"""Backend reliability regressions (Phase 11B): job retention, simulation workers, terrain."""

import json
import os
import threading
import time
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool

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

REQUEST = {"vehicles": [{"vehicle_type": "suv"}], "surface": {"mode": "manual"}, "trials": 500}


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
    store = SimulationStore(workers=1)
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
    store = SimulationStore(workers=1)
    store.runner = Hold()
    for i in range(MAX_ACTIVE):
        _sim(store, f"q{i}", f"k{i}", "queued")
    with pytest.raises(Busy):
        store.submit("a", [], 1000.0, [], REQUEST)
    store.jobs["q0"].status = "completed"
    assert store.submit("a", [], 1000.0, [], REQUEST).status == "queued"


class FakeProcess:
    terminated = False

    def terminate(self):
        self.terminated = True


class FakePool:
    """Futures that succeed, fail as after a worker crash, or never finish."""

    def __init__(self, mode):
        self.mode, self.futures, self.closed = mode, [], False
        self._processes = {1: FakeProcess()}

    def submit(self, fn, payload):
        f = Future()
        if self.mode == "ok":
            f.set_result({"n": 1, "quality": "eligible"})
        elif self.mode == "crash":
            f.set_exception(BrokenProcessPool("a child process terminated abruptly"))
        self.futures.append(f)
        return f

    def shutdown(self, wait=True, cancel_futures=False):
        self.closed = True


@pytest.fixture
def windows(monkeypatch):
    """Three fake windows; the summary only counts what was simulated."""
    items = [
        (dict(part=0, window=i, span=(i, i + 1), materials=["asphalt"], vehicle=0), f"payload-{i}")
        for i in range(3)
    ]
    monkeypatch.setattr(rs, "tasks", lambda parts, total, request, only=None: items)
    monkeypatch.setattr(rs, "combine", lambda done, request, total, basic: {"n": len(done)})


def _store(workers, pools, **k):
    store = SimulationStore(workers=workers, **k)
    store._new_pool = lambda: pools.pop(0)
    return store


def test_a_worker_crash_fails_one_job_and_the_next_gets_a_new_pool(windows):
    crashed, healthy = FakePool("crash"), FakePool("ok")
    store = _store(2, [crashed, healthy])
    first = SimJob("s1", "a", REQUEST, "k1")
    store._run(first, [], 1000.0, [])
    assert first.status == "failed" and "worker stopped unexpectedly" in first.message
    assert crashed.closed and store.pool is None
    second = SimJob("s2", "a", REQUEST | {"trials": 2000}, "k2")
    store._run(second, [], 1000.0, [])
    assert second.status == "completed" and second.result == {"n": 3}
    assert store.pool is healthy


def test_a_timeout_stops_running_windows(windows):
    stuck = FakePool("hang")
    store = _store(2, [stuck], timeout_s=0.05)
    job = SimJob("s1", "a", REQUEST, "k1")
    store._run(job, [], 1000.0, [])
    assert job.status == "timeout"
    assert stuck.closed and stuck._processes[1].terminated and store.pool is None


def test_cancelling_a_running_job_cancels_its_waiting_windows(windows):
    slow = FakePool("hang")
    store = _store(2, [slow])
    job = _sim(store, "s1", "k1", "queued")
    worker = threading.Thread(target=store._run, args=(job, [], 1000.0, []), daemon=True)
    worker.start()
    try:
        end = time.monotonic() + 10
        while job.status != "running" or not slow.futures:
            assert time.monotonic() < end, "the job never started its windows"
            time.sleep(0.01)
        assert store.cancel("s1")
        worker.join(5)
    finally:
        job.cancel.set()
    assert job.status == "cancelled" and all(f.cancelled() for f in slow.futures)
    assert store.pool is slow  # nothing was stuck, so the pool is kept


def test_in_process_runs_time_out_between_windows(windows, monkeypatch):
    def slow(payload):
        time.sleep(0.03)
        return {"n": 1}

    monkeypatch.setattr(simulation_api.rs, "run_safe", slow)
    store = SimulationStore(workers=1, timeout_s=0.05)
    job = SimJob("s1", "a", REQUEST, "k1")
    store._run(job, [], 1000.0, [])
    assert job.status == "timeout"
