"""Phase 10C.6E: experimental phys-exp2 simulation of real-route windows and its API."""

import time

import numpy as np
import pandas as pd
import pytest

from slopeaware.experimental import direct, integrated
from slopeaware.experimental import route_simulation as rs
from slopeaware.pipeline import model
from slopeaware.roads import access
from slopeaware.surface.classification import classify
from tests.test_api import A, B, make, wait  # noqa: F401
from tests.test_model_integration import VEHICLE, straight  # noqa: F401
from tests.test_pipeline import NOW, dem  # noqa: F401

T = pd.Timestamp("2026-12-26T12:00Z")
SUV = VEHICLE | dict(vehicle_type="suv", drivetrain="awd", tire_type="winter")


def part(inputs):
    total = float(inputs["source"]["points"].distance_m[-1])
    return [dict(lo=0.0, k=1.0, core=(0.0, total), eta=T, inputs=inputs)], total


def request(surface, vehicles=(VEHICLE,)):
    return dict(vehicles=list(vehicles), surface=surface)


@pytest.mark.parametrize(
    "condition, expected",
    [("dry", "dry"), ("wet", "wet"), ("fresh_snow", "fresh_snow"), ("packed_snow", "packed_snow"),
     ("ice", "ice"), ("wet_ice", "mixed"), ("slush", "slush")],
)  # fmt: skip
def test_manual_conditions_classify_as_named(condition, expected):
    s = rs.manual_state({"condition": condition, "depth_cm": 12, "density_kg_m3": 150}, T)
    assert classify(s)["condition"] == expected
    assert s.parameters.hourly_compaction_fraction == 0


def test_fresh_snow_keeps_the_requested_depth_and_density():
    s = rs.manual_state({"condition": "fresh_snow", "depth_cm": 25, "density_kg_m3": 220}, T)
    assert s.fresh_snow_depth_cm == pytest.approx(25)
    assert s.parameters.fresh_density_kg_m3 == 220
    assert rs.density_of({"mode": "manual", "density_kg_m3": 220}) == 220
    assert rs.density_of({"mode": "reconstructed", "density": "typical"}) == 125
    with pytest.raises(ValueError):
        rs.manual_state({"condition": "lava"}, T)


def test_config_is_phys_exp2_without_changing_production():
    cfg = direct.config()
    assert cfg["physics"] == "phys-exp2"
    assert {k: cfg[k] for k in integrated.NAMES} == integrated.PHYSICS["phys-exp2"]
    assert access.OWNERSHIP_POLICY == "vtrans"


def test_windows_simulate_and_combine(straight):  # noqa: F811
    parts, total = part(straight)
    req = request({"mode": "manual", "condition": "ice"}, (VEHICLE, SUV, VEHICLE))
    items = rs.tasks(parts, total, req)
    assert items and all(p is not None for _, p in items)
    outs = [(w, rs.run_safe(p)) for w, p in items]
    assert not any("error" in o for _, o in outs)
    out = rs.combine(outs, req, total)
    assert out["physics"] == "phys-exp2"
    first, suv, again = out["results"]
    assert first["route"] == again["route"]  # identical vehicles agree exactly
    for res in out["results"]:
        for k, r in res["route"].items():
            big = res["largest"][k]
            if r["rate"] is not None and big is not None:
                assert 1 >= r["rate"] >= big["value"]  # any-window rate >= each window
        assert 0 <= res["length"]["exceeded_m"] <= total and 0 <= res["length"]["share"] <= 1
        # The fake road's second half has no mapped material: left out and marked.
        assert res["coverage"]["share"] == pytest.approx(0.5, abs=0.01)
        assert res["windows"][-1]["reason"] == "unresolved"
        assert all(0 <= c["start_m"] <= c["end_m"] <= total for c in res["critical"])
    assert suv["route"]["route"]["rate"] <= first["route"]["route"]["rate"]


def test_unsupported_and_basic_sections_are_marked(straight):  # noqa: F811
    parts, total = part(straight)
    req = request({"mode": "reconstructed", "scenario": "none", "provider": "open_meteo"})
    items = rs.tasks(parts, total, req)
    bad = [(w | {"reason": "no_state"}, None) for w, _ in items[:1]]
    good = [(w, rs.run_safe(p)) for w, p in items[1:]]
    basic = [{"start_m": total, "end_m": total + 500.0}]
    res = rs.combine(bad + good, req, total + 500.0, basic)["results"][0]
    statuses = [s["status"] for s in res["coverage"]["sections"]]
    assert statuses[0] == "unsupported" and statuses[-1] == "unsupported"
    assert rs.UNSUPPORTED["no_state"] in res["coverage"]["sections"][0]["reasons"]
    assert rs.UNSUPPORTED["basic"] in res["coverage"]["sections"][-1]["reasons"]
    assert res["coverage"]["share"] < 1
    assert res["windows"][0]["status"] == "unsupported"


def test_vehicles_are_compared_on_common_windows():
    req = request({"mode": "manual", "condition": "ice"}, (VEHICLE, SUV))
    ok = dict(unsupported="", limits=dict.fromkeys(rs.KEYS, np.zeros((2, 1, 1))),
              rates=dict.fromkeys(rs.KEYS, 0.0), segments=[], stops=[], mapped=0, lights=0,
              exceeded_m=0.0, length_m=1000.0)  # fmt: skip
    bad = ok | dict(rates={"route": None}, unsupported="unknown material")
    w = lambda i, v: dict(part=0, window=i, start_m=1000.0 * i, end_m=1000.0 * (i + 1),  # noqa: E731
                          lo=0.0, k=1.0, core=(0.0, 2000.0), materials=["asphalt"],
                          vehicle=v)  # fmt: skip
    items = [(w(0, 0), ok), (w(1, 0), ok), (w(0, 1), ok), (w(1, 1), bad)]
    a, b = rs.combine(items, req, 2000.0)["results"]
    assert a["coverage"]["share"] == b["coverage"]["share"] == 0.5
    assert a["coverage"]["sections"][1]["reasons"] == [rs.UNSUPPORTED["other_vehicle"]]
    assert b["coverage"]["sections"][1]["reasons"] == [rs.UNSUPPORTED["unresolved"]]
    one = rs.combine(items[:2], request(req["surface"]), 2000.0)["results"][0]
    assert one["coverage"]["share"] == 1.0


def test_road_without_data_is_cut_out_even_if_the_rest_decides_the_window(straight):  # noqa: F811
    src = straight["source"]
    edge = next(r["start_m"] for r in src["rows"] if r["material"] == "unknown")
    across = model.rebuilt(straight, model.windows_at(src, [edge - 500, edge + 500]))
    parts, total = part(across)

    def simulate(items):  # as if known road always exceeded a limit
        return [
            (w, {"unsupported": "unknown material" * ("unknown" in w["materials"]),
                 "rates": {"route": 1.0 if set(w["materials"]) - {"unknown"} else None}})
            for w, _ in items
        ]  # fmt: skip

    ice = {"mode": "manual", "condition": "ice"}
    done = rs.simulated(parts, total, request(ice, (VEHICLE, SUV)), simulate)
    for vehicle in (0, 1):
        mine = [(w, rs.summarize(o)) for w, o in done if w["vehicle"] == vehicle]
        *known, (last, reason) = mine
        assert known and all(why is None for _, why in known) and reason == "unresolved"
        assert last["start_m"] == pytest.approx(edge, abs=10)


def test_a_length_that_is_partly_undecided_is_a_lower_bound():
    known = dict(exceeded_m=100.0, certain_m=90.0, length_m=1000.0)
    partly = dict(exceeded_m=None, certain_m=300.0, length_m=1000.0)
    assert rs._length([]) is None
    assert rs._length([({}, known)]) == dict(exceeded_m=100.0, share=0.1, at_least=False)
    both = rs._length([({}, known), ({}, partly)])
    assert both == dict(exceeded_m=400.0, share=0.2, at_least=True)


def test_no_windows_gives_no_values():
    req = request({"mode": "manual", "condition": "dry"})
    res = rs.combine([], req, 1000.0, [{"start_m": 0, "end_m": 1000.0}])["results"][0]
    assert all(v is None for v in res["route"].values())
    assert res["coverage"]["share"] == 0 and res["critical"] == []


def test_critical_stretches_merge_and_map_to_the_route():
    where = dict(lo=1000.0, k=1.0, core=(1000.0, 3000.0))
    seg = [[0, 50, 0.0, 0, 0, 0, 0], [50, 100, 0.2, 0.2, 0, 0, 0], [100, 150, 0.4, 0, 0.4, 0, 0],
           [150, 200, 0.01, 0, 0, 0, 0]]  # fmt: skip
    out = dict(segments=seg, stops=[[120.0, 0.3], [180.0, 0.0]])
    found = rs._critical([(where, out)])
    assert found[0] == dict(kind="braking", rate=0.4, start_m=1050.0, end_m=1150.0, peak_m=1125.0)
    stop = dict(kind="hill_start", rate=0.3, start_m=1120.0, end_m=1120.0, peak_m=1120.0)
    assert found[1] == stop
    assert len(found) == 2
    longer = dict(segments=[[200, 400, 0.4, 0, 0.4, 0, 0]], stops=[])
    assert [c["start_m"] for c in rs._critical([(where, out), (where, longer)])[:2]] == [1200, 1050]


def test_simulation_endpoint(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    v = {"vehicleType": "suv", "drivetrain": "awd", "tireType": "winter", "tractionDevice": "none",
         "speedKmh": 30}  # fmt: skip
    body = {"vehicles": [v], "surface": {"mode": "manual", "condition": "packed_snow"}}
    with make() as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        job = c.post(
            "/api/analysis", json={"route_id": route["id"], "departure_utc": "2026-12-26T12:00:00Z"}
        ).json()
        assert wait(c, job["id"])["status"] == "completed"
        r = c.post(f"/api/analysis/{job['id']}/simulate", json=body)
        assert r.status_code == 202 and r.json()["result"] is None
        sid = r.json()["id"]
        end = time.monotonic() + 120
        while (s := c.get(f"/api/simulation/{sid}").json())["status"] in ("queued", "running"):
            assert time.monotonic() < end
            time.sleep(0.1)
        assert s["status"] == "completed" and s["progress"] == 1 and s["runtime_s"] > 0
        res = s["result"]["results"][0]
        assert s["result"]["surface"] == {"mode": "manual", "condition": "packed_snow"}
        assert set(res["route"]) == set(rs.KEYS) and 0 < res["coverage"]["share"] <= 1
        assert "crash" in " ".join(s["result"]["limitations"])
        again = c.post(f"/api/analysis/{job['id']}/simulate", json=body).json()
        assert again["id"] == sid  # cached
        other = body | {"surface": {"mode": "manual", "condition": "dry"}}
        assert c.post(f"/api/analysis/{job['id']}/simulate", json=other).json()["id"] != sid
        assert c.delete(f"/api/simulation/{sid}").status_code == 409
        assert c.get("/api/simulation/none").status_code == 404
        for bad in (
            {"vehicles": [v | {"speedKmh": 100}], "surface": body["surface"]},
            {"vehicles": [v] * 13, "surface": body["surface"]},
            {"vehicles": [v], "surface": {"mode": "manual", "condition": "lava"}},
            {"vehicles": [v], "surface": {"mode": "manual", "condition": "fresh_snow",
                                          "depth_cm": 80}},
        ):  # fmt: skip
            assert c.post(f"/api/analysis/{job['id']}/simulate", json=bad).status_code == 422
        custom = {"vehicles": [v], "surface": {"mode": "reconstructed", "scenario": "custom"}}
        r = c.post(f"/api/analysis/{job['id']}/simulate", json=custom)
        assert r.status_code == 422 and r.json()["error"]["code"] == "no_custom_events"
        assert c.post("/api/analysis/0000/simulate", json=body).status_code == 404
        c.app.state.runtime["jobs"].jobs[job["id"]].model_inputs = None
        r = c.post(f"/api/analysis/{job['id']}/simulate", json=body)
        assert r.status_code == 422


def test_store_cancels_queued_jobs():
    from slopeaware.api.simulation import SimJob, SimulationStore

    store = SimulationStore()
    job = SimJob("x", "a", {}, "k")
    store.jobs["x"] = job
    assert store.cancel("x") and job.status == "cancelled"
    assert not store.cancel("x") and not store.cancel("missing")
    store.shutdown()


def test_a_route_joins_its_windows_in_every_scenario():
    """Limits by window: shares of the grip range that are too low, and whether the rest is in
    doubt, for every pattern of lights and scenario."""
    lit = np.array([[[0.2], [0.6]], [[0], [0]]])  # two patterns of lights, one scenario
    snow = np.array([[[0.1, 0.5]], [[0, 0]]])  # two scenarios of the snow
    route = rs._route([({}, dict(limits=dict.fromkeys(rs.KEYS, x))) for x in (lit, snow)])
    mean = pytest.approx((0.2 + 0.5 + 0.6 + 0.6) / 4)
    assert route["route"] == dict(rate=mean, minimum=mean, applicable=True)
    # Where friction data is missing, only what already exceeds a limit is known.
    doubt = np.array([[[0.95, 1.0]], [[1, 1]]])
    route = rs._route([({}, dict(limits=dict.fromkeys(rs.KEYS, doubt)))])
    assert route["route"]["rate"] == 1.0
    route = rs._route([({}, dict(limits=dict.fromkeys(rs.KEYS, doubt * [[[0.5]], [[1]]])))])
    assert route["route"] == dict(rate=None, minimum=0.4875, applicable=True)


def test_critical_kind_ignores_unknown_rates():
    assert rs._kind([0.0, float("nan"), 0.77, 0.794]) == "cornering"
    assert rs._kind([0.1, 0.0, 0.2, 0.6]) == "combined"
    assert rs._kind([0.5, float("nan"), float("nan"), 0.52]) == "traction"
