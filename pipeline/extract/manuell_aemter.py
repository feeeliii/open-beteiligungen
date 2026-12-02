"""Liest von Hand gepflegte Ämter (Oberbürgermeister, Senat, Referent:innen …) als Ratsmandate ein.

Aufruf:  python -m pipeline.extract.manuell_aemter muenchen-aemter

CSV-Spalten: name, funktion, amt, partei, von, bis, beleg, hinweis
  - funktion: z. B. "Oberbürgermeister", "Referentin"; mit "amt" wird daraus "Referentin: Kreisverwaltungsreferat"
  - von/bis leer = nicht geprüft (unbegrenzt); "hinweis" sagt, was offen ist
  - beleg: URL, die das Amt belegt (Pflicht)
"""
from __future__ import annotations

import csv
import hashlib
import sys
from pathlib import Path

from ..common import ROOT, load_source, write_table
from ..ids import IDS, TITEL_RE, Register

PFLICHT = ("name", "funktion", "beleg")


def parse(zeilen: list[dict], cfg: dict, ids_ordner: Path = IDS) -> dict[str, list[dict]]:
    k, q = cfg["koerperschaft"], cfg["quelle"]
    reg_p = Register("person", ids_ordner)
    tab = {"koerperschaft": [{"id": k["id"], "ags": k["ags"], "name": k["name"], "typ": k["typ"]}],
           "quelle": [], "person": [], "ratsmandat": []}
    personen: dict[str, dict] = {}
    for n, z in enumerate(zeilen, start=2):
        fehlend = [c for c in PFLICHT if not (z.get(c) or "").strip()]
        if fehlend:
            raise SystemExit(f"Zeile {n}: {', '.join(fehlend)} fehlt")
        titel = TITEL_RE.match(z["name"].strip())
        name = z["name"].strip()[titel.end():].strip() if titel else z["name"].strip()
        pid = reg_p.id_fuer(name, k["id"])
        personen.setdefault(pid, {"id": pid, "name": name, "titel": titel.group(0).strip() if titel else None})
        funktion = z["funktion"].strip() + (f": {z['amt'].strip()}" if (z.get("amt") or "").strip() else "")
        schluessel = f"{funktion}|{z.get('von') or ''}"
        tab["ratsmandat"].append({
            "id": f"{q['id']}:{pid}:{hashlib.sha1(schluessel.encode()).hexdigest()[:6]}",
            "person_id": pid, "koerperschaft_id": k["id"], "funktion": funktion,
            "fraktion": (z.get("partei") or "").strip() or None,
            "von": (z.get("von") or "").strip() or None, "bis": (z.get("bis") or "").strip() or None,
            "quelle_id": q["id"]})
    tab["person"] = list(personen.values())
    reg_p.speichern()
    return tab


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    cfg = load_source(sys.argv[1])
    q = cfg["quelle"]
    pfad = ROOT / q["datei"]
    with pfad.open(encoding="utf-8", newline="") as f:
        zeilen = list(csv.DictReader(f))
    tab = parse(zeilen, cfg)
    tab["quelle"].append({"id": q["id"], "titel": q["titel"], "herausgeber": q["herausgeber"], "url": q["url"],
                          "stand": q.get("stand"), "sha256": hashlib.sha256(pfad.read_bytes()).hexdigest(),
                          "lizenz": q.get("lizenz")})
    for t, rows in tab.items():
        write_table(t, q["id"], rows)
    offen = sum(1 for z in zeilen if (z.get("hinweis") or "").strip())
    print(f"{len(tab['ratsmandat'])} Ämter, {len(tab['person'])} Personen ({offen} Zeilen mit offenem Hinweis)")


if __name__ == "__main__":
    main()
