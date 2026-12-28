"""Where a long route gets the full analysis: equal sections, mountain roads or the last miles."""

import time

import numpy as np
from scipy.ndimage import median_filter

from ..elevation.dem import sample_corridor, usgs_3dep_sources
from ..maps.client import GeoServiceError

SECTION_M = 40_000.0
RETRY_S = 15.0
SCREEN_M = 50.0
# A 1 km stretch counts as mountainous when it climbs or descends this steeply over 100 m, rises
# this much within 2 km, or turns this tightly; the destination approach is always included.
MOUNTAIN_GRADE_PCT = 8.0
MOUNTAIN_RELIEF_M = 120.0
MOUNTAIN_RADIUS_M = 60.0
APPROACH_M = 3_000.0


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
