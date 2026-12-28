"""Experimental snow traction sensitivity (Phase 10C.6B.4)."""

import importlib.util
import json
from pathlib import Path
from statistics import median

import numpy as np
import pytest

from slopeaware.experimental import ice_friction as ice
from slopeaware.experimental import snow_traction as st
from slopeaware.friction.evidence import registry
from slopeaware.risk.monte_carlo import Physics, current

ROOT = Path(__file__).resolve().parents[1]
BASE = registry("unpaved-v2-evidence")
SENS = ("trac-sens-low", "trac-sens-high", "trac-sens-socks")


def _key(p):
    return (p.condition, p.direction, p.tire_type, p.material.value, p.device)


def _rows(table):
    return {_key(p): p for p in table}


def test_models_and_identity():
    assert st.model("v2") is None
    assert st.table(BASE, None) is BASE
    with pytest.raises(ValueError):
        st.model("trac-exp1")
    saved = current().registry
    with st.applied("v2"):
        assert current().registry is saved
    with pytest.raises(RuntimeError), st.applied("trac-sens-low"):
        assert current().registry is not saved
        raise RuntimeError
    assert current().registry is saved
    assert st.extend(Physics(), "trac-sens-low").registry("unpaved-v2-evidence") is (
        st.registry_for(BASE, "trac-sens-low")
    )


def test_only_snow_traction_rows_change():
    for name in SENS:
        new = _rows(st.registry_for(BASE, name))
        old = _rows(BASE)
        assert new.keys() == old.keys()
        changed = {k for k in old if new[k] != old[k]}
        assert changed
        for cond, direction, *_ in changed:
            assert direction == "traction" and cond in ("fresh_snow", "packed_snow")
        for k in changed:
            b = new[k].band
            assert 0 <= b.lower_bound <= b.central <= b.upper_bound
            ratio = b.central / old[k].band.central
            assert np.isclose(b.lower_bound, old[k].band.lower_bound * ratio)
            assert np.isclose(b.upper_bound, old[k].band.upper_bound * ratio)
            assert name in new[k].source_reference


def test_scales_follow_the_evidence():
    ref = ("fresh_snow", "traction", "all_season", "asphalt", "none")
    old = _rows(BASE)
    low = _rows(st.registry_for(BASE, "trac-sens-low"))
    high = _rows(st.registry_for(BASE, "trac-sens-high"))
    k_low = st.SHOOP_HIGH_SLIP / st.SHOOP_PEAK
    k_high = median(st.CRREL_LOOSE_GROSS) / old[ref].band.central
    assert np.isclose(high[ref].band.central, median(st.CRREL_LOOSE_GROSS))
    for k, p in old.items():
        if k[0] == "fresh_snow" and k[1] == "traction":
            assert np.isclose(low[k].band.central, p.band.central * k_low)
            assert np.isclose(high[k].band.central, p.band.central * k_high)
        else:
            assert low[k] == p and high[k] == p


def test_socks_ratio():
    old = _rows(BASE)
    new = _rows(st.registry_for(BASE, "trac-sens-socks"))
    for cond in ("fresh_snow", "packed_snow"):
        sock = (cond, "traction", "all_season", "asphalt", "snow_socks")
        base = (cond, "traction", "all_season", "asphalt", "none")
        assert np.isclose(new[sock].band.central, old[base].band.central * st.SOCK_RATIO)
        assert new[sock].band.central < old[sock].band.central
    assert {k for k in old if new[k] != old[k]} == {
        (c, "traction", "all_season", "asphalt", "snow_socks")
        for c in ("fresh_snow", "packed_snow")
    }


def test_composes_with_ice_model():
    with ice.applied("ice-exp1"), st.applied("trac-sens-low"):
        both = _rows(current().registry("unpaved-v2-evidence"))
    ice_only = _rows(ice.registry_for(BASE, "ice-exp1"))
    low = _rows(st.registry_for(BASE, "trac-sens-low"))
    old = _rows(BASE)
    for k in old:
        expect = ice_only[k] if k[0] == "ice" else low[k]
        assert both[k] == expect


def test_label_path_responds_to_traction_only():
    spec = importlib.util.spec_from_file_location(
        "vv", ROOT / "scripts/vehicle_validation_10c6b.py"
    )
    vv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vv)
    v = vv.vehicle("sedan", "fwd", "all_season")
    s = vv.state("fresh_snow", 5)
    kw = dict(stops=(150.0,), samples=40, uncertainty="none")
    base = vv.label(v, s, 12, **kw)
    saved = vv.TABLE
    try:
        vv.TABLE = st.registry_for(saved, "trac-sens-low")
        low = vv.label(v, s, 12, **kw)
        vv.TABLE = st.registry_for(saved, "trac-sens-high")
        high = vv.label(v, s, 12, **kw)
        down_low = vv.label(v, s, -12, **kw)
    finally:
        vv.TABLE = saved
    assert base["hill_start_exceedance_rate"] == 0.0
    assert low["hill_start_exceedance_rate"] == 1.0
    assert high["hill_start_exceedance_rate"] == 0.0
    down = vv.label(v, s, -12, **kw)
    for k in (
        "braking_exceedance_rate",
        "no_finite_stop_rate",
        "expected_max_combined_utilization",
    ):
        assert np.isfinite(down[k]) and down_low[k] == down[k]


def test_load_config(tmp_path):
    cfg = st.load_config(ROOT / "configs/experimental/snow_traction_sens.json")
    base = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    tags = {k: "v2" for k in st.NAMES} | {"snow_traction": "trac-sens-low"}
    assert cfg == base | tags
    bad = tmp_path / "configs" / "experimental"
    bad.mkdir(parents=True)
    (tmp_path / "configs" / "base.json").write_text('{"resistance": "synthetic_depth"}')
    (tmp_path / "configs" / "eff.json").write_text('{"resistance": "effective"}')
    (tmp_path / "configs" / "tagged.json").write_text('{"snow_traction": "v2"}')
    ok = {"base": "configs/base.json", "snow_traction": "trac-sens-high"}
    for spec in (
        ok | {"samples": 10},
        ok | {"snow_traction": "nope"},
        ok | {"label_rules": "nope"},
        ok | {"vehicle_dynamics": "nope"},
        ok | {"ice_friction": "nope"},
        ok | {"snow_resistance": "nope"},
        ok | {"base": "configs/eff.json", "snow_resistance": "snow-exp1"},
        ok | {"base": "configs/tagged.json"},
        {"base": "configs/base.json"},
    ):
        (bad / "x.json").write_text(json.dumps(spec))
        with pytest.raises(ValueError):
            st.load_config(bad / "x.json", tmp_path)
    full = ok | dict(
        label_rules="v3-exp1",
        vehicle_dynamics="dyn-exp1",
        ice_friction="ice-exp1",
        snow_resistance="snow-exp1",
    )
    (bad / "x.json").write_text(json.dumps(full))
    got = st.load_config(bad / "x.json", tmp_path)
    assert got == {"resistance": "synthetic_depth"} | {k: v for k, v in full.items() if k != "base"}
    (bad / "x.json").write_text(json.dumps(ok | {"base": "configs/eff.json"}))
    assert st.load_config(bad / "x.json", tmp_path)["snow_traction"] == "trac-sens-high"
