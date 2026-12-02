"""Register für stabile IDs von Unternehmen und Personen.

Eine ID wird einmal vergeben und ändert sich nie. Sie ist zufällig und sagt nichts über den Namen.
Das Register ordnet jeder bekannten Schreibweise (Schlüssel) eine ID zu:

    ids/unternehmen.csv   id, schluessel, name
    ids/person.csv        id, koerperschaft, schluessel, name

Mehrere Zeilen mit derselben ID = mehrere Schreibweisen derselben Einheit (z. B. nach Umfirmierung).
Personen werden nur innerhalb einer Körperschaft automatisch zugeordnet. Dass zwei Einträge
aus verschiedenen Körperschaften dieselbe Person sind, wird von Hand eingetragen: eine weitere
Zeile mit der vorhandenen ID und der anderen Körperschaft.
"""
from __future__ import annotations

import csv
import re
import secrets
from pathlib import Path

from .common import ROOT, slugify

IDS = ROOT / "ids"

TITEL_RE = re.compile(r"\b(Prof\.|Dr\.-Ing\.|Dr\.|med\.|h\.\s?c\.|Ph\.D\.|Dipl\.-\S+)\s*")


LIQUIDATION_RE = re.compile(r"\s+(?:i\.\s?L\.|i\.\s?A\.|in Liquidation|in Abwicklung)\s*$")


def schluessel_unternehmen(name: str) -> str:
    """Vergleichsschlüssel für Firmennamen: Kleinschreibung, Umlaute, Satzzeichen vereinheitlicht.
    Die Rechtsform bleibt drin, damit 'X GmbH' und 'X GmbH & Co. KG' getrennt bleiben.
    Ein Zusatz wie 'i.L.' (in Liquidation) ist ein Status, kein neues Unternehmen."""
    return slugify(LIQUIDATION_RE.sub("", name))


def schluessel_person(name: str) -> str:
    """Vergleichsschlüssel für Personen: ohne Titel, sonst wie oben."""
    return slugify(TITEL_RE.sub("", name))


class Register:
    def __init__(self, art: str, ordner: Path = IDS):
        if art not in ("unternehmen", "person"):
            raise ValueError(art)
        self.art = art
        self.prefix = "u" if art == "unternehmen" else "p"
        self.path = ordner / f"{art}.csv"
        self.cols = ["id", "schluessel", "name"] if art == "unternehmen" else ["id", "koerperschaft", "schluessel", "name"]
        self.rows: list[dict] = []
        self.index: dict[tuple, str] = {}
        self.vergebene: set[str] = set()
        self.neu: list[dict] = []
        if self.path.exists():
            with self.path.open(encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    self._add(r)

    def _key(self, r: dict) -> tuple:
        return (r["schluessel"],) if self.art == "unternehmen" else (r["koerperschaft"], r["schluessel"])

    def _add(self, r: dict) -> None:
        k = self._key(r)
        if k in self.index and self.index[k] != r["id"]:
            raise SystemExit(f"{self.path}: Schlüssel {k} zeigt auf zwei IDs ({self.index[k]}, {r['id']}). Bitte bereinigen.")
        self.rows.append(r)
        self.index[k] = r["id"]
        self.vergebene.add(r["id"])

    def _neue_id(self) -> str:
        while True:
            i = f"{self.prefix}-{secrets.token_hex(4)}"
            if i not in self.vergebene:
                return i

    def id_fuer(self, name: str, koerperschaft: str | None = None) -> str:
        """ID für einen Namen; unbekannte Namen bekommen eine neue ID."""
        if self.art == "unternehmen":
            r = {"schluessel": schluessel_unternehmen(name), "name": name}
        else:
            if not koerperschaft:
                raise ValueError("Personen brauchen eine Körperschaft")
            r = {"koerperschaft": koerperschaft, "schluessel": schluessel_person(name), "name": name}
        k = self._key(r)
        if k in self.index:
            return self.index[k]
        r["id"] = self._neue_id()
        self._add(r)
        self.neu.append(r)
        return r["id"]

    def speichern(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rows = sorted(self.rows, key=lambda r: tuple(r.get(c, "") for c in self.cols[1:]) + (r["id"],))
        with self.path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.cols)
            w.writeheader()
            w.writerows({c: r.get(c, "") for c in self.cols} for r in rows)
        if self.neu and self.path.parent == IDS:
            print(f"{len(self.neu)} neue {self.art}-IDs vergeben (bitte im Diff von {self.path.name} prüfen)")


def zusammenfuehren(art: str, alt: str, neu: str, ordner: Path = IDS) -> int:
    """Alle Schreibweisen von ID `alt` zeigen danach auf ID `neu`. Gibt die Zahl geänderter Zeilen zurück."""
    path = ordner / f"{art}.csv"
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        cols, rows = reader.fieldnames, list(reader)
    ids = {r["id"] for r in rows}
    for i in (alt, neu):
        if i not in ids:
            raise SystemExit(f"{i} steht nicht in {path}")
    n = 0
    for r in rows:
        if r["id"] == alt:
            r["id"], n = neu, n + 1
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return n


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 5 or sys.argv[1] != "zusammenfuehren" or sys.argv[2] not in ("unternehmen", "person"):
        raise SystemExit("Aufruf: python -m pipeline.ids zusammenfuehren <unternehmen|person> <alte-id> <neue-id>")
    n = zusammenfuehren(sys.argv[2], sys.argv[3], sys.argv[4])
    print(f"{n} Schreibweise(n) von {sys.argv[3]} zeigen jetzt auf {sys.argv[4]}. Danach Extraktoren neu laufen lassen.")
