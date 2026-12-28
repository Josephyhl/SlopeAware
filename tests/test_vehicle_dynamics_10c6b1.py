"""Analytical regression tests for the experimental vehicle dynamics (Phase 10C.6B.1)."""

import importlib.util
import json
from math import atan, cos, sin
from pathlib import Path

import numpy as np
import pytest

from slopeaware.experimental import vehicle_dynamics as vd
from slopeaware.risk import monte_carlo
from slopeaware.risk.monte_carlo import Physics, current
from slopeaware.vehicle.dynamics import operating_balance
from slopeaware.vehicle.forces import G

ROOT = Path(__file__).resolve().parents[1]
GEO = vd.Geometry(0.6, 0.2, 0.0)
CRR = 0.012


def _script():
    spec = importlib.util.spec_from_file_location(
        "vv", ROOT / "scripts/vehicle_validation_10c6b.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def balance_limit(mu, drivetrain, phi, chi, crr, accel=0.0, rear_max=0.5):
    """Independent bisection on forces in newtons (m = 1 kg, L = 1 m, angles)."""

    def ok(t):
        th = atan(t)
        n = G * cos(th)
        nf = min(max(n * phi - (G * sin(th) + accel) * chi, 0.0), n)
        cap = {
            "fwd": mu * nf,
            "rwd": mu * (n - nf),
            "four_wd": mu * n,
            "awd": mu * n if rear_max >= 1 else min(mu * n, mu * nf / (1 - rear_max)),
        }[drivetrain]
        return cap >= G * sin(th) + accel + crr * n

    lo, hi = 0.0, 2.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return 100 * lo


def test_axle_loads_static_and_transfer():
    f, r = vd.axle_loads(0.6, 0.2, 0.0)
    assert f == pytest.approx(0.6) and r == pytest.approx(0.4)
    f, r = vd.axle_loads(0.6, 0.2, 0.15, 0.05)
    assert f == pytest.approx(0.6 - 0.2 * 0.2) and f + r == pytest.approx(1.0)
    f, _ = vd.axle_loads(0.6, 0.2, 10.0)
    assert f == 0.0


@pytest.mark.parametrize("dt", ["fwd", "rwd", "awd", "four_wd"])
@pytest.mark.parametrize("mu", [0.08, 0.18, 0.36, 0.8])
def test_max_grade_matches_force_moment_balance(dt, mu):
    for r in (0.3, 0.5, 1.0):
        got = vd.max_grade_pct(mu, dt, GEO, CRR, rear_max=r)
        assert got == pytest.approx(balance_limit(mu, dt, 0.6, 0.2, CRR, rear_max=r), abs=1e-9)


def test_closed_forms():
    mu, chi, phi = 0.3, 0.2, 0.6
    assert vd.max_grade_pct(mu, "fwd", GEO, CRR) == pytest.approx(
        100 * (mu * phi - CRR) / (1 + mu * chi)
    )
    assert vd.max_grade_pct(mu, "rwd", GEO, CRR) == pytest.approx(
        100 * (mu * (1 - phi) - CRR) / (1 - mu * chi)
    )
    assert vd.max_grade_pct(mu, "four_wd", GEO, CRR) == pytest.approx(100 * (mu - CRR))


def test_weight_transfer_direction():
    mu = 0.3
    # Grade moves load to the rear: RWD gains over its static share, FWD loses.
    assert vd.max_grade_pct(mu, "rwd", GEO, CRR) > 100 * (mu * 0.4 - CRR)
    assert vd.max_grade_pct(mu, "fwd", GEO, CRR) < 100 * (mu * 0.6 - CRR)


def test_awd_coupling_bounds():
    mu = 0.3
    grades = [vd.max_grade_pct(mu, "awd", GEO, CRR, rear_max=r) for r in (0.0, 0.2, 0.4, 1.0)]
    assert grades[0] == pytest.approx(vd.max_grade_pct(mu, "fwd", GEO, CRR))
    assert np.all(np.diff(grades) >= -1e-12)
    assert grades[-1] == pytest.approx(100 * (mu - CRR))


@pytest.mark.parametrize("dt", ["fwd", "rwd", "awd", "four_wd"])
def test_restart_grade(dt):
    mu = 0.3
    assert vd.restart_grade_pct(mu, dt, GEO, CRR, 0.0) == pytest.approx(
        vd.max_grade_pct(mu, dt, GEO, CRR), abs=1e-9
    )
    r = [vd.restart_grade_pct(mu, dt, GEO, CRR, a) for a in (0.0, 0.3, 0.6, 1.0)]
    assert np.all(np.diff(r) < 0)
    assert r[2] == pytest.approx(balance_limit(mu, dt, 0.6, 0.2, CRR, 0.6), abs=1e-9)
    assert np.isnan(vd.restart_grade_pct(0.05, "fwd", GEO, CRR, 1.0))


def test_margin_zero_at_limit():
    for dt in ("fwd", "rwd", "awd", "four_wd"):
        t = vd.max_grade_pct(0.3, dt, GEO, CRR) / 100
        assert vd.margin(0.3, dt, GEO, t, CRR) == pytest.approx(0.0, abs=1e-12)


def test_model_validation_and_lookup():
    with pytest.raises(ValueError):
        vd.Model("x", 0.3, (0.6, 0.4))
    with pytest.raises(ValueError):
        vd.Model("x", -0.1, (0.4, 0.6))
    with pytest.raises(ValueError):
        vd.model("dyn-exp9")
    assert vd.model("v2") is None
    for kind in ("sedan", "hatchback", "crossover", "suv", "pickup", "van"):
        for dt in ("fwd", "rwd", "awd", "four_wd"):
            g = vd.geometry(kind, dt)
            assert 0.4 < g.front_share < 0.7 and 0.15 < g.h_over_l < 0.35


class _V:
    vehicle_type, drivetrain = "sedan", "fwd"


def test_applied_patches_and_restores():
    assert current().balance is operating_balance
    with vd.applied("v2", _V()):
        assert current().balance is operating_balance
    with pytest.raises(RuntimeError), vd.applied("dyn-exp1", _V()):
        assert current().balance is not operating_balance
        raise RuntimeError
    assert current().balance is operating_balance
    assert monte_carlo.operating_balance is operating_balance
    assert vd.extend(Physics(), "v2", _V()) == Physics()


def test_patched_balance_segments_and_starts():
    m = vd.model("dyn-exp1")
    geo = vd.geometry("sedan", "fwd")
    f = vd._balance(m, _V(), 0.6)
    grade = np.array([0.0, 0.1])
    normal = G / np.sqrt(1 + grade**2)
    eta = np.array([[0.6]])  # central draw: u = 0
    seg = f(grade, CRR, 0.0, eta, 0.3, 0.3, 0.3, normal, np.zeros(2), 0.0)
    share = geo.front_share - geo.h_over_l * grade
    assert seg[1] == pytest.approx(0.3 * share[None])
    assert seg[2] == pytest.approx(0.3 * share[None] - grade - CRR)
    st = f(grade, CRR, 0.0, eta, 0.3, 0.3, 0.3, normal, 0.0)
    a_n = m.start_accel_mps2 / normal
    share = geo.front_share - geo.h_over_l * (grade + a_n)
    assert st[2] == pytest.approx(0.3 * share[None] - grade - CRR - a_n)


def test_label_path_thresholds():
    vv = _script()
    m = vd.model("dyn-exp1")
    for dt in ("fwd", "rwd"):
        v = vv.vehicle("sedan", dt, "winter")
        geo = vd.geometry("sedan", dt)
        mu = vv.central("packed_snow", "winter")[0][1]
        snow = 0.0015  # 1 cm packed snow: k_packed 0.015 per 10 cm
        climb = vd.max_grade_pct(mu, dt, geo, CRR + snow)
        start = vd.restart_grade_pct(mu, dt, geo, CRR + snow, m.start_accel_mps2)
        with vd.applied("dyn-exp1", v):
            r = [
                vv.label(v, vv.state("packed_snow"), g, samples=4, uncertainty="none")
                for g in (climb - 0.5, climb + 0.5)
            ]
            s = [
                vv.label(
                    v,
                    vv.state("packed_snow"),
                    g,
                    3.0,
                    stops=(150.0,),
                    samples=4,
                    uncertainty="none",
                )
                for g in (start - 0.5, start + 0.5)
            ]
        assert [x["traction_exceedance_rate"] for x in r] == [0.0, 1.0]
        assert [x["hill_start_exceedance_rate"] for x in s] == [0.0, 1.0]


def test_v2_patch_is_identity_on_labels():
    vv = _script()
    v = vv.vehicle("pickup", "rwd", "all_season")
    plain = vv.label(v, vv.state("packed_snow"), 9.0, 3.0, stops=(150.0,), samples=64)
    with vd.applied("v2", v):
        same = vv.label(v, vv.state("packed_snow"), 9.0, 3.0, stops=(150.0,), samples=64)
    plain.pop("runtime_s"), same.pop("runtime_s")
    assert json.dumps(plain, default=repr) == json.dumps(same, default=repr)


def test_load_config(tmp_path):
    cfg = vd.load_config(ROOT / "configs/experimental/vehicle_dynamics_exp1.json")
    base = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    assert cfg == base | {"label_rules": "v2", "vehicle_dynamics": "dyn-exp1"}
    bad = tmp_path / "configs" / "experimental"
    bad.mkdir(parents=True)
    (tmp_path / "configs" / "base.json").write_text("{}")
    for spec in (
        {"base": "configs/base.json", "vehicle_dynamics": "dyn-exp1", "samples": 10},
        {"base": "configs/base.json", "vehicle_dynamics": "nope"},
        {"base": "configs/base.json"},
    ):
        (bad / "x.json").write_text(json.dumps(spec))
        with pytest.raises(ValueError):
            vd.load_config(bad / "x.json", tmp_path)
