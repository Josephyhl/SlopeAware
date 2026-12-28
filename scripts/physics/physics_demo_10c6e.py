"""Phase 10C.6E: run the experimental physics simulator on real routes through a running API.

Usage: python scripts/physics/physics_demo_10c6e.py [--api http://127.0.0.1:8010] [--departure ISO]
Writes data/experiments/physics_demo_10c6e/runs.json. Simulated exceedance, not crash risk.
"""

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/experiments/physics_demo_10c6e"
SEDAN = dict(vehicleType="sedan", drivetrain="fwd", tireType="all_season", tractionDevice="none",
             transmission="automatic", speedKmh=30)  # fmt: skip
SUV = SEDAN | dict(vehicleType="suv", drivetrain="awd", tireType="winter")
CHAINS = SEDAN | dict(tractionDevice="snow_chains")
RECON = {
    "mode": "reconstructed",
    "scenario": "none",
    "provider": "open_meteo",
    "density": "typical",
}
SNOW = {"mode": "manual", "condition": "fresh_snow", "depth_cm": 15, "density_kg_m3": 120}
ICE = {"mode": "manual", "condition": "ice"}
PACKED = {"mode": "manual", "condition": "packed_snow"}
ROUTES = {
    "stowe_access": ("9cc21be367619c1e", "full", 5),
    "driveway_approach": ("b959b088eb130691", "full", 5),
    "boston_driveway_last_mile": ("c35cc60adf2eb14b", "last_mile", 5),
}
BOSTON_STOWE = (
    {"lat": 42.3551, "lon": -71.0656, "label": "Boston Common"},
    {"lat": 44.529027, "lon": -72.7842753, "label": "Mansfield Base Lodge"},
)
CASES = [
    ("quick_reconstructed", [SEDAN], RECON, 500),
    ("quick_fresh_snow", [SEDAN], SNOW, 500),
    ("quick_ice_compare", [SEDAN, SUV, CHAINS], ICE, 500),
    ("quick_packed_compare", [SEDAN, SUV, SEDAN | {"speedKmh": 15}], PACKED, 500),
    ("detailed_reconstructed", [SEDAN], RECON, 2000),
    ("quick_reconstructed_repeat", [SEDAN], RECON, 500),
]


def call(api, path, body=None, method=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(api + path, data, {"Content-Type": "application/json"},
                                 method=method or ("POST" if body else "GET"))  # fmt: skip
    for _ in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 429:  # the API's own rate limit: wait it out
                raise
            time.sleep(int(e.headers.get("Retry-After") or 30))
    raise RuntimeError(f"Rate limited: {path}")


def poll(api, path, done=("queued", "running"), every=0.5, limit=1800):
    end = time.monotonic() + limit
    while (s := call(api, path))["status"] in done:
        if time.monotonic() > end:
            raise TimeoutError(path)
        time.sleep(every)
    return s


def summary(sim):
    out = []
    for r in sim["result"]["results"]:
        route = r["route"]
        out.append(dict(
            vehicle={k: r["vehicle"][k] for k in ("vehicle_type", "drivetrain", "tire_type",
                                                   "traction_device", "speed_kmh")},
            rates={k: v and v["rate"] for k, v in route.items()},
            bounds={k: v and [v["lower"], v["upper"], v["coverage"]] for k, v in route.items()},
            length=r["length"],
            route_interval=[route["route"] and route["route"]["low"],
                            route["route"] and route["route"]["high"]],
            coverage=r["coverage"]["share"],
            unsupported=[s for s in r["coverage"]["sections"] if s["status"] == "unsupported"][:8],
            critical=r["critical"][:5],
            mapped_share=r["mapped_share"],
            signal_stops=r["signal_stops"],
            compute_s=r["compute_s"],
        ))  # fmt: skip
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api", default="http://127.0.0.1:8010")
    p.add_argument("--departure", default="2026-12-28T15:00:00Z")
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    routes = dict(ROUTES)
    found = call(a.api, "/api/routes", {"origin": BOSTON_STOWE[0], "destination": BOSTON_STOWE[1],
                                        "alternatives": False})["routes"][0]  # fmt: skip
    routes["boston_stowe_mountain"] = (found["id"], "mountain", 5)
    routes["boston_stowe_full"] = (found["id"], "full", 5)
    path = OUT / "runs.json"
    runs = json.loads(path.read_text()) if path.exists() else {}
    for name, (rid, mode, last) in routes.items():
        if a.only and name not in a.only:
            continue
        t = time.perf_counter()
        job = call(a.api, "/api/analysis", {"route_id": rid, "departure_utc": a.departure,
                                            "mode": mode, "last_mile_km": last})  # fmt: skip
        status = poll(a.api, f"/api/analysis/{job['id']}/status", limit=2400)
        analysis_s = time.perf_counter() - t
        full = call(a.api, f"/api/analysis/{job['id']}")
        sections = (full["result"] or {}).get("sections") or {}
        entry = dict(route_id=rid, mode=mode, analysis_status=status["status"],
                     analysis_s=round(analysis_s, 1), distance_m=sections.get("distance_m"),
                     analysed_m=sections.get("analysed_m"), cases={})  # fmt: skip
        print(name, status["status"], round(analysis_s, 1), flush=True)
        if status["status"] not in ("completed", "partial"):
            entry["message"] = status["message"]
            runs[name] = entry
            path.write_text(json.dumps(runs, indent=1))
            continue
        for case, vehicles, surface, trials in CASES:
            t = time.perf_counter()
            sim = call(a.api, f"/api/analysis/{job['id']}/simulate",
                       {"vehicles": vehicles, "surface": surface, "trials": trials})  # fmt: skip
            sim = poll(a.api, f"/api/simulation/{sim['id']}", every=0.25)
            wall = time.perf_counter() - t
            entry["cases"][case] = dict(
                status=sim["status"], message=sim["message"], trials=trials,
                window_runs=sim["windows"], cached=sim["cached_windows"],
                runtime_s=sim["runtime_s"], wall_s=round(wall, 2),
                results=summary(sim) if sim["result"] else None,
            )  # fmt: skip
            print(" ", case, sim["status"], sim["windows"], sim["runtime_s"], flush=True)
        runs[name] = entry
        path.write_text(json.dumps(runs, indent=1))


if __name__ == "__main__":
    main()
