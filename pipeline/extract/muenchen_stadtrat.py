"""Liest die gewählten Münchner Stadtratsmitglieder aus der Bekanntmachung des Wahlergebnisses (Amtsblatt).

Aufruf:  python -m pipeline.extract.muenchen_stadtrat muenchen-stadtrat-2026

Das Amtsblatt ist zweispaltig, der Fließtext daher durcheinander; die Tabellen erkennt pdfplumber aber sauber:
  - Übersicht "Ordn.-zahl | Name des Wahlvorschlagsträgers | Stimmen | Sitze" (eine je Wahl: Stadtrat, dann
    die Bezirksausschüsse). Nur der Abschnitt bis zur zweiten Übersicht ist der Stadtrat.
  - "Wahlvorschlag | Kennwort": Beginn einer Liste
  - "Nr. | Familienname, Vorname | gültige Stimmen | Bewerber Nr.": erst die Gewählten, dann Listennachfolger.
    Gewählt ist, wer eine Nr. bis zur Zahl der Sitze hat.
Tabellen werden in Lesereihenfolge sortiert: linke Spalte von oben nach unten, dann rechte.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from ..common import RAW, ROOT, load_source, write_table
from ..ids import IDS, Register

TITEL_RE = re.compile(r"^((?:Prof\.|Dr\.(?:-Ing\.)?|h\.\s?c\.)\s*)+")


def tabellen_lesen(pdf: Path) -> list[list[dict]]:
    """Je Seite die Tabellen mit Spalte (0 = links, 1 = rechts), Oberkante und Zeilen. Zwischenspeicher wie beim FDB."""
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    cache = pdf.with_name(pdf.name + ".tables.json")
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("sha256") == sha:
            return data["seiten"]
    import pdfplumber
    print(f"Lese Tabellen aus {pdf.name} …")
    seiten = []
    with pdfplumber.open(pdf) as doc:
        for page in doc.pages:
            out = []
            for t in page.find_tables():
                x0, top = t.bbox[0], t.bbox[1]
                out.append({"spalte": 0 if x0 < page.width / 2 else 1, "top": round(top, 1), "rows": t.extract()})
            seiten.append(out)
    cache.write_text(json.dumps({"sha256": sha, "seiten": seiten}, ensure_ascii=False), encoding="utf-8")
    return seiten


def zelle(z: str | None) -> str:
    return " ".join((z or "").split())


def ganzzahl(z: str | None) -> int | None:
    z = zelle(z).replace(".", "")
    return int(z) if z.isdigit() else None


def person(zelle_name: str) -> dict:
    """'Dr. Menges Evelyne, Geschäftsführerin …' -> Name 'Evelyne Menges', Titel 'Dr.', Beruf '…'."""
    text = zelle(zelle_name)
    kopf, _, beruf = text.partition(",")
    titel = TITEL_RE.match(kopf)
    kopf = kopf[titel.end():].strip() if titel else kopf.strip()
    teile = kopf.split()
    name = f"{teile[-1]} {' '.join(teile[:-1])}" if len(teile) > 1 else kopf
    return {"name": name, "titel": titel.group(0).strip() if titel else None, "beruf": beruf.strip()}


def parse(seiten: list[list[dict]], cfg: dict, ids_ordner: Path = IDS) -> tuple[dict[str, list[dict]], list[dict]]:
    """Listen werden über die Nummerierung zugeordnet, nicht über den Kopf "Wahlvorschlag":
    Jede Liste beginnt mit Nr. 1, die Listen folgen in der Reihenfolge der Übersicht. Eine Tabelle, die mit
    einer höheren Nr. beginnt, gehört zu der Liste, deren Zählung dort weitergeht. Der Kopf dient zur Kontrolle
    und liefert den Listennamen mit Leerzeichen."""
    k, q, m = cfg["koerperschaft"], cfg["quelle"], cfg["mandat"]
    sitze: dict[int, int] = {}
    namen: dict[int, str] = {}
    reihenfolge: list[int] = []          # Ordnungszahlen in Reihenfolge der Übersicht
    letzte_nr: dict[int, int] = {}       # je begonnener Liste die zuletzt gelesene Nr.
    begonnen: list[int] = []
    kopf_liste: int | None = None        # zuletzt gesehener Kopf (nur zur Kontrolle)
    gewaehlte: list[tuple[int, dict]] = []
    nachfolger = 0
    hinweise: list[dict] = []
    uebersichten = 0

    def alle_begonnen() -> bool:
        return all(oz in begonnen for oz in reihenfolge if sitze[oz] > 0)

    def liste_fuer(erste_nr: int, nr_seite: int) -> int | None:
        nonlocal kopf_liste
        if erste_nr == 1:
            # Listen ohne Sitze haben keine Personentabelle (keine Gewählten, keine Nachfolger): nicht mitzählen
            offen = [oz for oz in reihenfolge if sitze[oz] > 0 and oz not in begonnen]
            if not offen:
                return None
            oz = offen[0]
            if kopf_liste in offen and kopf_liste != oz:
                oz = kopf_liste               # unverbrauchter Kopf direkt davor hat Vorrang vor der Zählung
            if uebersichten > 1 and kopf_liste != oz:
                return None                   # nach der Übersicht der Bezirksausschüsse: nur der erwartete Kopf zählt
            begonnen.append(oz)
            if kopf_liste is not None and kopf_liste != oz:
                hinweise.append({"seite": nr_seite, "liste": namen.get(oz),
                                 "zeile": f"Kopf nennt Liste {kopf_liste}, Zählung ergibt {oz}"})
            kopf_liste = None                 # Kopf verbraucht
            return oz
        # Fortsetzung: die Liste, an deren letzte Nr. die Tabelle am dichtesten anschließt
        kandidaten = [(erste_nr - letzte_nr[oz], oz) for oz in begonnen if letzte_nr.get(oz, 0) < erste_nr]
        if not kandidaten:
            hinweise.append({"seite": nr_seite, "liste": None, "zeile": f"Tabelle ab Nr. {erste_nr} passt zu keiner Liste"})
            return None
        return min(kandidaten)[1]

    for nr_seite, seite in enumerate(seiten, start=1):
        for t in sorted(seite, key=lambda t: (t["spalte"], t["top"])):
            rows = t["rows"] or []
            kopf = zelle(rows[0][0]) if rows and rows[0] else ""
            if reihenfolge and alle_begonnen() and uebersichten > 1:
                break                         # alle Listen begonnen und die nächste Wahl hat angefangen
            if kopf.startswith("Ordn."):
                uebersichten += 1
                if uebersichten > 1:          # Übersicht der Bezirksausschüsse: nicht mehr auswerten
                    continue
                for r in rows:
                    oz, s = ganzzahl(r[0]), ganzzahl(r[-1])
                    if oz is not None and s is not None:
                        sitze[oz], namen[oz] = s, zelle(r[1])
                        reihenfolge.append(oz)
            elif kopf.startswith("Wahlvorschlag") and uebersichten >= 1:
                for r in rows:
                    oz = ganzzahl(r[0])
                    if oz is not None:
                        kopf_liste = oz
                        if uebersichten == 1 and len(r) > 1 and zelle(r[1]):
                            namen[oz] = zelle(r[1])     # Kennwort mit Leerzeichen, schöner als in der Übersicht
            elif kopf.startswith("Nr.") and uebersichten >= 1:
                zeilen = [(ganzzahl(r[0]), r) for r in rows]
                erste = next((nr for nr, _ in zeilen if nr is not None), None)
                if erste is None:
                    continue
                if erste == 1 and reihenfolge and alle_begonnen():
                    continue                  # alle Stadtratslisten begonnen: das ist schon die nächste Wahl
                if erste > 1 and uebersichten > 1:
                    continue                  # Fortsetzungen nach der BA-Übersicht gehören zum Bezirksausschuss
                liste = liste_fuer(erste, nr_seite)
                for nr, r in zeilen:
                    if nr is None:
                        if zelle(r[0]) not in ("", "Nr."):
                            hinweise.append({"seite": nr_seite, "liste": namen.get(liste), "zeile": " | ".join(map(zelle, r))})
                        continue
                    if liste is None:
                        continue
                    letzte_nr[liste] = nr
                    if nr > sitze.get(liste, 0):
                        nachfolger += 1
                        continue
                    gewaehlte.append((liste, person(r[1])))
        if uebersichten > 1 and alle_begonnen():
            break

    reg_p = Register("person", ids_ordner)
    tab: dict[str, list[dict]] = {"koerperschaft": [{"id": k["id"], "ags": k["ags"], "name": k["name"], "typ": k["typ"]}],
                                  "quelle": [], "person": [], "ratsmandat": []}
    gelesen: dict[int, int] = {}
    for liste, p in gewaehlte:
        pid = reg_p.id_fuer(p["name"], k["id"])
        tab["person"].append({"id": pid, "name": p["name"], "titel": p["titel"]})
        tab["ratsmandat"].append({"id": f"{q['id']}:{pid}", "person_id": pid, "koerperschaft_id": k["id"],
                                  "funktion": m["funktion"], "fraktion": namen.get(liste),
                                  "von": m.get("von"), "bis": m.get("bis"), "quelle_id": q["id"]})
        gelesen[liste] = gelesen.get(liste, 0) + 1
    reg_p.speichern()
    bericht = [{"liste": namen.get(oz), "sitze": sitze[oz], "gelesen": gelesen.get(oz, 0)} for oz in reihenfolge]
    tab["_nachfolger"] = nachfolger      # nur fürs Protokoll, wird nicht geschrieben
    tab["_hinweise"] = hinweise
    return tab, bericht


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("quelle")
    a = ap.parse_args()
    cfg = load_source(a.quelle)
    q = cfg["quelle"]
    pdf = RAW / a.quelle / q["url"].rsplit("/", 1)[-1]
    if not pdf.exists():
        raise SystemExit(f"Keine Rohdatei ({pdf}). Erst: python -m pipeline.fetch {a.quelle}")
    meta_path = pdf.with_name(pdf.name + ".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    tab, bericht = parse(tabellen_lesen(pdf), cfg)
    nachfolger, hinweise = tab.pop("_nachfolger"), tab.pop("_hinweise")
    tab["quelle"].append({"id": q["id"], "titel": q["titel"], "herausgeber": q["herausgeber"], "url": q["url"],
                          "stand": q.get("stand"), "abgerufen": meta.get("abgerufen"), "sha256": meta.get("sha256"),
                          "lizenz": q.get("lizenz")})
    for t, rows in tab.items():
        write_table(t, q["id"], rows)

    review = ROOT / "review" / f"{q['id']}.csv"
    review.parent.mkdir(exist_ok=True)
    with review.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["liste", "sitze", "gelesen"])
        w.writeheader()
        w.writerows(bericht)
    for b in bericht:
        flag = "" if b["sitze"] == b["gelesen"] else "   <-- ABWEICHUNG"
        print(f"  {b['liste'][:45]:45} {b['sitze']:3} Sitze, {b['gelesen']:3} gelesen{flag}")
    print(f"{len(tab['ratsmandat'])} Stadtratsmitglieder (Soll {sum(b['sitze'] for b in bericht)}), "
          f"{nachfolger} Listennachfolger übersprungen, {len(hinweise)} unlesbare Zeilen")
    for h in hinweise[:10]:
        print(f"  S. {h['seite']} ({h['liste']}): {h['zeile'][:90]}")
    print(f"Prüfbericht: {review.relative_to(ROOT)}  (Stand {dt.date.today().isoformat()})")


if __name__ == "__main__":
    main()
