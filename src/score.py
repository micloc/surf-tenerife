"""Voto 0–10 per spot e ora (sezione 5 della spec). Funzioni pure: niente rete, niente file."""
from __future__ import annotations

import math

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"]
TIDE_ORDER = ["low", "mid", "high"]
TIDE_IT = {"low": "bassa", "mid": "media", "high": "alta"}


# ─────────── angoli ───────────
def ang_diff(a: float, b: float) -> float:
    """Differenza angolare minima 0–180°."""
    d = abs((a - b) % 360)
    return 360 - d if d > 180 else d


def cw(a: float, b: float) -> float:
    """Distanza in senso orario da a a b, 0–360."""
    return (b - a) % 360


def compass(deg: float | None) -> str:
    if deg is None:
        return "?"
    return COMPASS[int(((deg % 360) + 11.25) // 22.5) % 16]


def circ_mean(dirs: list[float], weights: list[float] | None = None) -> float | None:
    if not dirs:
        return None
    w = weights or [1.0] * len(dirs)
    s = sum(wi * math.sin(math.radians(d)) for d, wi in zip(dirs, w))
    c = sum(wi * math.cos(math.radians(d)) for d, wi in zip(dirs, w))
    if s == 0 and c == 0:
        return dirs[0]
    return math.degrees(math.atan2(s, c)) % 360


# ─────────── esposizione all'onda ───────────
def dir_factor(d: float, faces: float, window: list[float], wrap: float, core: float = 30) -> float:
    """1 entro ±core da faces, poi lineare fino a `wrap` sui bordi della finestra, 0 fuori."""
    if d is None:
        return 0.0
    if ang_diff(d, faces) <= core:
        return 1.0
    start, end = window
    length = cw(start, end) or 360
    t = cw(start, d)
    if t > length:
        return 0.0
    f = cw(start, faces)
    lo, hi = f - core, f + core            # nucleo, in coordinate della finestra
    if t < lo:
        return wrap + (1 - wrap) * (t / lo) if lo > 0 else wrap
    if t > hi:
        span = length - hi
        return wrap + (1 - wrap) * ((length - t) / span) if span > 0 else wrap
    return 1.0


def effective_wave(components: list[dict], spot: dict, cfg: dict) -> dict:
    """components: [{kind, h, dir, t}] (kind: swell1 | swell2 | wind | total).

    Ritorna H_eff, periodo rappresentativo, energia, dir_quality e il dettaglio per componente.
    """
    dcfg = cfg["direction"]
    wrap = spot.get("wrap_factor", dcfg["default_wrap_factor"])
    parts, sumsq, e_t, w_df, w_sum = [], 0.0, 0.0, 0.0, 0.0
    for c in components:
        if c["h"] is None or c["h"] <= 0 or c["dir"] is None:
            continue
        df = dir_factor(c["dir"], spot["faces"], spot["swell_window"], wrap, dcfg["core_half_width"])
        weight = 1.0
        if c["kind"] == "wind" and (c["t"] or 0) < dcfg["wind_wave_short_period"]:
            weight = dcfg["wind_wave_short_weight"]
        h_at = c["h"] * df * weight
        parts.append({**c, "df": round(df, 2), "h_at": round(h_at, 2)})
        sumsq += h_at ** 2
        e_t += h_at ** 2 * (c["t"] or 0)
        w_df += df * c["h"] ** 2
        w_sum += c["h"] ** 2
    h_eff = math.sqrt(sumsq)
    period = e_t / sumsq if sumsq > 0 else 0.0
    dir_q = w_df / w_sum if w_sum > 0 else 0.0
    return {"h_eff": h_eff, "period": period, "energy": h_eff ** 2 * period,
            "dir_quality": dir_q, "parts": parts}


# ─────────── fattori ───────────
def size_factor(h: float, size_m: list[float], period: float, min_period: float, cfg: dict) -> float:
    s = cfg["size"]
    lo, hi = size_m
    mid = (lo + hi) / 2
    z_lo, z_hi = lo * s["zero_below"], hi * s["zero_above"]
    if h <= z_lo or h >= z_hi:
        f = 0.0
    elif h < lo:
        f = s["at_min"] * (h - z_lo) / (lo - z_lo)
    elif h < mid:
        f = s["at_min"] + (1 - s["at_min"]) * (h - lo) / (mid - lo)
    elif h <= hi:
        f = 1.0
    else:
        f = (z_hi - h) / (z_hi - hi)
    if period < min_period:
        f *= s["short_period_factor"]
    return f


def _lerp(x, x0, x1, y0, y1):
    if x <= x0:
        return y0
    if x >= x1:
        return y1
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def wind_factor(speed: float, direction: float, gust: float | None, offshore_dir: float,
                cfg: dict) -> tuple[float, str]:
    """Ritorna (fattore 0–1, etichetta)."""
    w = cfg["wind"]
    if speed is None or direction is None:
        return 0.7, "?"
    if speed < w["glassy_below"]:
        f, label = 1.0, "glassy"
    else:
        delta = ang_diff(direction, offshore_dir)
        strong = _lerp(speed, w["offshore_ok_until"], w["offshore_strong_kmh"], 1.0,
                       w["offshore_strong_factor"])
        if delta < w["offshore_max_angle"]:
            f, label = strong, "offshore"
        elif delta < w["crossoff_max_angle"]:
            f, label = w["crossoff_factor"] * strong, "cross-off"
        elif delta <= w["cross_max_angle"]:
            f = _lerp(speed, w["cross_light_kmh"], w["cross_strong_kmh"],
                      w["cross_factor_light"], w["cross_factor_strong"])
            label = "cross"
        else:
            f = _lerp(speed, w["onshore_light_kmh"], w["onshore_strong_kmh"],
                      w["onshore_factor_light"], w["onshore_factor_strong"])
            label = "onshore"
    if gust is not None and speed >= w["glassy_below"] and gust > w["gust_ratio"] * speed:
        f *= w["gust_penalty"]
    return f, label


def tide_prefs(pref) -> list[str]:
    if pref in (None, "any"):
        return ["any"]
    return [pref] if isinstance(pref, str) else list(pref)


def tide_factor(label: str | None, rising: bool | None, spot: dict, cfg: dict,
                allow_bonus: bool = True) -> float:
    t = cfg["tide"]
    prefs = tide_prefs(spot.get("tide"))
    if label is None or "any" in prefs:
        f = t["match"]
    else:
        dist = min(abs(TIDE_ORDER.index(label) - TIDE_ORDER.index(p)) for p in prefs)
        f = [t["match"], t["adjacent"], t["opposite"]][dist]
    if allow_bonus and rising and "reef" in spot.get("bottom", ""):
        f *= t["rising_reef_bonus"]
    return f


def period_bonus(period: float, cfg: dict) -> float:
    p = cfg["period_bonus"]
    return min(p["max"], p["base"] + period / p["divisor"])


def reliability(wave_cv: float | None, wind_cv: float | None, cfg: dict) -> str:
    r = cfg["reliability"]

    def lvl(v, th):
        if v is None:
            return 0
        return 0 if v < th[0] else (1 if v <= th[1] else 2)
    worst = max(lvl(wave_cv, r["wave_cv"]), lvl(wind_cv, r["wind_cv"]))
    return ["alta", "media", "bassa"][worst]


# ─────────── voto completo ───────────
def score_hour(spot: dict, wave: dict, wind: dict, tide: dict | None, cfg: dict) -> dict:
    """wave: {components, total_h, total_dir, total_t, cv, n};
    wind: {speed, dir, gust, cv, n}; tide: {phase, rising, next} oppure None."""
    eff = effective_wave(wave["components"], spot, cfg)
    h_eff, period = eff["h_eff"], eff["period"]
    rel = reliability(wave.get("cv"), wind.get("cv"), cfg)
    low_rel = rel == "bassa"

    f_size = size_factor(h_eff, spot["size_m"], period, spot["min_period"], cfg)
    f_wind, wlabel = wind_factor(wind.get("speed"), wind.get("dir"), wind.get("gust"),
                                 spot["offshore_dir"], cfg)
    tlabel = None
    if tide:
        from .tides import phase_label
        tlabel = phase_label(tide["phase"], cfg["tide"])
    f_tide = tide_factor(tlabel, tide["rising"] if tide else None, spot, cfg, allow_bonus=not low_rel)
    f_dir = eff["dir_quality"] ** cfg["direction"]["quality_exponent"]
    bonus = 1.0 if low_rel else period_bonus(period, cfg)
    if low_rel:
        bonus = min(bonus, 1.0)          # con modelli in disaccordo non si alza il voto
    score = min(10.0, 10 * f_size * f_wind * f_tide * f_dir * bonus)

    return {
        "score": round(score, 1), "h_eff": round(h_eff, 2), "period": round(period, 1),
        "energy": round(eff["energy"], 1), "parts": eff["parts"],
        "f": {"size": round(f_size, 2), "wind": round(f_wind, 2), "tide": round(f_tide, 2),
              "dir": round(f_dir, 2), "bonus": round(bonus, 2)},
        "wind_label": wlabel, "tide_label": tlabel, "reliability": rel,
    }


# ─────────── note ───────────
def _fmt_m(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def exposure_words(df: float) -> str:
    if df >= 0.95:
        return "piena esposizione"
    if df >= 0.7:
        return "esposizione parziale"
    if df > 0:
        return "onda che gira attorno all'isola, ridotta"
    return "fuori dalla finestra dello spot"


WIND_IT = {"glassy": "quasi assente (glassy)", "offshore": "offshore", "cross-off": "cross-offshore",
           "cross": "laterale", "onshore": "onshore", "?": "dato mancante"}


def build_note(spot: dict, res: dict, wave: dict, wind: dict, tide: dict | None, cfg: dict) -> tuple[str, list[str]]:
    parts = res["parts"]
    main = max(parts, key=lambda p: p["h_at"]) if parts else None
    if main and main["h_at"] < 0.05:
        main = max(parts, key=lambda p: p["h"])
    bits = []
    if main:
        bits.append(f"{_fmt_m(main['h'])} m a {main['t']:.0f} s da {compass(main['dir'])}, "
                    f"{exposure_words(main['df'])} → ~{_fmt_m(res['h_eff'])} m allo spot")
    else:
        bits.append("nessuna onda utile per l'esposizione dello spot")
    if wind.get("speed") is not None:
        bits.append(f"vento {compass(wind['dir'])} {wind['speed']:.0f} km/h {WIND_IT[res['wind_label']]}")
    if tide:
        nxt = tide["next"]
        trend = "salente" if tide["rising"] else "calante"
        bits.append(f"marea {TIDE_IT[res['tide_label']]} {trend} "
                    f"({'alta' if nxt['type'] == 'high' else 'bassa'} alle {nxt['time'][11:16]})")
    agree = {"alta": "Modelli concordi.", "media": "Modelli abbastanza concordi.",
             "bassa": "Modelli in disaccordo."}[res["reliability"]]
    note = " · ".join(bits) + ". " + agree

    warnings = []
    lo, hi = spot["size_m"]
    if res["h_eff"] > hi:
        warnings.append("fuori scala per lo spot")
    elif res["h_eff"] < lo * cfg["size"]["zero_below"]:
        warnings.append("onda troppo piccola")
    prefs = tide_prefs(spot.get("tide"))
    if ("reef" in spot.get("bottom", "") and "high" in prefs and "low" not in prefs
            and res["tide_label"] == "low"):
        warnings.append("solo esperti, reef basso con bassa marea")
    w = cfg["wind"]
    if (wind.get("speed") or 0) > w["ne_trade_warning_kmh"] and wind.get("dir") is not None:
        a, b = w["ne_sector"]
        if a <= wind["dir"] % 360 <= b:
            warnings.append("possibili alisei più forti del previsto")
    if res["reliability"] == "bassa":
        warnings.append("modelli in disaccordo")
    return note, warnings
