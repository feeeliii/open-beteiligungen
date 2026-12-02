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


def schluessel_unternehmen(name: str) -> str:
    """Vergleichsschlüssel für Firmennamen: Kleinschreibung, Umlaute, Satzzeichen vereinheitlicht.
    Die Rechtsform bleibt drin, damit 'X GmbH' und 'X GmbH & Co. KG' getrennt bleiben."""
    return slugify(name)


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
