"""Findet mögliche Dubletten: ähnliche Namen mit verschiedenen IDs.

Aufruf:  python -m pipeline.dubletten [person|unternehmen] [--schwelle 0.85]

Liest die Tabellen in data/ und das Register in ids/. Zeigt Paare mit ähnlichem Namen und als Indiz,
ob sie im selben Unternehmen sitzen (Personen) bzw. in welchen Berichten sie vorkommen (Unternehmen).
Ob ein Paar wirklich dasselbe ist, entscheidet ein Mensch; zusammengeführt wird mit
python -m pipeline.ids zusammenfuehren <art> <alte-id> <neue-id>
"""
from __future__ import annotations

import argparse
import csv
import difflib
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from .common import DATA
from .ids import IDS, TITEL_RE


def lesen(pfad: Path) -> list[dict]:
    with pfad.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def tabelle(name: str, data: Path) -> dict[str, list[dict]]:
    """quelle_id -> Zeilen"""
    return {p.stem: lesen(p) for p in sorted((data / name).glob("*.csv"))}


def kandidaten(art: str, schwelle: float, data: Path = DATA, ids: Path = IDS) -> list[dict]:
    namen: dict[str, str] = {}
    quellen: dict[str, set[str]] = defaultdict(set)
    for q, rows in tabelle(art, data).items():
        for r in rows:
            namen[r["id"]] = r["name"]
            quellen[r["id"]].add(q)

    gruppe: dict[str, str] = {}   # Personen nur innerhalb einer Körperschaft vergleichen
    if art == "person":
        for r in lesen(ids / "person.csv"):
            gruppe.setdefault(r["id"], r["koerperschaft"])
    firmen: dict[str, set[str]] = defaultdict(set)
    for rows in tabelle("gremiensitz", data).values():
        for r in rows:
            firmen[r["person_id"]].add(r["unternehmen_id"])
    firmenname = {r["id"]: r["name"] for rows in tabelle("unternehmen", data).values() for r in rows}

    def norm(n: str) -> str:
        return TITEL_RE.sub("", n).lower()

    nach_gruppe: dict[str, list[str]] = defaultdict(list)
    for i in namen:
        nach_gruppe[gruppe.get(i, "")].append(i)

    out = []
    for ids_ in nach_gruppe.values():
        for a, b in combinations(sorted(ids_, key=lambda i: namen[i]), 2):
            na, nb = norm(namen[a]), norm(namen[b])
            if abs(len(na) - len(nb)) > 8:
                continue
            r = difflib.SequenceMatcher(None, na, nb).ratio()
            if r < schwelle:
                continue
            gemeinsam = firmen[a] & firmen[b] if art == "person" else set()
            out.append({"aehnlichkeit": r, "a": a, "b": b, "name_a": namen[a], "name_b": namen[b],
                        "quellen_a": sorted(quellen[a]), "quellen_b": sorted(quellen[b]),
                        "gemeinsam": sorted(firmenname.get(u, u) for u in gemeinsam)})
    out.sort(key=lambda k: (not k["gemeinsam"], -k["aehnlichkeit"]))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("art", nargs="?", default="person", choices=["person", "unternehmen"])
    ap.add_argument("--schwelle", type=float, default=0.85)
    a = ap.parse_args()
    ks = kandidaten(a.art, a.schwelle)
    for k in ks:
        jahre = lambda qs: ",".join(q.rsplit("-", 1)[-1] for q in qs)
        print(f"{k['aehnlichkeit']:.2f}  {k['name_a']} ({k['a']}, {jahre(k['quellen_a'])})"
              f"  ~  {k['name_b']} ({k['b']}, {jahre(k['quellen_b'])})")
        if k["gemeinsam"]:
            print(f"      gemeinsam in: {'; '.join(k['gemeinsam'][:3])}")
    print(f"\n{len(ks)} Kandidaten. Zusammenführen: python -m pipeline.ids zusammenfuehren {a.art} <alte-id> <neue-id>")


if __name__ == "__main__":
    main()
