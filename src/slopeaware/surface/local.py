"""Localized surface and terrain features (Phase 10C.2), added beside the V1 extractor.

V1 aggregates whole roads and uses an 8% steep threshold, so a short icy 5% climb barely
changes its inputs. These features describe the worst stretch at several scales. They use only
the geometry, the elevation profile and the reconstructed surface states that V1 uses, never
friction or simulator outcomes.
"""

from collections.abc import Mapping

import numpy as np

from slopeaware.roads.attributes import SurfaceProfile
from slopeaware.terrain.curvature import aligned_intervals
from slopeaware.terrain.features import longest_run, run_bounds
from slopeaware.terrain.geometry import RoadGeometry
from slopeaware.terrain.profile import RoadProfile

from .classification import classify
from .state import SurfaceState

SCALES_M = (25, 50, 100, 250)
CLIMB_PCT = 4.0
WARM_C = -1.0
CURVE_PER_M = 1 / 150
STEP_M = 5.0


def _window_max(d, f, length):
    """Largest mean of the piecewise-constant f over any stretch of the given length."""
    total = d[-1] - d[0]
    cum = np.r_[0, np.cumsum(f * np.diff(d))]
    if length >= total:
        return float(cum[-1] / total)
    starts = np.r_[np.arange(d[0], d[-1] - length, STEP_M), d[-1] - length]
    return float(((np.interp(starts + length, d, cum) - np.interp(starts, d, cum)) / length).max())


def _max(values, mask, default=0.0):
    return float(values[mask].max()) if mask.any() else default


def local_features(
    surface: SurfaceProfile,
    profile: RoadProfile,
    geometry: RoadGeometry,
    states: Mapping[float, SurfaceState],
) -> dict:
    starts = np.array([s.start_distance_m for s in surface.intervals])
    sections = [states.get(a) for a in starts]
    flags = [classify(s) if s else {} for s in sections]
    d, k, g = aligned_intervals(geometry, profile, starts)
    ids = starts.searchsorted(d[:-1], "right") - 1

    def per(fn):
        return np.array([fn(s, f) for s, f in zip(sections, flags, strict=True)], float)[ids]

    ice = per(lambda s, f: bool(f.get("has_ice"))) > 0
    snow = per(lambda s, f: bool(f.get("has_fresh_snow") or f.get("has_packed_snow"))) > 0
    temp = per(lambda s, f: s.surface_temperature_c if s else np.nan)
    water = per(lambda s, f: s.liquid_water_mm if s else np.nan)
    thick = per(lambda s, f: s.ice_thickness_mm if s else np.nan)
    up, down = np.maximum(g, 0), np.maximum(-g, 0)
    climb, descent = g >= CLIMB_PCT, g <= -CLIMB_PCT
    kk = abs(k)
    hazard = ice | snow
    lengths = np.diff(d)
    out = {}
    for L in SCALES_M:
        out[f"icy_climb_grade_{L}m"] = _window_max(d, up * ice, L)
        out[f"icy_descent_grade_{L}m"] = _window_max(d, down * ice, L)
        out[f"snow_grade_{L}m"] = _window_max(d, abs(g) * snow, L)
        out[f"ice_share_{L}m"] = _window_max(d, ice.astype(float), L)
    climb_len = lengths[climb].sum()
    starts_h, ends_h = run_bounds(hazard)
    starts_i, ends_i = run_bounds(ice)
    starts_c, ends_c = run_bounds(ice & climb)
    icy_runs, climb_runs = d[ends_i] - d[starts_i], d[ends_c] - d[starts_c]
    curve = kk >= CURVE_PER_M
    out |= {
        "max_uphill_grade_on_ice_pct": _max(up, ice),
        "max_downhill_grade_on_ice_pct": _max(down, ice),
        "max_uphill_grade_on_snow_pct": _max(up, snow),
        "max_downhill_grade_on_snow_pct": _max(down, snow),
        "max_uphill_grade_on_warm_ice_pct": _max(up, ice & (temp >= WARM_C)),
        "climb_ice_share": lengths[climb & ice].sum() / climb_len if climb_len else 0.0,
        "max_icy_climb_m": longest_run(d, climb & ice),
        "max_icy_descent_m": longest_run(d, descent & ice),
        "max_climb_m": longest_run(d, climb),
        "steep_ice_max_thickness_mm": _max(thick, ice & (climb | descent)),
        "icy_climb_max_curvature_per_m": _max(kk, ice & climb),
        "icy_descent_max_curvature_per_m": _max(kk, ice & descent),
        "snow_descent_max_curvature_per_m": _max(kk, snow & descent),
        "icy_max_surface_temperature_c": _max(temp, ice, np.nan),
        "icy_max_water_mm": _max(water, ice, np.nan),
        "hazard_run_count": len(starts_h),
        "min_hazard_run_m": float((d[ends_h] - d[starts_h]).min()) if len(starts_h) else 0.0,
        "icy_curve_uphill_grade_pct": _max(up, ice & curve),
        "icy_curve_downhill_grade_pct": _max(down, ice & curve),
        "snow_curve_downhill_grade_pct": _max(down, snow & curve),
        "icy_run_count": len(starts_i),
        "max_icy_run_m": float(icy_runs.max()) if len(icy_runs) else 0.0,
        "min_icy_run_m": float(icy_runs.min()) if len(icy_runs) else 0.0,
        "icy_climb_run_count": len(starts_c),
        "min_icy_climb_m": float(climb_runs.min()) if len(climb_runs) else 0.0,
    }
    return out


LOCAL = (
    *(
        f"{name}_{L}m"
        for L in SCALES_M
        for name in ("icy_climb_grade", "icy_descent_grade", "snow_grade", "ice_share")
    ),
    "max_uphill_grade_on_ice_pct",
    "max_downhill_grade_on_ice_pct",
    "max_uphill_grade_on_snow_pct",
    "max_downhill_grade_on_snow_pct",
    "max_uphill_grade_on_warm_ice_pct",
    "climb_ice_share",
    "max_icy_climb_m",
    "max_icy_descent_m",
    "max_climb_m",
    "steep_ice_max_thickness_mm",
    "icy_climb_max_curvature_per_m",
    "icy_descent_max_curvature_per_m",
    "snow_descent_max_curvature_per_m",
    "icy_max_surface_temperature_c",
    "icy_max_water_mm",
    "hazard_run_count",
    "min_hazard_run_m",
    "icy_curve_uphill_grade_pct",
    "icy_curve_downhill_grade_pct",
    "snow_curve_downhill_grade_pct",
    "icy_run_count",
    "max_icy_run_m",
    "min_icy_run_m",
    "icy_climb_run_count",
    "min_icy_climb_m",
)
WINDOWED = tuple(c for c in LOCAL if c.endswith(tuple(f"_{L}m" for L in SCALES_M)))
CURVES = (
    "icy_curve_uphill_grade_pct",
    "icy_curve_downhill_grade_pct",
    "snow_curve_downhill_grade_pct",
)
RUNS = ("icy_run_count", "max_icy_run_m", "min_icy_run_m", "icy_climb_run_count", "min_icy_climb_m")
COMPACT = tuple(
    c for c in LOCAL if c not in (*WINDOWED, *CURVES, *RUNS) and c != "icy_max_water_mm"
)
