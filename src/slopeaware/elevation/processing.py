"""Turn sampled DEM elevations into a road profile: gaps, spikes, smoothing and grades."""

import numpy as np

from ..terrain.features import run_bounds
from .structures import merge_spans

GRADE_WINDOWS_M = (10, 20, 30, 50, 100)


class ElevationGapError(ValueError):
    pass


def _spans(d, half_width_m):
    return np.searchsorted(d, d - half_width_m), np.searchsorted(d, d + half_width_m, "right")


def check_distance(d):
    d = np.asarray(d, float)
    if len(d) < 2 or not np.all(np.isfinite(d)) or np.any(np.diff(d) <= 0):
        raise ValueError("Distances must be finite, strictly increasing and at least two")
    return d


def fill_gaps(d, z, max_gap_m=25.0):
    """Linearly bridge short runs of missing values; longer runs are an error, not a guess."""
    d, z = check_distance(d), np.asarray(z, float)
    missing = ~np.isfinite(z)
    if missing.all():
        raise ElevationGapError("No elevation values")
    for a, b in zip(*run_bounds(missing)):
        span = d[min(b, len(d) - 1)] - d[max(a - 1, 0)]
        if span > max_gap_m:
            raise ElevationGapError(
                f"Missing elevation from {d[a]:.0f} to {d[b - 1]:.0f} m ({span:.0f} m gap)"
            )
    filled = z.copy()
    filled[missing] = np.interp(d[missing], d[~missing], z[~missing])
    return filled, missing


def _long_gaps(d, z, max_gap_m):
    """[start, end) sample runs without a value that `fill_gaps` would refuse to bridge."""
    runs = zip(*run_bounds(~np.isfinite(z)))
    return [(a, b) for a, b in runs if d[min(b, len(d) - 1)] - d[max(a - 1, 0)] > max_gap_m]


def rolling_median(d, z, half_width_m):
    lo, hi = _spans(d, half_width_m)
    return np.array([np.median(z[a:b]) for a, b in zip(lo, hi)])


def despike(d, z, half_width_m=12.5, threshold_m=1.0):
    """Replace isolated values that sit more than threshold_m off the local median."""
    spikes = np.abs(z - rolling_median(d, z, half_width_m)) > threshold_m
    if spikes.all():
        return np.array(z, float), np.zeros(len(z), bool)
    return np.interp(d, d[~spikes], z[~spikes]), spikes


def discontinuities(d, z, max_step_grade_pct=25.0):
    """Sample-to-sample grades no public road holds; the interval index is that of its start."""
    step = 100 * np.diff(z) / np.diff(d)
    return np.flatnonzero(np.abs(step) > max_step_grade_pct), step


def smooth(d, z, sigma_m):
    """Gaussian-weighted local linear fit, which keeps constant grades exact up to the ends."""
    if sigma_m <= 0:
        return np.array(z, float)
    out = np.empty(len(z))
    for i, (a, b) in enumerate(zip(*_spans(d, 3 * sigma_m))):
        x, y = d[a:b] - d[i], z[a:b]
        w = np.exp(-0.5 * (x / sigma_m) ** 2)
        s0, s1, s2 = w.sum(), (w * x).sum(), (w * x * x).sum()
        t0, t1 = (w * y).sum(), (w * x * y).sum()
        det = s0 * s2 - s1 * s1
        out[i] = (s2 * t0 - s1 * t1) / det if det > 1e-9 * s0 * s2 else z[i]
    return out


def window_grade(d, z, window_m):
    """Grade over a window centred on each sample, shifted inward at the route ends."""
    window = min(window_m, d[-1] - d[0])
    a = np.clip(d - window / 2, d[0], d[-1] - window)
    b = a + window
    return 100 * (np.interp(b, d, z) - np.interp(a, d, z)) / window


def interval_values(values):
    return (values[:-1] + values[1:]) / 2


def detect_dips(d, z, max_step_grade_pct=25.0, max_length_m=80.0, min_depth_m=1.0):
    """Short pits or humps bounded by implausible steps, typical of a bridge removed from a
    bare-earth DEM or a road in a cut. Each is returned as a span to bridge over."""
    breaks, _ = discontinuities(d, z, max_step_grade_pct)
    groups = []
    for i in breaks:
        if groups and d[i + 1] - d[groups[-1][0]] <= max_length_m:
            groups[-1][1] = i + 1
        else:
            groups.append([i, i + 1])
    spans = []
    for a, b in groups:
        if d[b] - d[a] > max_length_m:
            continue
        line = np.interp(d[a : b + 1], [d[a], d[b]], [z[a], z[b]])
        offset = z[a : b + 1] - line
        if offset.min() < -min_depth_m or offset.max() > min_depth_m:
            kind = "dip" if -offset.min() >= offset.max() else "hump"
            spans.append(
                {"start_m": float(d[a]), "end_m": float(d[b]), "kind": kind, "source": "dem"}
            )
    return spans


def reach_steps(d, z, spans, reach_m=20.0, max_step_grade_pct=25.0):
    """The spans, each end moved past implausible steps up to reach_m outside it. The DEM's cut
    for a bridge can begin before the mapped bridge, and would leave a wall at its end."""
    steps, _ = discontinuities(d, z, max_step_grade_pct)
    out = []
    for s in spans:
        a, b = s["start_m"], s["end_m"]
        before = [float(d[i]) for i in steps if 0 <= a - d[i + 1] <= reach_m]
        after = [float(d[i + 1]) for i in steps if 0 <= d[i] - b <= reach_m]
        out.append(s | {"start_m": min([a, *before]), "end_m": max([b, *after])})
    return out


def apply_spans(d, z, spans, pad_m=5.0):
    """Replace each span, widened by pad_m, with a straight line between the samples outside it."""
    out, flagged = np.array(z, float), np.zeros(len(d), bool)
    for s in spans:
        inside = (d >= s["start_m"] - pad_m) & (d <= s["end_m"] + pad_m)
        idx = np.flatnonzero(inside)
        if not len(idx):
            continue
        i0, i1 = max(idx[0] - 1, 0), min(idx[-1] + 1, len(d) - 1)
        out[i0 : i1 + 1] = np.interp(d[i0 : i1 + 1], [d[i0], d[i1]], [out[i0], out[i1]])
        flagged[idx] = True
    return out, flagged


def process_profile(
    d,
    z_raw,
    structures=(),
    smoothing_sigma_m=5.0,
    grade_window_m=30.0,
    max_gap_m=25.0,
    spike_threshold_m=1.0,
    max_step_grade_pct=25.0,
    structure_pad_m=5.0,
    structure_reach_m=20.0,
):
    """structures are known bridge or tunnel spans in route distance, e.g. from OSM."""
    d = check_distance(d)
    filled, missing = fill_gaps(d, z_raw, max_gap_m)
    despiked, spikes = despike(d, filled, threshold_m=spike_threshold_m)
    # Repaired spikes can hide part of a dip, so look for dips with and without them.
    dips = [s for v in (filled, despiked) for s in detect_dips(d, v, max_step_grade_pct)]
    known = reach_steps(d, despiked, structures, structure_reach_m, max_step_grade_pct)
    spans = merge_spans([*known, *dips], gap_m=2 * structure_pad_m)
    corrected, bridged = apply_spans(d, despiked, spans, structure_pad_m)
    z = smooth(d, corrected, smoothing_sigma_m)
    return {
        "distance_m": d,
        "elevation_raw_m": np.asarray(z_raw, float),
        "elevation_filled": missing,
        "elevation_spike": spikes,
        "elevation_structure": bridged,
        "elevation_corrected_m": corrected,
        "elevation_m": z,
        "grade_pct": window_grade(d, z, grade_window_m),
        "raw_step_grade_pct": np.r_[100 * np.diff(filled) / np.diff(d), np.nan],
        "raw_discontinuities": discontinuities(d, filled, max_step_grade_pct)[0],
        "remaining_discontinuities": discontinuities(d, corrected, max_step_grade_pct)[0],
        "spans": spans,
        "settings": {
            "smoothing": "Gaussian-weighted local linear fit",
            "smoothing_sigma_m": smoothing_sigma_m,
            "grade_window_m": grade_window_m,
            "max_gap_m": max_gap_m,
            "spike_threshold_m": spike_threshold_m,
            "max_step_grade_pct": max_step_grade_pct,
            "structure_pad_m": structure_pad_m,
            "structure_reach_m": structure_reach_m,
        },
    }


def process_known(d, z_raw, structures=(), max_gap_m=25.0):
    """`process_profile` on each stretch between long gaps, which stay NaN.

    One missing piece of elevation then costs its own length, not the whole profile.
    """
    d, z_raw = check_distance(d), np.asarray(z_raw, float)
    gaps = _long_gaps(d, z_raw, max_gap_m)
    if not gaps:
        return process_profile(d, z_raw, structures, max_gap_m=max_gap_m)
    ends = [0, *(i for gap in gaps for i in gap), len(d)]
    known = [(a, b) for a, b in zip(ends[::2], ends[1::2]) if b - a >= 2]
    if not known:
        raise ElevationGapError("No elevation values")
    out = {k: np.full(len(d), np.nan) for k in ("elevation_m", "grade_pct")}
    out |= {k: np.zeros(len(d), bool) for k in ("elevation_filled", "elevation_spike")}
    spans = []
    for a, b in known:
        lo, hi = d[a], d[b - 1]
        inside = [
            s | {"start_m": max(s["start_m"], lo), "end_m": min(s["end_m"], hi)}
            for s in structures
            if s["start_m"] < hi and s["end_m"] > lo
        ]
        p = process_profile(d[a:b], z_raw[a:b], inside, max_gap_m=max_gap_m)
        for k, v in out.items():
            v[a:b] = p[k]
        spans += p["spans"]
    return out | {"elevation_raw_m": z_raw, "spans": spans, "settings": p["settings"]}
