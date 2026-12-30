"""Frozen v1.0 model on real-route inputs: parity, applicability, integrity and the API."""

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from slopeaware.dataset.features import SPATIAL, extract, pilot_inputs
from slopeaware.ml import frozen
from slopeaware.ml.dataset import validate_inputs
from slopeaware.ml.inference import load_release
from slopeaware.pipeline import Context, analyze
from slopeaware.pipeline import model as mi
from slopeaware.terrain.curvature import geometry_route_features, point_curvature
from tests.test_api import make, wait  # noqa: F401
from tests.test_pipeline import NOW, FakeClient, dem  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
HAS_RELEASE = (frozen.RELEASE / "model.joblib").exists()
HAS_DATASET = (frozen.DATASET / "features.csv").exists()
needs_release = pytest.mark.skipif(not HAS_RELEASE, reason="local v1.0 release not present")
needs_both = pytest.mark.skipif(
    not (HAS_RELEASE and HAS_DATASET), reason="local release and large_v1 features not present"
)
STRAIGHT = dict(lat=np.linspace(39.605, 39.632, 60), lon=np.full(60, -105.95))
VEHICLE = dict(
    vehicle_type="sedan",
    drivetrain="fwd",
    tire_type="all_season",
    traction_device="none",
    transmission="automatic",
    speed_kmh=30.0,
)


@pytest.fixture
def straight(dem, tmp_path):  # noqa: F811
    events = pd.DataFrame(
        {
            "time_utc": [pd.Timestamp("2026-12-26T06:00Z")],
            "action": ["plowing"],
            "source": ["assumed"],
            "note": [""],
        }
    )
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "dem_cache", workers=2)
    out = analyze(
        ctx, STRAIGHT["lat"], STRAIGHT["lon"], pd.Timestamp("2026-12-26T12:00Z"), events, now=NOW
    )
    assert not out["errors"], out["errors"]
    return out["model_inputs"]


def test_inputs_follow_the_release_schema_and_window_lengths(straight):
    rows, wins = straight["rows"], straight["windows"]
    schema = json.loads((ROOT / "artifacts/releases/v1.0/feature_schema.json").read_text())
    assert list(rows.columns) == [*schema["inputs"], "_unknown_state_share"]
    assert set(rows.index.get_level_values("scenario")) == {*mi.SCENARIOS, "custom"}
    assert set(rows.index.get_level_values("smoothing_m")) == set(mi.SMOOTHING_M)
    lengths = [w.end_m - w.start_m for w in wins]
    # With the release, the second of two windows is cut where the mapped road ends.
    assert len(wins) == (3 if HAS_RELEASE and HAS_DATASET else 2)
    assert max(lengths) <= mi.WINDOW_M and min(lengths) >= 700
    x = rows.drop(columns="_unknown_state_share").assign(**VEHICLE).reset_index(drop=True)
    validate_inputs(x, SPATIAL)
    assert (rows.has_curve == 0).all() and rows.min_turn_radius_m.isna().all()
    assert (rows.total_distance_m <= mi.WINDOW_M).all()


@pytest.mark.parametrize("length", [150.0, 1950.0, 2000.0, 12000.0, 49_995.0])
def test_windows_stay_inside_the_training_lengths(length):
    d = np.r_[np.arange(0, length, 5.0), length]
    lengths = np.diff(d[mi.window_edges(d)])
    assert lengths.max() <= mi.WINDOW_M < 1999.96
    assert lengths.sum() == pytest.approx(length)
    assert lengths.min() >= min(length, mi.WINDOW_M / 2)


def test_window_features_equal_the_training_extractor(straight):
    src = straight["source"]
    items = dict(
        mi.physical(
            src["points"], src["frame"], src["z"], straight["windows"], src["units"],
            straight["departure"], src["events"],
        )
    )  # fmt: skip
    key = ("open_meteo", "plowed_3h", 10.0, 1)
    ph = items[key]
    f = extract(VEHICLE, (ph.geometry, ph.profile, None), ph.surface, ph.weather, ph.end, ph.states)
    raw = pd.DataFrame([f])
    expected = pilot_inputs(raw.drop(columns=list(SPATIAL))).join(raw[list(SPATIAL)])
    got = straight["rows"].loc[[key]].drop(columns="_unknown_state_share").assign(**VEHICLE)
    pd.testing.assert_frame_equal(
        got.reset_index(drop=True), expected[got.columns], check_dtype=False
    )
    assert got.plowed_ratio.iloc[0] == 1
    assert got.avg_hours_since_plowing.iloc[0] == pytest.approx(3)


def test_scenario_observations_follow_the_training_convention():
    end = pd.Timestamp("2026-12-26T12:00Z")
    none = mi.observation("none", end, None)
    assert none.is_plowed is False and none.hours_since_plowing is None
    plowed = mi.observation("plowed_6h", end, None)
    assert plowed.is_plowed and plowed.hours_since_plowing == 6 and plowed.observation_time == end
    events = pd.DataFrame(
        {
            "time_utc": pd.to_datetime(
                ["2026-12-25T06:00Z", "2026-12-26T09:00Z", "2026-12-27T00:00Z"]
            ),
            "action": ["salting", "plowing", "plowing"],
        }
    )
    custom = mi.observation("custom", end, events)
    assert custom.hours_since_plowing == 3 and custom.is_plowed
    assert custom.hours_since_salting == 30 and custom.is_salted is False


def test_smoothing_keeps_arcs_and_rounds_polyline_corners():
    t = np.arange(0, np.pi / 2, 5 / 100)
    x, y = 100 * np.cos(t), 100 * np.sin(t)
    d = np.r_[0, np.cumsum(np.hypot(np.diff(x), np.diff(y)))]
    xs, ys = mi.smoothed(x, y, 5.0, 10.0)
    arc = geometry_route_features(mi.geometry(d, xs, ys))
    assert arc["min_turn_radius_m"] == pytest.approx(100, rel=0.08)
    corner_x = np.r_[np.zeros(40), np.arange(1, 41) * 5.0]
    corner_y = np.r_[np.arange(40) * 5.0, np.full(40, 195.0)]
    dc = np.arange(80) * 5.0
    raw = geometry_route_features(mi.geometry(dc, corner_x, corner_y))["min_turn_radius_m"]
    soft = geometry_route_features(mi.geometry(dc, *mi.smoothed(corner_x, corner_y, 5, 10)))
    assert raw < 8 < soft["min_turn_radius_m"] < 20


DOM = pd.DataFrame(
    {
        "min": [0.0, 3.0],
        "p01": [1.0, 3.5],
        "p99": [9.0, 7.9],
        "max": [10.0, 8.0],
        "missing": [0.0, 0.0],
    },
    index=["steep_distance_m", "avg_road_width_m"],
)
DOM.attrs = {"snow_free_unpaved": False}
INFO = dict(
    unknown_material_share=0.0,
    untrained_material_share=0.0,
    untrained_materials=[],
    traffic_signals=0,
)


def status(row=None, **info):
    base = dict(
        steep_distance_m=5.0,
        avg_road_width_m=6.0,
        _unknown_state_share=0.0,
        estimated_snow_depth_cm=1.0,
        estimated_snow_covered_ratio=1.0,
        estimated_icy_ratio=0.0,
        estimated_surface_temperature_c=-5.0,
        paved_ratio=1.0,
        unpaved_ratio=0.0,
        gravel_ratio=0.0,
        dirt_ratio=0.0,
    )
    return frozen.check(pd.Series(base | (row or {})), INFO | info, DOM)


def test_applicability_statuses_and_reasons():
    assert status() == ("supported", [])
    assert status({"steep_distance_m": 9.5})[0] == "limited"
    s, reasons = status({"steep_distance_m": 12.0})
    assert s == "outside" and "training range 0–10" in reasons[0]["message"]
    assert status({"avg_road_width_m": np.nan})[0] == "limited"
    assert status({"steep_distance_m": np.nan})[0] == "insufficient"
    assert status({"_unknown_state_share": 0.3})[0] == "insufficient"
    assert status(unknown_material_share=0.5)[0] == "insufficient"
    assert status(unknown_material_share=0.05)[0] == "limited"
    compacted = dict(untrained_material_share=0.3, untrained_materials=["compacted"])
    assert status(**compacted)[0] == "outside"
    assert status(untrained_material_share=0.01, untrained_materials=["concrete"])[0] == "limited"
    assert status(traffic_signals=2)[0] == "limited"
    assert status({"estimated_snow_depth_cm": 25.0})[0] == "limited"
    assert status({"unpaved_ratio": 0.2, "paved_ratio": 0.8})[0] == "limited"
    assert status({"estimated_icy_ratio": 0.4})[0] == "limited"
    assert status({"estimated_icy_ratio": 1.0})[0] == "supported"
    assert status({"estimated_surface_temperature_c": 0.5})[0] == "limited"


def test_gravel_or_dirt_without_snow_is_outside_unless_training_had_it(monkeypatch):
    bare = {"gravel_ratio": 0.6, "estimated_snow_covered_ratio": 0.0}
    s, [reason] = status(bare)
    assert s == "outside" and "no road in the training dataset" in reason["message"]
    assert status(bare | {"gravel_ratio": 0.3, "dirt_ratio": 0.3})[0] == "outside"
    assert status(bare | {"estimated_icy_ratio": 1.0})[0] == "outside"
    for trained in ({"gravel_ratio": 0.5}, {"estimated_snow_covered_ratio": 1.0}):
        assert status(bare | trained) == ("supported", [])
    # Nothing is said about snow where the surface is unknown.
    unknown = status(bare | {"_unknown_state_share": 1.0})[1]
    assert [r["feature"] for r in unknown] == ["surface_state"]
    monkeypatch.setitem(DOM.attrs, "snow_free_unpaved", True)
    assert status(bare) == ("supported", [])


def test_ice_needs_snow_on_it_and_colder_than_one_degree_below_freezing():
    ice = {"estimated_icy_ratio": 1.0, "estimated_surface_temperature_c": -5.0}
    assert status(ice) == ("supported", [])
    assert status(ice | {"estimated_surface_temperature_c": -1.0})[0] != "outside"
    for change in (
        {"estimated_snow_covered_ratio": 0.0},
        {"estimated_snow_covered_ratio": 0.9},  # some of the ice may lie outside the snow
        {"estimated_surface_temperature_c": -0.9},
    ):
        s, reasons = status(ice | change)
        assert s == "outside" and reasons[0]["feature"] == "ice"
        assert status(change | {"estimated_icy_ratio": 0.0})[0] != "outside"
    # Nothing is said about ice where the surface is unknown.
    unknown = status(ice | {"_unknown_state_share": 1.0, "estimated_snow_covered_ratio": 0.0})[1]
    assert [r["feature"] for r in unknown] == ["surface_state"]


def test_devices_need_a_covered_asphalt_road(monkeypatch):
    support = {"combinations": {("all_season", "snow_chains")}, "device_bare_max": 0.0}
    monkeypatch.setattr(DOM, "attrs", support | {"device_asphalt_min": 1.0})

    def reasons(asphalt=1.0, dry=0.0):
        row = dict(asphalt_ratio=asphalt, estimated_dry_ratio=dry, estimated_wet_ratio=0.0)
        vehicle = VEHICLE | {"traction_device": "snow_chains"}
        return [m for _, m in frozen.vehicle_check(vehicle, row, DOM)]

    assert reasons() == []
    assert "50% is bare" in reasons(dry=0.5)[0]
    assert "on asphalt" in reasons(asphalt=0.5)[0]


@needs_release
def test_release_checksums_and_schema_are_enforced(tmp_path, monkeypatch):
    _, used, info = frozen.release()
    assert info["checksums_verified"] and len(used) == info["used_inputs"] == 84
    copy = tmp_path / "v1.0"
    shutil.copytree(frozen.RELEASE, copy)
    schema = json.loads((copy / "feature_schema.json").read_text())
    schema["used"] = schema["used"][:-1]
    (copy / "feature_schema.json").write_text(json.dumps(schema))
    sums = (copy / "checksums.sha256").read_text()
    from slopeaware.ml.artifacts import checksum

    fixed = [
        f"{checksum(copy / 'feature_schema.json')}  feature_schema.json"
        if line.endswith("  feature_schema.json")
        else line
        for line in sums.splitlines()
    ]
    (copy / "checksums.sha256").write_text("\n".join(fixed) + "\n")
    monkeypatch.setattr(frozen, "RELEASE", copy)
    frozen.release.cache_clear()
    try:
        with pytest.raises(frozen.ModelUnavailable, match="schema"):
            frozen.release()
        (copy / "model.joblib").write_bytes(b"tampered")
        with pytest.raises(ValueError, match="changed"):
            load_release(copy)
    finally:
        frozen.release.cache_clear()


@needs_both
def test_estimates_are_consistent_bounded_and_keep_scenarios_apart(straight):
    rows, wins = straight["rows"], straight["windows"]
    other = VEHICLE | {"tire_type": "studded_winter", "drivetrain": "awd"}
    one = frozen.estimate(rows, wins, [VEHICLE])
    two = frozen.estimate(rows, wins, [VEHICLE, other])
    assert one["results"][0] == two["results"][0]
    assert one["results"] == frozen.estimate(rows, wins, [VEHICLE])["results"]
    predictor, _, _ = frozen.release()
    base = rows.xs(("open_meteo", 10.0), level=("provider", "smoothing_m"))
    for s in one["results"][0]["scenarios"]:
        x = base.xs(s["scenario"], level="scenario").drop(columns="_unknown_state_share")
        p = predictor.predict_batch(x.assign(**VEHICLE).reset_index(drop=True)).prediction_clipped
        if s["lower"] is not None:
            assert s["lower"] == pytest.approx(p.max()) and s["upper"] == pytest.approx(
                min(1, p.sum())
            )
        assert s["windows"] == len(wins)
    r = one["results"][0]
    usable = [s for s in r["scenarios"] if s["scenario"] != "custom" and s["lower"] is not None]
    assert r["maintenance_range"]["included"] == [s["scenario"] for s in usable]
    if usable:
        assert r["maintenance_range"]["lower"] == min(s["lower"] for s in usable)
        assert r["maintenance_range"]["upper"] == max(s["upper"] for s in usable)
    assert "custom" not in r["maintenance_range"]["included"] + r["maintenance_range"]["excluded"]
    socks = frozen.estimate(
        rows, wins, [VEHICLE | {"tire_type": "winter", "traction_device": "snow_socks"}]
    )
    assert all(s["status"] == "outside" for s in socks["results"][0]["scenarios"])
    assert (
        "winter tires with snow socks"
        in socks["results"][0]["scenarios"][0]["reasons"][0]["message"]
    )
    fast = frozen.estimate(rows, wins, [VEHICLE | {"speed_kmh": 60.0}])["results"][0]
    assert all(s["status"] == "outside" and s["lower"] is None for s in fast["scenarios"])
    assert any(q["feature"] == "speed_kmh" for q in fast["scenarios"][0]["reasons"])


@needs_both
def test_estimate_endpoint(make, monkeypatch):  # noqa: F811
    from tests.test_api import A, B

    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    body = {
        "vehicles": [
            {
                "vehicleType": "suv",
                "drivetrain": "awd",
                "tireType": "winter",
                "tractionDevice": "none",
                "speedKmh": 30,
            }
        ]
    }
    with make() as c:
        assert c.get("/api/health").json()["model"]["available"]
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        job = c.post(
            "/api/analysis",
            json={"route_id": route["id"], "departure_utc": "2026-12-26T12:00:00Z"},
        ).json()
        status = wait(c, job["id"])
        assert status["status"] == "completed"
        r = c.post(f"/api/analysis/{job['id']}/estimate", json=body)
        assert r.status_code == 200
        out = r.json()
        assert out["model"]["version"] == "1.0" and out["provider"] == "open_meteo"
        scenarios = out["results"][0]["scenarios"]
        assert {s["scenario"] for s in scenarios} == set(mi.SCENARIOS)
        # The fake route turns a right angle, tighter than any training road.
        assert all(s["status"] == "outside" and s["lower"] is None for s in scenarios)
        assert any("min_turn_radius_m" in q["message"] for q in scenarios[0]["reasons"])
        assert "accident" in " ".join(out["limitations"])
        assert out["simulator_check"]["route_bounds_validated"] is False
        speed = c.get(f"/api/analysis/{job['id']}/speed?cruise_kmh=30").json()
        assert speed["speed_profile"] == "dsp-1" and len(speed["distance_m"]) == len(
            speed["local_kmh"]
        )
        assert max(speed["local_kmh"]) <= 30 + 1e-6 and speed["min_local_speed_mps"] * 3.6 < 30
        assert c.get(f"/api/analysis/{job['id']}/speed?driver=reckless").status_code == 422
        too_many = {"vehicles": body["vehicles"] * 25}
        assert c.post(f"/api/analysis/{job['id']}/estimate", json=too_many).status_code == 422
        fast = {"vehicles": [body["vehicles"][0] | {"speedKmh": 500}]}
        assert c.post(f"/api/analysis/{job['id']}/estimate", json=fast).status_code == 422
        assert c.post("/api/analysis/0000/estimate", json=body).status_code == 404
        c.app.state.runtime["jobs"].jobs[job["id"]].model_inputs = None
        assert c.get(f"/api/analysis/{job['id']}/speed").status_code == 422
        missing = c.post(f"/api/analysis/{job['id']}/estimate", json=body)
        assert (
            missing.status_code == 422
            and missing.json()["error"]["code"] == "model_inputs_unavailable"
        )
        c.app.state.runtime["jobs"].jobs[job["id"]].status = "running"
        assert c.post(f"/api/analysis/{job['id']}/estimate", json=body).status_code == 409


def test_a_sub_metre_last_step_is_merged_before_curvature():
    # A 100 m arc on the 5 m grid whose route ends 0.27 m after the last grid point,
    # with 10 cm of lateral noise there (the live App Gap route ended like this).
    d = np.r_[np.arange(0, 400, 5.0), 395.27]
    x, y = 100 * np.sin(d / 100), 100 * (1 - np.cos(d / 100))
    y[-1] += 0.1
    raw = point_curvature(mi.geometry(d, x, y))
    idx = mi.window_index(d, 0, len(d) - 1, 5.0)
    merged = point_curvature(mi.geometry(d[idx], x[idx], y[idx]))
    assert abs(raw).max() > 0.05 and len(idx) == len(d) - 1
    assert abs(merged).max() == pytest.approx(0.01, rel=0.05)
    assert list(mi.window_index(d[:-1], 0, len(d) - 2, 5.0)) == list(range(len(d) - 1))
