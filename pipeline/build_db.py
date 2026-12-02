"""Baut die SQLite-Datenbank aus den CSV-Dateien in data/<tabelle>/*.csv.

Aufruf:  python -m pipeline.build_db
Ergebnis: data/open_beteiligungen.db (wird bei jedem Lauf neu gebaut, nicht ins Repository)
"""
from __future__ import annotations

import csv
import sqlite3

from .common import DATA, DB, SCHEMA, TABLES

# Reihenfolge wegen Fremdschlüsseln
ORDER = ["koerperschaft", "quelle", "unternehmen", "person", "beteiligung", "gremiensitz", "ratsmandat", "kennzahl"]


def build() -> None:
    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.execute("PRAGMA foreign_keys = ON")

    for table in ORDER:
        cols = TABLES[table]
        rows: dict[str, dict] = {}
        for path in sorted((DATA / table).glob("*.csv")):
            with path.open(encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    # Gleiche ID aus mehreren Quellen (z. B. dasselbe Unternehmen): leere Felder ergänzen
                    if r["id"] in rows:
                        alt = rows[r["id"]]
                        for c in cols:
                            if not alt.get(c) and r.get(c):
                                alt[c] = r[c]
                    else:
                        rows[r["id"]] = r
        placeholders = ", ".join("?" for _ in cols)
        con.executemany(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})",
            [[(r.get(c) or None) for c in cols] for r in rows.values()],
        )
        print(f"{table:14} {len(rows):6} Zeilen")

    fehler = con.execute("PRAGMA foreign_key_check").fetchall()
    con.commit()
    con.close()
    if fehler:
        print(f"Achtung: {len(fehler)} verletzte Fremdschlüssel, z. B. {fehler[:3]}")
    print(f"Fertig: {DB}")


if __name__ == "__main__":
    build()
