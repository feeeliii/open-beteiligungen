"""Exportiert die Datenbank als JSON für die Website (site/).

Aufruf:  python -m pipeline.export_site
Ergebnis: site/src/data/{koerperschaften,unternehmen,personen,quellen}.json

Ein Unternehmen gehört zu einer Körperschaft, wenn diese es direkt oder über Töchter hält
oder wenn es in einer Quelle dieser Körperschaft vorkommt.
"""
from __future__ import annotations

import csv
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from .common import DATA, DB, ROOT

ZIEL = ROOT / "site" / "src" / "data"


def zeilen(db: sqlite3.Connection, sql: str, *args) -> list[dict]:
    cur = db.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def quelle_koerperschaft(data: Path = DATA) -> dict[str, str]:
    """quelle_id -> koerperschaft_id (aus data/koerperschaft/<quelle>.csv)."""
    out = {}
    for pfad in (data / "koerperschaft").glob("*.csv"):
        with pfad.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                out[pfad.stem] = r["id"]
    return out


def exportieren(db_pfad: Path = DB, ziel: Path = ZIEL, q2k: dict[str, str] | None = None) -> dict[str, int]:
    db = sqlite3.connect(db_pfad)
    q2k = quelle_koerperschaft() if q2k is None else q2k
    ziel.mkdir(parents=True, exist_ok=True)

    koerperschaften = {k["id"]: k for k in zeilen(db, "select * from koerperschaft")}
    quellen = {q["id"]: dict(q, koerperschaft_id=q2k.get(q["id"])) for q in zeilen(db, "select * from quelle")}
    unternehmen = {u["id"]: u for u in zeilen(db, "select * from unternehmen")}
    personen = {p["id"]: p for p in zeilen(db, "select * from person")}

    # Zuordnung Unternehmen -> Körperschaften: Beteiligungsketten von oben nach unten
    kinder = defaultdict(set)
    direkt = defaultdict(set)
    for b in zeilen(db, "select * from beteiligung"):
        if b["eigentuemer_koerperschaft_id"]:
            direkt[b["eigentuemer_koerperschaft_id"]].add(b["unternehmen_id"])
        elif b["eigentuemer_unternehmen_id"]:
            kinder[b["eigentuemer_unternehmen_id"]].add(b["unternehmen_id"])
    zu_k = defaultdict(set)
    for k, start in direkt.items():
        stapel = list(start)
        while stapel:
            u = stapel.pop()
            if k in zu_k[u]:
                continue
            zu_k[u].add(k)
            stapel.extend(kinder[u])
    for t in ("gremiensitz", "kennzahl", "beteiligung"):
        for r in zeilen(db, f"select unternehmen_id, quelle_id from {t}"):
            if q2k.get(r["quelle_id"]):
                zu_k[r["unternehmen_id"]].add(q2k[r["quelle_id"]])

    # Gremiensitze (mit "aktiv" laut Sicht gremiensitz_aktuell)
    aktiv = {r["id"] for r in zeilen(db, "select id from gremiensitz_aktuell")}
    sitze = zeilen(db, "select * from gremiensitz order by berichtsjahr desc, gremium, rolle")
    mandate = zeilen(db, "select * from ratsmandat order by von")
    beteiligungen = zeilen(db, "select * from beteiligung order by berichtsjahr desc")
    kennzahlen = zeilen(db, "select * from kennzahl order by jahr")

    u_out = {}
    for uid, u in unternehmen.items():
        u_out[uid] = dict(u, koerperschaften=sorted(zu_k[uid]), eigentuemer=[], toechter=[], gremien={}, kennzahlen=[],
                          quellen=set())
    for b in beteiligungen:
        uid, owner_u, owner_k = b["unternehmen_id"], b["eigentuemer_unternehmen_id"], b["eigentuemer_koerperschaft_id"]
        eintrag = {"anteil": b["anteil_prozent"], "jahr": b["berichtsjahr"], "quelle": b["quelle_id"], "seite": b["seite"]}
        if uid in u_out:
            if owner_k:
                u_out[uid]["eigentuemer"].append(dict(eintrag, typ="koerperschaft", id=owner_k,
                                                      name=koerperschaften.get(owner_k, {}).get("name", owner_k)))
            elif owner_u in unternehmen:
                u_out[uid]["eigentuemer"].append(dict(eintrag, typ="unternehmen", id=owner_u, name=unternehmen[owner_u]["name"]))
            u_out[uid]["quellen"].add(b["quelle_id"])
        if owner_u in u_out and uid in unternehmen:
            u_out[owner_u]["toechter"].append(dict(eintrag, id=uid, name=unternehmen[uid]["name"]))
    for s in sitze:
        if s["unternehmen_id"] not in u_out or s["person_id"] not in personen:
            continue
        jahr = str(s["berichtsjahr"])
        u_out[s["unternehmen_id"]]["gremien"].setdefault(jahr, []).append({
            "person": s["person_id"], "name": personen[s["person_id"]]["name"], "gremium": s["gremium"],
            "rolle": s["rolle"], "von": s["von"], "bis": s["bis"], "aktiv": s["id"] in aktiv,
            "quelle": s["quelle_id"], "seite": s["seite"]})
        u_out[s["unternehmen_id"]]["quellen"].add(s["quelle_id"])
    for kz in kennzahlen:
        if kz["unternehmen_id"] in u_out:
            u_out[kz["unternehmen_id"]]["kennzahlen"].append({k: v for k, v in kz.items() if k not in ("id", "unternehmen_id")})
            u_out[kz["unternehmen_id"]]["quellen"].add(kz["quelle_id"])
    for u in u_out.values():
        u["quellen"] = sorted(u["quellen"])
        # Eigentümer nur aus dem jüngsten Jahr anzeigen, Töchter ebenso (ältere bleiben in der Zeitreihe der Daten)
        for feld in ("eigentuemer", "toechter"):
            if u[feld]:
                j = max(e["jahr"] or 0 for e in u[feld])
                gesehen, liste = set(), []
                for e in u[feld]:
                    if (e["jahr"] or 0) == j and e["id"] not in gesehen:
                        gesehen.add(e["id"])
                        liste.append(e)
                u[feld] = sorted(liste, key=lambda e: -(e["anteil"] or 0))

    p_out = {}
    for pid, p in personen.items():
        p_out[pid] = dict(p, sitze=[], mandate=[])
    for s in sitze:
        if s["person_id"] in p_out and s["unternehmen_id"] in unternehmen:
            p_out[s["person_id"]]["sitze"].append({
                "unternehmen": s["unternehmen_id"], "name": unternehmen[s["unternehmen_id"]]["name"],
                "gremium": s["gremium"], "rolle": s["rolle"], "jahr": s["berichtsjahr"], "von": s["von"], "bis": s["bis"],
                "aktiv": s["id"] in aktiv, "quelle": s["quelle_id"], "seite": s["seite"]})
    for m in mandate:
        if m["person_id"] in p_out:
            p_out[m["person_id"]]["mandate"].append({k: m[k] for k in ("funktion", "fraktion", "von", "bis", "koerperschaft_id", "quelle_id")})
    # Personen ohne Gremiensitz (nur Mandat) werden nicht exportiert: Die Seite ist über Gremien.
    p_out = {pid: p for pid, p in p_out.items() if p["sitze"]}

    k_out = []
    for kid, k in koerperschaften.items():
        uids = [uid for uid, u in u_out.items() if kid in u["koerperschaften"]]
        pids = {s["person"] for uid in uids for js in u_out[uid]["gremien"].values() for s in js}
        jahre = sorted({int(j) for uid in uids for j in u_out[uid]["gremien"]})
        k_out.append(dict(k, unternehmen=len(uids), personen=len(pids), jahre=jahre,
                          quellen=sorted(q for q, kk in q2k.items() if kk == kid and q in quellen)))

    dateien = {"koerperschaften": k_out, "unternehmen": list(u_out.values()), "personen": list(p_out.values()),
               "quellen": list(quellen.values())}
    for name, inhalt in dateien.items():
        (ziel / f"{name}.json").write_text(json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {name: len(inhalt) for name, inhalt in dateien.items()}


def main() -> None:
    n = exportieren()
    print("Exportiert nach site/src/data/:", ", ".join(f"{k} {v}" for k, v in n.items()))


if __name__ == "__main__":
    main()
