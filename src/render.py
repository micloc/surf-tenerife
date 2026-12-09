"""Genera site/index.html, site/data.json, manifest e icone."""
from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATES = Path(__file__).parent / "templates"


def _png(size: int) -> bytes:
    """Icona semplice senza dipendenze: fondo blu notte con tre onde chiare."""
    bg, fg, fg2 = (12, 35, 64), (240, 248, 255), (64, 196, 220)
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            u, v = x / size, y / size
            c = bg
            for k, (base, col) in enumerate(((0.42, fg2), (0.58, fg), (0.74, fg2))):
                wave = base + 0.05 * math.sin(2 * math.pi * (u * 1.5 + k * 0.3))
                if abs(v - wave) < 0.035 and 0.12 < u < 0.88:
                    c = col
            row += bytes(c)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


MANIFEST = {
    "name": "Surf Tenerife", "short_name": "Surf TF", "lang": "it",
    "start_url": "./", "scope": "./", "display": "standalone",
    "background_color": "#0c2340", "theme_color": "#0c2340",
    "icons": [
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
    ],
}


def render(datas: dict, cfg: dict, out: Path) -> None:
    """datas: {isola: data}. Scrive un data-<isola>.json per isola e una sola pagina con il selettore."""
    out.mkdir(parents=True, exist_ok=True)
    islands = [{"id": iid, "name": isl["name"]} for iid, isl in cfg["islands"].items() if iid in datas]
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html", "j2"]))
    html = env.get_template("index.html.j2").render(
        islands=islands, timezone=cfg["timezone"], stale_hours=cfg["stale_hours"])
    (out / "index.html").write_text(html, encoding="utf-8")
    for iid, data in datas.items():
        (out / f"data-{iid}.json").write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=1), encoding="utf-8")
    for s in (192, 512):
        p = out / f"icon-{s}.png"
        if not p.exists():
            p.write_bytes(_png(s))
    (out / ".nojekyll").write_text("", encoding="utf-8")
