"""Schaut sich eine geladene PDF an: Seiten finden, Text und Tabellen einzelner Seiten ausgeben.

Aufruf:
  python -m pipeline.explore_pdf muenchen --suche "Stadtwerke München GmbH"
  python -m pipeline.explore_pdf muenchen --seiten 420-422

Die Seitenzahlen sind PDF-Seiten (1 = erste Seite der Datei), nicht die gedruckten Seitenzahlen.
Die Ausgabe von --seiten wird zusätzlich in data/raw/<quelle>/explore_<seiten>.txt gespeichert.
"""
from __future__ import annotations

import argparse
import sys

from .common import RAW, load_source

try:
    import pdfplumber
except ImportError:
    sys.exit("pdfplumber fehlt. Bitte: pip install -r requirements.txt")


def pdf_pfad(name: str):
    url = load_source(name)["quelle"]["url"]
    path = RAW / name / url.rsplit("/", 1)[-1]
    if not path.exists():
        sys.exit(f"Keine Rohdatei gefunden ({path}). Erst: python -m pipeline.fetch {name}")
    return path


def suche(name: str, text: str) -> None:
    with pdfplumber.open(pdf_pfad(name)) as pdf:
        print(f"{len(pdf.pages)} Seiten; suche '{text}' …")
        treffer = 0
        for i, page in enumerate(pdf.pages, 1):
            inhalt = page.extract_text() or ""
            if text.lower() in inhalt.lower():
                zeile = next(z for z in inhalt.splitlines() if text.lower() in z.lower())
                kopf = (inhalt.splitlines() or [""])[0]
                print(f"  Seite {i:4}: {zeile.strip()[:80]}   | Kopfzeile: {kopf.strip()[:50]}")
                treffer += 1
        print(f"{treffer} Treffer")


def seiten(name: str, bereich: str) -> None:
    von, _, bis = bereich.partition("-")
    von, bis = int(von), int(bis or von)
    zeilen: list[str] = []
    with pdfplumber.open(pdf_pfad(name)) as pdf:
        for i in range(von, bis + 1):
            page = pdf.pages[i - 1]
            zeilen.append(f"\n{'=' * 30} PDF-Seite {i} ({page.width:.0f} x {page.height:.0f}) {'=' * 30}")
            zeilen.append("\n--- Text ---")
            zeilen.append(page.extract_text() or "(kein Text)")
            tabellen = page.extract_tables()
            zeilen.append(f"\n--- {len(tabellen)} Tabelle(n) ---")
            for n, tab in enumerate(tabellen, 1):
                zeilen.append(f"[Tabelle {n}: {len(tab)} Zeilen]")
                for row in tab:
                    zeilen.append(" | ".join("" if c is None else str(c).replace("\n", " / ") for c in row))
    ausgabe = "\n".join(zeilen)
    print(ausgabe)
    datei = RAW / name / f"explore_{von}-{bis}.txt"
    datei.write_text(ausgabe, encoding="utf-8")
    print(f"\nGespeichert: {datei}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("quelle")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--suche", help="Text, nach dem alle Seiten durchsucht werden")
    g.add_argument("--seiten", help="PDF-Seiten, z. B. 420 oder 420-422")
    args = ap.parse_args()
    if args.suche:
        suche(args.quelle, args.suche)
    else:
        seiten(args.quelle, args.seiten)
