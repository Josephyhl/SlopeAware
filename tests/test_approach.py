"""The final approach summary: its own numbers for the last kilometres, and what it lacks."""

import numpy as np
import pytest

from slopeaware.elevation.terrain import STEEP_PCT
from slopeaware.pipeline import Context, approach
from slopeaware.pipeline import segmented as sg
from tests.test_api import A, B, make, wait  # noqa: F401
from tests.test_model_integration import STRAIGHT
from tests.test_pipeline import NOW, FakeClient, dem  # noqa: F401
from tests.test_segmented import DEPARTURE

SURFACE = {
    "conditions": ["dry", "ice", "unknown"],
    "intervals": [
        {"startM": 0.0, "endM": 3500.0, "unit": 0, "hour": 0},
        {"startM": 3500.0, "endM": 4000.0, "unit": 1, "hour": 1},
    ],
    "runs": {
        str(u): {
            "open_meteo": {
                "none": {"snowCm": [0.0, 2.0], "iceMm": [0.0, 1.5], "waterMm": [u + 0.1, 0.0],
                         "temperatureC": [1.0, -4.0], "condition": [0, 1]},
            }
        }
        for u in (0, 1)
    },
}  # fmt: skip


def terrain(grade, total=4000.0, radius=None):
    """A route whose grade (%) is a function of the distance."""
    d = np.arange(0.0, total + 1, 5.0)
    g = np.array([grade(x) for x in d], float)
    z = np.r_[100.0, 100.0 + np.cumsum((g[1:] + g[:-1]) / 2 * 5.0 / 100)]
    r = [None] * len(d) if radius is None else [radius(x) for x in d]
    return {"distanceM": list(d), "elevationM": list(z), "gradePct": list(g), "radiusM": r}


def road(*rows, controls=()):
    """Rows of (end_m, surface type, pavement, extra fields)."""
    out, a = [], 0.0
    for b, kind, pavement, extra in rows:
        winter = {"responsibility": "municipal", "responsibility_source": "vtrans",
                  "winter_maintenance_policy": True, "seasonal_closure": None,
                  "seasonal_closure_source": "unknown", "seasonal_closure_basis": ""}  # fmt: skip
        row = {"start_m": a, "end_m": b, "highway": "residential", "service": None, "access": "yes",
               "access_source": "osm", "material": kind, "surface_type": kind,
               "surface_status": "unknown" if kind == "unknown" else "confirmed",
               "pavement": pavement, "conditional_restrictions": []}  # fmt: skip
        out.append(row | extra | {"winter": winter | extra.get("winter", {})})
        a = b
    return {"intervals": out, "controls": list(controls)}


PAVED = road((4000.0, "asphalt", "paved", {}))


def test_every_length_has_its_own_numbers():
    grade = lambda x: 10.0 if x >= 3000 else -4.0  # noqa: E731
    one, three, whole = approach.summaries(terrain(grade), PAVED, SURFACE, 4000.0)
    assert [s["length_m"] for s in (one, three, whole)] == [1000, 3000, 4000]
    assert [s["whole_route"] for s in (one, three, whole)] == [False, False, True]
    t = one["terrain"]
    assert t["max_uphill_grade_pct"] == 10 and t["max_downhill_grade_pct"] == 0
    assert t["elevation_gain_m"] == pytest.approx(100, abs=0.5) and t["elevation_loss_m"] == 0
    assert t["net_grade_pct"] == pytest.approx(10, abs=0.1)
    t = three["terrain"]
    assert t["mean_abs_grade_pct"] == pytest.approx((2 * 4 + 10) / 3, abs=0.05)
    assert t["net_grade_pct"] == pytest.approx((-2 * 4 + 10) / 3, abs=0.05)
    assert (t["elevation_gain_m"], t["elevation_loss_m"]) == (
        pytest.approx(100, abs=0.5), pytest.approx(80, abs=0.5),
    )  # fmt: skip


def test_a_short_route_is_summarised_once():
    d = terrain(lambda x: 1.0, 600.0)
    [s] = approach.summaries(d, road((600.0, "asphalt", "paved", {})), None, 600.0)
    assert (s["start_m"], s["end_m"], s["whole_route"]) == (0.0, 600.0, True)
    assert {"what": "surface_state", "distance_m": 600.0} in s["missing"]
    assert approach.summaries(None, None, None, 600.0) is None


def test_roads_restrictions_and_missing_information():
    drive = {"highway": "service", "service": "driveway", "access": None,
             "winter": {"responsibility": None, "winter_maintenance_policy": None}}  # fmt: skip
    closed = {"winter": {"seasonal_closure": True, "seasonal_closure_source": "vtrans",
                         "seasonal_closure_basis": "ROADCLOSED=Closed-Winter"},
              "conditional_restrictions": [{"key": "access:conditional", "value": "no",
                                            "condition": "Nov-Apr", "seasonal": True}]}  # fmt: skip
    r = road(
        (3200.0, "asphalt", "paved", {}),
        (3800.0, "gravel", "unpaved", closed),
        (4000.0, "unknown", "unknown", drive),
    )
    s = approach.summaries(terrain(lambda x: 0.0), r, SURFACE, 4000.0)[0]
    kinds = {(x["type"], x["status"]): x["distance_m"] for x in s["road"]["surfaces"]}
    assert kinds == {("gravel", "confirmed"): 600, ("asphalt", "confirmed"): 200,
                     ("unknown", "unknown"): 200}  # fmt: skip
    assert s["road"]["unpaved_m"] == 600  # an unknown surface is not counted as unpaved
    assert s["road"]["responsibility_m"] == {"municipal": 800, "unknown": 200}
    found = {x["kind"]: x for x in s["road"]["restrictions"]}
    assert found["private"]["value"] == "driveway" and found["private"]["start_m"] == 3800
    assert found["seasonal_closure"]["source"] == "vtrans"
    assert found["conditional"]["value"] == "access:conditional=no @ Nov-Apr"
    assert s["missing"] == [{"what": "material", "distance_m": 200.0},
                            {"what": "winter_policy", "distance_m": 200.0}]  # fmt: skip


def test_the_surface_is_read_at_arrival():
    s = approach.summaries(terrain(lambda x: 0.0), PAVED, SURFACE, 4000.0)[0]
    state = s["surface"]["open_meteo"]["none"]
    assert state["conditions_m"] == {"dry": 500.0, "ice": 500.0} and state["unknown_m"] == 0
    assert state["ice_mm"] == [0.0, 1.5] and state["temperature_c"] == [-4.0, 1.0]
    assert "nws" not in s["surface"]


def test_missing_elevation_is_left_out_of_the_grades():
    t = terrain(lambda x: 5.0)
    for i, x in enumerate(t["distanceM"]):
        if 3400 < x < 3700:
            t["elevationM"][i] = t["gradePct"][i] = None
    s = approach.summaries(t, PAVED, SURFACE, 4000.0)[0]
    assert s["terrain"]["known_m"] == pytest.approx(700)
    assert s["terrain"]["elevation_gain_m"] == pytest.approx(35, abs=0.5)
    assert s["missing"][0] == {"what": "elevation", "distance_m": 300.0}


def test_stops_and_demanding_stretches():
    grade = lambda x: 12.0 if 3300 <= x <= 3500 else 0.0  # noqa: E731
    bend = lambda x: -20.0 if 3480 <= x <= 3520 else None  # noqa: E731
    stop = {"kind": "stop", "applies_to_travel_direction": None}
    controls = [stop | {"at_m": 3400.0}, stop | {"at_m": 3900.0},
                stop | {"at_m": 3450.0, "applies_to_travel_direction": False},
                stop | {"at_m": 3950.0, "kind": "crossing"}]  # fmt: skip
    r = road((4000.0, "gravel", "unpaved", {}), controls=controls)
    s = approach.summaries(terrain(grade, radius=bend), r, SURFACE, 4000.0)[0]
    assert [(x["at_m"], x["hill_start"]) for x in s["stops"]] == [(3400.0, True), (3900.0, False)]
    assert s["stops"][0]["grade_ahead_pct"] == pytest.approx(12)
    [hard] = s["demanding"]
    assert (hard["start_m"], hard["end_m"]) == (3295.0, 3525.0)
    factors = {f["kind"]: f["value"] for f in hard["factors"]}
    assert factors == {"steep_uphill": 12.0, "sharp_curve": 20.0, "surface": "gravel",
                       "hill_start": None}  # fmt: skip
    assert STEEP_PCT < 12
    assert s["curves"][0]["turn"] == "right"


@pytest.mark.parametrize("single_m", [sg.SINGLE_M, 2000.0])
def test_both_kinds_of_analysis_summarise_the_approach(dem, tmp_path, monkeypatch, single_m):  # noqa: F811
    monkeypatch.setattr(sg, "SINGLE_M", single_m)
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "dem_cache", workers=2)
    out = sg.analyze_route(ctx, STRAIGHT["lat"], STRAIGHT["lon"], DEPARTURE, 600.0, now=NOW)
    total = out["sections"]["distance_m"]
    assert [s["length_m"] for s in out["approach"]] == [1000.0, pytest.approx(total)]
    s = out["approach"][0]
    assert s["surface"]["open_meteo"]["none"]["temperature_c"] is not None
    assert s["terrain"]["known_m"] == pytest.approx(1000, abs=6)


def test_the_result_endpoint_returns_the_approach(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    with make() as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        assert route["snap_m"][1] >= 0
        start = {"route_id": route["id"], "departure_utc": "2026-12-26T12:00:00Z"}
        job = c.post("/api/analysis", json=start).json()
        assert wait(c, job["id"])["status"] == "completed"
        got = c.get(f"/api/analysis/{job['id']}").json()["result"]["approach"]
        assert got[0]["end_m"] == pytest.approx(got[-1]["end_m"])
