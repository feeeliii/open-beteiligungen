"""Liest den Finanzdaten- und Beteiligungsbericht der Landeshauptstadt München (PDF).

Aufruf:  python -m pipeline.extract.muenchen_pdf                 (aktueller Bericht, sources/muenchen.toml)
         python -m pipeline.extract.muenchen_pdf muenchen-2024   (älterer Jahrgang)

Ein Datenblatt beginnt auf der Seite mit der Zeile "Rechtsform: …"; die Zeile davor ist der Firmenname.
Aus jedem Datenblatt werden gelesen: Stammdaten, Gesellschafter (-> Beteiligungen), Geschäftsführung,
Kontrollgremium und Kennzahlen. Ein Prüfbericht landet in review/<quelle>.csv.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path

from ..common import RAW, ROOT, load_source, write_table
from ..ids import IDS, Register

SOURCE = "muenchen"
LHM = "Landeshauptstadt München"

# Überschriften, die einen Abschnitt beginnen oder beenden
GF_KOEPFE = {"Geschäftsführung", "Werkleitung", "Vorstand", "Betriebsleitung"}
GREMIEN = {"Aufsichtsrat", "Verwaltungsrat", "Beirat", "Board of Directors", "Kuratorium"}
AUSSCHUESSE = {"Werkausschuss", "Kommunalausschuss", "Gesellschafterversammlung"}
ABSCHNITTE = GF_KOEPFE | GREMIEN | AUSSCHUESSE | {
    "Gesellschafter", "Beteiligungen", "Beschäftigte", "Leistungsdaten", "Allgemeine Bemerkungen zu den Daten",
    "Finanzielle Zielvorgaben, Garantieverpflichtungen", "Gegenstand und Aufgaben des Unternehmens",
    "Bilanzdaten (in Tsd. €)", "Daten der Erfolgsrechnung (in Tsd. €)", "Sichtbare Finanzhilfen (Stadt)",
    "Finanzielle Zielvorgaben", "Garantieverpflichtungen",
}
ENDE_PRAEFIXE = ("Die Mitglieder", "Der Geschäftsführer", "Die Geschäftsführerin", "Die Geschäftsführung",
                 "Basierend auf", "Die Angabe", "Die Bezüge", "Herr ", "Frau ", "Die Werkleitung", "Der Vorstand",
                 "Die Mitglieder des", "vgl. ")

ROLLE_RE = re.compile(
    r"^(?P<name>.+?)\s+(?P<rolle>(?:\d\.\s*)?(?:[\wäöüß\-]+\(r\)\s+)?(?:[\wäöüß\-]+\(r\)|[\wäöüß\-]+/-in"
    r"|(?:[Ss]tellvertretende[rs]?\s+)?Vorsitzende[r]?|Geschäftsführer(?:in)?|Sprecher(?:in)?"
    r"|stellvertretendes Mitglied|Mitglied|Vorstandsvorsitz\w*|Vorstand|Geschäftsführung))$")
ZEIT_RE = re.compile(r"\s*\((?P<zeit>[^)]*\d{4}[^)]*)\)")
DATUM_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
GESELLSCHAFTER_RE = re.compile(r"^(?P<name>.+?)\s+(?P<betrag>[\d.,]+)\s+Tsd\.\s*€\s+(?P<pct>[\d.,]+)\s*%$")
TRAEGER_RE = re.compile(r"^(?P<name>.+?)\s+alleinige[rs]?\s+Träger(?:in)?$")
TITEL_RE = re.compile(r"^((?:Prof\.|Dr\.-Ing\.|Dr\.|med\.|h\.\s?c\.|Ph\.D\.|Dipl\.-\S+)\s*)+")
# Firmen und Organisationen (stehen in Personenlisten, sind aber keine Personen)
KONZERN_RE = re.compile(r"\s*[-–]\s*Konzern$")  # "Stadtwerke München GmbH - Konzern"
FIRMA_RE = re.compile(
    r"\b(?:GmbH|mbH|AG|KG|Ltd|LLC|SAS|AS|AB)\b|\b(?:S\.L\.|B\.V\.|e\.\s?V\.)"
    r"|kammer\b|[Vv]erband\b|[Vv]erein\b|[Cc]lub\b|\b(?:Stadt|Landeshauptstadt|Landkreis|Gemeinde|Freistaat"
    r"|Bezirk|Stiftung|Universität|Hochschule)\b")
JAHRE_RE = re.compile(r"^(20\d{2})(\s+20\d{2}){2,}$")
ZAHL_RE = r"-?[\d.]+(?:,\d+)?"

KENNZAHLEN = {  # Zeilenanfang im Bericht -> (Spalte, Faktor)
    "Erlöse / Gebühren / Entgelte": ("umsatz", 1000),
    "Jahresüberschuss / -fehlbetrag": ("jahresergebnis", 1000),
    "Summe Aktiva": ("bilanzsumme", 1000),
    "Eigenkapital": ("eigenkapital", 1000),
    "Gesamt-Summe Finanzhilfen (Stadt)": ("zuschuss", 1000),
    "Durchschnittliches Vollzeitäquivalent": ("beschaeftigte", 1),
}


def iso(text: str) -> str | None:
    m = DATUM_RE.search(text)
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def zahl(text: str) -> float | None:
    text = text.strip()
    if text in {"", "-"}:
        return None
    return float(text.replace(".", "").replace(",", "."))


# ---------- PDF lesen (mit Zwischenspeicher, weil 800 Seiten dauern) ----------

def seiten_lesen(pdf: Path) -> list[str]:
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    cache = pdf.with_name(pdf.name + ".pages.json")
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("sha256") == sha:
            return data["pages"]
    import pdfplumber
    print(f"Lese {pdf.name} … (einmalig, dauert ein bis zwei Minuten)")
    with pdfplumber.open(pdf) as doc:
        pages = [p.extract_text() or "" for p in doc.pages]
    cache.write_text(json.dumps({"sha256": sha, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return pages


# ---------- Datenblätter finden und zerlegen ----------

def datenblaetter(pages: list[str]) -> list[dict]:
    """Findet Datenblätter: Startseite = Seite mit 'Rechtsform:'; endet vor dem nächsten Start (max. 8 Seiten)."""
    starts = []
    for i, text in enumerate(pages):
        zeilen = [z.strip() for z in text.splitlines()]
        for j, z in enumerate(zeilen):
            if z.startswith("Rechtsform:") and j > 0:
                # Zeile 0 = Bereich (z. B. "Stadtwerke München"), dazwischen der Firmenname (auch zweizeilig)
                name = " ".join(zeilen[1:j]) if j > 1 else zeilen[0]
                starts.append((i, name, zeilen[0] if j > 1 else ""))
                break
    def zeilen_von(a: int, b: int) -> list[str]:
        return [z.strip() for p in pages[a:b] for z in p.splitlines() if z.strip()]

    blaetter = []
    for n, (i, name, bereich) in enumerate(starts):
        naechster = starts[n + 1][0] if n + 1 < len(starts) else len(pages)
        ende = min(naechster, i + 8)
        if KONZERN_RE.search(name):
            # Konzernblatt (z. B. Stadtwerke, Flughafen, Messe, Münchner Wohnen): Danach folgt das Datenblatt der
            # Muttergesellschaft selbst, ohne eigene "Rechtsform:"-Zeile; seine erste Seite beginnt mit ihrem Namen.
            mutter = KONZERN_RE.sub("", name)
            k = next((x for x in range(i + 1, naechster) if erste_zeile(pages[x]) == mutter), None)
            if k is not None:
                blaetter.append({"name": name, "bereich": bereich, "von": i + 1, "bis": k,
                                 "zeilen": zeilen_von(i, k)})
                # Stammdaten (Rechtsform, Gesellschafter) stehen nur im Kopf des Konzernblatts: bis zur ersten
                # Jahreszeile übernehmen, damit keine Konzernzahlen bei der GmbH landen. GmbH-Seiten zuerst.
                kopf = list(itertools.takewhile(lambda z: not JAHRE_RE.match(z), zeilen_von(i, k)))
                ende_m = min(naechster, k + 8)
                blaetter.append({"name": mutter, "bereich": bereich, "von": k + 1, "bis": ende_m,
                                 "seite": f"{i + 1}, {k + 1}–{ende_m}",
                                 "zeilen": zeilen_von(k, ende_m) + kopf})
                continue
        blaetter.append({"name": name, "bereich": bereich, "von": i + 1, "bis": ende, "zeilen": zeilen_von(i, ende)})
    return blaetter


def erste_zeile(text: str) -> str:
    return next((z.strip() for z in text.splitlines() if z.strip()), "")


def feld(zeilen: list[str], key: str) -> str | None:
    for z in zeilen:
        if z.startswith(key):
            return z[len(key):].strip() or None
    return None


def abschnitt(zeilen: list[str], koepfe: set[str]) -> tuple[str, list[str]] | None:
    """Zeilen unter einer Überschrift (nach der Zeile 'Funktion' bzw. 'Kapitalanteil') bis zur nächsten Überschrift."""
    for i, z in enumerate(zeilen):
        if z in koepfe:
            out = []
            for z2 in zeilen[i + 1:]:
                if z2 in {"Funktion", "Kapitalanteil"}:
                    continue
                if z2 in ABSCHNITTE or z2.startswith(ENDE_PRAEFIXE) or z2.isdigit():
                    break
                out.append(z2)
            return z, out
    return None


def person_zeile(z: str) -> dict | None:
    zeiten = ZEIT_RE.findall(z)
    rest = ZEIT_RE.sub("", z).strip()
    m = ROLLE_RE.match(rest)
    if not m:
        return None
    name = m["name"].strip()
    titel = TITEL_RE.match(name)
    von = bis = None
    for t in zeiten:
        if t.startswith("ab") or t.startswith("seit"):
            von = iso(t)
        elif t.startswith("bis"):
            bis = iso(t)
        elif len(DATUM_RE.findall(t)) == 2:
            von, bis = (iso(x) for x in t.replace("–", " ").replace("-", " ").split() if DATUM_RE.search(x))
    return {"name": name[titel.end():] if titel else name, "titel": titel.group(0).strip() if titel else None,
            "rolle": m["rolle"], "von": von, "bis": bis, "zeit_roh": "; ".join(zeiten)}


def rolle_norm(rolle: str, gf: bool) -> str:
    r = rolle.lower()
    if "vorsitz" in r:
        return "Stellv. Vorsitz" if "stellv" in r else "Vorsitz"
    if gf:
        return "Geschäftsführung"
    return "Mitglied"


def kennzahlen(zeilen: list[str], jahr: int) -> dict:
    """Liest Jahresreihen: Kopfzeile '2021 2022 2023 2024 2025', darunter 'Bezeichnung w1 w2 …'.
    Werte werden den Jahren von links zugeordnet (fehlende Planwerte stehen rechts)."""
    out, jahre = {}, None
    for z in zeilen:
        if JAHRE_RE.match(z):
            jahre = [int(x) for x in z.split()]
            continue
        if not jahre:
            continue
        for label, (spalte, faktor) in KENNZAHLEN.items():
            if z.startswith(label + " ") and spalte not in out:
                werte = re.findall(ZAHL_RE + r"|(?<=\s)-(?=\s|$)", z[len(label):])
                if jahr in jahre and jahre.index(jahr) < len(werte):
                    v = zahl(werte[jahre.index(jahr)])
                    out[spalte] = None if v is None else v * faktor
    return out


VERGUETUNG_RE = re.compile(r"erhielt(?:en)? für das Geschäftsjahr (\d{4}) insgesamt ([\d.,]+) Tsd\. €")


def parse(pages: list[str], cfg: dict, ids_ordner: Path = IDS) -> tuple[dict[str, list[dict]], list[dict]]:
    k, q = cfg["koerperschaft"], cfg["quelle"]
    qid, jahr_org, jahr_wirt = q["id"], q["berichtsjahr_organe"], q["jahr_wirtschaftsdaten"]
    reg_u, reg_p = Register("unternehmen", ids_ordner), Register("person", ids_ordner)  # leise, wenn nicht ids/
    blaetter = [b for b in datenblaetter(pages) if not KONZERN_RE.search(b["name"])]
    namen = {b["name"] for b in blaetter}

    tab: dict[str, list[dict]] = {t: [] for t in ("koerperschaft", "quelle", "unternehmen", "beteiligung",
                                                 "person", "gremiensitz", "kennzahl")}
    tab["koerperschaft"].append({"id": k["id"], "ags": k["ags"], "name": k["name"], "typ": k["typ"]})
    stand = next((iso(feld(b["zeilen"], "Stand der Firmendaten:") or "") for b in blaetter), None)
    tab["quelle"].append({"id": qid, "titel": q["titel"], "herausgeber": q["herausgeber"], "url": q["url"],
                          "stand": q.get("stand") or stand, "lizenz": q.get("lizenz") or None})
    personen: dict[str, dict] = {}
    bericht: list[dict] = []

    for b in blaetter:
        z = b["zeilen"]
        seite = b.get("seite") or (f"{b['von']}–{b['bis']}" if b["bis"] > b["von"] else str(b["von"]))
        uid = reg_u.id_fuer(b["name"])
        hinweise: list[str] = []
        externe: list[str] = []
        ort = None
        for i, line in enumerate(z):
            if line.startswith("Firmensitz:") and i + 1 < len(z) and re.match(r"^\d{5}\s", z[i + 1]):
                ort = z[i + 1]
        tab["unternehmen"].append({"id": uid, "name": b["name"], "rechtsform": feld(z, "Rechtsform:"), "sitz": ort})

        # Gesellschafter -> Beteiligungen
        ges = abschnitt(z, {"Gesellschafter"})
        for line in (ges[1] if ges else []):
            clean = ZEIT_RE.sub("", line).strip()
            m = GESELLSCHAFTER_RE.match(clean)
            if m:
                owner, pct = m["name"].strip(), zahl(m["pct"])
            elif mt := TRAEGER_RE.match(clean):
                owner, pct = mt["name"].strip(), 100.0
            else:
                hinweise.append(f"Gesellschafter nicht gelesen: {line}")
                continue
            if owner == LHM:
                eig_k, eig_u = k["id"], None
            elif owner in namen:
                eig_k, eig_u = None, reg_u.id_fuer(owner)
            else:
                externe.append(f"{owner} ({pct:g} %)")
                continue
            tab["beteiligung"].append({
                "id": f"{qid}:{uid}:{eig_k or eig_u}", "eigentuemer_koerperschaft_id": eig_k,
                "eigentuemer_unternehmen_id": eig_u, "unternehmen_id": uid, "anteil_prozent": pct,
                "berichtsjahr": jahr_org, "quelle_id": qid, "seite": seite})

        # Geschäftsführung und Kontrollgremium
        zaehler = {"gf": 0, "gremium": 0}
        gefuehrt_durch: list[str] = []
        organisationen: list[str] = []
        nicht_besetzt: list[str] = []
        for koepfe, gf in ((GF_KOEPFE, True), (GREMIEN, False)):
            sec = abschnitt(z, koepfe)
            if not sec:
                continue
            gremium, lines = sec
            if lines and lines[0].lower().startswith("nicht besetzt"):
                nicht_besetzt.append(gremium)
                continue
            for line in lines:
                p = person_zeile(line)
                if not p:
                    # Personen stehen am Anfang des Abschnitts; danach folgt Erklärtext
                    if not zaehler["gf" if gf else "gremium"] and not gefuehrt_durch:
                        hinweise.append(f"{gremium}: Zeile nicht gelesen: {line}")
                    break
                if FIRMA_RE.search(p["name"]):
                    # in der Geschäftsführung: Komplementär-Gesellschaft; im Gremium: entsendende Organisation
                    (gefuehrt_durch if gf else organisationen).append(p["name"])
                    continue
                pid = reg_p.id_fuer(p["name"], k["id"])
                personen.setdefault(pid, {"id": pid, "name": p["name"], "titel": p["titel"]})
                g = "Geschäftsführung" if gf else gremium
                tab["gremiensitz"].append({
                    "id": f"{qid}:{uid}:{pid}:{'gf' if gf else 'kg'}", "person_id": pid, "unternehmen_id": uid,
                    "gremium": g, "rolle": rolle_norm(p["rolle"], gf), "von": p["von"], "bis": p["bis"],
                    "berichtsjahr": jahr_org, "quelle_id": qid, "seite": seite})
                zaehler["gf" if gf else "gremium"] += 1
                if p["zeit_roh"] and not (p["von"] or p["bis"]):
                    hinweise.append(f"Zeitangabe nicht gelesen: {line}")

        # Kennzahlen
        kz = kennzahlen(z, jahr_wirt)
        verg = VERGUETUNG_RE.search(" ".join(z))
        if verg and int(verg[1]) == jahr_wirt:
            kz["verguetung_gf"] = zahl(verg[2]) * 1000
        if kz:
            tab["kennzahl"].append({"id": f"{qid}:{uid}:{jahr_wirt}", "unternehmen_id": uid, "jahr": jahr_wirt,
                                    "quelle_id": qid, "seite": seite, **kz})

        bericht.append({"seite": seite, "unternehmen": b["name"], "bereich": b["bereich"],
                        "kapitalanteil_lhm": feld(z, "Kapitalanteil LHM:"), "geschaeftsfuehrung": zaehler["gf"],
                        "gefuehrt_durch": "; ".join(gefuehrt_durch), "nicht_besetzt": "; ".join(nicht_besetzt),
                        "gremium": zaehler["gremium"], "organisationen_im_gremium": "; ".join(organisationen),
                        "umsatz": kz.get("umsatz"),
                        "externe_gesellschafter": "; ".join(externe), "hinweise": " | ".join(hinweise)})

    # doppelte IDs zusammenführen (z. B. Person mit zwei Funktionen im selben Gremium)
    for t in tab:
        seen: dict[str, dict] = {}
        for r in tab[t]:
            seen.setdefault(r["id"], r)
        tab[t] = list(seen.values())
    tab["person"] = list(personen.values())
    reg_u.speichern()
    reg_p.speichern()
    return tab, bericht


STAND_RE = re.compile(r"Stand der Firmendaten:\s*(\d{2}\.\d{2}\.\d{4})")


def extract(name: str = SOURCE) -> None:
    """name = Datei in sources/, z. B. 'muenchen' (aktueller Bericht) oder 'muenchen-2024'."""
    cfg = load_source(name)
    url = cfg["quelle"]["url"]
    pdf = RAW / name / url.rsplit("/", 1)[-1]
    if not pdf.exists():
        raise SystemExit(f"Keine Rohdatei gefunden ({pdf}). Erst: python -m pipeline.fetch {name}")
    meta_path = pdf.with_name(pdf.name + ".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    pages = seiten_lesen(pdf)
    # Plausibilität: passt der Stand im PDF zur Angabe in sources/<name>.toml?
    staende = Counter(m for p in pages for m in STAND_RE.findall(p))
    if staende:
        haeufigster = iso(staende.most_common(1)[0][0])
        if haeufigster != cfg["quelle"].get("stand"):
            print(f"WARNUNG: Stand der Firmendaten im PDF ist meist {haeufigster}, "
                  f"in sources/{name}.toml steht {cfg['quelle'].get('stand')!r}")
    tab, bericht = parse(pages, cfg)
    tab["quelle"][0].update({"abgerufen": meta.get("abgerufen"), "sha256": meta.get("sha256")})

    qid = cfg["quelle"]["id"]
    for t, rows in tab.items():
        write_table(t, qid, rows)
    review = ROOT / "review" / f"{qid}.csv"
    review.parent.mkdir(exist_ok=True)
    with review.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(bericht[0].keys()) if bericht else ["seite"])
        w.writeheader()
        w.writerows(bericht)

    ohne = sum(1 for b in bericht if b["geschaeftsfuehrung"] == 0 and not b["gefuehrt_durch"] and not b["nicht_besetzt"])
    mit_hinweis = sum(1 for b in bericht if b["hinweise"])
    print(f"{len(bericht)} Datenblätter gelesen; {ohne} ohne erkannte Geschäftsführung "
          f"(KGs mit Komplementär und 'nicht besetzt' ausgenommen); {mit_hinweis} mit Hinweisen")
    print("Geschrieben:", ", ".join(f"{t} {len(r)}" for t, r in tab.items()))
    print(f"Prüfbericht: {review.relative_to(ROOT)}  (Stand {dt.date.today().isoformat()})")


if __name__ == "__main__":
    extract(sys.argv[1] if len(sys.argv) > 1 else SOURCE)
