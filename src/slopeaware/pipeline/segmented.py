"""Routes up to 500 km: section the route, analyse the chosen sections, merge their fixtures.

Each section is a full analysis (`run.analyze`) of at most SECTION_M plus PAD_M of context on
both sides, read at its estimated arrival time. Only the samples, intervals and model windows
whose middle lies inside a section's core are kept, so nothing is counted twice. Sections that a
mode skips keep a coarse 3DEP terrain profile and are reported as basic analysis only.
"""

import threading
import time
from dataclasses import replace

import pandas as pd

from ..maps.route import RoutePoints
from . import approach, sections
from .merging import arrival_hour, incomplete, merge
from .overlap import overlapping
from .run import Context, analyze

SINGLE_M = 50_000.0  # routes up to this length run as one analysis in full mode
PAD_M = 1_000.0
SECTIONS_AT_ONCE = 2
MAX_M = 500_000.0
LAST_MILE_KM = (1, 3, 5, 10)
MODES = ("full", "mountain", "last_mile")


def _shared_progress(ctx, count):
    """Combined progress of sections that overlap, naming the stage of the first unfinished one."""
    lock, shares, stages = threading.Lock(), [0.0] * count, [None] * count

    def report(k, stage, share):
        with lock:
            shares[k], stages[k] = max(share, shares[k]), stage
            first = next((i for i in range(count) if shares[i] < 1.0), k)
            ctx.on_progress(stages[first] or stage, sum(shares) / count)

    return report


def analyze_route(ctx: Context, lat, lon, departure, duration_s, events=None, now=None,
                  mode="full", last_km=5):  # fmt: skip
    """Analysis of a route of up to MAX_M in the chosen mode, with the model inputs per section."""
    if mode not in MODES:
        raise ValueError(f"Unknown mode {mode!r}")
    if mode == "last_mile" and last_km not in LAST_MILE_KM:
        raise ValueError(f"Last mile is one of {LAST_MILE_KM} km")
    departure = pd.Timestamp(departure).tz_convert("UTC")
    points = RoutePoints.from_latlon(lat, lon).resample(5.0)
    d, total = points.distance_m, float(points.distance_m[-1])
    if total > MAX_M:
        raise ValueError(f"Routes are analysed up to {MAX_M / 1000:.0f} km")
    if mode == "full" and total <= SINGLE_M:
        res = analyze(ctx, lat, lon, departure, events, now)
        surface = res.get("surface")
        hour = arrival_hour(surface, departure) if surface else None
        res["approach"] = approach.summaries(res["terrain"], res.get("road"), surface, total, hour)
        res["sections"] = {
            "distance_m": total, "analysed_m": total, "basic": [],
            "incomplete": incomplete([{"core": (0.0, total), "result": res}]),
            "analysed": [{"start_m": 0.0, "end_m": total, "eta_utc": str(departure),
                          "ok": res["terrain"] is not None, "seconds": None}],
        }  # fmt: skip
        inputs = res.pop("model_inputs", None)  # None when terrain failed
        res["model_inputs"] = (
            [dict(lo=0.0, k=1.0, core=(0.0, total), eta=departure, inputs=inputs)] if inputs else []
        )
        return res

    s = None
    start = time.perf_counter()
    if mode == "mountain":
        ctx.on_progress("terrain", 0.02)
        s = sections.screen(ctx, points)
    screen_s = time.perf_counter() - start
    cores = sections.plan(total, mode, last_km, s)
    report, stop = _shared_progress(ctx, len(cores)), threading.Event()

    def section(k):
        a, b = cores[k]
        lo, hi = max(0.0, a - PAD_M), min(total, b + PAD_M)
        keep = (d >= lo) & (d <= hi)
        eta = departure + pd.Timedelta(seconds=duration_s * a / total)
        sub = replace(
            ctx,
            timings={},
            fractions={},
            on_progress=lambda stage, f: report(k, stage, f),
            cancelled=lambda: stop.is_set() or ctx.cancelled(),
        )
        t0 = time.perf_counter()
        res = analyze(sub, points.lat[keep], points.lon[keep], departure, events, now, eta=eta)
        if not res.get("terrain"):  # a data service hiccup: one more try after a pause
            time.sleep(sections.RETRY_S)
            sub.check()
            res = analyze(sub, points.lat[keep], points.lon[keep], departure, events, now, eta=eta)
        end = res["terrain"]["distanceM"][-1] if res.get("terrain") else hi - lo
        sub.check()
        return dict(lo=lo, k=(hi - lo) / end, core=(a, b), eta=eta, result=res,
                    seconds=round(time.perf_counter() - t0, 1))  # fmt: skip

    # A section mostly waits for data services, and the client keeps to their limits however many
    # sections ask, so the next one starts early.
    try:
        parts = overlapping(section, range(len(cores)), SECTIONS_AT_ONCE)
    finally:
        stop.set()
    out = merge(parts, total, s)
    out["timings"]["screen"] = round(screen_s, 2)
    out["sections"]["mode"] = mode
    out["sections"]["last_mile_km"] = last_km if mode == "last_mile" else None
    out["model_inputs"] = [
        dict(
            lo=p["lo"],
            k=p["k"],
            core=p["core"],
            eta=p["eta"],
            inputs=p["result"].get("model_inputs"),
        )
        for p in parts
        if p["result"].get("model_inputs")
    ]
    ctx.on_progress("done", 1.0)
    return out
