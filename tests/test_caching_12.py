"""Cache correctness (Phase 12B): keys, expiry, damaged entries, shared requests and limits."""

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from slopeaware.api.config import Settings
from slopeaware.api.jobs import Job, JobStore
from slopeaware.elevation import dem as dem_module
from slopeaware.elevation.dem import DemSource, DemUnavailableError, sample_corridor
from slopeaware.files import prune, replacing, write_atomic
from slopeaware.maps import GeoServiceError
from slopeaware.memo import Memo
from tests.test_real_route import FakeResponse, client
from tests.test_real_terrain import dem_tile, to_lonlat  # noqa: F401

URL = "https://example.org/a"


# ------------------------------------------------------------- service responses


def test_every_parameter_is_part_of_the_key(tmp_path):
    api, _ = client(
        *(FakeResponse({"n": n}) for n in range(4)), cache_dir=tmp_path, min_interval_s=1.0
    )
    asked = [{}, {"lat": 44.1}, {"lat": 44.2}, {"lat": 44.1, "hours": 2}]
    assert [api.get_json(URL, p)["n"] for p in asked] == [0, 1, 2, 3]
    assert [api.get_json(URL, p)["n"] for p in reversed(asked)] == [3, 2, 1, 0]
    assert len(api.session.calls) == 4


def test_weather_expires_at_its_own_age(tmp_path):
    api, _ = client(
        FakeResponse({"n": 1}), FakeResponse({"n": 2}), cache_dir=tmp_path, min_interval_s=1.0
    )
    api.get_json(URL, max_age_s=3600)
    (entry,) = tmp_path.glob("*.json")
    os.utime(entry, (time.time() - 3599,) * 2)
    assert api.get_json(URL, max_age_s=3600)["n"] == 1
    os.utime(entry, (time.time() - 3601,) * 2)
    assert api.get_json(URL, max_age_s=3600)["n"] == 2
    assert len(api.session.calls) == 2


@pytest.mark.parametrize("damage", ["", '{"url": "x", "bo', "[]", '{"url": "x"}', "\x00\x00"])
def test_a_damaged_entry_is_requested_again_and_repaired(tmp_path, damage):
    api, _ = client(
        FakeResponse({"n": 1}), FakeResponse({"n": 1}), cache_dir=tmp_path, min_interval_s=1.0
    )
    api.get_json(URL)
    (entry,) = tmp_path.glob("*.json")
    good = entry.read_text()
    entry.write_text(damage)
    assert api.get_json(URL) == {"n": 1} and api.stats["cache_corrupt"] == 1
    assert entry.read_text() == good
    assert api.get_json(URL) == {"n": 1} and len(api.session.calls) == 2


def test_equal_requests_at_the_same_time_share_one(tmp_path):
    api, _ = client(FakeResponse({"n": 1}), cache_dir=tmp_path, min_interval_s=1.0)
    entered, release, get = threading.Event(), threading.Event(), api.session.get

    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return get(*args, **kwargs)

    api.session.get = slow
    with ThreadPoolExecutor(6) as pool:
        first = pool.submit(api.get_json, URL)
        assert entered.wait(5)
        others = [pool.submit(api.get_json, URL) for _ in range(5)]
        while api.stats["deduplicated"] < 5:
            time.sleep(0.005)
        release.set()
        assert [f.result() for f in (first, *others)] == [{"n": 1}] * 6
    assert len(api.session.calls) == 1


def test_a_failure_is_not_kept(tmp_path):
    api, _ = client(
        FakeResponse({}, status=404), FakeResponse({"n": 1}), cache_dir=tmp_path, min_interval_s=1.0
    )
    with pytest.raises(GeoServiceError):
        api.get_json(URL)
    assert not list(tmp_path.iterdir()) and api.get_json(URL) == {"n": 1}


# ------------------------------------------------------------- files


def test_readers_never_see_a_partly_written_file(tmp_path):
    path = tmp_path / "entry.json"
    texts = [json.dumps({"n": n, "pad": "x" * 200_000}) for n in range(4)]
    write_atomic(path, texts[0])
    stop = threading.Event()

    def write(text):
        while not stop.is_set():
            write_atomic(path, text)

    with ThreadPoolExecutor(4) as pool:
        writers = [pool.submit(write, t) for t in texts]
        try:
            for _ in range(200):
                assert path.read_text() in texts
        finally:
            stop.set()
        for w in writers:
            w.result()
    assert [p.name for p in tmp_path.iterdir()] == ["entry.json"]


def test_an_interrupted_write_leaves_the_old_file(tmp_path):
    path = tmp_path / "entry.json"
    write_atomic(path, "old")
    with pytest.raises(KeyboardInterrupt):
        with replacing(path) as partial:
            partial.write_text("ne")
            raise KeyboardInterrupt
    assert path.read_text() == "old" and len(list(tmp_path.iterdir())) == 1


def _entry(folder, name, age_s, *suffixes):
    for suffix in suffixes:
        path = folder / f"{name}{suffix}"
        path.write_bytes(b"x" * 1000)
        os.utime(path, (time.time() - age_s,) * 2)


def test_prune_drops_the_oldest_entries_with_all_their_files(tmp_path):
    for name, age in (("old", 300), ("mid", 200), ("new", 100)):
        _entry(tmp_path, name, age, ".tif", ".json")
    _entry(tmp_path, "notes", 900, ".md")
    assert prune(tmp_path, 6000, (".tif", ".json")) == 0
    assert prune(tmp_path, 4500, (".tif", ".json")) == 2
    assert {p.stem for p in tmp_path.iterdir()} == {"mid", "new", "notes"}


@pytest.mark.parametrize("limit_mb, kept", [(0, 3), (0.0015, 1)])
def test_download_caches_are_only_limited_on_request(tmp_path, limit_mb, kept):
    http = tmp_path / "http"
    http.mkdir()
    for n in range(3):
        _entry(http, f"e{n}", 100 * n, ".json")
    store = JobStore(
        Settings(data_dir=tmp_path / "api", cache_dir=http, dem_cache=tmp_path / "dem",
                 cache_max_mb=limit_mb), client=None,
    )  # fmt: skip
    try:
        job, other = (Job(i, {}, {"coordinates": []}, i) for i in ("a", "b"))
        job.status, other.status = "completed", "running"
        store.jobs = {"a": job, "b": other}
        store._save(job)
        assert len(list(http.iterdir())) == 3  # another analysis may be reading them
        other.status = "completed"
        store._save(job)
        assert len(list(http.iterdir())) == kept
    finally:
        store.executor.shutdown()


# ------------------------------------------------------------- elevation windows


@pytest.fixture
def corridor(dem_tile, tmp_path):  # noqa: F811
    path, west, north = dem_tile
    lon, lat = to_lonlat(west + np.linspace(50, 250, 30), north - np.linspace(50, 150, 30))
    source = DemSource("tile", "1m", str(path))
    cache = tmp_path / "cache"

    def sample(**k):
        return sample_corridor(lon, lat, [source], cache, chunk_points=10, **k)

    return sample, cache


@pytest.mark.parametrize("suffix", [".tif", ".json"])
def test_a_damaged_window_is_read_again(corridor, suffix):
    sample, cache = corridor
    good = sample()
    damaged = sorted(cache.glob(f"*{suffix}"))[0]
    damaged.write_bytes(damaged.read_bytes()[:40])
    with pytest.raises(DemUnavailableError):
        sample(offline=True)
    again = sample()
    assert np.array_equal(again.elevation_m, good.elevation_m)
    assert sum(w["downloaded"] for w in again.windows) == 1
    assert not any("error" in w for w in again.windows)
    assert not any(w["downloaded"] for w in sample(offline=True).windows)


def test_analyses_of_one_road_download_each_window_once(corridor, monkeypatch):
    sample, _ = corridor
    downloads, real = [], dem_module._download_window

    def slow(source, lon, lat, buffer_m, path, meta):
        downloads.append(path.name)
        time.sleep(0.05)
        real(source, lon, lat, buffer_m, path, meta)

    monkeypatch.setattr(dem_module, "_download_window", slow)
    with ThreadPoolExecutor(4) as pool:
        results = [f.result() for f in [pool.submit(sample) for _ in range(4)]]
    assert len(downloads) == len(set(downloads)) == 3
    assert all(np.array_equal(r.elevation_m, results[0].elevation_m) for r in results)


# ------------------------------------------------------------- results within one analysis


def test_memo_compares_objects_not_values():
    calls = []

    def double(x):
        calls.append(x)
        return [2 * x[0]]

    memo, a, b = Memo(), [1], [1]
    assert memo(double, a) is memo(double, a) and len(calls) == 1
    assert memo(double, b) == [2] and len(calls) == 2
    for n in range(200):  # an argument that nobody else holds must not lend its identity on
        assert memo(double, [n]) == [2 * n]


def test_older_results_leave_memory_and_are_read_from_disk(tmp_path):
    store = JobStore(Settings(data_dir=tmp_path, keep_inputs=2), client=None)
    try:
        jobs = [Job(f"j{i}", {"route_id": "r"}, {"coordinates": []}, f"k{i}") for i in range(4)]
        before = {}
        for job in jobs:
            store.jobs[job.id] = job
            job.status, job.result, job.model_inputs = "completed", {"value": job.id}, ["x"]
            before[job.id] = job.full()
            store._save(job)
        assert [j.result is None for j in jobs] == [True, True, False, False]
        assert [j.model_inputs is None for j in jobs] == [True, True, False, False]
        assert {i: store.get(i) for i in before} == before
        jobs[3].status, jobs[3].result = "failed", None
        assert store.get("j3")["result"] is None  # nothing to read back for a failed analysis
    finally:
        store.executor.shutdown()
