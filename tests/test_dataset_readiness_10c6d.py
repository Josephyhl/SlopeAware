"""Final physics and dataset readiness (Phase 10C.6D)."""

import json
from collections import Counter
from statistics import median

import numpy as np
import pandas as pd
import pytest

from slopeaware.dataset import integrated_generation as ig
from slopeaware.dataset.features import FULL_SCHEMA, SCHEMA, SCHEMA_7D, extract_7d, interior, schema
from slopeaware.dataset.real_roads import describe
from slopeaware.experimental import ice_friction as ice
from slopeaware.experimental import integrated as it
from slopeaware.experimental import material_map as mm
from slopeaware.experimental import signals as sg
from slopeaware.experimental import snow_resistance as sr
from slopeaware.friction.evidence import DRY, registry
from slopeaware.pipeline import model as mi
from slopeaware.risk.diagnostics import DEFAULT_FEATURES
from slopeaware.risk.monte_carlo import Physics, current
from slopeaware.roads import access
from tests.test_model_integration import ROOT, VEHICLE, straight  # noqa: F401
from tests.test_pipeline import dem  # noqa: F401

BASE = registry("unpaved-v2-evidence")


def _ice(name, tire, device="none", direction="braking"):
    t = ice.registry_for(BASE, name)
    (p,) = [
        p
        for p in t
        if (p.material.value, p.condition, p.tire_type, p.device, p.direction)
        == ("asphalt", "ice", tire, device, direction)
    ]
    return p.band


# ---------------------------------------------------------------- tyres


def test_ice_exp1_unchanged_and_exp11_from_paired_ratios():
    assert _ice("ice-exp1", "all_weather").central == _ice("v2", "all_weather").central
    assert _ice("ice-exp1", "winter").central == pytest.approx(0.117)
    winter = _ice("ice-exp1.1", "winter").central
    assert winter == _ice("ice-exp1", "winter").central
    for tire in ("all_season", "all_weather"):
        rs = [r for r in ice.RATIOS if r.tire == tire]
        assert len(rs) >= ice.MINIMUM_TESTS
        b = _ice("ice-exp1.1", tire)
        assert b.central == pytest.approx(round(winter * median(r.mid for r in rs), 3))
        assert b.central < winter  # follows from every paired median, not imposed
        assert b.lower_bound <= b.central <= b.upper_bound
    # all-weather parity reports keep its band reaching the winter level
    assert _ice("ice-exp1.1", "all_weather").upper_bound >= winter


def test_ice_exp11_devices_keep_their_v2_ratio():
    for device in ("snow_chains", "snow_socks"):
        v2 = _ice("v2", "all_season", device).central / _ice("v2", "all_season").central
        new = _ice("ice-exp1.1", "all_season", device).central
        assert new / _ice("ice-exp1.1", "all_season").central == pytest.approx(v2, abs=0.01)


# ---------------------------------------------------------------- materials


def test_material_map_keeps_direct_rows_and_labels_every_mapped_row():
    t = mm.table(BASE)
    assert t[: len(BASE)] == tuple(BASE)
    keys = Counter(mm._key(p) for p in t)
    assert max(keys.values()) == 1
    for p in t[len(BASE) :]:
        assert p.parameter_source.startswith("mapped_")
        assert "ASSUMPTION" in p.notes and "mapped" in p.source_reference
        assert p.calibration_status == "synthetic"
        m, c = p.material.value, p.condition
        assert m not in ("sand", "paving_stones", "asphalt")
        if m != "concrete":
            assert c != "wet"
            assert not (c == "dry" and p.device != "none")


def test_material_map_values():
    t = mm.table(BASE)
    by = {mm._key(p): p for p in t}
    ground = by[("winter", "dry", "ground", "none", "braking")]
    lo, mid, hi = DRY["dirt"][0]
    assert (ground.band.lower_bound, ground.band.central, ground.band.upper_bound) == (lo, mid, hi)
    assert ground.parameter_source == "mapped_equivalent+tyre_transfer"
    cover = by[("winter", "packed_snow", "gravel", "none", "traction")]
    asphalt = by[("winter", "packed_snow", "asphalt", "none", "traction")]
    assert cover.band == asphalt.band and cover.parameter_source == "mapped_cover"
    assert mm.registry_for(BASE, "v2") is BASE


def test_material_map_patch_and_share():
    with mm.applied("map-exp1"):
        assert len(current().registry("unpaved-v2-evidence")) > len(BASE)
    assert current().registry("unpaved-v2-evidence") is BASE
    record = {}
    p = mm.extend(Physics(), "map-exp1", record)
    p.on_sections([])
    assert record == {"mapped_distance_ratio": 0.0, "mapped_kinds": ""}
    assert mm.extend(Physics(), "v2", record) == Physics()
    with pytest.raises(ValueError):
        mm.check("map-exp9")


# ---------------------------------------------------------------- snow density


def test_density_draw_is_deterministic_and_inside_its_class():
    m = sr.model("snow-exp2")
    draws = [sr.density_draw(m, s) for s in range(4000)]
    assert draws[:50] == [sr.density_draw(m, s) for s in range(50)]
    ranges = {n: r for n, _, r in sr.DENSITY_CLASSES}
    for name, rho in draws:
        assert ranges[name][0] <= rho <= ranges[name][1]
    share = Counter(n for n, _ in draws)
    for name, weight, _ in sr.DENSITY_CLASSES:
        assert share[name] / len(draws) == pytest.approx(weight, abs=0.03)
    assert sr.density_draw(sr.model("snow-exp1"), 1) is None


def test_constant_swe_density_moves_sinkage_not_linear_drag():
    m = sr.model("snow-exp2")
    swe = 6.0  # mm, 6 cm at 100 kg/m3
    out = {}
    for rho in (70.0, 100.0, 140.0):
        out[rho] = sr.drag(m, swe * 100 / rho / 10 * 10, 0.0, rho, 200, 0.35)
    values = [d.value for d in out.values()]
    assert max(values) - min(values) < 1e-12  # linear range: drag depends on SWE only
    assert out[70.0].sinkage_cm > out[140.0].sinkage_cm


def test_snow_exp2_needs_a_density_draw():
    class V:
        vehicle_type = "sedan"

    with pytest.raises(ValueError), sr.applied("snow-exp2", V()):
        pass
    with pytest.raises(ValueError), sr.applied("snow-exp1", V(), density=120.0):
        pass


# ---------------------------------------------------------------- access and signals


TAGS = [
    {},
    {"access": "private"},
    {"access": "customers"},
    {"access": "destination"},
    {"service": "driveway"},
    {"motor_vehicle": "private"},
    {"service": "parking_aisle"},
]


@pytest.mark.parametrize("highway", ["residential", "service", "track", "unclassified"])
@pytest.mark.parametrize("tags", TAGS)
def test_dataset_and_live_share_the_osm_ownership_rule(highway, tags):
    edge = dict(tags=tags | {"highway": highway}, highway=highway)
    expected = describe(edge)["private"]
    assert access.osm_private(edge["tags"], highway) == expected
    row = dict(osm_tags=edge["tags"], highway=highway, winter=dict(responsibility="unknown"))
    assert access.ownership(row, "osm") == expected
    assert access.ownership(row) is None  # default stays VTrans-only (frozen deployment)
    assert access.ownership(row | dict(osm_tags={}), "osm") is None


def test_signals_are_label_only_stops():
    row = dict(signal_positions="[0.0, 120.0, 480.5, 900.0]", length_m=900.0)
    assert sg.positions(row) == (120.0, 480.5)
    assert sg.positions({"length_m": 10.0}) is None
    hits = [len(sg.active("sig-exp1", row | {"simulation_seed": s})) for s in range(2000)]
    assert np.mean(hits) == pytest.approx(1.0, abs=0.08)
    assert sg.active("v2", row | {"simulation_seed": 1}) == ()
    assert interior([5.0, 0.0, 5.0004, 10.0], 10.0) == (5.0,)


# ---------------------------------------------------------------- features


def test_feature_versions():
    assert len(SCHEMA) == 88 and len(FULL_SCHEMA) == 108
    assert list(SCHEMA_7D)[:108] == list(FULL_SCHEMA) and len(SCHEMA_7D) == 112
    assert schema({"feature_version": "7D"}) is SCHEMA_7D
    assert schema({"feature_version": "7C"}) is FULL_SCHEMA
    assert set(SCHEMA_7D) <= DEFAULT_FEATURES


def test_7d_features_are_available_from_live_windows(straight):  # noqa: F811
    src = straight["source"]
    items = dict(
        mi.physical(
            src["points"], src["frame"], src["z"], straight["windows"], src["units"],
            straight["departure"], src["events"],
        )
    )  # fmt: skip
    for (provider, scenario, sigma, n), ph in items.items():
        w = straight["windows"][n]
        assert "signal_positions_m" in w.info
        f = extract_7d(
            VEHICLE, (ph.geometry, ph.profile, None), ph.surface, ph.weather, ph.end, ph.states,
            w.info["signal_positions_m"],
        )  # fmt: skip
        assert list(f) == list(SCHEMA_7D)
        assert f["traffic_signal_count"] == len(interior(w.info["signal_positions_m"], 1e9))
        total = f["estimated_snow_depth_cm"]
        split = f["estimated_fresh_snow_depth_cm"] + f["estimated_packed_snow_depth_cm"]
        assert split == pytest.approx(total, abs=1e-9) or not np.isfinite(total)


# ---------------------------------------------------------------- generator


def test_generator_config_and_fingerprint(tmp_path):
    # The committed pilot spec, with its generated signal sidecar replaced by a small one.
    spec = json.loads((ROOT / "configs/experimental/dataset_phys_exp2_pilot.json").read_text())
    sidecar = tmp_path / "signal_positions.json"
    sidecar.write_text(json.dumps({"g1": [40.0, 300.0]}))
    path = tmp_path / "pilot.json"
    path.write_text(json.dumps(spec | {"signal_positions": str(sidecar)}))
    cfg = ig.load(path, ROOT)
    assert cfg["signal_positions"] == str(sidecar)
    for k, v in it.PHYSICS["phys-exp2"].items():
        assert cfg[k] == v
    assert cfg["feature_version"] == "7D" and cfg["reuse"] == []
    assert cfg["name"] == "v2_dynamic"  # row identifiers and seeds equal the base plan's
    moved = cfg | dict(output_dir=str(tmp_path), batch_size=7)
    assert ig.key(moved) == ig.key(cfg)
    assert ig.key(cfg | {"material_map": "v2"}) != ig.key(cfg)
    sidecar.write_text(json.dumps({"g1": [40.0]}))
    assert ig.key(ig.load(path, ROOT)) != ig.key(cfg)  # the sidecar's content is fingerprinted
    bad = json.loads((ROOT / "configs/experimental/dataset_phys_exp2_pilot.json").read_text())
    (tmp_path / "x.json").write_text(json.dumps(bad | {"pavement": "v2"}))
    with pytest.raises(ValueError):
        ig.load(tmp_path / "x.json", ROOT)


def test_subset_is_deterministic_and_weighted():
    plan = [
        dict(
            scenario_id=f"s{i}",
            road_stratum="driveway" if i % 3 else "main",
            env_stratum="snow" if i % 2 else "general",
        )  # fmt: skip
        for i in range(300)
    ]
    spec = dict(seed=5, per_priority=20, per_other=5, priority=["driveway"])
    a, b = ig.subset(plan, spec), ig.subset(plan[::-1], spec)
    assert [r["scenario_id"] for r in a] == [r["scenario_id"] for r in b]
    frame = pd.DataFrame(a)
    assert frame.groupby(["road_stratum", "env_stratum"]).pilot_weight.apply(
        lambda w: w.sum()
    ).sum() == pytest.approx(300)


def test_signal_positions_follow_the_geometry_not_the_window_id(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"g1": [40.0, 300.0]}))
    plan = [
        dict(source="real", geometry_hash="g1", geometry_id="c1-w00"),
        dict(source="real", geometry_hash="g2", geometry_id="c1-w00"),  # same id, other window
        dict(source="synthetic", geometry_hash="g1", geometry_id="s1"),
    ]
    got = [r["signal_positions"] for r in ig._signals(plan, path)]
    assert got == ["[40.0, 300.0]", "[]", "[]"]
