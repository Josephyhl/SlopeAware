"""Backend reliability regressions (Phase 11B): job retention, simulation workers, terrain."""

import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from slopeaware.api import app as api
from slopeaware.api import simulation as simulation_api
from slopeaware.api.config import Settings
from slopeaware.api.jobs import Job, JobStore
from slopeaware.api.simulation import KEEP_JOBS, MAX_ACTIVE, Busy, SimJob, SimulationStore
from slopeaware.experimental import route_simulation as rs
from slopeaware.maps.client import GeoServiceError
from slopeaware.pipeline import Context
from slopeaware.pipeline import segmented as sg
from tests.test_api import A, ApiClient, B, wait
from tests.test_model_integration import STRAIGHT
from tests.test_pipeline import NOW, FakeClient, dem  # noqa: F401

REQUEST = {"vehicles": [{"vehicle_type": "suv"}], "surface": {"mode": "manual"}}


# ------------------------------------------------------------- terrain failures


def _no_elevation(base):
    class NoElevation(base):
        def get_json(self, url, params=None, max_age_s=...):
            if "elevation.nationalmap.gov" in url:
                raise GeoServiceError("elevation.nationalmap.gov returned HTTP 504")
            return super().get_json(url, params, max_age_s)

    return NoElevation


def test_terrain_failure_on_a_short_route_is_reported_not_a_key_error(dem, tmp_path):  # noqa: F811
    client = _no_elevation(FakeClient)(dem)
    ctx = Context(client=client, dem_cache=tmp_path / "dem_cache", workers=1)
    out = sg.analyze_route(ctx, STRAIGHT["lat"], STRAIGHT["lon"], NOW, 600.0, now=NOW)
    assert out["terrain"] is None and "HTTP 504" in out["errors"]["terrain"]
    assert out["model_inputs"] == []


def test_terrain_failure_fails_the_job_with_the_provider_error(dem, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    settings = Settings(data_dir=tmp_path / "api", dem_cache=tmp_path / "dem", workers=1)
    with TestClient(api.create_app(settings, _no_elevation(ApiClient)(dem))) as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        job = c.post(
            "/api/analysis", json={"route_id": route["id"], "departure_utc": "2026-12-26T12:00Z"}
        ).json()
        status = wait(c, job["id"])
        assert status["status"] == "failed"
        assert "HTTP 504" in status["message"] and "KeyError" not in status["message"]


# ------------------------------------------------------------- analysis job retention


def _job(store, id, key, status, inputs=None):
    job = Job(id, {"route_id": "r"}, {"coordinates": []}, key)
    job.status, job.model_inputs, job.started_at = status, inputs, time.time()
    store.jobs[id], store.by_key[key] = job, id
    return job


def test_job_store_bounds_memory_and_model_inputs(tmp_path):
    settings = Settings(data_dir=tmp_path, keep_jobs=4, keep_inputs=1)
    store = JobStore(settings, client=None)
    try:
        _job(store, "running", "k-run", "running")
        _job(store, "old", "k-dup", "failed")
        for i in range(3):
            _job(store, f"done{i}", f"k{i}", "completed", inputs=[i])
        store.by_key["k-dup"] = "newer"  # a resubmitted job now owns this key
        _job(store, "newer", "k-dup", "queued")
        with store.lock:
            store._prune()
        assert set(store.jobs) == {"running", "done1", "done2", "newer"}  # unfinished stay
        assert store.by_key["k-dup"] == "newer"
        assert [store.jobs[i].model_inputs for i in ("done1", "done2")] == [None, [2]]
    finally:
        store.executor.shutdown()


def test_stored_results_are_pruned_by_count_and_age_and_stay_readable(tmp_path):
    folder = tmp_path / "analyses"
    folder.mkdir()
    now = time.time()
    for i, age_days in enumerate([0, 0.1, 0.2, 40]):
        path = folder / f"a{i}.json"
        path.write_text(json.dumps({"id": f"a{i}", "status": "completed"}))
        os.utime(path, (now - age_days * 86400,) * 2)
    settings = Settings(data_dir=tmp_path, keep_results=2, keep_results_days=30)
    store = JobStore(settings, client=None)
    try:
        assert sorted(p.name for p in folder.iterdir()) == ["a0.json", "a1.json"]
        assert store.get("a1")["status"] == "completed"  # not in memory, read from disk
    finally:
        store.executor.shutdown()


# ------------------------------------------------------------- simulation store


class Hold:
    """A runner that queues nothing, so jobs keep the status a test gives them."""

    def submit(self, *a, **k):
        pass

    def shutdown(self, **k):
        pass


def _sim(store, id, key, status):
    job = SimJob(id, "a", REQUEST, key)
    job.status = status
    store.jobs[id], store.by_key[key] = job, id
    return job


def test_simulation_eviction_keeps_unfinished_jobs_and_newer_keys():
    store = SimulationStore()
    store.runner = Hold()
    _sim(store, "running", "k-run", "running")  # the oldest job, still running
    _sim(store, "old", "k-dup", "failed")
    for i in range(KEEP_JOBS):
        _sim(store, f"done{i}", f"k{i}", "completed")
    _sim(store, "newer", "k-dup", "queued")  # resubmitted after "old" failed
    store.submit("a", [], 1000.0, [], REQUEST)
    assert "running" in store.jobs and "newer" in store.jobs and "old" not in store.jobs
    assert store.by_key["k-dup"] == "newer"
    assert len(store.jobs) == KEEP_JOBS


def test_simulation_store_refuses_work_beyond_the_queue_limit():
    store = SimulationStore()
    store.runner = Hold()
    for i in range(MAX_ACTIVE):
        _sim(store, f"q{i}", f"k{i}", "queued")
    with pytest.raises(Busy):
        store.submit("a", [], 1000.0, [], REQUEST)
    store.jobs["q0"].status = "completed"
    assert store.submit("a", [], 1000.0, [], REQUEST).status == "queued"


@pytest.fixture
def windows(monkeypatch):
    """Three fake windows; the summary only counts what was simulated."""
    items = [
        (dict(part=0, window=i, span=(i, i + 1), materials=["asphalt"], vehicle=0), f"payload-{i}")
        for i in range(3)
    ]
    monkeypatch.setattr(rs, "tasks", lambda parts, total, request, only=None: items)
    monkeypatch.setattr(rs, "combine", lambda done, request, total, basic: {"n": len(done)})


def test_cancelling_stops_a_running_job_between_windows(windows, monkeypatch):
    store, ran = SimulationStore(), []
    job = _sim(store, "s1", "k1", "queued")

    def cancelled(payload):
        ran.append(payload)
        assert job.status == "running" and store.cancel("s1")
        return {"n": 1}

    monkeypatch.setattr(simulation_api.rs, "run_safe", cancelled)
    store._run(job, [], 1000.0, [])
    assert job.status == "cancelled" and ran == ["payload-0"]


def test_a_timeout_stops_a_job_and_the_next_one_runs(windows, monkeypatch):
    def slow(payload):
        time.sleep(0.03)
        return {"n": 1, "rates": {"route": 0.5}}

    monkeypatch.setattr(simulation_api.rs, "run_safe", slow)
    store = SimulationStore(timeout_s=0.05)
    job = SimJob("s1", "a", REQUEST, "k1")
    store._run(job, [], 1000.0, [])
    assert job.status == "timeout"
    store.timeout_s = 10
    job = SimJob("s2", "a", REQUEST, "k2")
    store._run(job, [], 1000.0, [])
    assert job.status == "completed" and job.result == {"n": 3} and job.windows == 3
