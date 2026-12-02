"""Lädt die Kreisgrenzen (VG2500, BKG) als GeoJSON für die Karte der Website.

Aufruf:  python -m pipeline.karte
Ergebnis: site/public/data/kreise.geojson (nur Name und Schlüssel je Kreis, Koordinaten gerundet)

Quelle: Verwaltungsgebiete 1:2 500 000 (VG2500) über den WFS des BKG,
© GeoBasis-DE / BKG (Jahr des Abrufs) dl-de/by-2-0 — der Vermerk steht im Fuß der Website.
Die Ringe werden für d3 im Uhrzeigersinn ausgerichtet (sonst füllt ein Kreis die ganze Welt).
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
import urllib.request

from .common import ROOT

WFS = "https://sgx.geodatenzentrum.de/wfs_vg2500"
ZIEL = ROOT / "site" / "public" / "data" / "kreise.geojson"
UA = {"User-Agent": "open-beteiligungen (Open-Data-Projekt)"}


def holen(params: dict) -> bytes:
    url = WFS + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def ebene_kreise() -> str:
    cap = holen({"service": "WFS", "request": "GetCapabilities"}).decode("utf-8", "replace")
    namen = re.findall(r"<(?:wfs:)?Name>([^<]+)</(?:wfs:)?Name>", cap)
    kreise = [n for n in namen if "krs" in n.lower()]
    if not kreise:
        raise SystemExit(f"Keine Kreis-Ebene im WFS gefunden. Vorhanden: {namen}")
    return kreise[0]


def flaeche(ring: list) -> float:
    return sum(x1 * y2 - x2 * y1 for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:] + ring[:1])) / 2


def ausrichten(polygon: list) -> list:
    """d3-geo: äußerer Ring im Uhrzeigersinn (Fläche < 0), Löcher gegen den Uhrzeigersinn."""
    out = []
    for i, ring in enumerate(polygon):
        ring = [[round(x, 4), round(y, 4)] for x, y, *_ in ring]
        soll_negativ = i == 0
        if (flaeche(ring) < 0) != soll_negativ:
            ring = ring[::-1]
        out.append(ring)
    return out


def main() -> None:
    ebene = ebene_kreise()
    print(f"Lade {ebene} …")
    roh = holen({"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": ebene,
                 "outputFormat": "application/json", "srsName": "EPSG:4326"})
    try:
        geo = json.loads(roh)
    except json.JSONDecodeError:
        sys.exit("Der WFS hat kein GeoJSON geliefert. Antwort beginnt mit: " + roh[:300].decode("utf-8", "replace"))
    features = []
    for f in geo["features"]:
        p, g = f["properties"], f["geometry"]
        ags = str(p.get("AGS") or p.get("ags") or p.get("ARS") or "")[:5]
        name = p.get("GEN") or p.get("gen") or ""
        if g["type"] == "Polygon":
            g = {"type": "Polygon", "coordinates": ausrichten(g["coordinates"])}
        elif g["type"] == "MultiPolygon":
            g = {"type": "MultiPolygon", "coordinates": [ausrichten(poly) for poly in g["coordinates"]]}
        features.append({"type": "Feature", "properties": {"ags": ags, "name": name}, "geometry": g})
    # EPSG:4326 im WFS liefert manchmal (Breite, Länge): erkennen und tauschen
    x, y = features[0]["geometry"]["coordinates"][0][0][0] if features[0]["geometry"]["type"] == "MultiPolygon" \
        else features[0]["geometry"]["coordinates"][0][0]
    if x > 40:   # Breitengrade in Deutschland ~47–55, Längengrade ~6–15
        def tauschen(c):
            return [tauschen(e) for e in c] if isinstance(c[0], list) else [c[1], c[0]]
        for f in features:
            f["geometry"]["coordinates"] = tauschen(f["geometry"]["coordinates"])
            f["geometry"]["coordinates"] = ([ausrichten(p) for p in f["geometry"]["coordinates"]]
                                            if f["geometry"]["type"] == "MultiPolygon"
                                            else ausrichten(f["geometry"]["coordinates"]))
        print("Koordinaten waren (Breite, Länge): getauscht")
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    ZIEL.write_text(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False,
                               separators=(",", ":")), encoding="utf-8")
    print(f"{len(features)} Kreise -> {ZIEL.relative_to(ROOT)} ({ZIEL.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
