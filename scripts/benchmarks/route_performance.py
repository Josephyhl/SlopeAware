"""End-to-end route analysis benchmark on recorded real routes (Phase 12).

`record` analyses each route once against the live providers and keeps every response and DEM
window. `run` replays them offline in fresh processes, so results do not depend on the network:

  cold        empty caches, with the median latency each provider had while recording
  cold_local  empty caches, no provider latency: the local work alone
  new_hour    primed caches, then a departure one hour later
  warm        primed caches, the same request again
  api         warm request through the HTTP API, with estimates, speed and simulation

Every run also hashes its exact output. Two versions of the code are compared by running this
script with PYTHONPATH pointing at each one:

  python scripts/benchmarks/route_performance.py record
  python scripts/benchmarks/route_performance.py run --label before
  python scripts/benchmarks/route_performance.py compare before after
"""

import argparse
import dataclasses
import hashlib
import json
import math
import os
import platform
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
STORE = Path(os.environ.get("SLOPEAWARE_BENCHMARKS", ROOT / "data/benchmarks"))
WORKERS = int(os.environ.get("SLOPEAWARE_WORKERS", 4))
# name: (origin, destination, OSRM alternative, terrain)
ROUTES = {
    "flat_5": ((40.1106, -88.2073), (40.1164, -88.2550), 0, "flat, town streets (Illinois)"),
    "mountain_12": ((44.4654, -72.6874), (44.529027, -72.7842753), 0, "mountain road (Vermont)"),
    "flat_20": ((40.1164, -88.2434), (40.1953, -88.4042), 0, "flat, rural (Illinois)"),
    "mountain_32": ((44.1898, -72.8245), (44.1334, -73.0790), 0, "mountain pass (Vermont)"),
    "hills_42": ((44.2601, -72.5754), (44.5617, -72.5984), 0, "hills, alternative 1 (Vermont)"),
    "hills_49": ((44.2601, -72.5754), (44.5617, -72.5984), 1, "hills, alternative 2 (Vermont)"),
    "long_107": ((44.4759, -73.2121), (43.6106, -72.9726), 0, "sectioned route (Vermont)"),
}
CONDITIONS = ("dry", "snow", "ice", "mixed")
MODES = ("cold", "cold_local", "new_hour", "warm")
PARTS = ["cold", "local", "api"]
VEHICLE = dict(
    vehicle_type="suv",
    drivetrain="awd",
    tire_type="winter",
    traction_device="none",
    transmission="automatic",
    speed_kmh=30.0,
)


# --- recording -----------------------------------------------------------------------------


class Timed:
    """A requests session that notes how long each host takes to answer."""

    def __init__(self, session):
        self.session, self.seconds = session, defaultdict(list)

    def get(self, url, **kw):
        start = time.perf_counter()
        try:
            return self.session.get(url, **kw)
        finally:
            self.seconds[urlsplit(url).hostname].append(time.perf_counter() - start)


def record(names):
    from slopeaware.api.config import Settings
    from slopeaware.api.providers import make_client
    from slopeaware.elevation import dem
    from slopeaware.maps.client import LatLon
    from slopeaware.maps.route import Route
    from slopeaware.pipeline import Context
    from slopeaware.pipeline.segmented import analyze_route

    download = dem._download_window
    with ProcessPoolExecutor(WORKERS) as pool:
        for name in names:
            a, b, k, about = ROUTES[name]
            folder = STORE / "routes" / name
            shutil.rmtree(folder, ignore_errors=True)
            client = make_client(Settings(cache_dir=folder / "http"))
            client.session = Timed(client.session)
            body = client.route(LatLon(*a), LatLon(*b))
            routes = Route.all_from_osrm(body, LatLon(*a), LatLon(*b))
            route = routes[min(k, len(routes) - 1)]
            now = pd.Timestamp.now(tz="UTC").floor("s")
            departure = now.ceil("h") + pd.Timedelta(hours=1)
            windows = []

            def timed(*args, windows=windows):
                start = time.perf_counter()
                download(*args)
                windows.append(time.perf_counter() - start)

            dem._download_window = timed
            runs = {}
            for mode, when in (("cold", departure), ("new_hour", departure + pd.Timedelta("1h"))):
                ctx = Context(client=client, dem_cache=folder / "dem", workers=WORKERS, pool=pool)
                before, start = dict(client.stats), time.perf_counter()
                res = analyze_route(
                    ctx, route.points.lat, route.points.lon, when, route.osrm_duration_s, now=now
                )
                runs[mode] = {
                    "wall_s": round(time.perf_counter() - start, 2),
                    "timings": res["timings"],
                    "errors": res["errors"],
                    "requests": client.stats["requests"] - before.get("requests", 0),
                }
            meta = {
                "about": about,
                "origin": a,
                "destination": b,
                "distance_m": float(route.geodesic_length_m),
                "duration_s": route.osrm_duration_s,
                "lat": list(map(float, route.points.lat)),
                "lon": list(map(float, route.points.lon)),
                "now": now.isoformat(),
                "departure": departure.isoformat(),
                "latency_s": {
                    h: round(statistics.median(s), 3) for h, s in client.session.seconds.items()
                },
                "dem_window_s": round(statistics.median(windows), 3) if windows else 0.0,
                "dem_windows": len(windows),
                "live": runs,
            }
            (folder / "route.json").write_text(json.dumps(meta, indent=1))
            print(name, f"{meta['distance_m'] / 1000:.1f} km", runs, flush=True)
    dem._download_window = download


# --- offline replay --------------------------------------------------------------------------


class Response:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


def weather_values(kind, hours):
    """Temperature (°C), rain (mm) and snowfall (cm) per hour before (-) or after departure."""
    t = np.asarray(hours, float)
    zero = np.zeros(len(t))
    if kind == "dry":
        return 8 + 4 * np.sin(t / 24 * 2 * np.pi), zero, zero
    if kind == "snow":
        return np.full(len(t), -8.0), zero, np.where((t > -30) & (t < 6), 0.7, 0.0)
    if kind == "ice":
        return np.where(t < -8, 2.0, -6.0), np.where((t > -20) & (t <= -6), 1.5, 0.0), zero
    wave = 2.5 * np.sin(t / 12 * 2 * np.pi)
    wet = (t.astype(int) % 5 == 0).astype(float)
    return wave, wet * (wave > 0), 0.7 * wet * (wave <= 0)


def with_weather(url, body, kind, departure):
    """The recorded weather response with its temperature and precipitation replaced."""
    if "open-meteo" in url:
        out = []
        for b in body if isinstance(body, list) else [body]:
            stamps = pd.to_datetime(b["hourly"]["time"]).tz_localize("UTC")
            t, rain, snow = weather_values(kind, (stamps - departure) / pd.Timedelta("1h"))
            h = b["hourly"] | {
                "temperature_2m": t.tolist(),
                "rain": rain.tolist(),
                "showers": [0.0] * len(t),
                "snowfall": snow.tolist(),
                "precipitation": (rain + snow / 0.7).tolist(),
            }
            out.append(b | {"hourly": h})
        return out if isinstance(body, list) else out[0]
    if "/gridpoints/" in url:
        p = dict(body["properties"])
        for layer in ("temperature", "quantitativePrecipitation", "snowfallAmount"):
            values = []
            for v in p[layer]["values"]:
                at = (pd.Timestamp(v["validTime"].split("/")[0]) - departure) / pd.Timedelta("1h")
                t, rain, snow = (float(x[0]) for x in weather_values(kind, [at]))
                value = {"temperature": t, "quantitativePrecipitation": rain + snow / 0.7,
                         "snowfallAmount": snow * 10}[layer]  # fmt: skip
                values.append(v | {"value": value})
            p[layer] = p[layer] | {"values": values}
        return body | {"properties": p}
    return body


class Session:
    """Answers from a recorded route folder after the host's recorded latency."""

    def __init__(self, folder, meta, latency, condition):
        self.folder, self.meta, self.latency, self.condition = folder, meta, latency, condition

    def get(self, url, params=None, **_):
        import requests

        path = recorded(self.folder / "http", url, params or {})
        if path.exists():
            body = json.loads(path.read_text())["body"]
        else:
            body = nearest_forecast(self.folder / "http", url, params or {})
        if body is None:
            raise requests.ConnectionError(f"Not recorded: {url}")
        if self.latency:
            time.sleep(self.meta["latency_s"].get(urlsplit(url).hostname, 0.1))
        if self.condition:
            body = with_weather(url, body, self.condition, pd.Timestamp(self.meta["departure"]))
        return Response(body)


def recorded(folder, url, params):
    key = json.dumps([url, sorted(params.items())], separators=(",", ":"))
    return Path(folder) / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"


def nearest_forecast(folder, url, params):
    """The recorded forecast nearest to each requested point, or None. Better terrain data can
    move the places on a route a forecast is asked for, such as its steepest climb."""

    def split(url, params):
        """What is asked for, and the points it is asked at."""
        if "/points/" in url:
            base, at = url.rsplit("/", 1)
            return (base, params), [tuple(map(float, at.split(",")))]
        if "latitude" not in params:
            return (url, params), []
        per_point = ("latitude", "longitude", "elevation")
        rest = {k: v for k, v in params.items() if k not in per_point}
        axes = (map(float, str(params[k]).split(",")) for k in ("latitude", "longitude"))
        return (url, rest), list(zip(*axes))

    wanted, points = split(url, params)
    known = []
    for path in Path(folder).glob("*.json") if points else ():
        call = json.loads(path.read_text())
        asked, at = split(call["url"], call["params"] or {})
        if asked == wanted:
            bodies = call["body"] if isinstance(call["body"], list) else [call["body"]]
            known += zip(at, bodies, strict=True)
    if not known:
        return None
    found = [min(known, key=lambda k: math.dist(k[0], p))[1] for p in points]
    return found if len(found) > 1 else found[0]


def replay(name, cache, latency=False, condition=None):
    """The application's client and DEM reader, answering from the recording."""
    import rasterio.errors

    from slopeaware.api.config import Settings
    from slopeaware.api.providers import make_client
    from slopeaware.elevation import dem
    from slopeaware.maps.client import GeoClient

    folder = STORE / "routes" / name
    meta = json.loads((folder / "route.json").read_text())

    class Client(GeoClient):
        def fetched_at(self, url, params=None):
            path = recorded(folder / "http", url, dict(params or {}))
            if not path.exists():
                return None
            return pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC").floor("s").isoformat()

    client = make_client(Settings(cache_dir=Path(cache) / "http"))
    client.__class__ = Client
    client.session = Session(folder, meta, latency, condition)
    if not latency:
        client.sleep = lambda s: None

    def copy(source, lon, lat, buffer_m, path, window_meta):
        if latency:
            time.sleep(meta["dem_window_s"])
        found = folder / "dem" / path.name
        if not found.exists():
            raise rasterio.errors.RasterioIOError(f"Not recorded: {path.name}")
        shutil.copyfile(found, path)
        shutil.copyfile(found.with_suffix(".json"), window_meta)

    dem._download_window = copy
    return client, meta


def exact(x, h):
    """Feed every value of a nested result into a hash without rounding."""
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        h.update(type(x).__name__.encode())
        for f in dataclasses.fields(x):
            h.update(f.name.encode())
            exact(getattr(x, f.name), h)
    elif isinstance(x, dict):
        for k in sorted(x, key=str):
            h.update(str(k).encode())
            exact(x[k], h)
    elif isinstance(x, (list, tuple)):
        h.update(f"[{len(x)}".encode())
        for v in x:
            exact(v, h)
    elif isinstance(x, pd.DataFrame):
        exact({str(c): x[c].tolist() for c in x}, h)
        exact(x.index.tolist(), h)
    elif isinstance(x, (np.ndarray, pd.Index, pd.Series)):
        exact(x.tolist(), h)
    elif isinstance(x, (bool, int, float, np.generic)):
        h.update(repr(float(x) if isinstance(x, (float, np.floating)) else int(x)).encode())
    else:
        h.update(str(x).encode())


def digest(x):
    h = hashlib.sha256()
    exact(x, h)
    return h.hexdigest()[:16]


def digests(res):
    """Exact hashes of a result, leaving out timings and what depends on the cache state."""
    parts = {k: res[k] for k in ("terrain", "road", "weather", "surface", "focus", "sections")}
    parts["sections"] = json.loads(
        json.dumps(parts["sections"], default=str), object_hook=without_seconds
    )
    avail = json.loads(json.dumps(res["availability"], default=str))
    for v in avail.values() if isinstance(avail, dict) else avail:
        if isinstance(v, dict):
            v.pop("windows_downloaded", None)
    parts["availability"] = avail
    parts["model_inputs"] = [
        {k: v for k, v in p.items() if k != "inputs"}
        | {"rows": p["inputs"]["rows"], "windows": p["inputs"]["windows"],
           "units": p["inputs"]["source"]["units"]}
        for p in res["model_inputs"]
    ]  # fmt: skip
    return {k: digest(v) for k, v in parts.items()} | {"errors": digest(res["errors"])}


def without_seconds(d):
    return {k: v for k, v in d.items() if k not in ("seconds", "windows_downloaded")}


# --- measuring -------------------------------------------------------------------------------


def comparable(d):
    """A simulation result without its run time and without the place of its largest rates.

    Up to Phase 12 equal rates named whichever window a worker had finished first.
    """
    if "largest" in d:
        d = d | {"largest": {k: v and v["value"] for k, v in d["largest"].items()}}
    return {k: v for k, v in d.items() if k != "compute_s"}


def cpu_s(pool):
    """CPU seconds of this process and of the pool's workers so far."""
    total = time.process_time()
    for pid in list(getattr(pool, "_processes", None) or {}):
        if sys.platform == "linux":
            f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            total += (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")
        else:
            out = subprocess.run(["ps", "-o", "cputime=", "-p", str(pid)],
                                 capture_output=True, text=True).stdout.strip()  # fmt: skip
            for part in [out.split(":")] if out else []:
                total += sum(float(x) * 60**i for i, x in enumerate(reversed(part)))
    return total


def rss_mb(who):
    r = resource.getrusage(who).ru_maxrss
    return round(r / (1024 if sys.platform == "linux" else 1024**2), 1)


def analyse(client, meta, cache, pool, hours=0):
    from slopeaware.pipeline import Context
    from slopeaware.pipeline.segmented import analyze_route

    ctx = Context(client=client, dem_cache=Path(cache) / "dem", workers=WORKERS,
                  weather_max_age_s=1e9, pool=pool)  # fmt: skip
    client.stats.clear()
    cpu, start = cpu_s(pool), time.perf_counter()
    res = analyze_route(
        ctx, meta["lat"], meta["lon"],
        pd.Timestamp(meta["departure"]) + pd.Timedelta(hours=hours),
        meta["duration_s"], now=pd.Timestamp(meta["now"]),
    )  # fmt: skip
    wall = time.perf_counter() - start
    return res, {
        "wall_s": wall,
        "cpu_s": cpu_s(pool) - cpu,
        "timings": res["timings"],
        "requests": client.stats["requests"],
        "cache_hits": client.stats["cache_hits"] + client.stats["memory_hits"],
        "windows_downloaded": _downloaded(res),
    }


def _downloaded(res):
    a = res["availability"]
    parts = a.values() if isinstance(a, dict) else a
    return sum((p or {}).get("windows_downloaded", 0) for p in parts if isinstance(p, dict))


def child(name, mode, n, condition):
    """One measurement process, warmed like the server: prints a JSON line with its runs."""
    from slopeaware.api.workers import load_model

    cache = tempfile.mkdtemp(prefix="slopeaware-bench-")
    try:
        client, meta = replay(name, cache, latency=mode == "cold", condition=condition)
        pool = ProcessPoolExecutor(WORKERS)
        list(pool.map(warm_worker, range(4 * WORKERS)))
        load_model()
        if mode == "api":
            out = api(client, meta, cache, pool, n)
        elif mode == "cold":
            out = {"cold": measured([analyse(client, meta, cache, pool)])}
        else:
            out = {
                "cold_local": measured([analyse(client, meta, cache, pool)]),
                "new_hour": measured([analyse(client, meta, cache, pool, hours=1)]),
                "warm": measured([analyse(client, meta, cache, pool) for _ in range(n)]),
            }
        pool.shutdown()
        out |= {"rss_mb": rss_mb(resource.RUSAGE_SELF),
                "worker_rss_mb": rss_mb(resource.RUSAGE_CHILDREN)}  # fmt: skip
        print("RESULT " + json.dumps(out))
    finally:
        shutil.rmtree(cache, ignore_errors=True)


def measured(results):
    res = results[-1][0]
    return {
        "runs": [r for _, r in results],
        "digests": digests(res),
        "errors": res["errors"],
    }


def warm_worker(_):
    from slopeaware.pipeline import surface  # noqa: F401

    time.sleep(0.05)


def api(client, meta, cache, pool, n):
    """The same warm request through the HTTP API, plus what the page asks for afterwards."""
    from functools import partial

    from fastapi.testclient import TestClient

    from slopeaware.api import jobs
    from slopeaware.api.app import create_app
    from slopeaware.api.config import Settings

    jobs.analyze_route = partial(jobs.analyze_route, now=pd.Timestamp(meta["now"]))
    settings = Settings(data_dir=Path(cache) / "api", cache_dir=Path(cache) / "http",
                        dem_cache=Path(cache) / "dem", weather_max_age_s=1e9)  # fmt: skip
    app = create_app(settings, client, pool)
    app.state.limiter.check = lambda *a, **k: None
    route = {
        "coordinates": [list(p) for p in zip(meta["lon"], meta["lat"])],
        "duration_s": meta["duration_s"], "geodesic_m": meta["distance_m"], "analyzable": True,
    }  # fmt: skip
    (Path(settings.data_dir) / "routes").mkdir(parents=True, exist_ok=True)
    (Path(settings.data_dir) / "routes/0123456789abcdef.json").write_text(json.dumps(route))
    t0 = pd.Timestamp(meta["departure"])
    v = dict(vehicleType="suv", drivetrain="awd", tireType="winter", tractionDevice="none",
             transmission="automatic", speedKmh=30)  # fmt: skip
    times, out = defaultdict(list), {}
    with TestClient(app) as c:

        def timed(key, call):
            start = time.perf_counter()
            r = call()
            times[key].append(time.perf_counter() - start)
            if r.status_code >= 300:
                raise RuntimeError(f"{key}: {r.text[:300]}")
            return r

        def finish(url, body, status):
            start = time.perf_counter()
            r = c.post(url, json=body)
            if r.status_code >= 300:
                raise RuntimeError(r.text[:300])
            id = r.json()["id"]
            while (s := c.get(status.format(id)).json())["status"] in ("queued", "running"):
                time.sleep(0.01)
            return s, time.perf_counter() - start

        body = {"route_id": "0123456789abcdef", "departure_utc": t0.isoformat()}
        for hours in (0, 1):
            s, _ = finish("/api/analysis", body | {
                "departure_utc": (t0 + pd.Timedelta(hours=hours)).isoformat()},
                "/api/analysis/{}/status")  # fmt: skip
        id = s["id"]
        for _ in range(n):
            r = timed("result", lambda: c.get(f"/api/analysis/{id}"))
            timed("repeat_submit", lambda: c.post("/api/analysis", json=body))
            timed("status", lambda: c.get(f"/api/analysis/{id}/status"))
        out["payload_kb"] = round(len(r.content) / 1e3, 1)
        url = f"/api/analysis/{id}/"
        for _ in range(n):
            one = timed("estimate_1", lambda: c.post(url + "estimate", json={"vehicles": [v]}))
            many = timed("estimate_12", lambda: c.post(url + "estimate", json={
                "vehicles": [v | {"speedKmh": 20 + i} for i in range(12)]}))  # fmt: skip
            speed = timed("speed", lambda: c.get(url + "speed"))
        sims = {}
        setups = [v | {"drivetrain": d, "tireType": t} for d in ("fwd", "rwd", "awd")
                  for t in ("all_season", "all_weather", "winter", "studded_winter")]  # fmt: skip
        for name, scope, vehicles in (("route", "route", [v]), ("12", "route", setups),
                                      ("without_estimate", "without_estimate", [v])):  # fmt: skip
            request = {
                "vehicles": vehicles,
                "surface": {"mode": "reconstructed", "scenario": "none", "density": "typical"},
                "scope": scope,
            }
            s, wall = finish(url + "simulate", request, "/api/simulation/{}")
            times[f"simulate_{name}"].append(wall)
            sims[name] = s["result"]
        out["digests"] = {
            "result": digest({k: v for k, v in r.json()["result"].items()
                              if k not in ("timings", "availability", "sections")}),
            "estimate_1": digest({k: v for k, v in one.json().items()
                                  if k not in ("inference_s", "analysis_id", "model")}),
            "estimate_12": digest({k: v for k, v in many.json().items()
                                   if k not in ("inference_s", "analysis_id", "model")}),
            "speed": digest(speed.json()),
            "simulate": digest(json.loads(json.dumps(sims), object_hook=comparable)),
        }  # fmt: skip
    return out | {"seconds": dict(times)}


def serve(name, port, latency):
    """The HTTP API on one recorded route, for page_performance.mjs."""
    from functools import partial

    import uvicorn

    from slopeaware.api import jobs
    from slopeaware.api.app import create_app
    from slopeaware.api.config import Settings

    cache = tempfile.mkdtemp(prefix="slopeaware-bench-")
    try:
        client, meta = replay(name, cache, latency)
        jobs.analyze_route = partial(jobs.analyze_route, now=pd.Timestamp(meta["now"]))
        settings = Settings(data_dir=Path(cache) / "api", cache_dir=Path(cache) / "http",
                            dem_cache=Path(cache) / "dem", weather_max_age_s=1e9)  # fmt: skip
        uvicorn.run(create_app(settings, client), port=port, log_level="warning")
    finally:
        shutil.rmtree(cache, ignore_errors=True)


def profile(name, lines):
    """Where the local work of a warm request goes, in one process."""
    import cProfile
    import pstats

    cache = tempfile.mkdtemp(prefix="slopeaware-bench-")
    try:
        client, meta = replay(name, cache)
        analyse(client, meta, cache, None)
        work = cProfile.Profile()
        res, r = work.runcall(analyse, client, meta, cache, None)
        print(name, r["timings"])
        for order in ("cumulative", "tottime"):
            pstats.Stats(work).sort_stats(order).print_stats("slopeaware|numpy|pandas|json", lines)
    finally:
        shutil.rmtree(cache, ignore_errors=True)


def spawn(name, mode, n, condition=None):
    cmd = [sys.executable, str(Path(__file__).resolve()), "child", name, mode, str(n)]
    p = subprocess.run(cmd + ([condition] if condition else []), capture_output=True, text=True)
    line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
    if line is None:
        raise RuntimeError(f"{name} {mode}: {p.stderr[-1500:]}")
    return json.loads(line.removeprefix("RESULT "))


def summary(outs, mode):
    parts = [o[mode] for o in outs]
    runs = [r for p in parts for r in p["runs"]]
    walls = sorted(r["wall_s"] for r in runs)
    stages = {k for r in runs for k in r["timings"]}
    if len({json.dumps(p["digests"], sort_keys=True) for p in parts}) != 1:
        raise RuntimeError("Repeated runs gave different outputs")
    return {
        "n": len(runs),
        "median_s": round(statistics.median(walls), 3),
        "p95_s": round(float(np.percentile(walls, 95)), 3),
        "cpu_s": round(statistics.median(r["cpu_s"] for r in runs), 3),
        "rss_mb": max(o["rss_mb"] for o in outs),
        "worker_rss_mb": max(o["worker_rss_mb"] for o in outs),
        **{k: runs[-1][k] for k in ("requests", "cache_hits", "windows_downloaded")},
        "stages": {k: round(statistics.median(r["timings"].get(k, 0) for r in runs), 3)
                   for k in sorted(stages)},
        "digests": parts[0]["digests"],
        "errors": parts[0]["errors"],
    }  # fmt: skip


def run(label, names, parts, n, conditions):
    out = {
        "label": label,
        "platform": f"{platform.platform()} {platform.machine()}, {os.cpu_count()} CPUs",
        "python": platform.python_version(),
        "load": [round(x, 1) for x in os.getloadavg()],
        "routes": {},
    }
    path = STORE / "results" / f"{label}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        out["routes"] = json.loads(path.read_text())["routes"]
    for name in names:
        meta = json.loads((STORE / "routes" / name / "route.json").read_text())
        r = out["routes"].setdefault(name, {})
        r |= {"km": round(meta["distance_m"] / 1000, 1), "live": meta["live"]}
        if "cold" in parts:
            r["cold"] = summary([spawn(name, "cold", 1)], "cold")
        if "local" in parts:
            each = [spawn(name, "local", 2) for _ in range(n)]
            r |= {mode: summary(each, mode) for mode in ("cold_local", "new_hour", "warm")}
        if "api" in parts:
            r["api"] = spawn(name, "api", n)
        for kind in CONDITIONS if name in conditions else ():
            r.setdefault("conditions", {})[kind] = summary([spawn(name, "local", n, kind)], "warm")
        shown = {m: (r[m]["median_s"], r[m]["stages"]) for m in MODES if m in r}
        shown |= {k: v["median_s"] for k, v in r.get("conditions", {}).items()}
        if "api" in r:
            shown |= {k: f"{1000 * statistics.median(s):.1f} ms"
                      for k, s in r["api"]["seconds"].items()}  # fmt: skip
        print(name, *(f"\n  {k}: {v}" for k, v in shown.items()), flush=True)
        path.write_text(json.dumps(out, indent=1))


def compare(a, b):
    """Markdown tables of two labels and whether their outputs are identical."""
    A, B = (json.loads((STORE / "results" / f"{x}.json").read_text())["routes"] for x in (a, b))
    print(f"| Route | Mode | {a} median / p95 (s) | {b} median / p95 (s) | Speedup |"
          f" CPU (s) | Memory (MB) | Output |\n|---|---|---|---|---|---|---|---|")  # fmt: skip
    changed = []

    def line(name, mode, x, y):
        same = x["digests"] == y["digests"]
        if not same:
            changed.append((name, mode, [k for k in x["digests"]
                                         if x["digests"][k] != y["digests"].get(k)]))  # fmt: skip
        print(f"| {name} | {mode} | {x['median_s']:.2f} / {x['p95_s']:.2f} | {y['median_s']:.2f} / "
              f"{y['p95_s']:.2f} | {x['median_s'] / y['median_s']:.1f}× | {x['cpu_s']:.2f} → "
              f"{y['cpu_s']:.2f} | {x['rss_mb'] + WORKERS * x['worker_rss_mb']:.0f} → "
              f"{y['rss_mb'] + WORKERS * y['worker_rss_mb']:.0f} | "
              f"{'identical' if same else 'CHANGED'} |")  # fmt: skip

    for name in A:
        if name not in B:
            continue
        for mode in MODES:
            x, y = (z[name].get(mode, {}).get("windows_downloaded") for z in (A, B))
            if None not in (x, y) and x != y:
                changed.append((name, mode, [f"windows_downloaded {x} -> {y}"]))
        for mode in MODES:
            if mode in A[name] and mode in B[name]:
                line(name, mode, A[name][mode], B[name][mode])
        for kind, x in A[name].get("conditions", {}).items():
            if kind in B[name].get("conditions", {}):
                line(name, f"warm, {kind}", x, B[name]["conditions"][kind])
        if "api" in A[name] and "api" in B[name]:
            x, y = A[name]["api"], B[name]["api"]
            if x["digests"] != y["digests"]:
                changed.append((name, "api", [k for k in x["digests"]
                                              if x["digests"][k] != y["digests"][k]]))  # fmt: skip
            for k, s in x["seconds"].items():
                p, q = (1000 * statistics.median(v["seconds"][k]) for v in (x, y))
                same = "identical" if x["digests"] == y["digests"] else "CHANGED"
                cells = [name, f"api: {k}", f"{p:.1f} ms", f"{q:.1f} ms", f"{p / q:.1f}×"]
                print("|", " | ".join([*cells, "", "", same]), "|")
    print("\nOutputs differ:" if changed else "\nAll outputs are identical.", changed or "")
    return bool(changed)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "child":
        name, mode, n, *rest = sys.argv[2:]
        return child(name, mode, int(n), rest[0] if rest else None)
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    for command in ("record", "run"):
        s = sub.add_parser(command)
        s.add_argument("--routes", nargs="+", default=list(ROUTES), choices=list(ROUTES))
        if command == "run":
            s.add_argument("--label", required=True)
            s.add_argument("--parts", nargs="+", default=PARTS, choices=PARTS)
            s.add_argument("--repeats", type=int, default=3)
            s.add_argument("--conditions", nargs="*", default=["mountain_12"])
    s = sub.add_parser("profile")
    s.add_argument("route", choices=list(ROUTES))
    s.add_argument("--lines", type=int, default=40)
    s = sub.add_parser("serve")
    s.add_argument("route", choices=list(ROUTES))
    s.add_argument("--port", type=int, default=8933)
    s.add_argument("--latency", action="store_true")
    s = sub.add_parser("compare")
    s.add_argument("before")
    s.add_argument("after")
    args = p.parse_args()
    if args.command == "record":
        record(args.routes)
    elif args.command == "run":
        run(args.label, args.routes, args.parts, args.repeats, args.conditions)
    elif args.command == "profile":
        profile(args.route, args.lines)
    elif args.command == "serve":
        serve(args.route, args.port, args.latency)
    else:
        sys.exit(compare(args.before, args.after))


if __name__ == "__main__":
    main()
