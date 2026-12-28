"""Routes up to 500 km: section the route, analyse the chosen sections, merge their fixtures.

Each section is a full analysis (`run.analyze`) of at most SECTION_M plus PAD_M of context on
both sides, read at its estimated arrival time. Only the samples, intervals and model windows
whose middle lies inside a section's core are kept, so nothing is counted twice. Sections that a
mode skips keep a coarse 3DEP terrain profile and are reported as basic analysis only.
"""

import re
import time
from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.ndimage import median_filter

from ..elevation.dem import sample_corridor, usgs_3dep_sources
from ..maps.client import GeoServiceError
from ..maps.route import RoutePoints
from .run import Context, analyze
from .wording import describe

SINGLE_M = 50_000.0  # routes up to this length run as one analysis in full mode
SECTION_M = 40_000.0
PAD_M = 1_000.0
RETRY_S = 15.0
MAX_M = 500_000.0
LAST_MILE_KM = (1, 3, 5, 10)
SCREEN_M = 50.0
MAX_SAMPLES = 20_000
# A 1 km stretch counts as mountainous when it climbs or descends this steeply over 100 m, rises
# this much within 2 km, or turns this tightly; the destination approach is always included.
MOUNTAIN_GRADE_PCT = 8.0
MOUNTAIN_RELIEF_M = 120.0
MOUNTAIN_RADIUS_M = 60.0
APPROACH_M = 3_000.0
MODES = ("full", "mountain", "last_mile")


def _runs(flags, step):
    """[start, end) distance runs of consecutive True bins."""
    out, start = [], None
    for i, f in enumerate([*flags, False]):
        if f and start is None:
            start = i
        if not f and start is not None:
            out.append((start * step, i * step))
            start = None
    return out


def split(a, b, size=None):
    n = max(1, int(np.ceil((b - a) / (size or SECTION_M))))
    cuts = np.linspace(a, b, n + 1)
    return [(float(p), float(q)) for p, q in zip(cuts[:-1], cuts[1:])]


def screen(ctx, points):
    """Coarse profile every SCREEN_M from 1/3 arc-second 3DEP: elevation, grade and turn radius."""
    p = points.resample(SCREEN_M)
    d = p.distance_m
    z = np.full(len(d), np.nan)
    for a, b in split(0.0, float(d[-1])):
        i = np.flatnonzero((d >= a) & (d <= b))
        lat, lon = p.lat[i], p.lon[i]
        box = (lon.min() - 0.002, lat.min() - 0.002, lon.max() + 0.002, lat.max() + 0.002)
        for attempt in range(2):
            try:
                sources = usgs_3dep_sources(ctx.client, box, products=("13",))
                z[i] = sample_corridor(lon, lat, sources, ctx.dem_cache,
                                       workers=ctx.workers).elevation_m  # fmt: skip
                break
            except GeoServiceError:  # left unknown, so that stretch gets the full analysis
                if attempt == 0:
                    time.sleep(RETRY_S)
        ctx.check()
    ok = np.isfinite(z)
    z = np.interp(d, d[ok], z[ok]) if ok.any() else z
    grade = 100 * np.gradient(z, d)
    # Bare-earth samples dip under bridges and overpasses; a 250 m median keeps the displayed
    # basic profile free of those spikes, while the raw grade still flags sections generously.
    zs = median_filter(z, size=5, mode="nearest") if ok.any() else z
    f = p.frame()
    heading = np.unwrap(np.arctan2(np.gradient(f.y_m.to_numpy()), np.gradient(f.x_m.to_numpy())))
    turn = np.abs(heading[3:] - heading[:-3])
    radius = np.full(len(d), np.inf)
    radius[1:-2] = np.where(turn > 1e-3, (d[3:] - d[:-3]) / np.maximum(turn, 1e-3), np.inf)
    return dict(d=d, z=z, grade=grade, radius=radius, z_smooth=zs, unknown=~ok,
                grade_smooth=100 * np.gradient(zs, d), filled=float(1 - ok.mean()))  # fmt: skip


def mountain_cores(s, total):
    """Sections worth a full analysis: steep, high-relief or tightly curved stretches, the
    destination approach, each with 1 km either side; gaps under 2 km are closed."""
    d, step = s["d"], 1000.0
    n = int(np.ceil(total / step))
    flags = np.zeros(n, bool)
    for k in range(n):
        m = (d >= k * step) & (d < (k + 1) * step)
        near = (d >= (k - 0.5) * step) & (d < (k + 1.5) * step)
        if not m.any():
            continue
        flags[k] = (
            s.get("unknown", np.zeros(len(d), bool))[m].any()
            or np.abs(s["grade"][m]).max() >= MOUNTAIN_GRADE_PCT
            or np.ptp(s["z"][near]) >= MOUNTAIN_RELIEF_M
            or s["radius"][m].min() <= MOUNTAIN_RADIUS_M
        )
    flags[int((total - APPROACH_M) // step) :] = True
    grown = flags.copy()
    grown[1:] |= flags[:-1]
    grown[:-1] |= flags[1:]
    runs = _runs(grown, step)
    merged = []
    for a, b in runs:
        if merged and a - merged[-1][1] < 2 * step:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return [c for a, b in merged for c in split(a, min(b, total))]


def plan(total, mode, last_km=5, s=None):
    if mode == "last_mile":
        return [(max(0.0, total - 1000.0 * last_km), total)]
    if mode == "mountain":
        return mountain_cores(s, total)
    return split(0.0, total)


def at(p, x):
    """Route distance of a section-local distance; `k` absorbs the few metres by which a
    section's own resampling differs from the route's."""
    return p["lo"] + p.get("k", 1.0) * np.asarray(x, float)


def _clip(items, p, start="start_m", end="end_m"):
    """Items of one section whose middle lies in the core [a, b), in route distance."""
    a, b = p["core"]
    out = []
    for it in items:
        s, e = float(at(p, it[start])), float(at(p, it[end]))
        if a <= (s + e) / 2 < b or (s + e) / 2 == b:
            out.append(it | {start: s, end: e})
    return out


def _basic_road(a, b):
    """A placeholder road interval for a stretch analysed with terrain only."""
    return {
        "start_m": a, "end_m": b, "osm_way": None, "osm_confidence": "none",
        "vtrans_confidence": "none", "highway": None, "name": None, "ref": None,
        "surface_tag": None, "material": "unknown", "material_source": "not analysed",
        "pavement": None, "pavement_source": "not analysed", "smoothness": None, "width_m": None,
        "lanes": None, "speed_limit_mph": None, "speed_limit_source": "not analysed",
        "access": None, "access_source": "not analysed", "oneway": None,
        "oneway_source": "not analysed", "bridge": False, "tunnel": False,
        "conditional_restrictions": [], "jurisdiction": None, "basic_only": True,
        "winter": {"responsibility": None, "responsibility_source": "not analysed",
                   "winter_maintenance_policy": None, "policy_source": "not analysed",
                   "policy_basis": "This stretch was not analysed in detail in this mode.",
                   "snow_priority": None, "snow_priority_label": None,
                   "snow_priority_source": "not analysed", "snow_priority_confidence": None,
                   "snow_priority_basis": None, "plowing_events": None, "treatment_events": None,
                   "events_source": "unknown", "seasonal_closure": None,
                   "seasonal_closure_source": "unknown", "seasonal_closure_basis": None},
    }  # fmt: skip


def _decimate(t, limit=MAX_SAMPLES):
    """Keep at most `limit` samples, each block's steepest, so grade peaks survive."""
    n = len(t["distanceM"])
    k = int(np.ceil(n / limit))
    if k <= 1:
        return t
    g = np.abs(np.nan_to_num(np.array(t["gradePct"], float)))
    keep = [i + int(np.argmax(g[i : i + k])) for i in range(0, n, k)]
    keep = sorted({0, *keep, n - 1})
    return t | {key: [t[key][i] for i in keep] for key in
                ("distanceM", "elevationM", "rawElevationM", "gradePct", "radiusM")}  # fmt: skip


def _weighted(dicts, weights):
    """Distance-weighted average of nested share dictionaries."""
    out = {}
    total = sum(weights) or 1.0
    for dct, w in zip(dicts, weights):
        for k, v in dct.items():
            if isinstance(v, dict):
                out.setdefault(k, {})
                for kk, vv in v.items():
                    out[k][kk] = out[k].get(kk, 0.0) + w * vv / total
    return {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in out.items()}


def merge(parts, total, s=None):
    """One result in the shape `run.analyze` returns, from analysed sections and the screen."""
    parts = sorted(parts, key=lambda p: p["core"][0])
    done = [p for p in parts if p["result"].get("terrain")]
    cover = [(p["core"][0], p["core"][1]) for p in done]
    gaps, pos = [], 0.0
    for a, b in cover:
        if a > pos + 1:
            gaps.append((pos, a))
        pos = max(pos, b)
    if total > pos + 1:
        gaps.append((pos, total))

    keys = ("distanceM", "elevationM", "rawElevationM", "gradePct", "radiusM")
    terrain = {k: [] for k in keys}
    pieces = []
    for p in done:
        t, (a, b) = p["result"]["terrain"], p["core"]
        d = at(p, t["distanceM"])
        m = (d >= a) & ((d < b) | (b >= total))
        pieces.append((a, {k: [x for x, keep in zip(t[k], m) if keep] for k in keys}, d[m]))
    for a, b in gaps:
        if s is None:
            continue
        m = (s["d"] >= a) & (s["d"] < b)
        z = [round(float(v), 2) for v in s.get("z_smooth", s["z"])[m]]
        raw = [round(float(v), 2) for v in s["z"][m]]
        r = [None if not np.isfinite(v) else round(float(v), 1) for v in s["radius"][m]]
        g = [round(float(v), 2) for v in s.get("grade_smooth", s["grade"])[m]]
        pieces.append((a, dict(zip(keys, ([], z, raw, g, r), strict=True)), s["d"][m]))
    for _, piece, d in sorted(pieces, key=lambda x: x[0]):
        piece["distanceM"] = [round(float(v), 2) for v in d]
        for k in keys:
            terrain[k] += piece[k]
    first = done[0]["result"] if done else None
    structures = [x for p in done for x in _clip(p["result"]["terrain"]["structures"], p)]
    terrain_fx = _decimate(terrain) | {
        "structures": structures,
        "provenance": (first["terrain"]["provenance"] if first else {})
        | {"sections": len(done), "basicSampleSpacingM": SCREEN_M if gaps else None},
    }

    road = None
    if any(p["result"].get("road") for p in done):
        intervals, controls, weights, cov, quality = [], [], [], [], []
        for p in done:
            r, (a, b) = p["result"].get("road"), p["core"]
            if not r:
                intervals.append(_basic_road(a, b))
                continue
            intervals += _clip(r["intervals"], p)
            controls += [c | {"at_m": float(at(p, c["at_m"]))} for c in r["controls"]
                         if a <= at(p, c["at_m"]) < b]  # fmt: skip
            weights.append(b - a)
            cov.append(r["coverage"])
            quality.append(r["matchQuality"])
        intervals += [_basic_road(a, b) for a, b in gaps]
        intervals.sort(key=lambda r: r["start_m"])
        for prev, nxt in zip(intervals, intervals[1:]):  # close rounding gaps between sections
            nxt["start_m"] = prev["end_m"]
        intervals[-1]["end_m"] = total
        base = next(p["result"]["road"] for p in done if p["result"].get("road"))
        road = base | {
            "intervals": intervals,
            "controls": controls,
            "coverage": _weighted(cov, weights),
            "matchQuality": _weighted(quality, weights),
        }

    weather, surface, unit_base, hours = None, None, 0, None
    wparts = [p for p in done if p["result"].get("weather")]
    if wparts:
        locations = []
        for p in wparts:
            for loc in p["result"]["weather"]["locations"]:
                x = float(at(p, loc["distanceM"]))
                if p["core"][0] <= x <= p["core"][1]:
                    locations.append(loc | {"distanceM": x})
        weather = wparts[0]["result"]["weather"] | {"locations": _pick(locations, total)}
    sparts = [p for p in done if p["result"].get("surface")]
    if sparts:
        hours = sparts[0]["result"]["surface"]["hours"]
        units, intervals, runs = [], [], {}
        for p in sparts:
            sf = p["result"]["surface"]
            if sf["hours"] != hours:
                continue
            eta = pd.Timestamp(p["eta"]).floor("h").isoformat()
            hour = hours.index(eta) if eta in hours else None
            idx = {u["id"]: unit_base + n for n, u in enumerate(sf["units"])}
            units += [u | {"id": idx[u["id"]]} for u in sf["units"]]
            runs |= {str(idx[int(k)]): v for k, v in sf["runs"].items()}
            moved = [i | {"unit": idx[i["unit"]], "hour": hour} for i in sf["intervals"]]
            intervals += _clip(moved, p, "startM", "endM")
            unit_base += len(sf["units"])
        intervals += [{"startM": a, "endM": b, "unit": -1, "bridge": False, "hour": None}
                      for a, b in gaps]  # fmt: skip
        intervals.sort(key=lambda i: i["startM"])
        for prev, nxt in zip(intervals, intervals[1:]):
            nxt["startM"] = prev["endM"]
        intervals[-1]["endM"] = total
        surface = sparts[0]["result"]["surface"] | {
            "units": units,
            "intervals": intervals,
            "runs": runs,
        }

    z = np.array([np.nan if v is None else v for v in terrain["elevationM"]], float)
    gr = np.array([np.nan if v is None else v for v in terrain["gradePct"]], float)
    dd = np.array(terrain["distanceM"], float)
    focus = {}
    if len(dd):
        focus = {
            "Start": 0.0,
            "Highest point": float(dd[np.nanargmax(z)]),
            "Steepest climb": float(dd[np.nanargmax(gr)]),
            "Steepest descent": float(dd[np.nanargmin(gr)]),
            "Destination": float(total),
        }
    errors = {}
    for p in parts:
        for k, v in p["result"].get("errors", {}).items():
            a, b = p["core"]
            errors[k] = (errors.get(k, "") + f" km {a / 1000:.0f}–{b / 1000:.0f}: {v}").strip()
    timings = {}
    for p in parts:
        for k, v in p["result"].get("timings", {}).items():
            timings[k] = round(timings.get(k, 0.0) + v, 2)
    availability = _availability(done, gaps, total)
    analysed = sum(b - a for a, b in cover)
    return {
        "terrain": terrain_fx if terrain["distanceM"] else None,
        "road": road,
        "weather": weather,
        "surface": surface,
        "focus": focus,
        "availability": availability,
        "errors": errors,
        "timings": timings,
        "points": len(terrain["distanceM"]),
        "sections": {
            "distance_m": total,
            "analysed_m": analysed,
            "analysed": [
                {
                    "start_m": p["core"][0],
                    "end_m": p["core"][1],
                    "eta_utc": str(p["eta"]),
                    "ok": p in done,
                    "seconds": p["seconds"],
                }
                for p in parts
            ],  # fmt: skip
            "basic": [
                {
                    "start_m": a,
                    "end_m": b,
                    "failed": any(
                        p not in done and p["core"][0] < b and p["core"][1] > a for p in parts
                    ),
                }
                for a, b in gaps
            ],
        },
    }


def _pick(locations, total):
    """Weather places for the whole trip: start, destination and up to six places between."""
    if len(locations) <= 8:
        return locations
    ends = [locations[0], locations[-1]]
    inner = locations[1:-1]
    step = max(1, len(inner) // 6)
    return [ends[0], *inner[::step][:6], ends[1]]


def _availability(done, gaps, total):
    out = {}
    for stage in ("terrain", "roads", "weather", "surface", "model"):
        items = [p["result"]["availability"].get(stage) for p in done]
        items = [i for i in items if i]
        if not items:
            continue
        merged = {}
        for k in items[0]:
            vals = [i.get(k) for i in items]
            if all(isinstance(v, bool) for v in vals):
                merged[k] = any(vals)
            elif all(isinstance(v, int | float) for v in vals):
                merged[k] = (sum(vals) if isinstance(vals[0], int) else
                             round(float(np.mean(vals)), 4))  # fmt: skip
            else:
                merged[k] = vals[0]
        out[stage] = merged
    out["sections"] = {"analysed": len(done), "basic_only": len(gaps), "distance_m": total}
    return out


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
        res["sections"] = {
            "distance_m": total, "analysed_m": total, "basic": [],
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
        s = screen(ctx, points)
    screen_s = time.perf_counter() - start
    cores = plan(total, mode, last_km, s)
    parts = []
    for k, (a, b) in enumerate(cores):
        lo, hi = max(0.0, a - PAD_M), min(total, b + PAD_M)
        keep = (d >= lo) & (d <= hi)
        eta = departure + pd.Timedelta(seconds=duration_s * a / total)
        sub = replace(
            ctx,
            timings={},
            on_progress=lambda stage, f, k=k: ctx.on_progress(stage, (k + f) / len(cores)),
        )
        t0 = time.perf_counter()
        res = analyze(sub, points.lat[keep], points.lon[keep], departure, events, now, eta=eta)
        if not res.get("terrain"):  # a data service hiccup: one more try after a pause
            time.sleep(RETRY_S)
            ctx.check()
            res = analyze(sub, points.lat[keep], points.lon[keep], departure, events, now, eta=eta)
        end = res["terrain"]["distanceM"][-1] if res.get("terrain") else hi - lo
        parts.append(dict(lo=lo, k=(hi - lo) / end, core=(a, b), eta=eta, result=res,
                          seconds=round(time.perf_counter() - t0, 1)))  # fmt: skip
        ctx.check()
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
        )  # fmt: skip
        for p in parts
        if p["result"].get("model_inputs")
    ]
    ctx.on_progress("done", 1.0)
    return out


CLASSES = {
    "supported": "Model supported",
    "limited": "Limited confidence",
    "outside": "Outside model domain",
    "insufficient": "Insufficient data",
    "basic": "Basic analysis only",
}
BASIC_REASON = "Not analysed in detail in this mode; terrain only"
FAILED_REASON = (
    "The full analysis failed here because a data service did not respond; "
    "nothing is known about this stretch beyond any terrain shown. Try again later."
)


def _key(a, b):
    return f"km {a / 1000:.1f}–{b / 1000:.1f}"


def _section_windows(part, total):
    """The part's windows that reach into its core, in route distance and cut at the core's
    ends, so neighbouring sections tile the route without overlap. A cut window keeps the value
    of the whole window it came from."""
    a, b = part["core"]
    out = []
    for w in part["inputs"]["windows"]:
        s, e = max(a, float(at(part, w.start_m))), min(b, float(at(part, w.end_m)))
        if e - s > 1.0:
            where = {k: float(at(part, v)) for k, v in w.info.get("at_m", {}).items()}
            out.append(replace(w, start_m=s, end_m=e, info=w.info | {"at_m": where}))
    return out


def estimate(parts, vehicles, provider, total, basic=()):
    """Frozen-model estimates over every analysed section, with section coverage.

    Window values are never combined beyond the frozen release's own route bounds (largest
    window value to the capped sum), and only when every part of the route is supported.
    """
    from ..ml import frozen

    outs = []
    for p in parts:
        wins = _section_windows(p, total)
        if not wins:
            continue
        rows = p["inputs"]["rows"]
        rows = rows[rows.index.get_level_values("window").isin({w.index for w in wins})]
        outs.append(frozen.estimate(rows, wins, vehicles, provider))
    if not outs:
        raise ValueError("No analysed section has model inputs")
    why = {True: FAILED_REASON, False: BASIC_REASON}
    basic = [(float(g["start_m"]), float(g["end_m"]), why[bool(g.get("failed"))]) for g in basic]
    if len(outs) == 1 and not basic:
        out = outs[0]
    else:
        out = outs[0] | {
            "windows": [w for o in outs for w in o["windows"]],
            "inference_s": round(sum(o["inference_s"] for o in outs), 4),
            "results": [
                _combine([o["results"][n] for o in outs], total, basic)
                for n in range(len(vehicles))
            ],
        }
    for r in out["results"]:
        for s in r["scenarios"]:
            for reason in s["reasons"]:
                reason["text"] = describe(reason)
            s["coverage"] = coverage(s, total, basic)
    return out


def _combine(results, total, basic):
    from ..ml import frozen

    scenarios = []
    for name in [s["scenario"] for s in results[0]["scenarios"]]:
        ss = [next(x for x in r["scenarios"] if x["scenario"] == name) for r in results]
        values = [w for s in ss for w in s["window_values"]]
        status = frozen.worst([s["status"] for s in ss])
        whole = all(s["lower"] is not None for s in ss) and not basic
        reasons = {}
        for s in ss:
            for r in s["reasons"]:
                k = (r["status"], r["message"])
                reasons.setdefault(k, r | {"where": []})["where"] += r["where"].split(", ")
        merged = sorted(reasons.values(), key=lambda r: -frozen.STATUSES.index(r["status"]))
        merged = [r | {"where": ", ".join(dict.fromkeys(r["where"]))} for r in merged]
        usable = [w for w in values if w["value"] is not None]
        excluded = [
            {"start_m": w["start_m"], "end_m": w["end_m"],
             "reasons": [describe(r) for r in merged if r["status"] in frozen.BLOCKING
                         and _key(w["start_m"], w["end_m"]) in r["where"].split(", ")]}
            for w in values if w["value"] is None
        ] + [{"start_m": a, "end_m": b, "reasons": [why]} for a, b, why in basic]  # fmt: skip
        covered = sum(w["end_m"] - w["start_m"] for w in usable)
        if basic and status not in frozen.BLOCKING:
            status = "insufficient"
        scenarios.append(
            {
                "scenario": name,
                "status": status,
                "lower": max(s["lower"] for s in ss) if whole else None,
                "upper": min(1.0, sum(s["upper"] for s in ss)) if whole else None,
                "windows": len(values),
                "window_status": {
                    k: sum(s["window_status"].get(k, 0) for s in ss) for k in frozen.STATUSES
                },
                "window_values": values,
                "partial": None
                if whole or not usable
                else {
                    "lower": max(w["value"] for w in usable),
                    "upper": min(1.0, sum(w["value"] for w in usable)),
                    "covered_m": covered,
                    "covered_share": round(covered / total, 3),
                    "excluded": excluded,
                },
                "completeness": min(s["completeness"] for s in ss),
                "smoothing_spread": max(s["smoothing_spread"] for s in ss),
                "reasons": merged,
            }
        )
    preset = [s for s in scenarios if s["scenario"] != "custom"]
    ok = [s for s in preset if s["lower"] is not None]
    return {
        "vehicle": results[0]["vehicle"],
        "scenarios": scenarios,
        "maintenance_range": {
            "lower": min(s["lower"] for s in ok) if ok else None,
            "upper": max(s["upper"] for s in ok) if ok else None,
            "included": [s["scenario"] for s in ok],
            "excluded": [s["scenario"] for s in preset if s["lower"] is None],
        },
    }


AT_KM = re.compile(r" at km [\d.]+")


def coverage(scenario, total, basic=()):
    """Distance in each section class and the sections themselves, with plain reasons."""
    from ..ml.frozen import BLOCKING

    reasons = scenario["reasons"]
    items = []
    for w in scenario["window_values"]:
        k = _key(w["start_m"], w["end_m"])
        if w["value"] is None and w["status"] not in BLOCKING:  # blocked for the whole route
            c = "outside"
            why = [r for r in reasons if r["where"] == "route" and r["status"] in BLOCKING]
        else:
            c = w["status"]
            why = [r for r in reasons if r["status"] == c and k in r["where"].split(", ")]
        # The section gives the place, so its reasons drop "at km" and repeat once.
        items.append([w["start_m"], w["end_m"], c, [AT_KM.sub("", describe(r)) for r in why]])
    items += [[a, b, "basic", [why]] for a, b, why in basic]
    items.sort(key=lambda x: x[0])
    sections = []
    for a, b, c, why in items:
        last = sections[-1] if sections else None
        if last and last["class"] == c and a - last["end_m"] < 1:
            last["end_m"] = b
            last["reasons"] = list(dict.fromkeys(last["reasons"] + why))[:4]
        else:
            sections.append({"start_m": a, "end_m": b, "class": c, "label": CLASSES[c],
                             "reasons": list(dict.fromkeys(why))[:4]})  # fmt: skip
    dist = {c: 0.0 for c in CLASSES}
    for s in sections:
        dist[s["class"]] += s["end_m"] - s["start_m"]
    return {
        "distance_m": total,
        "classes": {
            c: {"label": CLASSES[c], "m": round(m, 1), "share": round(m / total, 4)}
            for c, m in dist.items()
        },  # fmt: skip
        "sections": sections,
    }


def speed(parts, cruise_kmh, driver, total):
    """The modelled speed along every analysed section, joined in route distance."""
    from .model import route_speed

    d, v, stops, summaries = [], [], [], []
    slow_m = core_m = 0.0
    for p in parts:
        out = route_speed(p["inputs"]["source"], cruise_kmh, driver)
        x = at(p, out.pop("distance_m"))
        y = np.asarray(out.pop("local_kmh"))
        a, b = p["core"]
        m = (x >= a) & ((x < b) | (b >= total))
        d.append(x[m])
        v.append(y[m])
        # Slowed share over core distance only, so each section counts by its own length and
        # its pads (the neighbours' cores) are not counted twice.
        step = np.diff(x[m])
        slow_m += step[(y[m][1:] + y[m][:-1]) / 2 < 0.9 * cruise_kmh].sum()
        core_m += step.sum()
        stops += [float(at(p, s)) for s in out.pop("stops_m") if a <= at(p, s) < b]
        summaries.append(out)
    out = summaries[0] | {
        "min_local_speed_mps": min(s["min_local_speed_mps"] for s in summaries),
        "slowed_distance_ratio": float(slow_m / core_m)
        if len(summaries) > 1 and core_m
        else summaries[0]["slowed_distance_ratio"],
    }
    return out | {"distance_m": np.concatenate(d), "local_kmh": np.concatenate(v), "stops_m": stops}
