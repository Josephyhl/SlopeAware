"""Merge the analyses of a route's sections into one fixture in route distance."""

import numpy as np
import pandas as pd

from . import approach
from .sections import SCREEN_M, at

MAX_SAMPLES = 20_000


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
        "pavement": None, "pavement_source": "not analysed", "surface_type": "unknown",
        "surface_status": "unknown", "vtrans_surface": None, "tracktype": None,
        "smoothness": None, "width_m": None, "lanes": None,
        "speed_limit_mph": None, "speed_limit_source": "not analysed",
        "access": None, "access_source": "not analysed", "oneway": None,
        "oneway_source": "not analysed", "service": None, "bridge": False, "tunnel": False,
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
    """Keep the steepest sample of at most `limit` blocks, and the tightest of each sharp curve,
    so that neither peaks nor curves get lost."""
    n = len(t["distanceM"])
    k = int(np.ceil(n / limit))
    if k <= 1:
        return t
    g = np.abs(np.nan_to_num(np.array(t["gradePct"], float)))
    r = np.abs(np.array(t["radiusM"], float))
    r = np.where(r < approach.SHARP_RADIUS_M, r, np.inf)
    blocks = [slice(i, i + k) for i in range(0, n, k)]
    keep = [b.start + int(np.argmax(g[b])) for b in blocks]
    keep += [b.start + int(np.argmin(r[b])) for b in blocks if np.isfinite(r[b]).any()]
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


MISSING = {
    "road_network": "road data",
    "roads": "road data",
    "weather": "weather",
    "surface": "surface states",
    "model": "model inputs",
}


def incomplete(parts):
    """Stretches with terrain but without model inputs, and what they lack."""
    out = []
    for p in parts:
        res = p["result"]
        if res.get("terrain") and not res.get("model_inputs"):
            lacks = next((v for k, v in MISSING.items() if k in res["errors"]), "model inputs")
            reason = f"No {lacks} here: a data service or a calculation failed. Terrain is shown."
            out.append({"start_m": p["core"][0], "end_m": p["core"][1], "reason": reason})
    return out


def arrival_hour(surface, time):
    """Position in the surface's hours of the hour that holds `time`."""
    hour = pd.Timestamp(time).floor("h").isoformat()
    return surface["hours"].index(hour) if hour in surface["hours"] else None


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
            hour = arrival_hour(sf, p["eta"])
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
        "approach": approach.summaries(terrain, road, surface, total),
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
            ],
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
            "incomplete": incomplete(parts),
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
