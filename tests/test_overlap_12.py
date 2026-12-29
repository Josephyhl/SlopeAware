"""Services asked at the same time (Phase 12C) and worker processes (12E)."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio

import slopeaware
from slopeaware.api.config import Settings
from slopeaware.api.providers import make_client
from slopeaware.api.workers import Workers
from slopeaware.elevation import dem as dem_module
from slopeaware.elevation.dem import DemSource, sample_corridor
from slopeaware.maps import GeoClient, GeoServiceError
from slopeaware.pipeline import Cancelled, Context, analyze, run
from slopeaware.pipeline import segmented as sg
from slopeaware.pipeline.overlap import Tasks, overlapping, requests
from slopeaware.pipeline.run import STAGES
from tests.test_pipeline import NOW, ROUTE_LAT, ROUTE_LON, FakeClient, dem  # noqa: F401
from tests.test_real_route import FakeResponse
from tests.test_real_terrain import dem_tile, to_lonlat  # noqa: F401
from tests.test_real_weather import grid_body

DEPARTURE = NOW + pd.Timedelta(hours=12)


# ------------------------------------------------------------- limits of the services


class Slow:
    """A service that takes `seconds` per request and records how many were open at once."""

    def __init__(self, seconds=0.05, fail=()):
        self.seconds, self.fail = seconds, list(fail)
        self.lock, self.open, self.most, self.starts = threading.Lock(), Counter(), Counter(), []

    def get(self, url, params=None, **_):
        host = url.split("/")[2]
        with self.lock:
            self.starts.append((host, time.monotonic()))
            self.open[host] += 1
            self.most[host] = max(self.most[host], self.open[host])
            status = self.fail.pop(0) if self.fail else 200
        time.sleep(self.seconds)
        with self.lock:
            self.open[host] -= 1
        return FakeResponse({"n": 1}, status)


def _ask(client, host, count, threads=8):
    with ThreadPoolExecutor(threads) as pool:
        jobs = [pool.submit(client.get_json, f"https://{host}/{n}") for n in range(count)]
        return [j.result() for j in jobs]


def test_a_listed_host_overlaps_up_to_its_limit_and_keeps_the_spacing():
    # With the clock stopped, each request waits for exactly its own turn.
    slow, waits = Slow(0.1), []
    client = GeoClient(session=slow, host_min_interval_s={"a": 0.02}, host_overlap={"a": 3},
                       clock=lambda: 0.0, sleep=waits.append)  # fmt: skip
    _ask(client, "a", 9)
    assert slow.most["a"] == 3
    assert sorted(waits) == pytest.approx([0.02 * n for n in range(1, 9)])


def test_other_hosts_stay_at_one_request_with_a_pause_after_each():
    slow = Slow(0.03)
    client = GeoClient(session=slow, host_min_interval_s={"b": 0.02}, host_overlap={"a": 3})
    _ask(client, "b", 5)
    starts = [t for _, t in slow.starts]
    assert slow.most["b"] == 1
    assert np.diff(starts).min() > 0.045


def test_a_retry_waits_and_counts_as_before():
    slow = Slow(0.0, fail=[503, 503])
    waits = []
    client = GeoClient(session=slow, retries=2, retry_backoff_s=2.0, host_overlap={"a": 3},
                       host_min_interval_s={"a": 0.0}, sleep=waits.append)  # fmt: skip
    assert client.get_json("https://a/x") == {"n": 1}
    assert waits == [2.0, 4.0] and client.stats["retries"] == 2


@pytest.mark.parametrize("host", ["api.weather.gov", "maps.vtrans.vermont.gov"])
def test_the_application_asks_every_service_for_one_thing_at_a_time(tmp_path, host):
    client = make_client(Settings(cache_dir=tmp_path))
    assert set(client.host_overlap.values()) == {1} and client.min_interval_s >= 1
    pause, latency = client.host_min_interval_s[host], 0.05
    client.session = slow = Slow(latency)
    _ask(client, host, 4)
    assert slow.most[host] == 1
    # The pause begins with the answer, not with the request.
    assert np.diff([t for _, t in slow.starts]).min() > pause + latency - 0.01


# ------------------------------------------------------------- waiting and cancelling


def test_waiting_ends_as_soon_as_the_analysis_is_cancelled():
    cancelled, release = threading.Event(), threading.Event()
    ctx = Context(client=None, dem_cache=None, cancelled=cancelled.is_set)
    threading.Timer(0.1, cancelled.set).start()
    start = time.monotonic()
    try:
        with pytest.raises(Cancelled), Tasks(ctx) as tasks:
            tasks.result(tasks.start(release.wait, 10))
        assert time.monotonic() - start < 1
    finally:
        release.set()


def test_overlapping_keeps_order_and_stops_after_a_failure():
    assert overlapping(lambda n: n * n, range(20)) == [n * n for n in range(20)]
    seen = []

    def work(n):
        seen.append(n)
        time.sleep(0.02)
        if n == 1:
            raise ValueError("one")
        return n

    with pytest.raises(ValueError, match="one"):
        overlapping(work, range(200))
    time.sleep(0.1)
    assert len(seen) < 20


def test_a_service_that_is_down_is_asked_once():
    assert requests(lambda n: n * n, range(20)) == [n * n for n in range(20)]
    assert requests(abs, []) == []
    seen = []

    def down(n):
        seen.append(n)
        raise ValueError("down")

    with pytest.raises(ValueError, match="down"):
        requests(down, range(200))
    assert seen == [0]


def _analysis(client, tmp_path, **k):
    ctx = Context(client=client, dem_cache=tmp_path / "dem_cache", workers=2, **k)
    return analyze(ctx, ROUTE_LAT, ROUTE_LON, DEPARTURE, now=NOW), ctx


def test_progress_only_moves_forward_and_names_known_stages(dem, tmp_path):  # noqa: F811
    seen = []
    _analysis(FakeClient(dem), tmp_path, on_progress=lambda stage, f: seen.append((stage, f)))
    shares = [f for _, f in seen]
    assert shares == sorted(shares) and shares[-1] == 1.0
    assert {s for s, _ in seen} <= {*STAGES, "done"}


def test_each_service_failure_is_reported_once_and_the_rest_continues(dem, tmp_path):  # noqa: F811
    client = FakeClient(dem)
    asked = Counter()
    real = client.get_json

    def get_json(url, params=None, max_age_s=...):
        host = url.split("/")[2]
        asked[url] += 1
        if host == "api.open-meteo.com":
            raise GeoServiceError("open-meteo is down")
        return real(url, params, max_age_s)

    client.get_json = get_json
    out, _ = _analysis(client, tmp_path)
    assert "open-meteo is down" in out["errors"]["weather"]
    assert out["terrain"] and out["road"] and out["weather"] is None and out["surface"] is None
    assert max(asked.values()) == 1


@pytest.mark.parametrize("down", [None, "/points/", "/gridpoints/"])
def test_forecasts_requested_early_change_nothing(dem, tmp_path, monkeypatch, down):  # noqa: F811
    outputs = []
    for early in (True, False):
        client, asked = FakeClient(dem), Counter()
        real = client.get_json

        def get_json(url, params=None, max_age_s=..., real=real, asked=asked):
            asked[url] += 1
            if down and down in url:
                raise GeoServiceError("the forecast is down")
            if "/points/" in url:
                cell = int(float(url.split(",")[1]) * -100)
                return {"properties": {"gridId": "BOU", "gridX": cell, "gridY": 1,
                                       "timeZone": "America/Denver"}}  # fmt: skip
            if "/gridpoints/" in url:
                return grid_body()
            return real(url, params, max_age_s)

        client.get_json = get_json
        if not early:
            monkeypatch.setattr(run, "early_nws", lambda ctx, points: (None, None))
        out, _ = _analysis(client, tmp_path / str(early))
        parts = ("errors", "availability", "weather", "surface")
        outputs.append(json.dumps([out[k] for k in parts], default=str))
        if down:
            assert max(n for url, n in asked.items() if down in url) == 1
        else:
            assert sum("/gridpoints/" in url for url in asked) > 1
    assert outputs[0] == outputs[1]
    assert ("the forecast is down" in outputs[0]) == bool(down)


def test_cancelling_during_the_first_requests_raises(dem, tmp_path):  # noqa: F811
    cancelled = threading.Event()
    client = FakeClient(dem)
    real = client.get_json

    def get_json(url, params=None, max_age_s=...):
        cancelled.set()
        return real(url, params, max_age_s)

    client.get_json = get_json
    with pytest.raises(Cancelled):
        _analysis(client, tmp_path, cancelled=cancelled.is_set)


def test_a_failing_section_stops_the_others(dem, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sg, "SINGLE_M", 1000.0)
    monkeypatch.setattr(sg.sections, "SECTION_M", 1000.0)
    monkeypatch.setattr(sg, "PAD_M", 200.0)
    started, running, stopped = [], threading.Event(), threading.Event()

    def broken(ctx, lat, lon, departure, *a, eta, **k):
        started.append(eta)
        if eta == departure:
            assert running.wait(5)
            raise TypeError("a mistake in the first section")
        running.set()
        while not ctx.cancelled():
            time.sleep(0.01)
        stopped.set()
        raise Cancelled()

    monkeypatch.setattr(sg, "analyze", broken)
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "dem_cache")
    with pytest.raises(TypeError):
        sg.analyze_route(ctx, ROUTE_LAT, ROUTE_LON, DEPARTURE, 600.0, now=NOW)
    assert stopped.wait(2) and len(started) <= 3


# ------------------------------------------------------------- elevation reads


def test_reading_threads_use_the_gdal_settings_and_open_a_tile_once(
    dem_tile, tmp_path, monkeypatch  # noqa: F811
):  # fmt: skip
    path, west, north = dem_tile
    lon, lat = to_lonlat(west + np.linspace(50, 250, 60), north - np.linspace(50, 150, 60))
    opened, real = [], dem_module._open

    def spy(url):
        opened.append(rasterio.env.getenv())
        return real(url)

    monkeypatch.setattr(dem_module, "_open", spy)

    def sample():
        source = DemSource("tile", "1m", str(path))
        return sample_corridor(lon, lat, [source], tmp_path / "c", chunk_points=10, workers=1)

    # The API runs analyses in threads, where settings made in the main thread do not apply.
    with ThreadPoolExecutor(1) as pool:
        out = pool.submit(sample).result()
    assert len(out.windows) == 6 and len(opened) == 1
    assert opened[0]["GDAL_HTTP_TIMEOUT"] in ("60", 60)
    assert opened[0]["GDAL_DISABLE_READDIR_ON_OPEN"] == "EMPTY_DIR"


def test_a_source_without_values_falls_back_in_order(dem_tile, tmp_path):  # noqa: F811
    path, west, north = dem_tile
    lower = tmp_path / "lower.tif"
    with rasterio.open(path) as src:
        profile, values = src.profile, src.read(1)
        values[values > 0] -= 100
        values[values < 0] = 50.0
    with rasterio.open(lower, "w", **profile) as dst:
        dst.write(values, 1)
    # The line crosses the hole in the first tile; "gone" is listed but cannot be opened.
    lon, lat = to_lonlat(west + np.linspace(200, 380, 91), north - np.full(91, 305.0))
    gone, first, second = (
        DemSource(name, "1m", str(p))
        for name, p in (("gone", tmp_path / "gone.tif"), ("tile", path), ("lower", lower))
    )
    out = sample_corridor(lon, lat, [gone, first, second], tmp_path / "c", chunk_points=20)
    assert np.isfinite(out.elevation_m).all() and set(out.source_index) == {1, 2}
    hole = out.source_index == 2
    assert 4 <= hole.sum() <= 8 and np.ptp(np.flatnonzero(hole)) == hole.sum() - 1
    alone = sample_corridor(lon[~hole], lat[~hole], [first], tmp_path / "d", chunk_points=20)
    assert np.array_equal(out.elevation_m[~hole], alone.elevation_m)
    assert [w["source"] for w in out.windows if "error" in w] == ["gone"] * 5


def test_a_window_planned_twice_still_counts_as_downloaded(dem_tile, tmp_path):  # noqa: F811
    path, west, north = dem_tile
    lon, lat = to_lonlat(west + np.linspace(50, 100, 10), np.full(10, north - 50.0))
    tile = DemSource("tile", "1m", str(path))

    def downloaded(fetched):
        return dem_module._read_window(tile, lon, lat, tmp_path, 30.0, False, fetched)[0][
            "downloaded"
        ]

    this_analysis = set()
    assert [downloaded(this_analysis), downloaded(this_analysis)] == [True, True]
    assert downloaded(set()) is False  # a later analysis finds it in the cache


# ------------------------------------------------------------- worker processes


def _crash():
    os._exit(3)


def _exists(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _left(pids, seconds=20):
    """The processes that still run after a while. A pool's own thread collects its workers, so
    this asks the system and not the process objects."""
    end = time.monotonic() + seconds
    while any(map(_exists, pids)) and time.monotonic() < end:
        time.sleep(0.05)
    return [pid for pid in pids if _exists(pid)]


def test_workers_are_replaced_after_a_crash_and_end_with_the_server():
    workers = Workers(2)
    try:
        workers.warm()
        assert workers.submit(abs, -2).result(60) == 2
        pids = list(workers.pool._processes)
        assert len(pids) == 2
        with pytest.raises(BrokenProcessPool):
            workers.submit(_crash).result(60)
        assert workers.submit(abs, -3).result(60) == 3
        pids += workers.pool._processes
    finally:
        workers.shutdown()
    assert _left(pids) == []


# The real application, which names its workers once both pools run (and are busy, if asked).
SERVER = """
import os
import time
from contextlib import asynccontextmanager

from slopeaware.api.app import create_app


def create():
    app = create_app()
    lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def started(app):
        async with lifespan(app):
            pools = app.state.runtime["pool"].pool, app.state.runtime["sims"]._executor()
            for pool in pools:
                assert [f.result() for f in [pool.submit(abs, -1) for _ in range(2)]] == [1, 1]
                if os.environ["BUSY"] == "1":
                    for _ in range(2):
                        pool.submit(time.sleep, 120)
            print("workers", *(pid for pool in pools for pid in pool._processes), flush=True)
            yield

    app.router.lifespan_context = started
    return app
"""


@pytest.mark.parametrize(("name", "busy"), [("SIGTERM", 1), ("SIGKILL", 1), ("SIGINT", 0)])
def test_no_worker_outlives_the_server(tmp_path, name, busy):
    (tmp_path / "server.py").write_text(SERVER)
    env = os.environ | {
        "PYTHONPATH": str(Path(slopeaware.__file__).parents[1]),
        "SLOPEAWARE_DATA_DIR": str(tmp_path / "api"),
        "SLOPEAWARE_CACHE_DIR": str(tmp_path / "http"),
        "SLOPEAWARE_DEM_CACHE": str(tmp_path / "dem"),
        "SLOPEAWARE_WORKERS": "2",
        "SLOPEAWARE_SIM_WORKERS": "2",
        "SLOPEAWARE_WARM_START": "0",
        "SLOPEAWARE_OFFLINE": "1",
        "BUSY": str(busy),
    }
    command = [sys.executable, "-m", "uvicorn", "--app-dir", str(tmp_path), "server:create"]
    log = tmp_path / "log"
    pids = []
    with log.open("w") as out:
        server = subprocess.Popen(
            [*command, "--factory", "--port", "0"], env=env, stdout=out, stderr=out
        )
    try:
        end = time.monotonic() + 90
        while "Uvicorn running" not in log.read_text():
            assert server.poll() is None and time.monotonic() < end, log.read_text()
            time.sleep(0.05)
        line = next(x for x in log.read_text().splitlines() if x.startswith("workers"))
        pids = [int(pid) for pid in line.split()[1:]]
        assert len(pids) == 4 and all(map(_exists, pids))
        server.send_signal(getattr(signal, name))
        server.wait(30)
        assert _left(pids) == []
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()
        for pid in filter(_exists, pids):
            os.kill(pid, signal.SIGKILL)
