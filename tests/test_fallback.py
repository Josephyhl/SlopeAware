"""Physics results for the whole route or where the frozen model has no estimate: apart from it,
conditional on a named material where the road's own is not known."""

import time

import numpy as np
import pytest

from slopeaware.experimental import fallback
from slopeaware.experimental import route_simulation as rs
from slopeaware.ml.frozen import ModelUnavailable
from slopeaware.pipeline import model, section_estimates
from tests.test_api import A, B, make, wait  # noqa: F401
from tests.test_assumptions import driveway, unpaved  # noqa: F401
from tests.test_model_integration import VEHICLE, needs_release, straight  # noqa: F401
from tests.test_pipeline import NOW, dem  # noqa: F401
from tests.test_route_coverage import assert_accounts_for_all
from tests.test_route_simulation_10c6e import part

SURFACE = {"mode": "reconstructed", "scenario": "none", "provider": "open_meteo",
           "density": "typical"}  # fmt: skip
UNPAVED = ["gravel", "dirt", "compacted", "fine_gravel"]


def request(**k):
    return {"vehicles": [VEHICLE], "surface": SURFACE, "scope": "without_estimate"} | k


class Simulate:
    """Runs windows in place and remembers which."""

    def __init__(self):
        self.ran = []

    def __call__(self, items):
        self.ran += [w for w, p in items if p is not None]
        return [(w, None if p is None else rs.run_safe(p)) for w, p in items]


@pytest.fixture
def no_model(monkeypatch):
    def missing(*a, **k):
        raise ModelUnavailable("Model release not found")

    monkeypatch.setattr(fallback, "estimate", missing)


def judged(values):
    """An estimate that gives one window after the other these values; None is out of its domain."""

    def estimate(parts, vehicles, provider, total, gaps=()):
        shown, _ = section_estimates.assessed(parts, total)
        wins = [w for ws in shown for w in ws]
        rows = [
            {"start_m": w.start_m, "end_m": w.end_m, "value": v, "reasons": [] if v else [0],
             "status": "limited" if v else "outside"}
            for w, v in zip(wins, values, strict=True)
        ]  # fmt: skip
        reason = {"status": "outside", "feature": "speed_kmh", "message": "Too fast"}
        scenario = {"scenario": "none", "window_values": rows, "reasons": [reason]}
        return {"results": [{"scenarios": [scenario]}]}

    return estimate


def test_only_stretches_without_an_estimate_are_simulated(straight, monkeypatch):  # noqa: F811
    parts, total = part(straight)
    n = len(straight["windows"])
    monkeypatch.setattr(fallback, "estimate", judged([None] + [0.2] * (n - 1)))
    simulate = Simulate()
    out = fallback.run(parts, total, [], request(), simulate)
    first = straight["windows"][0]
    assert {w["span"] for w in simulate.ran} == {(first.start_m, first.end_m)}
    assert_accounts_for_all(out["coverage"], total)
    classes = out["coverage"]["classes"]
    assert classes["physics"]["m"] == pytest.approx(first.end_m - first.start_m, abs=0.1)
    assert classes["limited"]["m"] == pytest.approx(total - first.end_m, abs=0.1)
    # The simulator's section still says why the model gave nothing, and has its own numbers.
    section = out["coverage"]["sections"][0]
    assert section["class"] == "physics" and section["reasons"] == ["Too fast."]
    [window] = out["results"][0]["windows"]
    assert 0 <= window["rate"] <= 1 and "value" not in window and out["conditional"] == []


def test_the_same_window_has_the_same_result_in_a_whole_simulation(straight, no_model):  # noqa: F811
    parts, total = part(straight)
    alone = fallback.run(parts, total, [], request(), Simulate())
    whole = fallback.run(parts, total, [], request(scope="route"), Simulate())
    for r in (*alone["results"], *whole["results"]):
        del r["compute_s"]
    assert alone["results"] == whole["results"]
    assert alone["coverage"]["sections"][0]["reasons"] == ["Model release not found."]
    assert alone["coverage"]["classes"] == whole["coverage"]["classes"]
    done = [w for w in whole["results"][0]["windows"] if w["status"] == "simulated"]
    classes = whole["coverage"]["classes"]
    assert classes["physics"]["m"] == pytest.approx(sum(w["end_m"] - w["start_m"] for w in done))


def test_the_whole_route_is_covered_by_the_simulators_own_windows(straight):  # noqa: F811
    """The model's windows are cut finer where its road alone would leave them out."""
    parts, total = part(straight)
    src = straight["source"]
    edges = [0.0, 160.0, *(w.end_m for w in straight["windows"])]
    finer = model.rebuilt(straight, model.windows_at(src, edges))
    out = fallback.run(
        [parts[0] | {"inputs": finer}], total, [], request(scope="route"), Simulate()
    )
    [result] = out["results"]
    assert out["coverage"]["classes"]["physics"]["share"] == pytest.approx(
        result["coverage"]["share"], abs=1e-3
    )
    assert result["coverage"]["share"] > 0


def test_the_whole_route_is_judged_without_the_model(unpaved, monkeypatch):  # noqa: F811
    monkeypatch.setattr(fallback, "estimate", None)  # is not asked
    total, parts = unpaved["sections"]["distance_m"], unpaved["model_inputs"]
    ice = {"mode": "manual", "condition": "ice"}
    asked = request(
        scope="route", surface=ice, vehicles=[VEHICLE, VEHICLE | {"tire_type": "winter"}]
    )
    out = fallback.run(parts, total, [], asked, Simulate())
    assert len(out["results"]) == 2
    assert_accounts_for_all(out["coverage"], total)
    assert not any(s["reasons"] for s in out["coverage"]["sections"])
    scenarios = [s for c in out["conditional"] for s in c["scenarios"]]
    assert scenarios and all(s["model"] is None and s["physics"] for s in scenarios)
    assert out["coverage"]["classes"]["conditional"]["m"] > 0


def test_missing_friction_data_hides_only_its_own_stretch(straight, no_model):  # noqa: F811
    parts, total = part(straight)
    rows = straight["source"]["rows"]
    known = [r for r in rows if r["material"] != "unknown"]
    simulate = Simulate()
    out = fallback.run(parts, total, [], request(), simulate)
    done = [w for w in out["results"][0]["windows"] if w["status"] == "simulated"]
    covered = sum(w["end_m"] - w["start_m"] for w in done)
    assert covered == pytest.approx(sum(r["end_m"] - r["start_m"] for r in known), abs=10)
    blocked = [w for w in out["results"][0]["windows"] if w["reason"] == "unresolved"]
    assert blocked and all(w["text"] == "No source names the road material" for w in blocked)
    assert not set(out["coverage"]["classes"]) - set(section_estimates.CLASSES)


def test_pieces_hold_one_kind_of_road_and_tile_the_window():
    d = np.arange(0.0, 1001.0, 5.0)
    kinds = [(0.0, 401.0, "asphalt"), (401.0, 402.0, "unknown"), (402.0, 700.0, "concrete"),
             (700.0, 1000.0, "gravel")]  # fmt: skip
    rows = [{"start_m": a, "end_m": b, "material": m, "surface_type": m} for a, b, m in kinds]
    points = type("P", (), {"distance_m": d})
    unit_at = np.where(d < 850, 0, 1)
    src = {"points": points, "rows": rows, "controls": [], "unit_at": unit_at}
    got = [(w.start_m, w.end_m, w.rows[0]["material"]) for w in rs.pieces(src, 0.0, 1000.0)]
    assert got == [(0.0, 700.0, "asphalt"), (700.0, 850.0, "gravel"), (850.0, 1000.0, "gravel")]


def test_materials_are_compared_on_the_same_road(unpaved, no_model):  # noqa: F811
    total = unpaved["sections"]["distance_m"]
    parts = unpaved["model_inputs"]
    out = fallback.run(parts, total, [], request(), Simulate())
    stretches = section_estimates.unspecified(parts)
    covered = sum(c["end_m"] - c["start_m"] for c in out["conditional"])
    assert covered == pytest.approx(sum(s["end_m"] - s["start_m"] for s in stretches), abs=10)
    for c in out["conditional"]:
        assert c["status"] == "confirmed"
        assert [s["material"] for s in c["scenarios"]] == UNPAVED
        for s in c["scenarios"]:
            assert (s["physics"]["start_m"], s["physics"]["end_m"]) == (
                pytest.approx(c["start_m"], abs=0.1), pytest.approx(c["end_m"], abs=0.1),
            )  # fmt: skip
        rates = {s["material"]: s["physics"]["rate"] for s in c["scenarios"]}
        assert rates["gravel"] != rates["dirt"]
        assert set(c) == {"start_m", "end_m", "status", "scenarios"}  # no combined value
    assert out["coverage"]["classes"]["conditional"]["m"] == pytest.approx(covered, abs=0.1)
    assert out["coverage"]["classes"]["physics"]["m"] == 0
    assert all(r["material"] == "unknown" for p in parts for w in p["inputs"]["windows"]
               for r in w.rows if r["surface_type"] == "unpaved")  # fmt: skip


def test_a_driveway_without_a_surface_may_also_be_paved(driveway):  # noqa: F811
    total, parts = driveway["sections"]["distance_m"], driveway["model_inputs"]
    out = fallback.run(parts, total, [], request(scope="route"), Simulate())
    assert out["conditional"] and out["coverage"]["classes"]["physics"]["m"] == 0
    for c in out["conditional"]:
        assert c["status"] == "unknown"
        assert [s["material"] for s in c["scenarios"]] == [*UNPAVED, "asphalt"]
        assert all(s["physics"]["rate"] is not None for s in c["scenarios"])
    [stretch] = section_estimates.unspecified(parts)
    assert stretch["status"] == "unknown"


def test_a_settled_window_is_not_judged_again_by_material(unpaved, no_model, monkeypatch):  # noqa: F811
    total, parts = unpaved["sections"]["distance_m"], unpaved["model_inputs"]
    gravel = [{"start_m": 0, "end_m": total, "material": "gravel"}]
    assumed, _ = section_estimates.assume(parts, gravel)
    known = rs.simulated(assumed, total, request(), Simulate())
    monkeypatch.setattr(rs, "simulated", lambda *a: known)
    out = fallback.run(parts, total, [], request(), Simulate())
    assert_accounts_for_all(out["coverage"], total)
    assert out["conditional"] == [] and out["coverage"]["classes"]["physics"]["share"] == 1


@needs_release
def test_model_and_simulator_results_stay_apart(unpaved):  # noqa: F811
    total = unpaved["sections"]["distance_m"]
    out = fallback.run(unpaved["model_inputs"], total, [], request(), Simulate())
    # The first stretch has ice near freezing, where the model has no value.
    by = {s["material"]: s for s in out["conditional"][-1]["scenarios"]}
    for material in ("gravel", "dirt"):
        s = by[material]
        assert s["model"]["status"] == "limited" and 0 <= s["model"]["value"] <= 1
        assert "Assumed material or maintenance" in [r["cause"] for r in s["model"]["reasons"]]
        assert s["physics"]["rate"] is not None
    assert by["compacted"]["model"]["value"] is None  # never mapped to a trained material
    assert by["compacted"]["physics"]["rate"] is not None


def test_the_endpoint_simulates_what_has_no_estimate(make, monkeypatch, no_model):  # noqa: F811
    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    v = {"vehicleType": "suv", "drivetrain": "awd", "tireType": "winter", "tractionDevice": "none",
         "speedKmh": 30}  # fmt: skip
    body = {"vehicles": [v], "surface": {"mode": "reconstructed"}}
    with make() as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        start = {"route_id": route["id"], "departure_utc": "2026-12-26T12:00:00Z"}
        job = c.post("/api/analysis", json=start).json()
        assert wait(c, job["id"])["status"] == "completed"
        url = f"/api/analysis/{job['id']}/simulate"

        def finished(extra):
            sid = c.post(url, json=body | extra).json()["id"]
            end = time.monotonic() + 120
            while (s := c.get(f"/api/simulation/{sid}").json())["status"] != "completed":
                assert s["status"] in ("queued", "running") and time.monotonic() < end, s
                time.sleep(0.05)
            return s

        s = finished({"scope": "without_estimate"})
        assert s["result"]["scope"] == "without_estimate"
        assert_accounts_for_all(s["result"]["coverage"], s["result"]["distance_m"])
        manual = {"mode": "manual", "condition": "ice"}
        for bad in ({"vehicles": [v, v]}, {"surface": manual}):
            r = c.post(url, json=body | bad | {"scope": "without_estimate"})
            assert r.status_code == 422
