"""Lädt die Originaldatei einer Quelle und hält Prüfsumme und Abrufdatum fest.

Aufruf:  python -m pipeline.fetch berlin
Ergebnis: data/raw/berlin/<datei> und data/raw/berlin/<datei>.meta.json
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

from .common import RAW, load_source

USER_AGENT = "open-beteiligungen (https://github.com/) Datenabruf für ein Open-Data-Projekt"


def fetch(name: str) -> Path:
    cfg = load_source(name)
    url = cfg["quelle"]["url"]
    target_dir = RAW / name
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / url.rsplit("/", 1)[-1]

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        content = resp.read()
    target.write_bytes(content)

    meta = {
        "url": url,
        "abgerufen": dt.date.today().isoformat(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "bytes": len(content),
    }
    target.with_name(target.name + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"{target} ({len(content):,} Bytes, sha256 {meta['sha256'][:12]}…)")
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Aufruf: python -m pipeline.fetch <quelle>   z. B. berlin")
    fetch(sys.argv[1])
