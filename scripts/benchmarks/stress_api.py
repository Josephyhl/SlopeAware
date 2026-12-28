"""Stress the HTTP API with recorded routes: load, cancellation, failures, expiry and leaks.

    python scripts/benchmarks/stress_api.py --label after

Answers come from the folders that `route_performance.py record` made; no provider is contacted.
Every scenario checks its results against an undisturbed analysis of the same request. The
results are written to data/benchmarks/results/stress_<label>.json.
"""

import argparse
import collections
import json
import os
import random
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pandas as pd
import requests
import route_performance as bench

SMALL = ("flat_5", "mountain_12", "flat_20")
RUNNING = ("queued", "running")


class Faults:
    """The recorded session with provider problems that a scenario switches on and off."""

    def __init__(self, session):
        self.session, self.lock = session, threading.Lock()
        self.down, self.rate, self.random = None, 0.0, random.Random(12)
        self.hosts = collections.Counter()

    def get(self, url, **kw):
        host = url.split("/")[2]
        with self.lock:
            self.hosts[host] += 1
            unlucky = self.random.random() < self.rate
        if self.down and self.down in host:
            raise requests.ConnectTimeout(f"{host} is down")
        if unlucky:
            raise requests.ReadTimeout(f"{host} timed out")
        return self.session.get(url, **kw)


def merge(names, folder):
    """One recording that answers for all routes."""
    for kind in ("http", "dem"):
        (folder / kind).mkdir(parents=True, exist_ok=True)
        for name in names:
            for path in (bench.STORE / "routes" / name / kind).iterdir():
                link = folder / kind / path.name
                if not link.exists():
                    link.symlink_to(path)


def processes(parent):
    """pid -> resident MB of the processes below `parent`, with `parent` itself."""
    ps = subprocess.Popen(["ps", "-axo", "pid=,ppid=,rss="], stdout=subprocess.PIPE, text=True)
    table = [tuple(map(int, r.split())) for r in ps.communicate()[0].splitlines()]
    table = [row for row in table if row[0] != ps.pid]
    found, grew = {parent}, True
    while grew:
        new = {p for p, pp, _ in table if pp in found} - found
        found, grew = found | new, bool(new)
    return {p: rss / 1024 for p, _, rss in table if p in found and rss}


class Bench:
    def __init__(self, client, metas, app, http):
        self.client, self.metas, self.app, self.http = client, metas, app, http
        self.minute = 0
        self.expected = {}

    def body(self, name, minute=0, hours=0):
        at = pd.Timestamp(self.metas[name]["departure"]) + pd.Timedelta(hours=hours, minutes=minute)
        return {"route_id": self.metas[name]["id"], "departure_utc": at.isoformat()}

    def fresh(self, name):
        """A request that no earlier one answers: same hour of weather, another minute."""
        self.minute += 1
        return self.body(name, self.minute % 50)

    def submit(self, body):
        r = self.http.post("/api/analysis", json=body)
        r.raise_for_status()
        return r.json()["id"]

    def wait(self, id, limit=300):
        start = time.perf_counter()
        while (s := self.http.get(f"/api/analysis/{id}/status").json())["status"] in RUNNING:
            if time.perf_counter() - start > limit:
                raise RuntimeError(f"{id} still {s['status']} after {limit} s")
            time.sleep(0.01)
        return s

    def run(self, body):
        start = time.perf_counter()
        id = self.submit(body)
        status = self.wait(id)
        return id, status["status"], time.perf_counter() - start

    def digest(self, id):
        result = self.http.get(f"/api/analysis/{id}").json()["result"]
        skip = ("timings", "availability", "sections")
        return bench.digest({k: v for k, v in result.items() if k not in skip})

    def clear(self):
        """Forget finished jobs, so that the same request is analysed again."""
        jobs = self.app.state.runtime["jobs"]
        with jobs.lock:
            jobs.by_key.clear()

    def again(self, name):
        self.clear()
        id, status, seconds = self.run(self.body(name))
        digest = self.digest(id)
        return {
            "status": status,
            "seconds": round(seconds, 3),
            "digest": digest,
            "same": digest == self.expected[name],
        }


def quantiles(v):
    s = pd.Series(v)
    return {"median_s": round(s.median(), 3), "p95_s": round(s.quantile(0.95), 3)}


def first_runs(b):
    """Undisturbed results, which every other scenario has to reproduce."""
    out = {}
    for name in b.metas:
        id, status, seconds = b.run(b.body(name))
        b.expected[name] = b.digest(id)
        out[name] = {"status": status, "seconds": round(seconds, 3)}
    return out


def identical(b):
    """Forty people ask for the same thing at once."""
    b.clear()
    ids, body = [], b.body("mountain_12")
    start = time.perf_counter()
    threads = [threading.Thread(target=lambda: ids.append(b.submit(body))) for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    b.wait(ids[0])
    return {"requests": len(ids), "analyses": len(set(ids)),
            "seconds": round(time.perf_counter() - start, 3),
            "same": b.digest(ids[0]) == b.expected["mountain_12"]}  # fmt: skip


def concurrent(b):
    """1 to 12 different analyses submitted together; the server runs two at a time."""
    out = {}
    for n in (1, 2, 4, 8, 12):
        names = [SMALL[i % 3] for i in range(n)]
        for name in SMALL:
            b.again(name)
        rows, start = [], time.perf_counter()
        ids = [(b.submit(b.fresh(name)), time.perf_counter()) for name in names]
        left = dict(ids)
        while left:
            for id in list(left):
                s = b.http.get(f"/api/analysis/{id}/status").json()["status"]
                if s not in RUNNING:
                    rows.append((s, time.perf_counter() - left.pop(id)))
            time.sleep(0.01)
        wall = time.perf_counter() - start
        out[n] = quantiles([s for _, s in rows]) | {
            "per_minute": round(60 * n / wall, 1),
            "statuses": dict(collections.Counter(s for s, _ in rows)),
        }
    return out


def overlapping(b, dem):
    """Two alternatives between the same places: the second one reuses shared windows."""
    if not {"hills_42", "hills_49"} <= set(b.metas):
        return None
    shutil.rmtree(dem, ignore_errors=True)
    out = {}
    for name in ("hills_42", "hills_49"):
        before = len(list(Path(dem).rglob("*.tif")))
        b.clear()
        id, status, _ = b.run(b.body(name))
        out[name] = {"status": status, "same": b.digest(id) == b.expected[name],
                     "windows_new": len(list(Path(dem).rglob("*.tif"))) - before}  # fmt: skip
    shutil.rmtree(dem, ignore_errors=True)
    b.again("hills_49")
    out["hills_49"]["windows_alone"] = len(list(Path(dem).rglob("*.tif")))
    return out


def cancelling(b, rounds):
    """Cancel at a random moment and ask again at once."""
    pick, stops, same, statuses = random.Random(5), [], 0, collections.Counter()
    for i in range(rounds):
        name = SMALL[i % 3]
        b.clear()
        id = b.submit(b.body(name))
        time.sleep(pick.uniform(0, 0.8))
        start = time.perf_counter()
        r = b.http.delete(f"/api/analysis/{id}")
        status = b.wait(id)["status"]
        if r.status_code == 200:
            stops.append(time.perf_counter() - start)
        statuses[status] += 1
        same += b.again(name)["same"]
    return {"rounds": rounds, "statuses": dict(statuses), "retries_same": same,
            "stop": quantiles(stops), "stop_max_s": round(max(stops), 3)}  # fmt: skip


def failures(b, session, cache):
    """Random timeouts, one provider down, and recovery from both."""
    out, name = {}, "mountain_12"

    def empty():
        shutil.rmtree(Path(cache) / "http", ignore_errors=True)
        shutil.rmtree(Path(cache) / "dem", ignore_errors=True)
        (Path(cache) / "http").mkdir()
        b.client.memory.clear() if hasattr(b.client, "memory") else None

    session.rate = 0.15
    empty()
    out["15 % timeouts"] = b.again(name)
    session.rate = 0.0
    for host in ("weather.gov", "open-meteo", "overpass", "elevation"):
        session.down = host
        empty()
        out[f"{host} down"] = b.again(name)
        session.down = None
        out[f"{host} back"] = b.again(name)
    return out


def expiry(b, session, cache):
    """Old and damaged cache entries are fetched again, current ones are not."""
    out, name = {}, "mountain_12"
    settings = b.app.state.settings
    b.again(name)

    def asked():
        session.hosts.clear()
        r = b.again(name)
        return r | {"requests": sum(session.hosts.values()), "hosts": dict(session.hosts)}

    out["current"] = asked()
    age, settings.weather_max_age_s = settings.weather_max_age_s, 0
    out["weather expired"] = asked()
    settings.weather_max_age_s = age
    for path in sorted((Path(cache) / "http").rglob("*.json"))[::3]:
        path.write_text(path.read_text()[:40])
    for path in sorted((Path(cache) / "dem").rglob("*.tif"))[::3]:
        path.write_bytes(path.read_bytes()[:500])
    out["every third entry damaged"] = asked()
    return out


def killed_worker(b, me):
    """A worker process dies during an analysis."""
    b.clear()
    id = b.submit(b.body("flat_20"))
    time.sleep(0.15)
    pool = b.app.state.runtime["pool"]
    pids = list(getattr(pool, "pool", pool)._processes)
    os.kill(pids[0], signal.SIGKILL)
    first = b.wait(id)
    return {"during": first["status"], "message": (first["message"] or "")[:200],
            "next": b.again("flat_20")}  # fmt: skip


def repeated(b, rounds, me):
    """The same three analyses over and over; memory has to level off."""
    seconds, memory, threads, files, same = [], [], [], [], 0
    for i in range(rounds):
        r = b.again(SMALL[i % 3])
        seconds.append(r["seconds"])
        same += r["same"]
        if i % 10 == 9:
            use = processes(me)
            memory.append([round(use[me]), round(sum(use.values()) - use[me])])
            threads.append(threading.active_count())
            files.append(len(os.listdir("/dev/fd")))
    k = max(3, rounds // 5)
    return {"rounds": rounds, "same": same, "first": quantiles(seconds[:k]),
            "last": quantiles(seconds[-k:]), "server_and_workers_mb": memory,
            "threads": threads, "open_files": files}  # fmt: skip


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--label", required=True)
    p.add_argument("--rounds", type=int, default=120, help="repeated analyses in the leak check")
    p.add_argument("--long", action="store_true", help="add the 107 km route")
    p.add_argument("--only", nargs="+", help="scenarios to run after the first analyses")
    args = p.parse_args()

    from fastapi.testclient import TestClient

    from slopeaware.api import jobs
    from slopeaware.api.app import create_app
    from slopeaware.api.config import Settings

    names = [*SMALL, "hills_42", "hills_49", *(["long_107"] if args.long else [])]
    names = [n for n in names if (bench.STORE / "routes" / n / "route.json").exists()]
    work = Path(tempfile.mkdtemp(prefix="slopeaware-stress-"))
    me, out = os.getpid(), {}
    try:
        merge(names, work / "routes/all")
        metas = {n: json.loads((bench.STORE / "routes" / n / "route.json").read_text())
                 for n in names}  # fmt: skip
        (work / "routes/all/route.json").write_text(json.dumps(metas[names[0]]))
        for i, meta in enumerate(metas.values()):
            meta["id"] = f"{i:016x}"
        store, bench.STORE = bench.STORE, work
        client, _ = bench.replay("all", work / "cache")
        session = client.session = Faults(client.session)
        now = {(m["lat"][0], m["lon"][0], len(m["lat"])): m["now"] for m in metas.values()}
        analyse = jobs.analyze_route
        jobs.analyze_route = lambda ctx, lat, lon, *a, **k: analyse(
            ctx, lat, lon, *a, now=pd.Timestamp(now[lat[0], lon[0], len(lat)]), **k)  # fmt: skip
        settings = Settings(data_dir=work / "api", cache_dir=work / "cache/http",
                            dem_cache=work / "cache/dem", weather_max_age_s=1e9)  # fmt: skip
        start = time.perf_counter()
        app = create_app(settings, client)
        app.state.limiter.check = lambda *a, **k: None
        for meta in metas.values():
            route = {"coordinates": [list(c) for c in zip(meta["lon"], meta["lat"])],
                     "duration_s": meta["duration_s"], "geodesic_m": meta["distance_m"],
                     "analyzable": True}  # fmt: skip
            (work / f"api/routes/{meta['id']}.json").write_text(json.dumps(route))
        with TestClient(app) as http:
            b = Bench(client, metas, app, http)
            out["server_start_s"] = round(time.perf_counter() - start, 3)
            steps = {
                "first_runs": lambda: first_runs(b),
                "identical": lambda: identical(b),
                "concurrent": lambda: concurrent(b),
                "overlapping": lambda: overlapping(b, work / "cache/dem"),
                "cancelling": lambda: cancelling(b, 30),
                "failures": lambda: failures(b, session, work / "cache"),
                "expiry": lambda: expiry(b, session, work / "cache"),
                "repeated": lambda: repeated(b, args.rounds, me),
                "killed_worker": lambda: killed_worker(b, me),
            }
            for name, step in steps.items():
                if args.only and name not in ("first_runs", *args.only):
                    continue
                began = time.perf_counter()
                out[name] = step()
                print(f"{name} ({time.perf_counter() - began:.0f} s)", json.dumps(out[name]))
        time.sleep(2)
        # Python keeps one small process of its own for shared resources until the end.
        out["processes_left"] = len(processes(me)) - 1
        out["partial_files_left"] = len(list(work.rglob("*.part*")))
        print({k: out[k] for k in ("processes_left", "partial_files_left")})
        target = store / "results" / f"stress_{args.label}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(out, indent=1))
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
