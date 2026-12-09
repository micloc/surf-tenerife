"""Punto d'ingresso: python -m src.main [--island ID] [--offline DIR] [--record DIR] [--out site]

Per ogni isola in config.yaml scarica i dati, calcola i voti e scrive site/data-<isola>.json.
Se per un'isola falliscono tutte le fonti d'onda si riusa il data-<isola>.json già pubblicato
(SITE_URL), che la pagina mostrerà come vecchio. Esce con codice 2 se nessuna isola ha dati:
il workflow allora non pubblica e resta online la pagina precedente.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import requests

from .build import build, load_config, load_spots
from .fetch import USER_AGENT, fetch_all
from .render import render

ROOT = Path(__file__).resolve().parent.parent


def previous_data(base_url: str | None, island_id: str) -> dict | None:
    if not base_url:
        return None
    url = base_url.rstrip("/") + f"/data-{island_id}.json"
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT})
        return r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Surf finder per le Canarie")
    ap.add_argument("--island", action="append", help="solo queste isole (ripetibile)")
    ap.add_argument("--offline", type=Path, help="cartella con raw-<isola>.json salvati invece di scaricare")
    ap.add_argument("--record", type=Path, help="cartella dove salvare raw-<isola>.json")
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    ap.add_argument("--cache", type=Path, default=ROOT / ".cache")
    ap.add_argument("--previous-url", default=os.environ.get("SITE_URL"),
                    help="sito pubblicato da cui riprendere i dati di un'isola se il run fallisce")
    args = ap.parse_args(argv)

    cfg = load_config()
    islands = args.island or list(cfg["islands"])
    datas = {}
    for iid in islands:
        spots = load_spots(cfg, iid)
        if args.offline:
            f = args.offline / f"raw-{iid}.json"
            if not f.exists():
                print(f"[{iid}] nessun file {f}: isola saltata")
                continue
            raw = json.loads(f.read_text(encoding="utf-8"))
            raw.setdefault("island", iid)
        else:
            raw = fetch_all(spots, cfg, iid, args.cache)
        if args.record:
            args.record.mkdir(parents=True, exist_ok=True)
            (args.record / f"raw-{iid}.json").write_text(json.dumps(raw), encoding="utf-8")

        for s in raw["sources"]:
            print(f"[{iid}] [{'ok' if s['ok'] else 'KO'}] {s['kind']:5s} {s['name']}: {s['status']}")
        if any(s["ok"] for s in raw["sources"] if s["kind"] == "onda"):
            datas[iid] = build(raw, spots, cfg)
        else:
            prev = previous_data(args.previous_url, iid)
            if prev:
                print(f"[{iid}] tutte le fonti d'onda fallite: riuso i dati pubblicati del "
                      f"{prev.get('generated_local')}", file=sys.stderr)
                datas[iid] = prev
            else:
                print(f"[{iid}] tutte le fonti d'onda fallite e nessun dato precedente: isola saltata",
                      file=sys.stderr)

    if not datas:
        print("Nessuna isola con dati: la pagina precedente non viene sovrascritta.", file=sys.stderr)
        return 2
    render(datas, cfg, args.out)
    for iid, d in datas.items():
        print(f"[{iid}] {len(d['spots'])} spot · {len(d['days'])} giorni · dati del {d['generated_local']}")
    print(f"Pagina generata in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
