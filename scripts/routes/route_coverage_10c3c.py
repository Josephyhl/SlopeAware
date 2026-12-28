"""Phase 10C.3C: analysis and model coverage of the development routes in each analysis mode.

  case     one route in one mode, in a fresh process; prints one JSON line
  run      every route and mode, each twice (first and repeated run), into coverage_runs.jsonl
  summary  coverage_routes.csv and coverage_reasons.csv from the runs

Coverage is reported by distance per section class. Values for parts of a route are never
combined into a route probability, and sections without a model value are not zero risk.
"""

import argparse
import json
import resource
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/experiments/feature_selection"
LONG = ROOT / "data/raw/long_routes"
# The two short development routes, stored by the API under their route ids.
SHORT = {"boston_urban": "2dd129cbd549b372", "stowe_driveway": "b959b088eb130691"}
LONG_NAMES = ("boston_stowe", "boston_killington", "boston_mount_snow", "boston_nyc")
MODES = (("full", 5), ("mountain", 5), ("last_mile", 1), ("last_mile", 5))
VEHICLE = dict(
    vehicle_type="suv", drivetrain="awd", tire_type="all_season", traction_device="none",
    transmission="automatic", speed_kmh=30,
)  # fmt: skip
WORST = ("outside", "insufficient", "limited", "supported")


def load(name):
    if name in SHORT:
        r = json.loads((ROOT / f"data/api/routes/{SHORT[name]}.json").read_text())
        return r["coordinates"], r["distance_m"], r.get("duration_s") or r["distance_m"] / 8
    r = json.loads((LONG / f"{name}.json").read_text())
    return r["coordinates"], r["distance_m"], r["duration_s"]


def pick(scenarios):
    """The scenario the app's model card shows: the worst status among those with a value."""
    presets = [s for s in scenarios if s["scenario"] != "custom"]
    pool = [s for s in presets if s["lower"] is not None] or presets
    status = next(c for c in WORST if any(s["status"] == c for s in pool))
    return next(s for s in pool if s["status"] == status)


def case(name, mode, last_km, departure):
    from concurrent.futures import ProcessPoolExecutor

    from slopeaware.api.config import Settings
    from slopeaware.api.providers import make_client
    from slopeaware.pipeline import Context
    from slopeaware.pipeline.section_estimates import estimate, unassessed
    from slopeaware.pipeline.segmented import analyze_route

    s = Settings()
    coords, _, duration = load(name)
    lat, lon = [c[1] for c in coords], [c[0] for c in coords]
    t0 = time.perf_counter()
    with ProcessPoolExecutor(s.workers) as pool:
        ctx = Context(client=make_client(s), dem_cache=s.dem_cache, workers=s.workers, pool=pool)
        res = analyze_route(ctx, lat, lon, pd.Timestamp(departure), duration, mode=mode,
                            last_km=last_km)  # fmt: skip
        t_analysis = time.perf_counter() - t0
        sec = res["sections"]
        est = estimate(res["model_inputs"], [VEHICLE], "open_meteo", sec["distance_m"],
                       unassessed(sec))  # fmt: skip
    t_total = time.perf_counter() - t0
    sc = pick(est["results"][0]["scenarios"])
    cov = sc["coverage"]
    total = cov["distance_m"]
    tail = max(0.0, total - last_km * 1000)
    last = {}
    for x in cov["sections"]:
        m = max(0.0, x["end_m"] - max(x["start_m"], tail))
        last[x["class"]] = last.get(x["class"], 0.0) + m
    rss = max(resource.getrusage(r).ru_maxrss for r in (resource.RUSAGE_SELF,
                                                         resource.RUSAGE_CHILDREN))  # fmt: skip
    return dict(
        route=name, mode=mode, last_km=last_km, distance_m=total,
        analysed_m=sec["analysed_m"], sections=len(sec["analysed"]),
        basic_m=sum(b["end_m"] - b["start_m"] for b in sec["basic"]),
        failed=[a for a in sec["analysed"] if not a["ok"]],
        classes={k: v["m"] for k, v in cov["classes"].items()},
        last={k: v / max(1.0, total - tail) for k, v in last.items()},
        scenario=sc["scenario"], status=sc["status"],
        reasons=[[x["class"], x["end_m"] - x["start_m"], x["reasons"]] for x in cov["sections"]
                 if x["class"] in ("outside", "insufficient")],
        errors=res.get("errors", {}), timings=res.get("timings", {}),
        seconds_analysis=round(t_analysis, 1), seconds_total=round(t_total, 1),
        peak_rss_mb=round(rss / 2**20, 1),
    )  # fmt: skip


def run(departure, names, repeat):
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / "coverage_runs.jsonl"
    for name in names:
        for mode, km in MODES:
            for attempt in range(1, repeat + 1):
                cmd = [sys.executable, __file__, "case", name, mode, str(km), departure]
                p = subprocess.run(cmd, capture_output=True, text=True)
                if p.returncode:
                    print(name, mode, km, "failed:", p.stderr.strip().splitlines()[-1], flush=True)
                    continue
                row = json.loads(p.stdout.strip().splitlines()[-1]) | {"run": attempt}
                with log.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                share = row["classes"].get("supported", 0) + row["classes"].get("limited", 0)
                print(
                    name, mode, km, f"run {attempt}", f"{row['seconds_total']:.0f}s",
                    f"{row['peak_rss_mb']:.0f} MB", f"model {share / row['distance_m']:.0%}",
                    flush=True,
                )  # fmt: skip


def summary():
    from slopeaware.pipeline.section_estimates import AT_KM

    rows = [json.loads(x) for x in (OUT / "coverage_runs.jsonl").read_text().splitlines()]
    df = pd.DataFrame(rows)
    out, reasons = [], {}
    for (name, mode, km), g in df.groupby(["route", "mode", "last_km"], sort=False):
        first, last = g.iloc[0], g.iloc[-1]
        d = first.distance_m
        c = {k: v / d for k, v in first.classes.items()}
        tail = first["last"]
        out.append(
            dict(
                route=name,
                mode=mode if mode != "last_mile" else f"last {km} km",
                km=round(d / 1000, 1),
                sections=first.sections,
                full_analysis=first.analysed_m / d,
                basic_only=first.basic_m / d,
                model_supported=c.get("supported", 0),
                limited=c.get("limited", 0),
                outside=c.get("outside", 0),
                insufficient=c.get("insufficient", 0),
                unsupported_km=d / 1000 * (1 - c.get("supported", 0) - c.get("limited", 0)),
                last_mile_model=tail.get("supported", 0) + tail.get("limited", 0),
                status=first.status,
                first_s=first.seconds_total,
                repeat_s=last.seconds_total if len(g) > 1 else None,
                peak_mb=g.peak_rss_mb.max(),
                failed_sections=len(first.failed),
            )
        )
        if mode == "full":
            for cls, m, why in first.reasons:
                for r in dict.fromkeys(AT_KM.sub("", r) for r in why or ["(no reason given)"]):
                    k = (name, cls, r)
                    reasons[k] = reasons.get(k, 0) + m / 1000
    pd.DataFrame(out).round(3).to_csv(OUT / "coverage_routes.csv", index=False)
    why = [dict(route=a, cls=b, reason=c, km=round(v, 1)) for (a, b, c), v in reasons.items()]
    why = pd.DataFrame(why, columns=["route", "cls", "reason", "km"])
    why.sort_values(["route", "km"], ascending=[True, False]).to_csv(
        OUT / "coverage_reasons.csv", index=False
    )
    print(pd.DataFrame(out).round(3).to_string(index=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("case")
    c.add_argument("route")
    c.add_argument("mode")
    c.add_argument("last_km", type=int)
    c.add_argument("departure")
    r = sub.add_parser("run")
    r.add_argument("--departure", required=True)
    r.add_argument("--routes", nargs="*", default=[*SHORT, *LONG_NAMES])
    r.add_argument("--repeat", type=int, default=2)
    sub.add_parser("summary")
    a = p.parse_args()
    if a.cmd == "case":
        print(json.dumps(case(a.route, a.mode, a.last_km, a.departure), default=str))
    elif a.cmd == "run":
        run(a.departure, a.routes, a.repeat)
    else:
        summary()
