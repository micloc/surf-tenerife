"""Scarica onda, vento, marea, alba e tramonto da Open-Meteo.

Una chiamata per modello con tutti i punti insieme (l'API accetta liste di coordinate).
Ogni risposta riuscita va in cache; se una chiamata fallisce si usa la cache se è abbastanza recente.
Il risultato è un dizionario "raw" serializzabile: la pipeline offline dei test parte da lì.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WAVE_VARS = [
    "wave_height", "wave_direction", "wave_period", "wave_peak_period",
    "swell_wave_height", "swell_wave_direction", "swell_wave_period", "swell_wave_peak_period",
    "secondary_swell_wave_height", "secondary_swell_wave_direction", "secondary_swell_wave_period",
    "wind_wave_height", "wind_wave_direction", "wind_wave_period",
]
TIDE_VARS = ["sea_level_height_msl", "sea_surface_temperature"]
WIND_VARS = ["wind_speed_10m", "wind_direction_10m", "wind_gusts_10m", "weather_code"]

USER_AGENT = "tenerife-surf-finder/1.0 (static site generator)"


def wind_point(spot: dict, km: float = 1.0) -> tuple[float, float]:
    """Punto ~1 km al largo dello spot, nella direzione in cui guarda: lì il vento non è quello della collina."""
    f = math.radians(spot["faces"])
    dlat = km / 111.0 * math.cos(f)
    dlon = km / (111.0 * math.cos(math.radians(spot["lat"]))) * math.sin(f)
    return round(spot["lat"] + dlat, 4), round(spot["lon"] + dlon, 4)


def _get(url: str, params: dict, http: dict) -> list[dict]:
    last_err = None
    for attempt in range(http["retries"]):
        try:
            r = requests.get(url, params=params, timeout=http["timeout_s"],
                             headers={"User-Agent": USER_AGENT})
            if r.status_code == 200:
                data = r.json()
                return data if isinstance(data, list) else [data]
            try:
                reason = r.json().get("reason", r.text[:200])
            except ValueError:
                reason = r.text[:200]
            last_err = f"HTTP {r.status_code}: {reason}"
            if 400 <= r.status_code < 500 and r.status_code != 429:
                break  # errore del client: inutile riprovare
        except requests.RequestException as e:
            last_err = f"{type(e).__name__}: {e}"
        time.sleep(http["backoff_s"] * (attempt + 1))
    raise RuntimeError(last_err or "errore sconosciuto")


def _cached_get(key: str, url: str, params: dict, http: dict, cache_dir: Path | None):
    """Ritorna (dati, stato) con stato 'ok', 'cache (Xh)' oppure solleva RuntimeError."""
    try:
        data = _get(url, params, http)
        if cache_dir:
            cache_dir.mkdir(parents=True, exist_ok=True)
            (cache_dir / f"{key}.json").write_text(
                json.dumps({"saved": time.time(), "data": data}), encoding="utf-8")
        return data, "ok"
    except RuntimeError as err:
        f = cache_dir / f"{key}.json" if cache_dir else None
        if f and f.exists():
            c = json.loads(f.read_text(encoding="utf-8"))
            age_h = (time.time() - c["saved"]) / 3600
            if age_h <= http["cache_max_age_h"]:
                return c["data"], f"cache ({age_h:.1f} h) — {err}"
        raise


def fetch_all(spots: list[dict], cfg: dict, island_id: str, cache_dir: Path | None = None) -> dict:
    island = cfg["islands"][island_id]
    tz = cfg["timezone"]
    days = cfg["forecast_days"]
    http = cfg["http"]
    mp_ids = list(island["model_points"].keys())
    mps = [island["model_points"][k] for k in mp_ids]

    raw = {
        "island": island_id,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_point_ids": mp_ids,
        "spot_ids": [s["id"] for s in spots],
        "wave": {}, "wind": {}, "tide": None, "sources": [],
    }

    def src(name, kind, status, ok):
        raw["sources"].append({"name": name, "kind": kind, "status": status, "ok": ok})

    # Onda: un modello per chiamata, tutti i model_point insieme
    for model in cfg["models"]["wave"]:
        params = {
            "latitude": ",".join(str(p["lat"]) for p in mps),
            "longitude": ",".join(str(p["lon"]) for p in mps),
            "hourly": ",".join(WAVE_VARS), "models": model,
            "timezone": tz, "forecast_days": days, "cell_selection": "sea",
        }
        try:
            data, status = _cached_get(f"{island_id}_wave_{model}", MARINE_URL, params, http, cache_dir)
            raw["wave"][model] = data
            src(model, "onda", status, True)
        except RuntimeError as e:
            src(model, "onda", str(e), False)

    # Marea e temperatura dell'acqua: model_point + stazioni di marea
    stations = island["tide_stations"]
    tide_pts = mps + list(stations.values())
    params = {
        "latitude": ",".join(str(p["lat"]) for p in tide_pts),
        "longitude": ",".join(str(p["lon"]) for p in tide_pts),
        "hourly": ",".join(TIDE_VARS), "models": cfg["models"]["tide"],
        "timezone": tz, "forecast_days": days, "cell_selection": "sea",
    }
    try:
        data, status = _cached_get(f"{island_id}_tide", MARINE_URL, params, http, cache_dir)
        raw["tide"] = {"points": mp_ids + list(stations.keys()), "data": data}
        src(cfg["models"]["tide"], "marea", status, True)
    except RuntimeError as e:
        src(cfg["models"]["tide"], "marea", str(e), False)

    # Vento: un punto per spot, appena al largo, a quota 0
    wpts = [wind_point(s) for s in spots]
    for model in cfg["models"]["wind"]:
        params = {
            "latitude": ",".join(str(p[0]) for p in wpts),
            "longitude": ",".join(str(p[1]) for p in wpts),
            "elevation": ",".join("0" for _ in wpts),
            "hourly": ",".join(WIND_VARS), "daily": "sunrise,sunset",
            "models": model, "timezone": tz, "forecast_days": days,
            "wind_speed_unit": "kmh",
        }
        try:
            data, status = _cached_get(f"{island_id}_wind_{model}", FORECAST_URL, params, http, cache_dir)
            raw["wind"][model] = data
            src(model, "vento", status, True)
        except RuntimeError as e:
            src(model, "vento", str(e), False)

    return raw
