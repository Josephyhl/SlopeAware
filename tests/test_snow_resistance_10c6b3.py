"""Phase 10C.6B.3 experimental deep-snow resistance: analytic and regression checks."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from slopeaware.experimental import snow_resistance as sr
from slopeaware.risk import monte_carlo
from slopeaware.risk.constraints import CATEGORIES, State
from slopeaware.vehicle.configuration import Assumptions
from slopeaware.vehicle.dynamics import operating_balance
from slopeaware.vehicle.sensitivity import parameter_draws

ROOT = Path(__file__).resolve().parents[1]
EXP = sr.model("snow-exp1")
SEDAN = (140.0, sr.RADIUS_M["sedan"])


def _script():
    spec = importlib.util.spec_from_file_location(
        "vv", ROOT / "scripts/vehicle_validation_10c6b.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_models_and_identity():
    assert sr.model("v2") is None
    with pytest.raises(ValueError):
        sr.model("snow-exp2")
    with pytest.raises(ValueError):
        sr.SnowExp("x", resistance="v2", bound=True)
    saved = (monte_carlo._snow_draws, monte_carlo.operating_balance, monte_carlo.targets)
    with sr.applied("v2", _Kind("sedan")):
        assert (monte_carlo._snow_draws, monte_carlo.operating_balance) == saved[:2]
        assert monte_carlo.targets is saved[2]


class _Kind:
    def __init__(self, kind):
        self.vehicle_type = kind


def test_closed_forms():
    gap, r = SEDAN
    assert sr.drag(EXP, 10, 0, 100, gap, r).value == pytest.approx(0.018)
    assert sr.drag(EXP, 10, 0, 250, gap, r).value == pytest.approx(0.045)
    # Below contact and the deep-snow thresholds the drag depends on SWE only.
    assert sr.drag(EXP, 12, 0, 100, gap, r).value == pytest.approx(
        sr.drag(EXP, 6, 0, 200, gap, r).value
    )
    for packed in (0.5, 5, 30):
        assert sr.drag(EXP, 0, packed, 100, gap, r).value == pytest.approx(0.0055)
    assert sr.drag(EXP, 0, 0, 100, gap, r).value == 0.0
    assert sr.drag(EXP, 10, 0, 100, gap, r, (1, -1, 0, 0)).value == pytest.approx(0.018 * 1.35)
    assert sr.drag(EXP, 0, 3, 100, gap, r, (0, 1, 0, 0)).value == pytest.approx(0.010)


def test_sinkage_underbody_and_multiplier():
    gap, r = SEDAN
    # 100 kg/m3, rho_f 500: z = 0.8 h, so contact (z > 14 cm) from h > 17.5 cm.
    below, above = sr.drag(EXP, 17, 0, 100, gap, r), sr.drag(EXP, 18, 0, 100, gap, r)
    assert below.underbody == 0 and below.remaining_mm == pytest.approx(140 - 136)
    assert above.underbody == pytest.approx(0.018 * 1.8 * 0.195)
    assert above.value == pytest.approx(0.018 * 1.8 * 1.195)
    assert above.supported and above.remaining_mm < 0  # deeper than clearance is not failure
    assert sr.multiplier(20, 30, 100) == 1 and sr.multiplier(30, 30, 100) == 1.5
    assert sr.multiplier(19.9, 30, 200) == 1 and sr.multiplier(20, 30, 200) == 1.5
    assert sr.multiplier(30, 30, 200) == 2.5
    # Drag never falls with depth inside the domain, so the domain edge is a lower bound.
    for rho in (100, 160, 250):
        v = [sr.drag(EXP, h, 0, rho, gap, r).lower for h in np.arange(0, 51, 0.5)]
        assert np.all(np.diff(v) >= -1e-12)


def test_unsupported_domain():
    gap, r = 180.0, sr.RADIUS_M["crossover"]
    d = sr.drag(EXP, 40, 2, 100, gap, r)
    edge = sr.drag(EXP, 37, 2, 100, gap, r)
    assert not d.supported and np.isnan(d.value) and d.lower == pytest.approx(edge.value)
    wet = sr.drag(EXP, 5, 2, 400, gap, r)
    assert not wet.supported and wet.lower == pytest.approx(0.0055)
    # Sinkage beyond clearance limits the domain for low cars: 14 + 14 cm at z = 0.8 h.
    assert sr.drag(EXP, 35, 0, 100, *SEDAN).supported
    low = sr.drag(EXP, 36, 0, 100, *SEDAN)
    assert not low.supported and low.lower == pytest.approx(sr.drag(EXP, 35, 0, 100, *SEDAN).value)


def test_paired_uniforms():
    draws = list(parameter_draws(Assumptions(0.6, 0.012), sr.BASE, "combined", 50, 3))
    rng = np.random.default_rng(np.random.SeedSequence(3).spawn(1)[0])
    raw = rng.uniform(-1, 1, (50, 7))
    for (m, _, depth), (kf, kp, p, h, ku, _, _) in zip(draws, raw, strict=True):
        assert sr.uniforms(m) == pytest.approx((kf, kp, p, ku))
        assert depth == pytest.approx(1 + 0.2 * h)
    with pytest.raises(ValueError):
        sr.uniforms(sr.BASE.__class__("synthetic_depth", k_fresh=0.04, k_underbody=0.1))


def _balance(added, mask):
    holder = {}
    f = sr.bounded(operating_balance, holder)
    a = np.ma.MaskedArray(np.array([[added]]), np.array([[mask]]))
    return f(0.05, 0.012, a, 0.6, np.array([[0.3]]), 0.3, 0.3, 1.0, np.zeros((1, 1))), holder


def test_lower_bound_outcomes():
    # Available 0.18. A lower bound of 0.2 already fails: kept. 0.1 does not: unknown.
    out, holder = _balance(0.2, True)
    assert out[2][0, 0] < 0 and holder["mask"].all()
    out, _ = _balance(0.1, True)
    assert np.isnan(out[2][0, 0]) and out[3][0, 0] > 0 and out[4][0, 0] > 0
    assert np.isnan(out[9][0, 0])
    plain, _ = _balance(0.1, False)
    assert plain[2][0, 0] == pytest.approx(0.18 - 0.05 - 0.012 - 0.1)
    # Parked (v2 zeroes the drag): no unknowns.
    f = sr.bounded(operating_balance, {})
    z = np.ma.MaskedArray(np.zeros((1, 1)), np.ones((1, 1), bool))
    parked = f(0.0, 0.0, z, 0.6, np.array([[0.3]]), 0.3, 0.3, 1.0, np.zeros((1, 1)))
    assert np.isfinite(parked[2]).all()


def test_braking_need_above_lower_bound_is_unknown():
    holder = {"mask": np.array([[True, False]])}
    states = sr.bounded_states(monte_carlo.interval_states, holder)
    decel = np.array([[2.0, 2.0]])
    out = states(
        np.array([[0.1, 0.1]]),
        np.array([[0.1, 0.1]]),
        decel,
        np.zeros((1, 2)),
        np.array([[0.5, 0.5]]),
        np.array([[50.0, 50.0]]),
        8.0,
        np.array([0.0, 0.0]),
        np.array([0.0, 0.0]),
        1e-12,
        np.array([3.0, 3.0]),
    )
    assert list(out["braking"][0]) == [State.UNKNOWN, State.EXCEEDED]


def test_known_exceedance_rule():
    seen = {}
    rule = sr.known_exceedance(lambda t: seen.setdefault("t", t))
    cols = {}
    for key in (*CATEGORIES, "route"):
        cols |= {
            key + "_exceeded": [True, False, True],
            key + "_unknown": [True, True, False],
            key + "_applicable": [True, True, True],
        }
    rule(pd.DataFrame(cols))
    t = seen["t"]
    assert list(t.route_unknown) == [False, True, False]
    assert list(t.traction_unknown) == [False, True, False]


def test_label_path_deep_snow():
    vv = _script()
    v = vv.vehicle("sedan", "fwd", "all_season")
    deep = vv.state("fresh_snow", 45)
    v2 = vv.label(v, deep, 10, samples=40, uncertainty="none")
    assert np.isnan(v2["route_exceedance_rate"]) and v2["route_coverage_ratio"] == 0
    with sr.applied("snow-exp1", v):
        new = vv.label(v, deep, 10, samples=40, uncertainty="none")
        flat = vv.label(v, deep, 0, samples=40, uncertainty="none")
    assert monte_carlo.targets.__module__ == "slopeaware.risk.targets"
    assert new["route_exceedance_rate"] == 1.0 and new["route_coverage_ratio"] == 1.0
    assert np.isnan(flat["route_exceedance_rate"]) and flat["route_coverage_ratio"] == 0
    shallow = vv.state("fresh_snow", 10)
    with sr.applied("snow-exp1-drag", v):
        r = vv.label(v, shallow, 0, samples=40, uncertainty="none")
    assert r["route_coverage_ratio"] == 1.0


def test_patches_restore_on_error():
    saved = (
        monte_carlo._snow_draws,
        monte_carlo.operating_balance,
        monte_carlo.interval_states,
        monte_carlo.targets,
    )
    with pytest.raises(RuntimeError), sr.applied("snow-exp1", _Kind("van")):
        assert monte_carlo._snow_draws is not saved[0]
        raise RuntimeError
    assert (
        monte_carlo._snow_draws,
        monte_carlo.operating_balance,
        monte_carlo.interval_states,
        monte_carlo.targets,
    ) == saved


def test_load_config(tmp_path):
    cfg = sr.load_config(ROOT / "configs/experimental/snow_resistance_exp1.json")
    base = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    tags = dict(label_rules="v2", vehicle_dynamics="v2", ice_friction="v2")
    assert cfg == base | tags | {"snow_resistance": "snow-exp1"}
    bad = tmp_path / "configs" / "experimental"
    bad.mkdir(parents=True)
    (tmp_path / "configs" / "base.json").write_text('{"resistance": "synthetic_depth"}')
    (tmp_path / "configs" / "eff.json").write_text('{"resistance": "effective"}')
    ok = {"base": "configs/base.json", "snow_resistance": "snow-exp1"}
    for spec in (
        ok | {"samples": 10},
        ok | {"snow_resistance": "nope"},
        ok | {"label_rules": "nope"},
        ok | {"vehicle_dynamics": "nope"},
        ok | {"ice_friction": "nope"},
        ok | {"base": "configs/eff.json"},
        {"base": "configs/base.json"},
    ):
        (bad / "x.json").write_text(json.dumps(spec))
        with pytest.raises(ValueError):
            sr.load_config(bad / "x.json", tmp_path)
    full = ok | dict(label_rules="v3-exp1", vehicle_dynamics="dyn-exp1", ice_friction="ice-exp1")
    (bad / "x.json").write_text(json.dumps(full))
    got = sr.load_config(bad / "x.json", tmp_path)
    assert got == {"resistance": "synthetic_depth"} | {k: v for k, v in full.items() if k != "base"}
