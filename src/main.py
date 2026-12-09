"""Punto d'ingresso: python -m src.main [--offline raw.json] [--record raw.json] [--out site]

Esce con codice 2 se tutte le fonti d'onda falliscono: il workflow allora non pubblica
e resta online la pagina precedente.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .build import build, load_config, load_spots
from .fetch import fetch_all
from .render import render

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Tenerife Surf Finder")
    ap.add_argument("--offline", type=Path, help="usa un raw.json salvato invece di scaricare")
    ap.add_argument("--record", type=Path, help="salva i dati grezzi scaricati in questo file")
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    ap.add_argument("--cache", type=Path, default=ROOT / ".cache")
    args = ap.parse_args(argv)

    cfg, spots = load_config(), load_spots()
    if args.offline:
        raw = json.loads(args.offline.read_text(encoding="utf-8"))
    else:
        raw = fetch_all(spots, cfg, args.cache)
    if args.record:
        args.record.parent.mkdir(parents=True, exist_ok=True)
        args.record.write_text(json.dumps(raw), encoding="utf-8")

    for s in raw["sources"]:
        print(f"[{'ok' if s['ok'] else 'KO'}] {s['kind']:5s} {s['name']}: {s['status']}")
    if not any(s["ok"] for s in raw["sources"] if s["kind"] == "onda"):
        print("Tutte le fonti d'onda sono fallite: la pagina precedente non viene sovrascritta.", file=sys.stderr)
        return 2

    data = build(raw, spots, cfg)
    render(data, args.out)
    print(f"Pagina generata in {args.out} · {len(data['spots'])} spot · {len(data['days'])} giorni")
    return 0


if __name__ == "__main__":
    sys.exit(main())
