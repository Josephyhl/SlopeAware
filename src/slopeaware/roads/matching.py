"""Match linear map features (OSM ways, VTrans centerlines) to a sampled route.

Each route sample gets candidate features within a distance and heading tolerance. A Viterbi
pass then prefers staying on one feature and moving between features that share a node, which
keeps a route on its own road where it runs beside a parallel road or crosses an intersection.
"""

from dataclasses import dataclass, field

import numpy as np
from pyproj import Transformer

from ..maps.client import GEOD


@dataclass(frozen=True)
class LineFeature:
    id: str
    lon: tuple
    lat: tuple
    tags: dict = field(default_factory=dict)
    nodes: tuple = ()
    """Node ids at the ends (or all vertices) used for connectivity; empty if unknown."""


@dataclass
class Match:
    feature: np.ndarray
    offset_m: np.ndarray
    heading_diff_deg: np.ndarray
    forward: np.ndarray
    confidence: np.ndarray
    ambiguous: np.ndarray


def _projector(lat0, lon0):
    proj = f"+proj=aeqd +lat_0={lat0} +lon_0={lon0} +datum=WGS84 +units=m"
    return Transformer.from_crs("EPSG:4326", proj, always_xy=True)


def route_headings(x, y):
    """Direction of travel at each sample, from the neighbouring samples, in radians."""
    gx, gy = np.gradient(x), np.gradient(y)
    return np.arctan2(gy, gx)


def _segment_distances(px, py, ax, ay, bx, by):
    """Distance from each point to each segment, and the segment index of the nearest."""
    dx, dy = bx - ax, by - ay
    length2 = np.maximum(dx * dx + dy * dy, 1e-12)
    t = np.clip(((px[:, None] - ax) * dx + (py[:, None] - ay) * dy) / length2, 0, 1)
    gap = np.hypot(px[:, None] - (ax + t * dx), py[:, None] - (ay + t * dy))
    k = gap.argmin(axis=1)
    return gap[np.arange(len(px)), k], np.arctan2(dy, dx)[k]


def match_route(
    lat,
    lon,
    features,
    max_offset_m=15.0,
    max_heading_deg=35.0,
    sigma_m=4.0,
    switch_cost=2.0,
    jump_cost=25.0,
):
    """Feature index per sample (-1 where unmatched) with offset, heading and confidence.

    Confidence is high where the feature lies within 5 m and 15 degrees and no unconnected
    feature is nearly as close, medium within 10 m and 25 degrees, otherwise low. A sample is
    ambiguous when an unconnected feature scores within 1 of the chosen one.
    """
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    to_xy = _projector(float(lat.mean()), float(lon.mean()))
    x, y = to_xy.transform(lon, lat)
    heading = route_headings(x, y)
    n, m = len(lat), len(features)
    if m == 0:
        none = np.full(n, "none", dtype=object)
        return Match(np.full(n, -1), np.full(n, np.nan), np.full(n, np.nan), np.zeros(n, bool),
                     none, np.zeros(n, bool))  # fmt: skip
    cost = np.full((n, m), np.inf)
    offset = np.full((n, m), np.inf)
    turn = np.full((n, m), np.nan)
    fwd = np.zeros((n, m), bool)
    for j, f in enumerate(features):
        fx, fy = to_xy.transform(np.asarray(f.lon, float), np.asarray(f.lat, float))
        fx, fy = np.asarray(fx), np.asarray(fy)
        if len(fx) < 2:
            continue
        near = (x > fx.min() - max_offset_m) & (x < fx.max() + max_offset_m)
        near &= (y > fy.min() - max_offset_m) & (y < fy.max() + max_offset_m)
        if not near.any():
            continue
        idx = np.flatnonzero(near)
        gap, seg = _segment_distances(x[idx], y[idx], fx[:-1], fy[:-1], fx[1:], fy[1:])
        diff = np.angle(np.exp(1j * (heading[idx] - seg)))
        aligned = np.minimum(np.abs(diff), np.pi - np.abs(diff))
        ok = (gap <= max_offset_m) & (np.degrees(aligned) <= max_heading_deg)
        rows = idx[ok]
        offset[rows, j] = gap[ok]
        turn[rows, j] = np.degrees(aligned[ok])
        fwd[rows, j] = np.abs(diff[ok]) < np.pi / 2
        cost[rows, j] = 0.5 * (gap[ok] / sigma_m) ** 2 + (np.degrees(aligned[ok]) / 15.0) ** 2

    connected = np.eye(m, dtype=bool)
    ends = [set(f.nodes) for f in features]
    for a in range(m):
        for b in range(a + 1, m):
            if ends[a] & ends[b]:
                connected[a, b] = connected[b, a] = True
    transition = np.where(np.eye(m, dtype=bool), 0.0, np.where(connected, switch_cost, jump_cost))

    # Viterbi with an extra "unmatched" state at index m.
    unmatched = 8.0
    emit = np.c_[cost, np.full(n, unmatched)]
    trans = np.full((m + 1, m + 1), switch_cost)
    trans[:m, :m] = transition
    trans[m, m] = 0.0
    score = emit[0].copy()
    back = np.zeros((n, m + 1), int)
    for i in range(1, n):
        total = score[:, None] + trans
        back[i] = total.argmin(axis=0)
        score = total.min(axis=0) + emit[i]
    path = np.empty(n, int)
    path[-1] = int(score.argmin())
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    path[path == m] = -1

    rows = np.arange(n)
    chosen = np.where(path >= 0, path, 0)
    off = np.where(path >= 0, offset[rows, chosen], np.nan)
    hd = np.where(path >= 0, turn[rows, chosen], np.nan)
    forward = np.where(path >= 0, fwd[rows, chosen], False)
    rival = cost.copy()
    rival[rows, chosen] = np.inf
    rival[np.where(path[:, None] >= 0, connected[chosen], False)] = np.inf
    best_rival = rival.min(axis=1)
    own = np.where(path >= 0, cost[rows, chosen], np.inf)
    ambiguous = (path >= 0) & (best_rival <= own + 1.0)
    confidence = np.where(
        path < 0,
        "none",
        np.where(
            (off <= 5) & (hd <= 15) & ~ambiguous,
            "high",
            np.where((off <= 10) & (hd <= 25), "medium", "low"),
        ),
    )
    return Match(path, off, hd, forward, confidence, ambiguous)


def intervals(distance_m, values):
    """Runs of equal values as (start_m, end_m, value), split halfway between samples."""
    d = np.asarray(distance_m, float)
    cuts = np.r_[d[0], (d[1:] + d[:-1]) / 2, d[-1]]
    out, start = [], 0
    for i in range(1, len(values) + 1):
        if i == len(values) or values[i] != values[start]:
            out.append((float(cuts[start]), float(cuts[i]), values[start]))
            start = i
    return out


def distance_along(lat, lon, distance_m, plat, plon, max_offset_m=15.0):
    """Route distance of the sample nearest each point, or NaN beyond max_offset_m."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    out = []
    for y, x in zip(plat, plon):
        gap = GEOD.inv(np.full(len(lat), x), np.full(len(lat), y), lon, lat)[2]
        i = gap.argmin()
        out.append(float(distance_m[i]) if gap[i] <= max_offset_m else np.nan)
    return np.array(out)


def match_route_chunked(lat, lon, features, chunk_points=400, max_work=2e9, **kwargs):
    """match_route over route chunks with only nearby features, for long or dense routes.

    Short routes with few candidates run in one piece, exactly as match_route. Viterbi
    restarts at chunk edges, so a feature switch exactly at an edge costs nothing.
    """
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    n, m = len(lat), len(features)
    if n * (m + 1) ** 2 <= max_work:
        return match_route(lat, lon, features, **kwargs)
    pad = kwargs.get("max_offset_m", 15.0) / 111_000 * 2
    boxes = np.array(
        [
            (min(f.lon), min(f.lat), max(f.lon), max(f.lat)) if len(f.lon) else (np.inf,) * 4
            for f in features
        ]
    )
    parts = []
    for start in range(0, n, chunk_points):
        sl = slice(start, min(n, start + chunk_points))
        a, b = lat[sl], lon[sl]
        near = np.flatnonzero(
            (boxes[:, 0] <= b.max() + pad * 2)
            & (boxes[:, 2] >= b.min() - pad * 2)
            & (boxes[:, 1] <= a.max() + pad)
            & (boxes[:, 3] >= a.min() - pad)
        )
        if len(a) < 2:
            prev = parts[-1]
            parts[-1] = Match(*(np.r_[getattr(prev, k), getattr(prev, k)[-1:]] for k in FIELDS))
            continue
        part = match_route(a, b, [features[j] for j in near], **kwargs)
        ids = near[np.maximum(part.feature, 0)] if len(near) else np.full(len(part.feature), -1)
        part.feature = np.where(part.feature >= 0, ids, -1)
        parts.append(part)
    return Match(*(np.concatenate([getattr(p, k) for p in parts]) for k in FIELDS))


FIELDS = ("feature", "offset_m", "heading_diff_deg", "forward", "confidence", "ambiguous")
