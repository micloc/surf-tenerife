import math
from datetime import datetime, timedelta

from src.build import load_config
from src.tides import find_extremes, phase_at, phase_label

CFG = load_config()


def test_extremes_on_synthetic_sine_to_the_minute():
    # marea semidiurna M2 (12 h 25 min) con alta nota alle 03:17 e ampiezza 0,8 m
    period_h = 12.42
    t_high = 3 + 17 / 60
    t0 = datetime(2026, 12, 10)
    times = [(t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(48)]
    levels = [0.8 * math.cos(2 * math.pi * (h - t_high) / period_h) for h in range(48)]
    ex = find_extremes(times, levels)
    highs = [e for e in ex if e["type"] == "high"]
    lows = [e for e in ex if e["type"] == "low"]
    expected_high = t0 + timedelta(hours=t_high)
    got = datetime.fromisoformat(highs[0]["time"])
    assert abs((got - expected_high).total_seconds()) <= 120          # entro 2 minuti
    assert abs(highs[0]["height"] - 0.8) < 0.03
    expected_low = expected_high + timedelta(hours=period_h / 2)
    got_low = datetime.fromisoformat(lows[0]["time"])
    assert abs((got_low - expected_low).total_seconds()) <= 120
    assert abs(lows[0]["height"] + 0.8) < 0.03
    assert all(a["type"] != b["type"] for a, b in zip(ex, ex[1:]))   # alternanza alta/bassa


def test_extremes_skip_nulls():
    times = [f"2026-12-10T{h:02d}:00" for h in range(8)]
    levels = [0.0, 0.5, 0.8, None, 0.5, 0.0, -0.3, -0.1]
    ex = find_extremes(times, levels)
    assert [e["type"] for e in ex] == ["low"]     # l'alta accanto al buco non è affidabile: saltata


def test_phase_and_trend():
    ex = [{"time": "2026-12-10T06:00", "height": -0.8, "type": "low"},
          {"time": "2026-12-10T12:12", "height": 0.8, "type": "high"},
          {"time": "2026-12-10T18:24", "height": -0.8, "type": "low"}]
    p = phase_at(datetime(2026, 12, 10, 9, 6), ex)
    assert p["rising"] and abs(p["phase"] - 0.5) < 0.01
    assert phase_label(p["phase"], CFG["tide"]) == "mid"
    p = phase_at(datetime(2026, 12, 10, 13, 0), ex)
    assert not p["rising"] and phase_label(p["phase"], CFG["tide"]) == "high"
    assert phase_at(datetime(2026, 12, 10, 5, 0), ex) is None      # prima del primo estremo
