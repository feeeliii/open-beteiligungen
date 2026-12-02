"""Gemeinsame Hilfsfunktionen für die Pipeline."""
from __future__ import annotations

import csv
import re
import tomllib
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
DATA = ROOT / "data"
RAW = DATA / "raw"
SCHEMA = ROOT / "schema" / "schema.sql"
DB = DATA / "open_beteiligungen.db"

# Spalten je Tabelle, in der Reihenfolge des Schemas
TABLES: dict[str, list[str]] = {
    "koerperschaft": ["id", "ags", "name", "typ", "parent_id"],
    "quelle": ["id", "titel", "herausgeber", "url", "stand", "abgerufen", "sha256", "lizenz", "kennzahlen_anteilig"],
    "unternehmen": ["id", "name", "rechtsform", "registergericht", "register_nr", "lei", "sitz", "website"],
    "beteiligung": ["id", "eigentuemer_koerperschaft_id", "eigentuemer_unternehmen_id", "unternehmen_id",
                    "anteil_prozent", "berichtsjahr", "quelle_id", "seite"],
    "person": ["id", "name", "titel", "wikidata_id"],
    "gremiensitz": ["id", "person_id", "unternehmen_id", "gremium", "rolle", "von", "bis",
                    "berichtsjahr", "quelle_id", "seite"],
    "ratsmandat": ["id", "person_id", "koerperschaft_id", "funktion", "fraktion", "von", "bis", "quelle_id"],
    "kennzahl": ["id", "unternehmen_id", "jahr", "umsatz", "jahresergebnis", "bilanzsumme", "eigenkapital",
                 "investitionen", "zuschuss", "beschaeftigte", "verguetung_gf", "quelle_id", "seite"],
}


def load_source(name: str) -> dict:
    path = SOURCES / f"{name}.toml"
    if not path.exists():
        raise SystemExit(f"Quelle '{name}' nicht gefunden: {path}")
    with path.open("rb") as f:
        return tomllib.load(f)


def slugify(text: str) -> str:
    """Kleinbuchstaben, ASCII, Bindestriche: 'Berliner Bäder-Betriebe' -> 'berliner-baeder-betriebe'."""
    text = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def write_table(table: str, source_id: str, rows: list[dict]) -> Path:
    """Schreibt die Zeilen einer Quelle nach data/<tabelle>/<quelle>.csv (sortiert, für lesbare Diffs)."""
    cols = TABLES[table]
    out = DATA / table / f"{source_id}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda r: str(r.get("id", "")))
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="raise")
        w.writeheader()
        for r in rows:
            w.writerow({c: "" if r.get(c) is None else r.get(c) for c in cols})
    return out
