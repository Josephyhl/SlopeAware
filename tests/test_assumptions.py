"""Assumed materials and maintenance: applied only where uncertain, stated, and reversible."""

import copy

import pandas as pd
import pytest

from slopeaware.ml import frozen
from slopeaware.pipeline import Context, model, section_estimates
from slopeaware.pipeline import segmented as sg
from tests.test_api import A, B, make, wait  # noqa: F401
from tests.test_model_integration import STRAIGHT, VEHICLE, needs_release
from tests.test_pipeline import NOW, FakeClient, dem, osm_body  # noqa: F401

DEPARTURE = pd.Timestamp("2026-12-26T12:00Z")


class Unpaved(FakeClient):
    """The mapped road is tagged unpaved without a material."""

    tags = {"surface": "unpaved"}

    def get_json(self, url, params=None, max_age_s=...):
        body = super().get_json(url, params, max_age_s)
        if "overpass" in url:
            for way in body["elements"]:
                way["tags"] = {k: v for k, v in way["tags"].items() if k != "surface"} | self.tags
        return body


class Driveway(Unpaved):
    """The mapped road is a driveway, which nothing says is paved or not."""

    tags = {"highway": "service", "service": "driveway"}


def analysed(client, tmp_path):
    ctx = Context(client=client, dem_cache=tmp_path / "dem_cache", workers=2)
    out = sg.analyze_route(ctx, STRAIGHT["lat"], STRAIGHT["lon"], DEPARTURE, 600.0, now=NOW)
    assert not out["errors"], out["errors"]
    return out


@pytest.fixture
def unpaved(dem, tmp_path):  # noqa: F811
    return analysed(Unpaved(dem), tmp_path)


@pytest.fixture
def driveway(dem, tmp_path):  # noqa: F811
    return analysed(Driveway(dem), tmp_path)


def first(out, parts=None):
    total = out["sections"]["distance_m"]
    parts = parts or out["model_inputs"]
    return section_estimates.estimate(parts, [VEHICLE], "open_meteo", total)["results"][0][
        "scenarios"
    ][0]


def row(a, b, material="unknown", pavement="unknown", kind=None, status="unknown"):
    return {"start_m": a, "end_m": b, "material": material, "pavement": pavement,
            "surface_type": kind or material, "surface_status": status}  # fmt: skip


def test_a_material_is_assumed_only_where_no_source_confirms_one():
    rows = [
        row(0, 100, "gravel", "unpaved", status="confirmed"),
        row(100, 300, pavement="unpaved", kind="unpaved", status="confirmed"),
        row(300, 400, pavement="unpaved", kind="rock", status="confirmed"),
        row(400, 500, "gravel", "unpaved", status="inferred"),
        row(500, 600),
    ]
    before = copy.deepcopy(rows)
    out, applied = model.assumed_rows(rows, [{"start_m": 50, "end_m": 550, "material": "dirt"}])
    assert rows == before
    assert [(r["start_m"], r["end_m"], r["material"]) for r in out] == [
        (0, 100, "gravel"), (100, 300, "dirt"), (300, 400, "unknown"), (400, 500, "dirt"),
        (500, 550, "dirt"), (550, 600, "unknown"),
    ]  # fmt: skip
    assert [a["source"]["surface_type"] for a in applied] == ["unpaved", "gravel", "unknown"]
    # A road known to be unpaved is not assumed to be asphalt, nor the other way round.
    assert not model.assumed_rows(rows[1:2], [{"start_m": 0, "end_m": 900, "material": "asphalt"}])[
        1
    ]
    paved = [row(0, 100, pavement="paved", kind="paved", status="confirmed")]
    assert not model.assumed_rows(paved, [{"start_m": 0, "end_m": 90, "material": "gravel"}])[1]
    assert model.assumed_rows(paved, [{"start_m": 0, "end_m": 90, "material": "concrete"}])[1]


@needs_release
def test_unspecified_material_has_no_estimate_until_one_is_assumed(unpaved):
    parts = unpaved["model_inputs"]
    stretch = section_estimates.unspecified(parts)
    assert len(stretch) == 1 and stretch[0]["start_m"] == 0 and stretch[0]["status"] == "confirmed"
    end = stretch[0]["end_m"]
    plain = first(unpaved)
    assert all(w["value"] is None for w in plain["window_values"])

    values = {}
    for material in ("gravel", "dirt"):
        assumption = {"start_m": 0.0, "end_m": end, "material": material}
        assumed, applied = section_estimates.assume(parts, [assumption])
        assert [(a["start_m"], a["end_m"], a["material"]) for a in applied] == [(0, end, material)]
        s = first(unpaved, assumed)
        usable = [w for w in s["window_values"] if w["value"] is not None]
        assert usable and all(w["end_m"] <= end + model.CUT_M for w in usable)
        for w in usable:
            own = [s["reasons"][i]["feature"] for i in w["reasons"]]
            assert w["status"] == "limited" and "assumption" in own
        values[material] = [w["value"] for w in usable]
        ratio = assumed[0]["inputs"]["rows"][f"{material}_ratio"]
        assert ratio.max() == 1.0
    assert values["gravel"] != values["dirt"]
    assert first(unpaved) == plain  # the analysis itself is as it was


@needs_release
def test_assumed_maintenance_uses_that_scenario_on_its_stretch_only(dem, tmp_path):  # noqa: F811
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "dem_cache", workers=2)
    out = sg.analyze_route(ctx, STRAIGHT["lat"], STRAIGHT["lon"], DEPARTURE, 600.0, now=NOW)
    parts = out["model_inputs"]
    wins = parts[0]["inputs"]["windows"]
    a, b = wins[0].start_m, wins[0].end_m
    assumption = {"start_m": a, "end_m": b, "maintenance": "plowed_1h"}
    changed, applied = section_estimates.assume(parts, [assumption])
    assert applied[0]["maintenance"] == "plowed_1h" and applied[0]["material"] is None
    was, now = (p[0]["inputs"]["rows"].xs(10.0, level="smoothing_m") for p in (parts, changed))
    plowed = was.loc[("open_meteo", "plowed_1h", 0)]
    pd.testing.assert_series_equal(now.loc[("open_meteo", "none", 0)], plowed, check_names=False)
    rest = [w.index for w in wins[1:]]
    pick = lambda x: x[x.index.get_level_values("window").isin(rest)]  # noqa: E731
    pd.testing.assert_frame_equal(pick(now).sort_index(), pick(was).sort_index())


@needs_release
def test_estimate_and_simulation_accept_assumptions(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    vehicle = {"vehicleType": "suv", "drivetrain": "awd", "tireType": "winter",
               "tractionDevice": "none", "speedKmh": 30}  # fmt: skip
    with make() as c:
        client = c.app.state.runtime["jobs"].client
        monkeypatch.setattr(client, "get_json", Unpaved(client.dem_path).get_json)
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        start = {"route_id": route["id"], "departure_utc": "2026-12-26T12:00:00Z"}
        job = c.post("/api/analysis", json=start).json()
        assert wait(c, job["id"])["status"] == "completed"
        url = f"/api/analysis/{job['id']}"
        plain = c.post(f"{url}/estimate", json={"vehicles": [vehicle]}).json()
        assert plain["assumptions"] == [] and plain["unspecified_unpaved"]
        gravel = {"start_m": 0, "end_m": 5000, "material": "gravel"}
        body = {"vehicles": [vehicle], "assumptions": [gravel]}
        out = c.post(f"{url}/estimate", json=body).json()
        assert out["assumptions"][0]["material"] == "gravel"
        assert out["assumptions"][0]["source"]["surface_type"] == "unpaved"
        assert out["results"][0]["scenarios"][0]["partial"]
        for bad in ({"start_m": 5, "end_m": 5, "material": "gravel"}, {"start_m": 0, "end_m": 9},
                    {"start_m": 0, "end_m": 9, "material": "lava"}):  # fmt: skip
            assert c.post(f"{url}/estimate", json=body | {"assumptions": [bad]}).status_code == 422
        asphalt = {"start_m": 0, "end_m": 1000, "material": "asphalt"}
        r = c.post(f"{url}/estimate", json=body | {"assumptions": [asphalt]})
        assert r.status_code == 422 and r.json()["error"]["code"] == "nothing_to_assume"
        surface = {"mode": "manual", "condition": "packed_snow"}
        ids = {c.post(f"{url}/simulate", json={"vehicles": [vehicle], "surface": surface} | extra)
               .json()["id"] for extra in ({}, {"assumptions": [gravel]})}  # fmt: skip
        assert len(ids) == 2  # not the same simulation


def test_road_limits_match_the_applicability_rules():
    limits = frozen.road_limits()
    if limits is None:
        pytest.skip("local v1.0 release not present")
    assert limits["climb_pct"] == pytest.approx(19.99, abs=0.01)
    assert 1 / limits["curvature_per_m"] == pytest.approx(15.06, abs=0.01)
