"""Dai dati grezzi (raw) al data.json: consenso tra modelli, maree, ore di luce, voti e note."""
from __future__ import annotations

import math
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import score as S
from .tides import find_extremes, phase_at

SRC = Path(__file__).parent
DAYS_IT = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]


def load_config(path: Path | None = None) -> dict:
    return yaml.safe_load((path or SRC / "config.yaml").read_text(encoding="utf-8"))


def load_spots(cfg: dict, island_id: str) -> list[dict]:
    return yaml.safe_load((SRC / cfg["islands"][island_id]["spots"]).read_text(encoding="utf-8"))


# ─────────── geometria ───────────
def bearing(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(x, y)) % 360


def dist_km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(a))


def _med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def _cv(xs, floor=0.0):
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return None
    m = statistics.fmean(xs)
    return statistics.pstdev(xs) / max(m, floor) if max(m, floor) > 0 else None


def _series(resp: dict, var: str) -> dict[str, float | None]:
    h = resp.get("hourly", {})
    vals = h.get(var)
    if vals is None:
        return {}
    return dict(zip(h["time"], vals))


# ─────────── onda: consenso tra modelli ───────────
def accepted_wave_models(raw, spots, cfg) -> tuple[dict, list[str]]:
    """Per ogni model_point, i modelli la cui cella sta davanti agli spot. Ritorna (mappa, note esclusioni)."""
    gc = cfg["grid_check"]
    mpts = cfg["islands"][raw["island"]]["model_points"]
    ids = raw["model_point_ids"]
    accepted = {mp: [] for mp in ids}
    excluded = []
    for mp in ids:
        group = [s for s in spots if s["model_point"] == mp]
        if not group:
            continue
        lat = statistics.fmean(s["lat"] for s in group)
        lon = statistics.fmean(s["lon"] for s in group)
        faces = S.circ_mean([s["faces"] for s in group])
        for model, locs in raw["wave"].items():
            r = locs[ids.index(mp)]
            if not any(v is not None for v in r.get("hourly", {}).get("wave_height", [])):
                excluded.append(f"{model} @ {mpts[mp]['name']}: nessun dato (null)")
                continue
            b = bearing(lat, lon, r["latitude"], r["longitude"])
            d = dist_km(lat, lon, r["latitude"], r["longitude"])
            if S.ang_diff(b, faces) > gc["max_bearing_diff"] or d > gc["max_distance_km"]:
                excluded.append(f"{model} @ {mpts[mp]['name']}: cella "
                                f"{r['latitude']:.2f}, {r['longitude']:.2f} sul lato sbagliato o lontana")
                continue
            accepted[mp].append(model)
    return accepted, excluded


COMP = {"swell1": "swell_wave", "swell2": "secondary_swell_wave", "wind": "wind_wave"}


def wave_consensus(raw, mp, models, t) -> dict | None:
    ids = raw["model_point_ids"]
    resp = {m: raw["wave"][m][ids.index(mp)] for m in models}
    totals = {}
    for m, r in resp.items():
        v = _series(r, "wave_height").get(t)
        if v is not None:
            totals[m] = v
    if not totals:
        return None
    total_med = statistics.median(totals.values())
    # modelli con la scomposizione in swell / onda da vento
    part_models = [m for m in totals if _series(resp[m], "swell_wave_height").get(t) is not None]
    comps = []
    if part_models:
        sub_med = statistics.median(totals[m] for m in part_models)
        scale = max(0.7, min(1.3, total_med / sub_med)) if sub_med else 1.0
        for kind, pre in COMP.items():
            hs, ds, ts = [], [], []
            for m in part_models:
                h = _series(resp[m], f"{pre}_height").get(t)
                d = _series(resp[m], f"{pre}_direction").get(t)
                p = _series(resp[m], f"{pre}_period").get(t)
                if h is not None and d is not None and h > 0.05:
                    hs.append(h); ds.append(d); ts.append(p)
            if not hs or len(hs) * 2 < len(part_models):   # componente vista da meno della metà dei modelli
                continue
            comps.append({"kind": kind, "h": round(statistics.median(hs) * scale, 2),
                          "dir": round(S.circ_mean(ds, [h * h for h in hs])),
                          "t": round(_med(ts) or 0, 1)})
    if not comps:
        ds = [_series(resp[m], "wave_direction").get(t) for m in totals]
        ps = [(_series(resp[m], "wave_peak_period").get(t) or _series(resp[m], "wave_period").get(t))
              for m in totals]
        ds = [d for d in ds if d is not None]
        comps.append({"kind": "total", "h": round(total_med, 2),
                      "dir": round(S.circ_mean(ds)) if ds else None, "t": round(_med(ps) or 0, 1)})
    tot_dirs = [_series(resp[m], "wave_direction").get(t) for m in totals]
    tot_dirs = [d for d in tot_dirs if d is not None]
    return {"components": comps, "total_h": round(total_med, 2),
            "total_dir": round(S.circ_mean(tot_dirs)) if tot_dirs else None,
            "min": round(min(totals.values()), 2), "max": round(max(totals.values()), 2),
            "cv": _cv(list(totals.values())), "n": len(totals)}


def wind_consensus(raw, spot_idx, t, cfg) -> dict:
    sp, dr, gu, codes = [], [], [], []
    for m, locs in raw["wind"].items():
        r = locs[spot_idx]
        s = _series(r, "wind_speed_10m").get(t)
        d = _series(r, "wind_direction_10m").get(t)
        if s is None or d is None:
            continue
        sp.append(s); dr.append(d)
        g = _series(r, "wind_gusts_10m").get(t)
        if g is not None:
            gu.append(g)
        c = _series(r, "weather_code").get(t)
        if c is not None:
            codes.append(int(c))
    if not sp:
        return {"speed": None, "dir": None, "gust": None, "cv": None, "n": 0}
    return {"speed": round(statistics.median(sp), 1),
            "dir": round(S.circ_mean(dr, [max(s, 1) for s in sp])),
            "gust": round(statistics.median(gu), 1) if gu else None,
            "cv": _cv(sp, cfg["reliability"]["wind_floor_kmh"]), "n": len(sp),
            "code": statistics.mode(codes) if codes else None}


# ─────────── giorni e ore di luce ───────────
def daylight(raw, cfg) -> list[dict]:
    daily = None
    for locs in raw["wind"].values():
        if locs and locs[0].get("daily", {}).get("sunrise"):
            daily = locs[0]["daily"]
            break
    if daily is None:
        raise RuntimeError("alba e tramonto non disponibili (nessun modello di vento)")
    b, a = cfg["daylight"]["before_sunrise_min"], cfg["daylight"]["after_sunset_min"]
    days = []
    for i, (date, sr, ss) in enumerate(zip(daily["time"], daily["sunrise"], daily["sunset"])):
        sr_t, ss_t = datetime.fromisoformat(sr), datetime.fromisoformat(ss)
        start, end = sr_t - timedelta(minutes=b), ss_t + timedelta(minutes=a)
        hours = []
        for h in range(24):
            slot = datetime.fromisoformat(date) + timedelta(hours=h)
            if start <= slot + timedelta(minutes=30) <= end:     # conta il centro dell'ora
                hours.append(slot.strftime("%Y-%m-%dT%H:%M"))
        d = datetime.fromisoformat(date)
        label = "Oggi" if i == 0 else ("Domani" if i == 1 else DAYS_IT[d.weekday()].capitalize())
        days.append({"date": date, "label": label, "short": f"{DAYS_IT[d.weekday()]} {d.day}",
                     "sunrise": sr[11:16], "sunset": ss[11:16], "hours": hours})
    return days


# ─────────── maree ───────────
def tide_tables(raw) -> dict:
    out = {}
    if not raw.get("tide"):
        return out
    for name, r in zip(raw["tide"]["points"], raw["tide"]["data"]):
        h = r.get("hourly", {})
        times, lv = h.get("time", []), h.get("sea_level_height_msl", [])
        if not any(v is not None for v in lv):
            continue
        out[name] = {"times": times, "levels": lv, "extremes": find_extremes(times, lv),
                     "sst": h.get("sea_surface_temperature", [])}
    return out


# ─────────── tutto insieme ───────────
def build(raw: dict, spots: list[dict], cfg: dict) -> dict:
    tz = ZoneInfo(cfg["timezone"])
    island_id = raw["island"]
    island = cfg["islands"][island_id]
    if not any(s["ok"] for s in raw["sources"] if s["kind"] == "onda"):
        raise RuntimeError("tutte le fonti d'onda sono fallite")
    accepted, excluded = accepted_wave_models(raw, spots, cfg)
    days = daylight(raw, cfg)
    tides = tide_tables(raw)
    spot_index = {sid: i for i, sid in enumerate(raw["spot_ids"])}

    all_hours = [h for d in days for h in d["hours"]]
    # onda per model_point e ora
    waves = {mp: {t: wave_consensus(raw, mp, models, t) for t in all_hours}
             for mp, models in accepted.items() if models}

    grid, spot_meta = {}, []
    for spot in spots:
        mp = spot["model_point"]
        tide_src = tides.get(mp)
        cells = {}
        for t in all_hours:
            wave = waves.get(mp, {}).get(t)
            if wave is None:
                continue
            wind = wind_consensus(raw, spot_index[spot["id"]], t, cfg)
            tide = phase_at(datetime.fromisoformat(t), tide_src["extremes"]) if tide_src else None
            res = S.score_hour(spot, wave, wind, tide, cfg)
            note, warns = S.build_note(spot, res, wave, wind, tide, cfg)
            main = max(res["parts"], key=lambda p: p["h_at"]) if res["parts"] else None
            cells[t] = {
                "s": res["score"], "r": res["reliability"],
                "he": res["h_eff"], "tp": res["period"], "en": round(res["energy"]),
                "h": main["h"] if main else wave["total_h"],
                "t": main["t"] if main else None, "d": main["dir"] if main else None,
                "ws": wind["speed"], "wd": wind["dir"], "wg": wind["gust"], "wl": res["wind_label"],
                "tl": res["tide_label"], "tr": tide["rising"] if tide else None,
                "n": note, "w": warns,
                "f": [res["f"][k] for k in ("size", "wind", "tide", "dir", "bonus")],
            }
        grid[spot["id"]] = cells
        lat, lon = spot["lat"], spot["lon"]
        spot_meta.append({
            "id": spot["id"], "name": spot["name"], "area": spot["area"], "lat": lat, "lon": lon,
            "level": spot["level"], "bottom": spot["bottom"],
            "tide": S.tide_prefs(spot.get("tide")), "size": spot["size_m"],
            "notes": spot.get("notes", ""), "coords": spot.get("coords", "approx"),
            "maps": f"https://maps.google.com/?q={lat},{lon}",
            "sf": (f"https://www.surf-forecast.com/breaks/{spot['sf']}/forecasts/latest/six_day" if spot.get("sf")
                   else cfg["islands"][raw["island"]].get("surf_forecast")),
            "sf_own": bool(spot.get("sf")),
        })

    # situazione generale per model_point
    overview = []
    for mp, models in accepted.items():
        if not models:
            continue
        sst_series = tides.get(mp, {})
        sst = dict(zip(sst_series.get("times", []), sst_series.get("sst", [])))
        overview.append({"id": mp, "name": island["model_points"][mp]["name"], "models": models,
                         "hours": {t: {**w, "sst": sst.get(t)} for t, w in waves[mp].items() if w}})

    stations = {}
    for k, st in island["tide_stations"].items():
        if k in tides:
            tt = tides[k]
            stations[k] = {"name": st["name"], "extremes": tt["extremes"],
                           "series": [[t, lv] for t, lv in zip(tt["times"], tt["levels"]) if lv is not None]}

    gen_utc = datetime.fromisoformat(raw["fetched_at"])
    if gen_utc.tzinfo is None:
        gen_utc = gen_utc.replace(tzinfo=timezone.utc)
    gen_loc = gen_utc.astimezone(tz)
    nxt = gen_loc + timedelta(hours=cfg["update_every_hours"])
    return {
        "island": island_id, "island_name": island["name"],
        "generated_at": gen_utc.isoformat(timespec="seconds"),
        "generated_local": gen_loc.strftime("%Y-%m-%d %H:%M"),
        "generated_hhmm": gen_loc.strftime("%H:%M"),
        "next_hhmm": nxt.strftime("%H:%M"),
        "stale_hours": cfg["stale_hours"], "timezone": cfg["timezone"],
        "top_n": cfg["ranking"]["top_n"], "slots": cfg["ranking"]["slots"],
        "sources": raw["sources"], "excluded": excluded,
        "days": days, "spots": spot_meta, "grid": grid,
        "overview": overview, "tides": stations, "buoys": raw.get("buoys"),
    }
