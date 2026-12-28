"""Integrated experimental physics (Phase 10C.6C)."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from slopeaware.experimental import integrated as it
from slopeaware.experimental import snow_resistance as sr
from slopeaware.experimental import vehicle_dynamics as vd
from slopeaware.friction import mixed_surface
from slopeaware.friction.model import friction_profile
from slopeaware.risk import monte_carlo
from slopeaware.risk.monte_carlo import Physics, current
from slopeaware.vehicle.configuration import Assumptions
from slopeaware.vehicle.sensitivity import parameter_draws

ROOT = Path(__file__).resolve().parents[1]
PHYS = it.PHYSICS["phys-exp1"]


def _vv():
    spec = importlib.util.spec_from_file_location(
        "vv", ROOT / "scripts/vehicle_validation_10c6b.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


VV = _vv()
SEDAN = VV.vehicle("sedan", "fwd", "all_season")


def _state():
    return it.patched()


def test_versions():
    assert PHYS == dict(
        label_rules="v3-exp1",
        vehicle_dynamics="dyn-exp1",
        ice_friction="ice-exp1",
        snow_resistance="snow-exp1",
        snow_traction="v2",
        material_map="v2",
        signals="v2",
    )
    assert it.versions("phys-exp1", "trac-sens-low")["snow_traction"] == "trac-sens-low"
    assert it.versions("v2") == it.V2
    for bad in (("phys-exp9", "v2"), ("phys-exp1", "nope")):
        with pytest.raises(ValueError):
            it.versions(*bad)
    with pytest.raises(ValueError):
        it.check({k: v for k, v in PHYS.items() if k != "snow_traction"})
    with pytest.raises(ValueError):
        it.check(PHYS | {"ice_friction": "ice-exp9"})


def test_composition_order_and_restore():
    saved = _state()
    with it.applied(it.V2, SEDAN):  # v2 rules wrap the frozen candidates; nothing else changes
        inside = _state()
        assert all(inside[k] is saved[k] for k in saved if k != "candidates")
    with it.applied(PHYS, SEDAN):
        inside = _state()
        assert all(inside[k] is not saved[k] for k in saved)
        outer = inside["operating_balance"]
        assert outer.__qualname__ == "bounded.<locals>.operating"
        inner = [c.cell_contents for c in outer.__closure__ if callable(c.cell_contents)]
        assert any(f.__qualname__ == "_balance.<locals>.operating" for f in inner)
    assert _state() == saved
    with pytest.raises(RuntimeError), it.applied(PHYS, SEDAN):
        raise RuntimeError
    assert _state() == saved
    explicit = it.extend(Physics(), PHYS, SEDAN)  # the same composition, passed explicitly
    assert explicit.balance.__qualname__ == "bounded.<locals>.operating"
    assert monte_carlo.operating_balance is Physics().balance


def test_no_double_counted_utilisation():
    with it.applied(PHYS, SEDAN):
        r = current().balance(
            np.zeros(1), 0.012, np.zeros(1), np.array([0.6]), np.array([0.3]),
            np.array([0.3]), np.array([0.3]), np.ones(1), np.zeros(1),
        )  # fmt: skip
    share = vd.geometry("sedan", "fwd").front_share
    assert np.isclose(r[1][0], 0.3 * share)


def test_snow_drag_counted_once():
    draws = [next(parameter_draws(Assumptions(0.6, 0.012), VV.SNOW, "none", 1, 0))]
    assert VV.SNOW.start_factor == 1
    s = VV.state("fresh_snow", 20)

    class Section:
        state = s

    got = np.asarray(sr.snow_draws(sr.model("snow-exp1"), "sedan")(draws, [Section], 140.0))
    exp = sr.drag(sr.model("snow-exp1"), 20.0, 0.0, 100.0, 140.0, sr.RADIUS_M["sedan"])
    assert np.isclose(got[0, 0, 0], exp.value) and got[0, 0, 1] == got[0, 0, 0]


def test_wet_ice_single_contact():
    reg = VV.TABLE
    p = it.extend(Physics(), PHYS, SEDAN)
    reg = p.registry("unpaved-v2-evidence")
    sec = friction_profile(
        "r", VV.surface(), {0.0: VV.state("wet_ice")}, SEDAN.tire, VV.T0,
        mode="synthetic", registry=reg, speed_mps=8,
    )[0]  # fmt: skip
    contacts = p.contacts(sec, 8.0, "equal", None, reg)
    assert mixed_surface.candidates(sec, 8.0, "equal", None, reg) != contacts
    assert [c.condition for c in contacts] == ["ice"]
    v2_ice = [p for p in VV.TABLE if p.condition == "ice" and p.direction == "braking"]
    exp_ice = [p for p in reg if p.condition == "ice" and p.direction == "braking"]
    assert v2_ice != exp_ice  # the ice-exp1 table, not the frozen one


def test_load_config(tmp_path):
    cfg = it.load_config(ROOT / "configs/experimental/phys_exp1.json")
    base = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    assert cfg == base | PHYS | {"physics": "phys-exp1"}
    d = tmp_path / "configs" / "experimental"
    d.mkdir(parents=True)
    (tmp_path / "configs" / "base.json").write_text('{"resistance": "synthetic_depth"}')
    (tmp_path / "configs" / "eff.json").write_text('{"resistance": "effective"}')
    (tmp_path / "configs" / "tagged.json").write_text('{"physics": "v2"}')
    ok = {"base": "configs/base.json", "physics": "phys-exp1"}
    for spec in (
        ok | {"pavement": "pavement-v2"},
        ok | {"label_rules": "v2"},
        ok | {"physics": "nope"},
        ok | {"snow_traction": "nope"},
        ok | {"base": "configs/eff.json"},
        ok | {"base": "configs/tagged.json"},
        {"base": "configs/base.json"},
    ):
        (d / "x.json").write_text(json.dumps(spec))
        with pytest.raises(ValueError):
            it.load_config(d / "x.json", tmp_path)
    (d / "x.json").write_text(json.dumps(ok | {"snow_traction": "trac-sens-high"}))
    got = it.load_config(d / "x.json", tmp_path)
    assert got["snow_traction"] == "trac-sens-high" and got["physics"] == "phys-exp1"


def test_label_path_runs_and_is_deterministic():
    s = VV.state("packed_snow")
    with it.applied(PHYS, SEDAN):
        a = VV.label(SEDAN, s, 12, stops=(150.0,), samples=40, uncertainty="none")
        b = VV.label(SEDAN, s, 12, stops=(150.0,), samples=40, uncertainty="none")
    a.pop("runtime_s", None), b.pop("runtime_s", None)
    assert json.dumps(a, sort_keys=True, default=repr) == json.dumps(
        b, sort_keys=True, default=repr
    )
    assert np.isfinite(a["route_exceedance_rate"])
