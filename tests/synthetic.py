"""Costruisce dati grezzi sintetici (stesso formato di fetch_all) per i test di plausibilità."""
from __future__ import annotations

import math
from datetime import datetime, timedelta

DATE = "2026-12-10"


def _times(days=2):
    t0 = datetime.fromisoformat(DATE)
    return [(t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(24 * days)]


def make_raw(cfg, spots, swell, wind, tide_amp=0.8, days=2, island="tenerife"):
    """swell: dict(h, dir, t) per lo swell primario; wind: dict(speed, dir, gust)."""
    times = _times(days)
    n = len(times)
    isl = cfg["islands"][island]
    ids = list(isl["model_points"].keys())

    def wave_loc(mp):
        p = isl["model_points"][mp]
        return {"latitude": p["lat"], "longitude": p["lon"], "hourly": {
            "time": times,
            "wave_height": [swell["h"]] * n, "wave_direction": [swell["dir"]] * n,
            "wave_period": [swell["t"]] * n, "wave_peak_period": [swell["t"]] * n,
            "swell_wave_height": [swell["h"]] * n, "swell_wave_direction": [swell["dir"]] * n,
            "swell_wave_period": [swell["t"]] * n,
            "secondary_swell_wave_height": [None] * n, "secondary_swell_wave_direction": [None] * n,
            "secondary_swell_wave_period": [None] * n,
            "wind_wave_height": [0.0] * n, "wind_wave_direction": [0] * n, "wind_wave_period": [3] * n,
        }}

    # marea: 12h25m, bassa alle ~09:00 del primo giorno → a mezzogiorno è "media" salente
    def level(i):
        return -tide_amp * math.cos(2 * math.pi * (i - 9) / 12.42)
    tide_pts = ids + list(isl["tide_stations"].keys())
    tide = {"points": tide_pts, "data": [{"hourly": {
        "time": times, "sea_level_height_msl": [round(level(i), 3) for i in range(n)],
        "sea_surface_temperature": [21.0] * n}} for _ in tide_pts]}

    def wind_loc():
        return {"hourly": {"time": times, "wind_speed_10m": [wind["speed"]] * n,
                           "wind_direction_10m": [wind["dir"]] * n,
                           "wind_gusts_10m": [wind.get("gust", wind["speed"] * 1.3)] * n,
                           "weather_code": [1] * n},
                "daily": {"time": [times[24 * d][:10] for d in range(days)],
                          "sunrise": [times[24 * d][:10] + "T07:47" for d in range(days)],
                          "sunset": [times[24 * d][:10] + "T18:10" for d in range(days)]}}

    return {
        "island": island, "fetched_at": f"{DATE}T08:07:00+00:00",
        "model_point_ids": ids, "spot_ids": [s["id"] for s in spots],
        "wave": {"synthetic": [wave_loc(mp) for mp in ids]},
        "wind": {"synthetic": [wind_loc() for _ in spots]},
        "tide": tide,
        "sources": [{"name": "synthetic", "kind": "onda", "status": "ok", "ok": True},
                    {"name": "synthetic", "kind": "vento", "status": "ok", "ok": True}],
    }


def top(data, hour, n=5):
    key = f"{DATE}T{hour}"
    rows = [(data["grid"][s["id"]][key]["s"], s) for s in data["spots"] if key in data["grid"][s["id"]]]
    rows.sort(key=lambda x: -x[0])
    return [s for _, s in rows[:n]], rows
