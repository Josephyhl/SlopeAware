"""Phase 10C.6B.2 experimental ice friction: analytic and regression checks."""

import importlib.util
import json
from pathlib import Path
from statistics import median

import pytest

from slopeaware.experimental import ice_friction as ice
from slopeaware.friction.evidence import registry
from slopeaware.risk.monte_carlo import Physics, current

ROOT = Path(__file__).resolve().parents[1]
BASE = registry("unpaved-v2-evidence")
EXP = ice.model("ice-exp1")
TABLE = ice.table(BASE, EXP)
CRR = 0.012


def _script():
    spec = importlib.util.spec_from_file_location(
        "vv", ROOT / "scripts/vehicle_validation_10c6b.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _key(p):
    return p.tire_type, p.condition, p.material.value, p.device, p.direction


def _rows(table):
    return {_key(p): p for p in table}


def test_v2_is_identity():
    assert ice.model("v2") is None
    assert ice.table(BASE, None) is BASE
    with ice.applied("v2"):
        assert current().registry("unpaved-v2-evidence") is BASE
    with pytest.raises(ValueError):
        ice.model("ice-exp2")


def test_only_ice_rows_change_and_coverage_is_kept():
    old, new = _rows(BASE), _rows(TABLE)
    assert old.keys() == new.keys() and len(TABLE) == len(BASE)
    for k, p in old.items():
        if k[1] != "ice":
            assert new[k] is p
            continue
        q = new[k]
        assert q.temperature_range_c == (p.temperature_range_c or ice.WIDE)
        assert q.temperature_curve[0][0] == q.temperature_range_c[0]
        assert q.temperature_curve[-1][0] == q.temperature_range_c[1]
        assert q.band.lower_bound <= q.band.central <= q.band.upper_bound
    assert new[("all_season", "ice", "asphalt", "none", "braking")].temperature_range_c == (-20, 0)


def test_cold_level_from_vehicle_tests_only():
    by_tire = {}
    for p in ice.COLD:
        assert -6 <= p.temperature_c <= -1.5 and p.source.endswith("]")
        by_tire.setdefault(p.tire, []).append(p.decel_g)
    assert set(EXP.braking) == {t for t, v in by_tire.items() if len(v) >= ice.MINIMUM_POINTS}
    assert "all_season" not in EXP.braking and "all_weather" not in EXP.braking
    for tire, (lo, c, hi) in EXP.braking.items():
        assert c == round(median(by_tire[tire]), 3)
        assert lo <= min(by_tire[tire]) and hi >= max(by_tire[tire])
        assert lo <= 0.7 * c + 5e-4 and hi >= 1.3 * c - 5e-4
    assert EXP.braking["winter"][1] == pytest.approx(0.117)
    assert EXP.warm == {"non_studded": 0.6, "studded": 0.88}


def test_directions_and_devices_keep_v2_ratios():
    old, new = _rows(BASE), _rows(TABLE)
    for k, p in old.items():
        if k[1] != "ice":
            continue
        b = ("braking",)
        r_old = p.band.central / old[k[:4] + b].band.central
        r_new = new[k].band.central / new[k[:4] + b].band.central
        assert r_new == pytest.approx(r_old)
    for device in ("snow_chains", "snow_socks"):
        k = ("all_season", "ice", "asphalt", device, "braking")
        assert new[k].band == old[k].band


@pytest.mark.parametrize("warm", [0.6, 0.88])
def test_temperature_factor(warm):
    assert ice.factor(-10, warm) == ice.factor(ice.ONSET_C, warm) == 1.0
    assert ice.factor(0, warm) == ice.factor(5, warm) == warm
    assert ice.factor(ice.ONSET_C / 2, warm) == pytest.approx((1 + warm) / 2)
    knots = ice.curve(warm, ice.WIDE)
    assert [t for t, _ in knots] == [ice.WIDE[0], ice.ONSET_C, 0.0, ice.WIDE[1]]
    assert all(f == pytest.approx(ice.factor(t, warm)) for t, f in knots)
    assert ice.curve(warm, (-20, 0)) == ((-20, 1.0), (ice.ONSET_C, 1.0), (0, warm))


def test_lookup_through_label_path():
    vv = _script()
    vv.TABLE = TABLE
    for tire, cold, warm in (("winter", 0.117, 0.6), ("studded", 0.201, 0.88)):
        for temp, f in ((-8, 1.0), (-5, 1.0), (-1.5, (1 + warm) / 2), (0, warm)):
            s = vv.state("ice")
            s = type(s)(vv.T0, temp, 0, 0, 0, 1.0, parameters=vv.SURFACE)
            mu_b = _central(vv, tire, s)
            assert mu_b == pytest.approx(cold * f)


def _central(vv, tire, s):
    v = vv.vehicle(tire=tire)
    sec = vv.friction_profile(
        "r", vv.surface(), {0.0: s}, v.tire, vv.T0, mode="synthetic", registry=vv.TABLE
    )[0]
    return sec.estimate.braking.central


def test_unresolved_domain_unchanged():
    vv = _script()
    s = type(vv.state("ice"))(vv.T0, -25.0, 0, 0, 0, 1.0, parameters=vv.SURFACE)
    for table in (BASE, TABLE):
        vv.TABLE = table
        assert _central(vv, "all_season", s) is None
        assert _central(vv, "winter", s) is not None


def test_applied_patches_and_restores():
    original = current().registry
    with ice.applied("ice-exp1"):
        assert current().registry is not original
        t = current().registry("unpaved-v2-evidence")
        assert t is ice.registry_for(BASE, "ice-exp1")
        assert _rows(t) == _rows(TABLE)
    assert current().registry is original
    with pytest.raises(RuntimeError), ice.applied("ice-exp1"):
        raise RuntimeError
    assert current().registry is original
    explicit = ice.extend(Physics(), "ice-exp1")
    assert explicit.registry("unpaved-v2-evidence") is ice.registry_for(BASE, "ice-exp1")


def test_downhill_hold_threshold_in_labels():
    vv = _script()
    vv.TABLE = TABLE
    v = vv.vehicle("sedan", "fwd", "winter")
    s = type(vv.state("ice"))(vv.T0, 0.0, 0, 0, 0, 1.0, parameters=vv.SURFACE)
    hold = 100 * (0.117 * 0.6 + CRR)
    r = [
        vv.label(v, s, -g, stops=(150.0,), samples=4, uncertainty="none")
        for g in (hold - 0.5, hold + 0.5)
    ]
    assert [x["no_finite_stop_rate"] for x in r] == [0.0, 1.0]


def test_load_config_and_run_tags(tmp_path):
    cfg = ice.load_config(ROOT / "configs/experimental/ice_friction_exp1.json")
    base = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    tags = {"label_rules": "v2", "vehicle_dynamics": "v2", "ice_friction": "ice-exp1"}
    assert cfg == base | tags
    bad = tmp_path / "configs" / "experimental"
    bad.mkdir(parents=True)
    (tmp_path / "configs" / "base.json").write_text("{}")
    (tmp_path / "configs" / "tagged.json").write_text('{"ice_friction": "v2"}')
    for spec in (
        {"base": "configs/base.json", "ice_friction": "ice-exp1", "samples": 10},
        {"base": "configs/base.json", "ice_friction": "nope"},
        {"base": "configs/base.json", "ice_friction": "ice-exp1", "label_rules": "nope"},
        {"base": "configs/base.json", "ice_friction": "ice-exp1", "vehicle_dynamics": "nope"},
        {"base": "configs/tagged.json", "ice_friction": "ice-exp1"},
        {"base": "configs/base.json"},
    ):
        (bad / "x.json").write_text(json.dumps(spec))
        with pytest.raises(ValueError):
            ice.load_config(bad / "x.json", tmp_path)
    ok = {"base": "configs/base.json", "ice_friction": "ice-exp1", "label_rules": "v3-exp1"}
    (bad / "x.json").write_text(json.dumps(ok | {"vehicle_dynamics": "dyn-exp1"}))
    got = ice.load_config(bad / "x.json", tmp_path)
    assert got == {"label_rules": "v3-exp1", "vehicle_dynamics": "dyn-exp1"} | {
        "ice_friction": "ice-exp1"
    }
