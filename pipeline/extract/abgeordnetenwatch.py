"""Lädt Parlamentsmandate aus der abgeordnetenwatch-API (CC0) und schreibt sie als Ratsmandate.

Aufruf:  python -m pipeline.extract.abgeordnetenwatch berlin-abgeordnetenhaus
         python -m pipeline.extract.abgeordnetenwatch berlin-abgeordnetenhaus --offline   (nur gespeicherte Rohdaten)

Rohdaten: data/raw/<quelle>/periode-<id>.json (eine Datei je Wahlperiode, nicht im Repository).
Personen werden über das Register der Körperschaft zugeordnet: Wer im Abgeordnetenhaus sitzt und
unter demselben Namen in einem Berliner Aufsichtsrat, bekommt dieselbe Personen-ID.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import urllib.request
from pathlib import Path

from ..common import RAW, load_source, write_table
from ..ids import IDS, TITEL_RE, Register

API = "https://www.abgeordnetenwatch.de/api/v2/candidacies-mandates"
USER_AGENT = "open-beteiligungen (Open-Data-Projekt)"
# "SPD (Berlin 2021 - 2026)" -> "SPD"
FRAKTION_SUFFIX = re.compile(r"\s*\([^)]*\d{4}[^)]*\)\s*$")


def abrufen(periode: int, ziel: Path) -> dict:
    url = f"{API}?parliament_period={periode}&range_end=1000"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        inhalt = resp.read()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_bytes(inhalt)
    daten = json.loads(inhalt)
    gesamt = daten.get("meta", {}).get("result", {}).get("total")
    if gesamt is not None and gesamt > len(daten["data"]):
        raise SystemExit(f"Periode {periode}: {gesamt} Einträge, aber nur {len(daten['data'])} geladen. Paging nötig.")
    return daten


def fraktion(m: dict, stichtag: str | None) -> str | None:
    """Fraktion zum Ende des Mandats (bzw. die zuletzt gültige)."""
    mitglied = m.get("fraction_membership") or []
    if not mitglied:
        return None
    gueltig = [f for f in mitglied if not stichtag or (f.get("valid_from") or "") <= stichtag]
    f = (gueltig or mitglied)[-1]
    label = sauber((f.get("fraction") or {}).get("label") or "")
    return FRAKTION_SUFFIX.sub("", label) or None


def sauber(text: str) -> str:
    """Weiche Trennstriche (U+00AD) und doppelte Leerzeichen entfernen: 'BÜNDNIS 90/\xadDIE GRÜNEN'."""
    return " ".join(text.replace("\u00ad", "").split())


def parse(perioden: dict[int, dict], cfg: dict, ids_ordner: Path = IDS) -> dict[str, list[dict]]:
    """perioden: {periode_id: (Konfiguration der Periode, API-Antwort)}"""
    k, q = cfg["koerperschaft"], cfg["quelle"]
    reg_p = Register("person", ids_ordner)
    tab: dict[str, list[dict]] = {"koerperschaft": [{"id": k["id"], "ags": k["ags"], "name": k["name"], "typ": k["typ"]}],
                                  "quelle": [], "person": [], "ratsmandat": []}
    personen: dict[str, dict] = {}
    for pid_periode, (pcfg, daten) in perioden.items():
        for m in daten["data"]:
            if m.get("type") not in (None, "mandate"):
                continue
            label = sauber((m.get("politician") or {}).get("label", ""))
            if not label:
                continue
            titel = TITEL_RE.match(label)
            name = label[titel.end():].strip() if titel else label
            pid = reg_p.id_fuer(name, k["id"])
            personen.setdefault(pid, {"id": pid, "name": name, "titel": titel.group(0).strip() if titel else None})
            von = m.get("start_date") or pcfg["von"]
            bis = m.get("end_date") or pcfg["bis"]
            tab["ratsmandat"].append({
                "id": f"{q['id']}:{pid_periode}:{pid}", "person_id": pid, "koerperschaft_id": k["id"],
                "funktion": cfg["mandat"]["funktion"], "fraktion": fraktion(m, bis), "von": von, "bis": bis,
                "quelle_id": q["id"]})
    tab["person"] = list(personen.values())
    reg_p.speichern()
    return tab


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("quelle")
    ap.add_argument("--offline", action="store_true", help="keine Abfrage, nur gespeicherte Rohdaten nutzen")
    a = ap.parse_args()
    cfg = load_source(a.quelle)
    q = cfg["quelle"]
    perioden, hashes = {}, hashlib.sha256()
    for p in cfg["periode"]:
        roh = RAW / a.quelle / f"periode-{p['id']}.json"
        daten = json.loads(roh.read_text(encoding="utf-8")) if a.offline else abrufen(p["id"], roh)
        hashes.update(roh.read_bytes())
        perioden[p["id"]] = (p, daten)
        print(f"Periode {p['id']} ({p['label']}): {len(daten['data'])} Mandate")
    tab = parse(perioden, cfg)
    heute = dt.date.today().isoformat()
    tab["quelle"].append({"id": q["id"], "titel": q["titel"], "herausgeber": q["herausgeber"], "url": q["url"],
                          "stand": q.get("stand") or heute, "abgerufen": heute, "sha256": hashes.hexdigest(),
                          "lizenz": q.get("lizenz")})
    for t, rows in tab.items():
        write_table(t, q["id"], rows)
    ohne = sum(1 for r in tab["ratsmandat"] if not r["fraktion"])
    print("Geschrieben:", ", ".join(f"{t} {len(r)}" for t, r in tab.items()), f"({ohne} Mandate ohne Fraktion)")


if __name__ == "__main__":
    main()
