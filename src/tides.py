"""Alte e basse maree dalla serie oraria sea_level_height_msl.

Ogni estremo locale si raffina con una parabola sui 3 punti attorno: orario al minuto e altezza.
"""
from __future__ import annotations

from datetime import datetime, timedelta


def _parse(t: str) -> datetime:
    return datetime.fromisoformat(t)


def find_extremes(times: list[str], levels: list[float | None]) -> list[dict]:
    """Ritorna [{time: 'YYYY-MM-DDTHH:MM', height: m, type: 'high'|'low'}] in ordine di tempo."""
    pts = [(i, h) for i, h in enumerate(levels) if h is not None]
    out = []
    for k in range(1, len(pts) - 1):
        (i0, y0), (i1, y1), (i2, y2) = pts[k - 1], pts[k], pts[k + 1]
        if i1 - i0 != 1 or i2 - i1 != 1:
            continue
        if y1 > y0 and y1 >= y2:
            kind = "high"
        elif y1 < y0 and y1 <= y2:
            kind = "low"
        else:
            continue
        denom = y0 - 2 * y1 + y2
        if denom == 0:
            off, h = 0.0, y1
        else:
            off = 0.5 * (y0 - y2) / denom          # in ore, tra -0.5 e 0.5
            off = max(-1.0, min(1.0, off))
            h = y1 - 0.25 * (y0 - y2) * off
        t = _parse(times[i1]) + timedelta(hours=off)
        t = (t + timedelta(seconds=30)).replace(second=0, microsecond=0)
        # due estremi uguali consecutivi (plateau) → tieni il primo
        if out and out[-1]["type"] == kind:
            continue
        out.append({"time": t.strftime("%Y-%m-%dT%H:%M"), "height": round(h, 2), "type": kind})
    return out


def phase_at(t: datetime, extremes: list[dict]) -> dict | None:
    """Fase normalizzata 0 (bassa) – 1 (alta) all'istante t, con tendenza.

    Tra due estremi si usa una curva a coseno, che è la forma della marea semidiurna.
    """
    import math
    prev = nxt = None
    for e in extremes:
        et = _parse(e["time"])
        if et <= t:
            prev = e
        elif nxt is None:
            nxt = e
            break
    if prev is None or nxt is None or prev["type"] == nxt["type"]:
        return None
    t0, t1 = _parse(prev["time"]), _parse(nxt["time"])
    frac = (t - t0).total_seconds() / max(1.0, (t1 - t0).total_seconds())
    curve = (1 - math.cos(math.pi * frac)) / 2       # 0 → 1 lungo il semiciclo
    rising = prev["type"] == "low"
    phase = curve if rising else 1 - curve
    return {"phase": round(phase, 3), "rising": rising,
            "next": {"type": nxt["type"], "time": nxt["time"], "height": nxt["height"]}}


def phase_label(phase: float, cfg_tide: dict) -> str:
    if phase < cfg_tide["low_below"]:
        return "low"
    if phase > cfg_tide["high_above"]:
        return "high"
    return "mid"
