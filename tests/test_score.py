import pytest

from src import score as S
from src.build import load_config

CFG = load_config()


@pytest.mark.parametrize("a,b,exp", [(350, 10, 20), (10, 350, 20), (0, 180, 180), (359, 1, 2),
                                     (0, 360, 0), (90, 270, 180), (720, 0, 0), (-10, 10, 20)])
def test_ang_diff(a, b, exp):
    assert S.ang_diff(a, b) == pytest.approx(exp)


def test_cw():
    assert S.cw(350, 10) == 20
    assert S.cw(10, 350) == 340


def test_circ_mean_wraps_north():
    assert S.ang_diff(S.circ_mean([350, 10]), 0) < 1e-6


def test_dir_factor_core_edges_and_outside():
    # spot che guarda a N, finestra 270→90 attraverso lo 0
    win, wrap = [270, 90], 0.5
    assert S.dir_factor(0, 0, win, wrap) == 1
    assert S.dir_factor(330, 0, win, wrap) == 1          # bordo del nucleo ±30
    assert S.dir_factor(30, 0, win, wrap) == 1
    assert S.dir_factor(270, 0, win, wrap) == pytest.approx(0.5)   # bordo della finestra
    assert S.dir_factor(90, 0, win, wrap) == pytest.approx(0.5)
    assert S.dir_factor(300, 0, win, wrap) == pytest.approx(0.75)  # a metà della rampa
    assert S.dir_factor(180, 0, win, wrap) == 0
    assert S.dir_factor(100, 0, win, wrap) == 0


def test_dir_factor_asymmetric_window_southwest():
    # Las Américas: guarda a SO 225, finestra 150→320: lo swell da NO 315 entra ridotto
    f = S.dir_factor(315, 225, [150, 320], 0.55)
    assert 0.55 < f < 0.7
    assert S.dir_factor(330, 225, [150, 320], 0.55) == 0


def test_wind_wave_short_period_counts_half():
    spot = {"faces": 0, "swell_window": [270, 90]}
    a = S.effective_wave([{"kind": "wind", "h": 1.0, "dir": 0, "t": 5}], spot, CFG)
    b = S.effective_wave([{"kind": "swell1", "h": 1.0, "dir": 0, "t": 5}], spot, CFG)
    assert a["h_eff"] == pytest.approx(0.5 * b["h_eff"])


def test_size_factor_shape():
    def f(h, t=12):
        return S.size_factor(h, [1.0, 2.0], t, 9, CFG)
    assert f(0.6) == 0
    assert f(1.0) == pytest.approx(CFG["size"]["at_min"])
    assert f(1.5) == 1 and f(2.0) == 1
    assert f(2.8) == 0                                    # fuori scala (1.4 × max)
    assert 0 < f(2.4) < 1
    assert f(1.5, t=7) == pytest.approx(0.6)              # periodo corto


@pytest.mark.parametrize("speed,dirn,exp_label", [
    (4, 0, "glassy"), (15, 180, "offshore"), (15, 120, "cross-off"),
    (15, 90, "cross"), (15, 0, "onshore")])
def test_wind_labels(speed, dirn, exp_label):
    # offshore ideale da S (180)
    _, label = S.wind_factor(speed, dirn, None, 180, CFG)
    assert label == exp_label


def test_wind_values():
    def w(s, d, g=None):
        return S.wind_factor(s, d, g, 180, CFG)[0]
    assert w(4, 0) == 1.0                    # glassy da qualsiasi direzione
    assert w(20, 180) == 1.0                 # offshore moderato
    assert w(45, 180) == pytest.approx(0.5)  # offshore troppo forte
    assert w(15, 120) == pytest.approx(0.85)
    assert w(8, 0) == pytest.approx(0.5)     # onshore leggero
    assert w(25, 0) == pytest.approx(0.2)    # onshore forte
    assert w(10, 90) == pytest.approx(0.6) and w(30, 90) == pytest.approx(0.3)
    assert w(15, 180, 30) == pytest.approx(0.9)   # raffiche > 1,6× → −10%


def test_tide_factor():
    reef = {"tide": "high", "bottom": "reef"}
    assert S.tide_factor("high", False, reef, CFG) == 1.0
    assert S.tide_factor("mid", False, reef, CFG) == 0.75
    assert S.tide_factor("low", False, reef, CFG) == 0.5
    assert S.tide_factor("high", True, reef, CFG) == pytest.approx(1.05)
    assert S.tide_factor("low", True, {"tide": "any", "bottom": "beach"}, CFG) == 1.0
    assert S.tide_factor("low", False, {"tide": ["low", "mid"], "bottom": "beach"}, CFG) == 1.0


def test_reliability_levels():
    assert S.reliability(0.10, 0.1, CFG) == "alta"
    assert S.reliability(0.20, 0.1, CFG) == "media"
    assert S.reliability(0.40, 0.1, CFG) == "bassa"
    assert S.reliability(0.10, 0.6, CFG) == "bassa"


def test_low_reliability_does_not_raise_score():
    spot = {"faces": 0, "swell_window": [270, 90], "size_m": [1.0, 2.0], "min_period": 9,
            "offshore_dir": 180, "tide": "any", "bottom": "reef"}
    wave = {"components": [{"kind": "swell1", "h": 1.1, "dir": 0, "t": 16}], "cv": 0.05}
    wind = {"speed": 3, "dir": 0, "gust": None, "cv": 0.1}
    good = S.score_hour(spot, wave, wind, None, CFG)
    bad = S.score_hour(spot, {**wave, "cv": 0.5}, wind, None, CFG)
    assert good["f"]["bonus"] > 1 and bad["f"]["bonus"] == 1
    assert bad["score"] <= 10 and bad["score"] < good["score"]


def test_warnings():
    spot = {"faces": 0, "swell_window": [270, 90], "size_m": [0.5, 1.0], "min_period": 9,
            "offshore_dir": 180, "tide": "high", "bottom": "reef"}
    wave = {"components": [{"kind": "swell1", "h": 2.0, "dir": 0, "t": 14}], "cv": 0.4}
    wind = {"speed": 30, "dir": 45, "gust": None, "cv": 0.1}
    tide = {"phase": 0.1, "rising": True,
            "next": {"type": "high", "time": "2026-12-10T15:42", "height": 0.6}}
    res = S.score_hour(spot, wave, wind, tide, CFG)
    note, warns = S.build_note(spot, res, wave, wind, tide, CFG)
    assert "fuori scala per lo spot" in warns
    assert "solo esperti, reef basso con bassa marea" in warns
    assert "possibili alisei più forti del previsto" in warns
    assert "modelli in disaccordo" in warns
    assert "alta alle 15:42" in note and "Modelli in disaccordo" in note
