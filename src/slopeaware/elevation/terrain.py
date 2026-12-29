"""Route terrain statistics from a processed profile and its planar geometry."""

import numpy as np

from ..terrain.features import run_bounds
from .processing import GRADE_WINDOWS_M, interval_values, window_grade

GRADE_THRESHOLDS_PCT = (5, 8, 10, 12, 15)
GRADE_BINS_PCT = (-15, -12, -10, -8, -5, -2, 2, 5, 8, 10, 12, 15)
STEEP_PCT = 8.0
SHARP_RADIUS_M = 50.0


def _runs(d, mask):
    starts, ends = run_bounds(mask)
    return [(float(d[a]), float(d[b])) for a, b in zip(starts, ends)]


def _longest(d, mask, grade):
    """Longest run of intervals in mask, with its distance-weighted mean grade."""
    starts, ends = run_bounds(mask)
    if not len(starts):
        return None
    k = np.argmax(d[ends] - d[starts])
    a, b = starts[k], ends[k]
    lengths = np.diff(d)[a:b]
    return {
        "start_m": float(d[a]),
        "end_m": float(d[b]),
        "length_m": float(d[b] - d[a]),
        "mean_grade_pct": float(np.average(grade[a:b], weights=lengths)),
    }


def grade_statistics(d, z, grade, steep_pct=STEEP_PCT):
    """grade holds per-sample values; each interval takes the mean of its two ends."""
    lengths, rise, g = np.diff(d), np.diff(z), interval_values(grade)
    up, down = g > 0, g < 0
    total = d[-1] - d[0]
    edges = np.r_[-np.inf, GRADE_BINS_PCT, np.inf]
    histogram = np.histogram(g, bins=edges, weights=lengths)[0]
    labels = [f"{lo:g} to {hi:g}" for lo, hi in zip(edges[:-1], edges[1:])]
    return {
        "length_m": float(total),
        "start_elevation_m": float(z[0]),
        "end_elevation_m": float(z[-1]),
        "min_elevation_m": float(z.min()),
        "max_elevation_m": float(z.max()),
        "elevation_gain_m": float(rise.clip(min=0).sum()),
        "elevation_loss_m": float((-rise).clip(min=0).sum()),
        "net_grade_pct": float(100 * (z[-1] - z[0]) / total),
        "max_uphill_grade_pct": float(max(grade.max(), 0)),
        "max_uphill_at_m": float(d[grade.argmax()]),
        "max_downhill_grade_pct": float(min(grade.min(), 0)),
        "max_downhill_at_m": float(d[grade.argmin()]),
        "mean_uphill_grade_pct": float(np.average(g[up], weights=lengths[up])) if up.any() else 0.0,
        "mean_downhill_grade_pct": (
            float(np.average(g[down], weights=lengths[down])) if down.any() else 0.0
        ),
        "uphill_distance_m": float(lengths[up].sum()),
        "downhill_distance_m": float(lengths[down].sum()),
        "distance_at_or_above_pct": {
            f"{t:g}": {
                "uphill_m": float(lengths[g >= t].sum()),
                "downhill_m": float(lengths[g <= -t].sum()),
            }
            for t in GRADE_THRESHOLDS_PCT
        },
        "grade_distribution_m": dict(zip(labels, histogram.round(1).tolist())),
        "longest_steep_uphill": _longest(d, g >= steep_pct, g),
        "longest_steep_downhill": _longest(d, g <= -steep_pct, g),
        "steep_threshold_pct": steep_pct,
    }


def compare_windows(d, z, windows=GRADE_WINDOWS_M, steep_pct=STEEP_PCT):
    rows = []
    for w in windows:
        g = window_grade(d, z, w)
        gi = interval_values(g)
        rows.append(
            {
                "window_m": w,
                "max_uphill_grade_pct": float(g.max()),
                "max_downhill_grade_pct": float(g.min()),
                "steep_distance_m": float(np.diff(d)[abs(gi) >= steep_pct].sum()),
                "longest_steep_uphill_m": (_longest(d, gi >= steep_pct, gi) or {}).get(
                    "length_m", 0.0
                ),
                "longest_steep_downhill_m": (_longest(d, gi <= -steep_pct, gi) or {}).get(
                    "length_m", 0.0
                ),
            }
        )
    return rows


def chord_radius(d, x, y, offset_m):
    """Unfiltered signed radius (left turns positive) of the circle through the points offset_m
    behind, at and ahead of each sample. NaN where the offsets leave the route; inf on straights."""
    a, b = d - offset_m, d + offset_m
    x0, y0, x2, y2 = (np.interp(t, d, v) for t in (a, b) for v in (x, y))
    ax, ay, bx, by = x - x0, y - y0, x2 - x, y2 - y
    cross = ax * by - ay * bx
    product = np.hypot(ax, ay) * np.hypot(bx, by) * np.hypot(x2 - x0, y2 - y0)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(np.abs(cross) > 1e-9 * product, product / (2 * cross), np.inf)
    r[(a < d[0]) | (b > d[-1])] = np.nan
    return r


def heading_radius(d, x, y, window_m):
    """Signed radius from the heading change across a window centred on each sample.

    A circular arc gives the same radius for any window inside it. A single polyline vertex
    turns the same angle for every window that contains it, so its radius grows with the window.
    """
    theta = np.unwrap(np.arctan2(np.diff(y), np.diff(x)))
    mid = (d[:-1] + d[1:]) / 2
    a, b = d - window_m / 2, d + window_m / 2
    turn = np.interp(b, mid, theta) - np.interp(a, mid, theta)
    with np.errstate(divide="ignore"):
        r = np.where(np.abs(turn) > 1e-9, window_m / turn, np.inf)
    r[(a < d[0]) | (b > d[-1])] = np.nan
    return r


def reliable_radius(d, x, y, windows_m=(20.0, 40.0), tolerance=0.25, min_run_m=10.0):
    """Radius over the short window where the long window agrees within tolerance for at least
    min_run_m; a window edge cutting through a vertex can agree at isolated points."""
    short, long = (heading_radius(d, x, y, w) for w in windows_m)
    with np.errstate(invalid="ignore"):
        ratio = np.abs(short) / np.abs(long)
    agree = (np.sign(short) == np.sign(long)) & (np.abs(ratio - 1) <= tolerance)
    agree &= np.isfinite(short)
    for a, b in zip(*run_bounds(agree)):
        if d[b - 1] - d[a] < min_run_m:
            agree[a:b] = False
    return np.where(agree, short, np.nan), short, long


def curvature_statistics(d, x, y, grade, sharp_radius_m=SHARP_RADIUS_M, steep_pct=STEEP_PCT):
    radius, short, long = reliable_radius(d, x, y)
    raw = chord_radius(d, x, y, float(np.median(np.diff(d))))
    curved = np.abs(short) < 200
    sharp = np.abs(radius) < sharp_radius_m
    sharp_i = sharp[:-1] & sharp[1:]
    steep_i = abs(interval_values(grade)) >= steep_pct
    lengths = np.diff(d)
    k = np.nanargmin(np.abs(radius)) if np.isfinite(radius).any() else None
    return {
        "method": "heading change over 20 m and 40 m windows; kept where they agree within 25%",
        "min_reliable_radius_m": float(abs(radius[k])) if k is not None else None,
        "min_reliable_radius_at_m": float(d[k]) if k is not None else None,
        "min_raw_radius_m": float(np.nanmin(np.abs(raw))),
        "curve_points": int(curved.sum()),
        "reliable_curve_fraction": float(np.isfinite(radius[curved]).mean())
        if curved.any()
        else 1.0,
        "sharpest_reliable_curves": sharpest_curves(d, radius, count=3, separation_m=100),
        "sharp_radius_m": sharp_radius_m,
        "sharp_distance_m": float(lengths[sharp_i].sum()),
        "steep_on_sharp_distance_m": float(lengths[sharp_i & steep_i].sum()),
        "steep_on_sharp_sections": _runs(d, sharp_i & steep_i),
        "radius_100m_distance_m": float(
            lengths[(np.abs(radius[:-1]) < 100) & (np.abs(radius[1:]) < 100)].sum()
        ),
    }, radius


def sharpest_curves(d, radius, count, separation_m):
    out = []
    for i in np.argsort(np.nan_to_num(np.abs(radius), nan=np.inf)):
        if len(out) == count or not np.isfinite(radius[i]):
            break
        if all(abs(d[i] - o["at_m"]) > separation_m for o in out):
            turn = "left" if radius[i] > 0 else "right"
            out.append({"at_m": float(d[i]), "radius_m": float(abs(radius[i])), "turn": turn})
    return out


def combined_sections(d, grade, radius, length_m=200.0, count=3):
    """Rank route windows by steepness and curvature relative to the model's 8% and 50 m
    thresholds. An ordering aid, not a hazard measure."""
    curvature = np.nan_to_num(SHARP_RADIUS_M / np.abs(radius), nan=0.0, posinf=0.0)
    score = np.abs(grade) / STEEP_PCT * curvature
    out, taken = [], np.zeros(len(d), bool)
    lo, hi = np.searchsorted(d, d), np.searchsorted(d, d + length_m)
    window = np.array([score[a:b].mean() for a, b in zip(lo, hi)])
    window[d + length_m > d[-1]] = -1
    for i in np.argsort(-window):
        if len(out) == count or window[i] <= 0:
            break
        span = slice(lo[i], hi[i])
        if taken[span].any():
            continue
        taken[span] = True
        j = lo[i] + np.argmax(score[span])
        out.append(
            {
                "start_m": float(d[lo[i]]),
                "end_m": float(d[min(hi[i], len(d) - 1)]),
                "score": float(window[i]),
                "max_abs_grade_pct": float(np.abs(grade[span]).max()),
                "min_reliable_radius_m": (
                    float(np.nanmin(np.abs(radius[span])))
                    if np.isfinite(radius[span]).any()
                    else None
                ),
                "peak_at_m": float(d[j]),
            }
        )
    return out
