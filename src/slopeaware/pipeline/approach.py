"""The final approach: what an analysed route is like over its last kilometres.

Everything is read from the stages' own results; where one of them is missing the summary says
how much of the approach it does not know.
"""

import numpy as np

from ..elevation.terrain import (
    SHARP_RADIUS_M,
    STEEP_PCT,
    grade_statistics,
    sharpest_curves,
)
from ..roads.access import osm_private
from ..roads.features import forward_grade
from ..surface.treated import SALT_G_M2, SEEN
from ..terrain.features import run_bounds
from ..terrain.profile import RoadProfile
from .weather import clean

LENGTHS_M = (1000.0, 3000.0, 5000.0)
JOIN_M = 50.0  # demanding stretches closer together than this are one
STARTS = ("stop", "traffic_signals", "give_way")


def summaries(terrain, road, surface, total, hour=None):
    """A summary of each length, or of the whole route where it is shorter. `hour` is when the
    surface is read if its intervals do not say (`hours` position)."""
    if not terrain or not terrain["distanceM"]:
        return None
    lengths = sorted({min(x, total) for x in LENGTHS_M})
    return clean([_summary(terrain, road, surface, total, x, hour) for x in lengths])


def _summary(terrain, road, surface, total, length, hour):
    start = total - length
    d, z, grade, radius = (
        np.array(terrain[k], float) for k in ("distanceM", "elevationM", "gradePct", "radiusM")
    )
    here = d >= start
    d, z, grade, radius = d[here], z[here], grade[here], radius[here]
    known = [(a, b) for a, b in zip(*run_bounds(np.isfinite(z) & np.isfinite(grade))) if b > a + 1]
    rows = _within(road["intervals"], "start_m", "end_m", start, total) if road else []
    stops = _stops(d, z, known, road["controls"] if road else [], start)
    ground = _terrain(d, z, grade, known)
    states = _states(surface, start, total, hour) if surface else None
    covered = sum(b - a for a, b, _ in rows)

    def without(test):
        return length - covered + sum(b - a for a, b, r in rows if test(r))

    base = next(iter(states.values()))["none"] if states else None
    missing = {
        "elevation": length - (ground["known_m"] if ground else 0.0),
        "road": without(lambda r: r["highway"] is None),
        "material": without(lambda r: r["material"] == "unknown"),
        "surface_state": base["unknown_m"] if base else length,
        "winter_policy": without(lambda r: r["winter"]["winter_maintenance_policy"] is None),
    }
    return {
        "length_m": length,
        "start_m": start,
        "end_m": total,
        "whole_route": length == total,
        "terrain": ground,
        "curves": sharpest_curves(d, radius, count=3, separation_m=100),
        "road": _road(rows) if road else None,
        "stops": stops,
        "surface": states,
        "demanding": _demanding(d, grade, radius, rows, stops),
        # an unsampled remainder below one step is no gap
        "missing": [{"what": k, "distance_m": round(m, 1)} for k, m in missing.items() if m > 6],
    }


def _within(items, start, end, a, b):
    """(start, end, item) of the items between a and b, cut at both."""
    found = [(max(a, i[start]), min(b, i[end]), i) for i in items]
    return [x for x in found if x[1] > x[0]]


def _terrain(d, z, grade, known):
    """Grades and climbing over the samples with elevation."""
    parts = [grade_statistics(d[a:b], z[a:b], grade[a:b]) for a, b in known]
    if not parts:
        return None
    length = sum(p["length_m"] for p in parts)
    up = max(parts, key=lambda p: p["max_uphill_grade_pct"])
    down = min(parts, key=lambda p: p["max_downhill_grade_pct"])
    slope = sum(
        p["mean_uphill_grade_pct"] * p["uphill_distance_m"]
        - p["mean_downhill_grade_pct"] * p["downhill_distance_m"]
        for p in parts
    )
    first, last = known[0][0], known[-1][1] - 1
    return {
        "known_m": length,
        "max_uphill_grade_pct": up["max_uphill_grade_pct"],
        "max_uphill_at_m": up["max_uphill_at_m"],
        "max_downhill_grade_pct": down["max_downhill_grade_pct"],
        "max_downhill_at_m": down["max_downhill_at_m"],
        "mean_abs_grade_pct": slope / length,
        "net_grade_pct": 100 * (z[last] - z[first]) / (d[last] - d[first]),
        "elevation_gain_m": sum(p["elevation_gain_m"] for p in parts),
        "elevation_loss_m": sum(p["elevation_loss_m"] for p in parts),
    }


def _road(rows):
    """Distance by surface and by who maintains it, and every restriction with its source."""
    surfaces, classes, responsibility, restrictions = {}, {}, {}, []

    def restrict(a, b, kind, value, source):
        same = next((x for x in restrictions if x["kind"] == kind and x["value"] == value
                     and x["source"] == source and a - x["end_m"] < 1), None)  # fmt: skip
        if same:
            same["end_m"] = b
        else:
            restrictions.append(
                {"kind": kind, "value": value, "source": source, "start_m": a, "end_m": b}
            )

    for a, b, r in rows:
        kind = (r["surface_type"], r["surface_status"], r["pavement"])
        surfaces[kind] = surfaces.get(kind, 0.0) + b - a
        road = r["highway"], r["service"]
        classes[road] = classes.get(road, 0.0) + b - a
        winter = r["winter"]
        who = winter["responsibility"] or "unknown"
        responsibility[who] = responsibility.get(who, 0.0) + b - a
        if who == "private":
            restrict(a, b, "private", None, winter["responsibility_source"])
        elif osm_private(r, r["highway"]):
            restrict(a, b, "private", r["service"] or r["access"] or r["highway"], "osm")
        if winter["seasonal_closure"]:
            basis = winter["seasonal_closure_basis"]
            restrict(a, b, "seasonal_closure", basis, winter["seasonal_closure_source"])
        for c in r["conditional_restrictions"]:
            restrict(a, b, "conditional", f"{c['key']}={c['value']} @ {c['condition']}", "osm")
    return {
        "surfaces": [
            {"type": t, "status": s, "pavement": p, "distance_m": m}
            for (t, s, p), m in sorted(surfaces.items(), key=lambda x: -x[1])
        ],
        "unpaved_m": sum(m for (_, _, p), m in surfaces.items() if p == "unpaved"),
        "classes": [
            {"highway": h, "service": s, "distance_m": m}
            for (h, s), m in sorted(classes.items(), key=lambda x: -x[1])
        ],
        "responsibility_m": responsibility,
        "restrictions": restrictions,
    }


def _stops(d, z, known, controls, start):
    """Mapped stops with the grade over the next 10 m, as the model's uphill stops count it."""
    out = []
    for c in controls:
        x = c["at_m"]
        if x < start or c["kind"] not in STARTS or c["applies_to_travel_direction"] is False:
            continue
        run = next(((a, b) for a, b in known if d[a] <= x < d[b - 1]), None)
        ahead = None
        if run:
            a, b = run
            ahead = forward_grade(RoadProfile(d[a:b] - d[a], z[a:b]), x - d[a])
        out.append(
            {
                "at_m": x,
                "kind": c["kind"],
                "grade_ahead_pct": ahead,
                "hill_start": ahead is not None and ahead > 0,
            }
        )
    return out


def _states(surface, start, total, hour):
    """Range of the reconstructed surface per provider and maintenance scenario, each interval
    at the hour the trip reaches it."""
    rows = _within(surface["intervals"], "startM", "endM", start, total)
    out = {}
    for provider in ("open_meteo", "nws"):
        runs = [
            (a, b, i.get("hour", hour), surface["runs"].get(str(i["unit"]), {}).get(provider))
            for a, b, i in rows
        ]
        names = next((r.keys() for *_, r in runs if r), None)
        if names is None:
            continue
        names = sorted(n for n in names if n.partition(SEEN)[0] not in SALT_G_M2)
        out[provider] = {n: _range(surface["conditions"], runs, n) for n in names}
        usual = [
            (a, b, h, r and {"typical": r[i.get("treatment") or "none"]})
            for (a, b, h, r), (*_, i) in zip(runs, rows)
        ]
        out[provider]["typical"] = _range(surface["conditions"], usual, "typical")
    return out or None


def _range(conditions, runs, scenario):
    keys = {"snow_cm": "snowCm", "ice_mm": "iceMm", "water_mm": "waterMm",
            "temperature_c": "temperatureC"}  # fmt: skip
    values, share, unknown = {k: [] for k in keys}, {}, 0.0
    for a, b, hour, run in runs:
        r = run[scenario] if run and hour is not None else None
        name = conditions[r["condition"][hour]] if r else "unknown"
        if name == "unknown":
            unknown += b - a
            continue
        share[name] = share.get(name, 0.0) + b - a
        for k, column in keys.items():
            if r[column][hour] is not None:
                values[k].append(r[column][hour])
    return {k: [min(v), max(v)] if v else None for k, v in values.items()} | {
        "conditions_m": share,
        "unknown_m": unknown,
    }


def _demanding(d, grade, radius, rows, stops):
    """Stretches at or over the analysis' own steep and sharp thresholds, and what adds to them."""
    with np.errstate(invalid="ignore"):
        steep, sharp = np.abs(grade) >= STEEP_PCT, np.abs(radius) < SHARP_RADIUS_M
    spans = []
    for a, b in zip(*run_bounds(steep | sharp)):
        if spans and d[a] - d[spans[-1][1] - 1] < JOIN_M:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    out = []
    for a, b in spans:
        g, r, factors = grade[a:b], radius[a:b], []
        if (g >= STEEP_PCT).any():
            factors.append({"kind": "steep_uphill", "value": float(np.nanmax(g))})
        if (g <= -STEEP_PCT).any():
            factors.append({"kind": "steep_downhill", "value": float(np.nanmin(g))})
        if sharp[a:b].any():
            k = int(np.nanargmin(np.abs(r)))
            turn = "left" if r[k] > 0 else "right"
            factors.append({"kind": "sharp_curve", "value": float(abs(r[k])), "turn": turn})
        lo, hi = float(d[max(a - 1, 0)]), float(d[min(b, len(d) - 1)])
        for kind in dict.fromkeys(
            r["surface_type"] for s, e, r in rows
            if s < hi and e > lo and r["pavement"] != "paved"
        ):  # fmt: skip
            factors.append({"kind": "surface", "value": kind})
        if any(s["hill_start"] and lo <= s["at_m"] <= hi for s in stops):
            factors.append({"kind": "hill_start", "value": None})
        out.append({"start_m": lo, "end_m": hi, "factors": factors})
    return out
