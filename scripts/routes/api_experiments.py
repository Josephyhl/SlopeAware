"""Run the FastAPI backend on a set of real routes with a cold and then a warm cache.

Each route and pass runs in its own process so peak memory is per run. Results go to
data/processed/api_experiments.json. This makes real requests to the configured providers.
"""

import argparse
import hashlib
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ROUTES = {
    "stowe": {
        "about": "Stowe village to Mansfield base, Vermont mountain road (the Phase 9 study route)",
        "origin": {"lat": 44.465633, "lon": -72.686255},
        "destination": {"query": "Mansfield Base Lodge, Stowe, VT"},
    },
    "app_gap": {
        "about": "Waitsfield to the Appalachian Gap on VT 17, Vermont mountain pass",
        "origin": {"query": "Waitsfield, VT"},
        "destination": {"lat": 44.2096, "lon": -72.9311},
    },
    "boston": {
        "about": "Boston Common to Harvard Square, Massachusetts urban",
        "origin": {"query": "Boston Common, Boston, MA"},
        "destination": {"query": "Harvard Square, Cambridge, MA"},
    },
    "kancamagus": {
        "about": "Lincoln to the Kancamagus Pass on NH 112, New Hampshire mountain road",
        "origin": {"query": "Lincoln, NH"},
        "destination": {"lat": 44.0307, "lon": -71.5004},
    },
    "lincoln_gap": {
        "about": "Lincoln to Warren over Lincoln Gap Road, Vermont, partly unpaved",
        "origin": {"query": "Lincoln, VT"},
        "destination": {"query": "Warren, VT"},
    },
    "too_long": {
        "about": "Boston to Worcester, beyond the 50 km limit",
        "origin": {"query": "Boston Common, Boston, MA"},
        "destination": {"query": "Worcester, MA"},
    },
}


PARTS = ("terrain", "road", "weather", "surface")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:12]


def run_one(name: str, departure: str) -> dict:
    from fastapi.testclient import TestClient

    from slopeaware.api.app import create_app
    from slopeaware.api.config import Settings
    from slopeaware.api.providers import make_client

    settings = Settings()
    client = make_client(settings)
    spec = ROUTES[name]
    out = {"route": name, "about": spec["about"]}
    t0 = time.perf_counter()
    with TestClient(create_app(settings, client=client)) as api:

        def point(p):
            if "query" not in p:
                return {**p, "label": "coordinates"}
            r = api.get("/api/geocode", params={"q": p["query"]}).json()
            c = r["candidates"][0]
            return {"lat": c["lat"], "lon": c["lon"], "label": c["label"]}

        body = {"origin": point(spec["origin"]), "destination": point(spec["destination"])}
        r = api.post("/api/routes", json={**body, "alternatives": False})
        if r.status_code != 200:
            return {**out, "status": "route_error", "error": r.json()["error"]}
        route = r.json()["routes"][0]
        out |= {
            "distance_km": round(route["distance_m"] / 1000, 2),
            "analyzable": route["analyzable"],
            "limit_reason": route["limit_reason"],
            "time_zone": route["time_zone"],
        }
        if not route["analyzable"]:
            out["status"] = "refused"
        else:
            job = api.post(
                "/api/analysis", json={"route_id": route["id"], "departure_utc": departure}
            ).json()
            while True:
                s = api.get(f"/api/analysis/{job['id']}/status").json()
                if s["status"] not in ("queued", "running"):
                    break
                time.sleep(0.5)
            full = api.get(f"/api/analysis/{job['id']}").json()
            res = full["result"] or {}
            out |= {
                "status": full["status"],
                "message": full["message"],
                "timings_s": res.get("timings"),
                "errors": res.get("errors"),
                "availability": res.get("availability"),
                "digest": {k: digest(res.get(k)) for k in PARTS},
            }
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    out |= {
        "wall_s": round(time.perf_counter() - t0, 1),
        "peak_rss_mb": round(rss / (1 if sys.platform == "darwin" else 1 / 1024) / 2**20, 0),
        "client": dict(client.stats),
    }
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--one")
    ap.add_argument("--departure", default=None, help="UTC ISO time; default: next hour")
    ap.add_argument("--work", type=Path, default=ROOT / "data/raw/api_experiments")
    ap.add_argument("--routes", default=",".join(ROUTES))
    ap.add_argument("--out", type=Path, default=ROOT / "data/processed/api_experiments.json")
    args = ap.parse_args()
    if args.one:
        print(json.dumps(run_one(args.one, args.departure)))
        return

    import pandas as pd

    departure = args.departure or (pd.Timestamp.now("UTC").ceil("h")).isoformat()
    env = {
        **os.environ,
        "SLOPEAWARE_DATA_DIR": str(args.work / "api"),
        "SLOPEAWARE_CACHE_DIR": str(args.work / "http"),
        "SLOPEAWARE_DEM_CACHE": str(args.work / "dem"),
    }
    results = []
    for name in args.routes.split(","):
        for cache in ("cold", "warm"):
            p = subprocess.run(
                [sys.executable, __file__, "--one", name, "--departure", departure],
                env=env,
                capture_output=True,
                text=True,
            )
            if p.returncode:
                row = {"route": name, "status": "crashed", "stderr": p.stderr[-2000:]}
            else:
                row = json.loads(p.stdout.strip().splitlines()[-1])
            row["cache"] = cache
            results.append(row)
            print(
                f"{name:12} {cache:4} {row.get('status')!s:10} "
                f"{row.get('distance_km', '-')!s:>6} km {row.get('wall_s', '-')!s:>6} s "
                f"{row.get('peak_rss_mb', '-')!s:>5} MB "
                f"{row.get('client', {}).get('requests', 0)} req",
                flush=True,
            )
    args.out.write_text(json.dumps({"departure_utc": departure, "runs": results}, indent=2) + "\n")


if __name__ == "__main__":
    main()
