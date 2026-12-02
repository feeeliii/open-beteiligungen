"""Übernimmt echte Seitentexte aus dem PDF-Zwischenspeicher ins Testmaterial.

Aufruf:  python -m tests.fixture_seiten muenchen 408-413
Schreibt die Seiten (gedruckte Seitenzahl = PDF-Seite) nach tests/fixtures/<quelle>/seiten.json.
"""
import json
import sys
from pathlib import Path

from pipeline.common import RAW

ROOT = Path(__file__).parent


def main(quelle: str, bereich: str) -> None:
    caches = list((RAW / quelle).glob("*.pages.json"))
    if not caches:
        raise SystemExit(f"Kein Zwischenspeicher in {RAW / quelle}. Erst den Extraktor laufen lassen.")
    pages = json.loads(caches[0].read_text(encoding="utf-8"))["pages"]
    von, bis = (int(x) for x in bereich.split("-"))
    ziel = ROOT / "fixtures" / quelle / "seiten.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    daten = json.loads(ziel.read_text(encoding="utf-8")) if ziel.exists() else {}
    for n in range(von, bis + 1):
        daten[str(n)] = pages[n - 1]
    ziel.write_text(json.dumps(dict(sorted(daten.items(), key=lambda kv: int(kv[0]))), ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"Seiten {von}–{bis} nach {ziel.relative_to(ROOT.parent)} übernommen")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
