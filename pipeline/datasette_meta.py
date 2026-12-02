"""Schreibt die Datasette-Konfiguration (Titel, Lizenz, Quellen, gespeicherte Abfragen).

Aufruf:  python -m pipeline.datasette_meta
         datasette data/open_beteiligungen.db -m data/datasette.json

Jede Datei in queries/ wird zu einer Abfrage; die erste Kommentarzeile ist der Titel.
"""
from __future__ import annotations

import json

from .common import DATA, ROOT


def main() -> None:
    abfragen = {}
    for pfad in sorted((ROOT / "queries").glob("*.sql")):
        sql = pfad.read_text(encoding="utf-8")
        kommentare = [z[2:].strip() for z in sql.splitlines() if z.startswith("--")]
        abfragen[pfad.stem] = {"title": kommentare[0] if kommentare else pfad.stem,
                               "description": " ".join(kommentare[1:]), "sql": sql}
    meta = {
        "title": "open-beteiligungen",
        "description": "Wem gehören die öffentlichen Unternehmen, und wer sitzt in ihren Gremien? "
                       "Prototyp mit Daten aus Berlin und München. Jeder Eintrag verweist auf seine Quelle (quelle_id, seite).",
        "license": "CC BY 4.0 (Daten), MIT (Code)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "source": "Beteiligungsberichte, Amtsblätter, abgeordnetenwatch (siehe Tabelle quelle)",
        "databases": {"open_beteiligungen": {
            "queries": abfragen,
            "tables": {
                "gremiensitz": {"sort_desc": "berichtsjahr", "facets": ["berichtsjahr", "gremium", "rolle"]},
                "ratsmandat": {"facets": ["koerperschaft_id", "funktion", "fraktion"]},
                "beteiligung": {"facets": ["berichtsjahr"]},
                "kennzahl": {"facets": ["jahr"]},
            },
        }},
    }
    ziel = DATA / "datasette.json"
    ziel.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{ziel.relative_to(ROOT)} geschrieben ({len(abfragen)} Abfragen)")


if __name__ == "__main__":
    main()
