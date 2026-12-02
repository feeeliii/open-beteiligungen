"""Liest die Beteiligungsdaten des Landes Berlin (CSV) und schreibt sie in unsere Tabellen.

Aufruf:  python -m pipeline.extract.berlin_csv            (nimmt die zuletzt geladene Datei)
         python -m pipeline.extract.berlin_csv --datei pfad/zur/datei.csv
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
from pathlib import Path

from ..common import RAW, load_source, write_table
from ..ids import Register

SOURCE = "berlin"

ROLE_RE = re.compile(r"^(?P<name>.*?)\s+(?P<rolle>(?:\d\.\s*)?Stellv\.\s*Vorsitz\w*|Vorsitz\w*|Mitglied\w*)$")
ZEIT_RE = re.compile(r"^(?P<text>.*?)\s*\((?P<zeit>[^)]*)\)\s*$")
TITLE_RE = re.compile(r"^(Prof\.|Dr\.|Dr\.-Ing\.|med\.|h\.c\.|Ph\.D\.|Dipl\.-\S+)$")

RECHTSFORMEN = [
    (r"GmbH\s*&\s*Co\.?\s*KG", "GmbH & Co. KG"),
    (r"\bgGmbH\b|gemeinnützige\s+GmbH|gemeinnützige Betriebsgesellschaft mbH", "gGmbH"),
    (r"Anstalt des öffentlichen Rechts|\bAöR\b", "AöR"),
    (r"Aktiengesellschaft|\bAG\b", "AG"),
    (r"GmbH|Gesellschaft mit beschränkter Haftung|\bmbH\b", "GmbH"),
]


def rechtsform(name: str) -> str | None:
    for pattern, label in RECHTSFORMEN:
        if re.search(pattern, name):
            return label
    return None


def zahl(text: str | None) -> float | None:
    """'1640,31' -> 1640.31; leer -> None."""
    text = (text or "").strip()
    if not text:
        return None
    return float(text.replace(".", "").replace(",", ".")) if "," in text else float(text)


def mio(text: str | None) -> float | None:
    v = zahl(text)
    return None if v is None else round(v * 1_000_000)


def person_aus(raw: str) -> dict | None:
    """'Fischer, Severin, Dr.' -> {'name': 'Severin Fischer', 'titel': 'Dr.'}; Platzhalter wie 'N., N.' -> None."""
    raw = raw.strip()
    if not raw or raw.replace(" ", "") in {"N.,N.", "N.N.", "N.N"}:
        return None
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) == 1:
        return {"name": parts[0], "titel": None}
    nachname, vorname, rest = parts[0], parts[1], parts[2:]
    titel = " ".join(rest).strip() or None
    return {"name": f"{vorname} {nachname}", "titel": titel}


def rolle_norm(rolle: str) -> str:
    if "Stellv" in rolle:
        return "Stellv. Vorsitz"
    if rolle.startswith("Vorsitz"):
        return "Vorsitz"
    return "Mitglied"


def lese_csv(path: Path) -> list[dict]:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def letzte_datei(url: str) -> Path:
    path = RAW / SOURCE / url.rsplit("/", 1)[-1]
    if not path.exists():
        raise SystemExit(f"Keine Rohdatei gefunden ({path}). Erst: python -m pipeline.fetch {SOURCE}")
    return path


def extract(datei: Path | None = None) -> dict[str, int]:
    cfg = load_source(SOURCE)
    k, q = cfg["koerperschaft"], cfg["quelle"]
    datei = datei or letzte_datei(q["url"])
    meta_path = datei.with_name(datei.name + ".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    qid = q["id"]
    jahr_org, jahr_wirt = q["berichtsjahr_organe"], q["jahr_wirtschaftsdaten"]

    tabellen: dict[str, list[dict]] = {t: [] for t in
                                       ("koerperschaft", "quelle", "unternehmen", "beteiligung",
                                        "person", "gremiensitz", "kennzahl")}
    tabellen["koerperschaft"].append({"id": k["id"], "ags": k["ags"], "name": k["name"], "typ": k["typ"]})
    tabellen["quelle"].append({
        "id": qid, "titel": q["titel"], "herausgeber": q["herausgeber"], "url": q["url"], "stand": q["stand"],
        "abgerufen": meta.get("abgerufen"), "sha256": meta.get("sha256"), "lizenz": q["lizenz"],
        "kennzahlen_anteilig": 1 if q.get("kennzahlen_anteilig") else None,
    })
    personen: dict[str, dict] = {}
    warnungen: list[str] = []
    reg_u, reg_p = Register("unternehmen"), Register("person")

    def person_id(p: dict) -> str:
        pid = reg_p.id_fuer(p["name"], k["id"])
        personen.setdefault(pid, {"id": pid, "name": p["name"], "titel": p["titel"]})
        return pid

    for row in lese_csv(datei):
        name = row.get("unternehmen", "")
        if not name:
            continue
        uid = reg_u.id_fuer(name)
        sitz = " ".join(x for x in (row.get("plz"), row.get("ort")) if x) or None
        tabellen["unternehmen"].append({
            "id": uid, "name": name, "rechtsform": rechtsform(name), "sitz": sitz,
            "website": row.get("internet") or None,
        })
        tabellen["beteiligung"].append({
            "id": f"{qid}:{uid}", "eigentuemer_koerperschaft_id": k["id"], "unternehmen_id": uid,
            "anteil_prozent": zahl(row.get("anteil")), "berichtsjahr": jahr_org, "quelle_id": qid,
        })
        tabellen["kennzahl"].append({
            "id": f"{qid}:{uid}:{jahr_wirt}", "unternehmen_id": uid, "jahr": jahr_wirt,
            "umsatz": mio(row.get("umsatz")), "jahresergebnis": mio(row.get("jahresergebnis")),
            "bilanzsumme": mio(row.get("bilanzsumme")), "eigenkapital": mio(row.get("eigenkapital")),
            "investitionen": mio(row.get("investitionen")), "zuschuss": mio(row.get("zufuehrungen")),
            "beschaeftigte": zahl(row.get("beschaeftigte")), "quelle_id": qid,
        })

        # Geschäftsführung: "Nachname, Vorname, Titel; Nachname, Vorname (bis 31.10.2026)"
        gf = row.get("geschaeftsfuehrung", "")
        if gf and gf != "Komplementärin":
            for eintrag in gf.split(";"):
                text, bis = eintrag.strip(), None
                if m := ZEIT_RE.match(text):
                    text, bis = m["text"], m["zeit"].removeprefix("bis ").strip()
                if not (p := person_aus(text)):
                    continue
                pid = person_id(p)
                tabellen["gremiensitz"].append({
                    "id": f"{qid}:{uid}:{pid}:gf", "person_id": pid, "unternehmen_id": uid,
                    "gremium": "Geschäftsführung", "rolle": "Geschäftsführung", "bis": bis,
                    "berichtsjahr": jahr_org, "quelle_id": qid,
                })

        # Kontrollgremium: "Nachname, Vorname, Titel Vorsitz; Nachname, Vorname Mitglied; …"
        for eintrag in (row.get("kontrollgremium") or "").split(";"):
            eintrag = eintrag.strip()
            if not eintrag:
                continue
            m = ROLE_RE.match(eintrag)
            if not m:
                warnungen.append(f"{name}: Rolle nicht erkannt in '{eintrag}'")
                continue
            if not (p := person_aus(m["name"])):
                continue
            pid = person_id(p)
            rolle = rolle_norm(m["rolle"])
            tabellen["gremiensitz"].append({
                "id": f"{qid}:{uid}:{pid}:kg", "person_id": pid, "unternehmen_id": uid,
                "gremium": "Kontrollgremium", "rolle": rolle, "berichtsjahr": jahr_org, "quelle_id": qid,
            })

    tabellen["person"] = list(personen.values())

    # Doppelte IDs innerhalb der Quelle melden (z. B. gleiche Person zweimal im selben Gremium)
    for t in ("unternehmen", "gremiensitz"):
        ids = [r["id"] for r in tabellen[t]]
        if len(ids) != len(set(ids)):
            dup = sorted({i for i in ids if ids.count(i) > 1})
            warnungen.append(f"{t}: doppelte IDs {dup[:5]}")
            seen, unique = set(), []
            for r in tabellen[t]:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    unique.append(r)
            tabellen[t] = unique

    reg_u.speichern()
    reg_p.speichern()
    for t, rows in tabellen.items():
        write_table(t, qid, rows)
    for w in warnungen:
        print("Warnung:", w)
    counts = {t: len(r) for t, r in tabellen.items()}
    print("Geschrieben:", ", ".join(f"{t} {n}" for t, n in counts.items()))
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--datei", type=Path, help="statt der zuletzt geladenen Rohdatei")
    extract(ap.parse_args().datei)
