import copy
import json
from pathlib import Path

import pytest

from src.build import accepted_wave_models, build, load_config, load_spots, wave_consensus
from src.render import render
from tests.synthetic import make_raw, top

FIXDIR = Path(__file__).parent / "fixtures"
CFG = load_config()
SPOTS = load_spots(CFG, "tenerife")
SPOTS_FV = load_spots(CFG, "fuerteventura")
ISLANDS = list(CFG["islands"])


@pytest.fixture(scope="module")
def raw():
    return json.loads((FIXDIR / "raw-tenerife.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("island", ISLANDS)
def test_spots_file_is_consistent(island):
    spots = load_spots(CFG, island)
    ids = [s["id"] for s in spots]
    assert len(ids) == len(set(ids))
    mps = CFG["islands"][island]["model_points"]
    for s in spots:
        assert s["model_point"] in mps, s["id"]
        assert s["size_m"][0] < s["size_m"][1]
        assert s["level"] in {"beg", "int", "adv", "int-adv", "beg-int", "all"}
    assert all(any(s["model_point"] == mp for s in spots) for mp in mps), "model_point senza spot"


@pytest.mark.parametrize("island", ISLANDS)
def test_model_points_are_in_front_of_their_spots(island):
    """Con celle esattamente sui model_point il controllo del lato non deve scartare nulla."""
    spots = load_spots(CFG, island)
    raw = make_raw(CFG, spots, {"h": 1, "dir": 0, "t": 10}, {"speed": 10, "dir": 90}, island=island)
    _, excl = accepted_wave_models(raw, spots, CFG)
    assert not excl, excl


@pytest.mark.parametrize("island", ISLANDS)
def test_full_pipeline_offline(island, tmp_path):
    raw = json.loads((FIXDIR / f"raw-{island}.json").read_text(encoding="utf-8"))
    data = build(raw, load_spots(CFG, island), CFG)
    assert data["island"] == island
    assert data["days"] and data["spots"]
    for sid, cells in data["grid"].items():
        assert cells, f"nessuna ora per {sid}"
        for c in cells.values():
            assert 0 <= c["s"] <= 10
            assert c["r"] in ("alta", "media", "bassa")
    for d in data["days"]:                       # niente ore di notte
        for h in d["hours"]:
            assert "06:00" < h[11:16] < "19:00"
    assert data["tides"]["north"]["extremes"]
    render({island: data}, CFG, tmp_path)
    assert "Surf " in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert json.loads((tmp_path / f"data-{island}.json").read_text(encoding="utf-8"))["spots"]
    assert (tmp_path / "manifest.json").exists() and (tmp_path / "icon-192.png").exists()


def test_model_with_nulls_is_excluded(raw):
    bad = copy.deepcopy(raw)
    model = next(iter(bad["wave"]))
    for loc in bad["wave"][model]:
        h = loc["hourly"]
        for k in h:
            if k != "time":
                h[k] = [None] * len(h[k])
    acc, excl = accepted_wave_models(bad, SPOTS, CFG)
    assert all(model not in v for v in acc.values())
    assert any(model in e and "null" in e for e in excl)
    data = build(bad, SPOTS, CFG)               # la pipeline continua con gli altri modelli
    assert any(data["grid"][s["id"]] for s in data["spots"])


def test_partial_nulls_in_one_hour(raw):
    bad = copy.deepcopy(raw)
    mp = bad["model_point_ids"][2]
    i = bad["model_point_ids"].index(mp)
    models = list(bad["wave"])
    t = bad["wave"][models[0]][i]["hourly"]["time"][12]
    for m in models[:-1]:
        bad["wave"][m][i]["hourly"]["wave_height"][12] = None
    w = wave_consensus(bad, mp, models, t)
    assert w is not None and w["n"] == 1 and w["cv"] is None


def test_all_wave_sources_failed_raises(raw):
    bad = copy.deepcopy(raw)
    for s in bad["sources"]:
        if s["kind"] == "onda":
            s["ok"] = False
    with pytest.raises(RuntimeError):
        build(bad, SPOTS, CFG)


# ─────────── plausibilità (sezione 7 della spec) ───────────
WEST_NW = {"chalet", "puntablanca", "socorro", "gigantes"}


def test_plausibility_nw_swell_east_wind():
    raw = make_raw(CFG, SPOTS, {"h": 1.2, "dir": 315, "t": 14}, {"speed": 12, "dir": 90})
    data = build(raw, SPOTS, CFG)
    best, rows = top(data, "12:00")
    ids = [s["id"] for s in best]
    assert len(WEST_NW & set(ids)) >= 2, [(round(x, 1), s["id"]) for x, s in rows[:8]]
    # nessuno spot di Las Américas deve superare il miglior spot dell'ovest/nord-ovest
    score = {s["id"]: x for x, s in rows}
    best_w = max(score[i] for i in WEST_NW)
    assert all(x < best_w for x, s in rows if "Las Américas" in s["area"]), rows[:8]


def test_plausibility_ssw_swell():
    raw = make_raw(CFG, SPOTS, {"h": 0.7, "dir": 200, "t": 16}, {"speed": 8, "dir": 20})
    data = build(raw, SPOTS, CFG)
    best, rows = top(data, "12:00")
    assert all(s["area"].startswith("Sud") for s in best), \
        [(round(x, 1), s["id"]) for x, s in rows[:8]]
    assert sum("Las Américas" in s["area"] for s in best) >= 2


def test_no_scores_at_night():
    raw = make_raw(CFG, SPOTS, {"h": 1.2, "dir": 315, "t": 14}, {"speed": 12, "dir": 90})
    data = build(raw, SPOTS, CFG)
    for cells in data["grid"].values():
        assert not any(k[11:13] in ("00", "03", "06", "19", "21", "23") for k in cells)


# ─────────── plausibilità Fuerteventura ───────────
NORTH_FV = {"majanicho", "hierro", "bubbles", "alemanes", "generoso", "bristol", "punta_elena",
            "punta_blanca_fv", "muelle", "lobos"}
WEST_FV = {"cotillo", "esquinzo", "jarugo", "garcey", "la_pared", "acid_drop"}


def test_fv_north_swell_south_wind_favours_north_shore():
    raw = make_raw(CFG, SPOTS_FV, {"h": 1.5, "dir": 0, "t": 12}, {"speed": 10, "dir": 180},
                   island="fuerteventura")
    data = build(raw, SPOTS_FV, CFG)
    best, rows = top(data, "12:00")
    assert sum(s["id"] in NORTH_FV for s in best) >= 4, [(round(x, 1), s["id"]) for x, s in rows[:8]]


def test_fv_nw_swell_east_wind_favours_west_coast():
    raw = make_raw(CFG, SPOTS_FV, {"h": 1.5, "dir": 300, "t": 13}, {"speed": 18, "dir": 80},
                   island="fuerteventura")
    data = build(raw, SPOTS_FV, CFG)
    best, rows = top(data, "12:00")
    assert sum(s["id"] in WEST_FV for s in best) >= 3, [(round(x, 1), s["id"]) for x, s in rows[:8]]
    assert not any(s["area"].startswith("Est") for s in best)
