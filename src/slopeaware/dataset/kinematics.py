"""Phase 10C.2.3 inputs shared by dataset generation and live inference.

Kinematic demands follow the driver's speed profile on the simulator's interval grid; grade
windows and turn reliability describe geometry. None of them reads friction.
"""

import numpy as np

from slopeaware.surface.classification import classify
from slopeaware.terrain.curvature import aligned_intervals, interval_curvature
from slopeaware.terrain.features import segment_boundaries
from slopeaware.vehicle.forces import G
from slopeaware.vehicle.speed_profile import speed_profile

GRADE_WINDOWS_M = (20.0, 30.0)
# Below a passenger car's minimum turning radius a centreline turn is not driveable.
MIN_DRIVEABLE_RADIUS_M = 5.0
TIGHT_RADIUS_M = 15.0
MIN_TURN_DEG = 30.0
KINEMATIC = (
    "dyn_min_speed_kmh",
    "dyn_mean_speed_kmh",
    "dyn_slowed_ratio",
    "dyn_max_lateral_g",
    "dyn_max_accel_g",
    "dyn_max_decel_g",
    "dyn_max_drive_demand_g",
    "dyn_max_brake_demand_g",
    "dyn_max_combined_g",
    "dyn_max_lateral_g_on_ice",
    "dyn_max_combined_g_on_ice",
    "dyn_max_lateral_g_on_snow",
    "dyn_max_combined_g_on_snow",
)
GEOMETRY = (
    "max_uphill_grade_20m_pct",
    "max_downhill_grade_20m_pct",
    "max_uphill_grade_30m_pct",
    "max_downhill_grade_30m_pct",
    "genuine_min_turn_radius_m",
    "tight_turn_count",
    "artifact_turn_count",
)


def window_grades(profile, window_m, step_m=1.0):
    """Steepest rise and fall over any window_m stretch of the profile, in percent."""
    d, z = profile.distance_m, profile.elevation_m
    if d[-1] < window_m:
        g = 100 * (z[-1] - z[0]) / d[-1]
        return g, g
    start = np.arange(0, d[-1] - window_m + 1e-9, step_m)
    g = 100 * (np.interp(start + window_m, d, z) - np.interp(start, d, z)) / window_m
    return float(g.max()), float(g.min())


def turns(geometry):
    """Each run of tight curvature as (min radius, heading change in degrees, reliable)."""
    k = interval_curvature(geometry)
    ds = np.diff(geometry.distance_m)
    tight = np.abs(k) >= 1 / TIGHT_RADIUS_M
    out = []
    edges = np.flatnonzero(np.diff(np.r_[0, tight.astype(int), 0]))
    for a, b in zip(edges[::2], edges[1::2]):
        # The heading change includes the 15 m approach and exit spirals of a smoothed turn.
        lo = np.searchsorted(geometry.distance_m, geometry.distance_m[a] - 15)
        hi = np.searchsorted(geometry.distance_m, geometry.distance_m[b] + 15)
        heading = abs(np.rad2deg((k[lo:hi] * ds[lo:hi]).sum()))
        radius = 1 / np.abs(k[a:b]).max()
        out.append((radius, heading, radius >= MIN_DRIVEABLE_RADIUS_M and heading >= MIN_TURN_DEG))
    return out


def geometry_features(geometry, profile):
    f = {}
    for w in GRADE_WINDOWS_M:
        up, down = window_grades(profile, w)
        f[f"max_uphill_grade_{w:.0f}m_pct"] = max(0.0, up)
        f[f"max_downhill_grade_{w:.0f}m_pct"] = max(0.0, -down)
    found = turns(geometry)
    genuine = [r for r, _, ok in found if ok]
    f["genuine_min_turn_radius_m"] = min(genuine) if genuine else np.nan
    f["tight_turn_count"] = len(genuine)
    f["artifact_turn_count"] = len(found) - len(genuine)
    return f


def kinematic_features(surface, profile, geometry, states, cruise_mps, driver):
    """Demands, in g, of the driver's speed profile; no friction is involved."""
    stops = surface.stop_locations_m or ()
    starts = np.array([s.start_distance_m for s in surface.intervals])
    bounds = np.r_[segment_boundaries(surface.road_length_m, 50), starts, list(stops)]
    d, k, g = aligned_intervals(geometry, profile, np.unique(bounds))
    p = speed_profile(d, k, cruise_mps, stops, driver)
    ids = starts.searchsorted(d[:-1], "right") - 1
    flags = [classify(states[a]) if a in states else {} for a in starts]
    ice = np.array([bool(f.get("has_ice")) for f in flags])[ids]
    snow = np.array([bool(f.get("has_fresh_snow") or f.get("has_packed_snow")) for f in flags])
    snow = snow[ids]
    lateral = p.speed_mps**2 * np.abs(k) / G
    longitudinal = g / 100 + p.accel_mps2 / G
    combined = np.hypot(longitudinal, lateral)

    def peak(x, mask):
        return float(x[mask].max()) if mask.any() else 0.0

    summary = p.summary()
    return {
        "dyn_min_speed_kmh": summary["min_local_speed_mps"] * 3.6,
        "dyn_mean_speed_kmh": summary["mean_local_speed_mps"] * 3.6,
        "dyn_slowed_ratio": summary["slowed_distance_ratio"],
        "dyn_max_lateral_g": float(lateral.max()),
        "dyn_max_accel_g": max(float(p.accel_mps2.max()), 0.0) / G,
        "dyn_max_decel_g": max(float(-p.accel_mps2.min()), 0.0) / G,
        "dyn_max_drive_demand_g": max(float(longitudinal.max()), 0.0),
        "dyn_max_brake_demand_g": max(float(-longitudinal.min()), 0.0),
        "dyn_max_combined_g": float(combined.max()),
        "dyn_max_lateral_g_on_ice": peak(lateral, ice),
        "dyn_max_combined_g_on_ice": peak(combined, ice),
        "dyn_max_lateral_g_on_snow": peak(lateral, snow),
        "dyn_max_combined_g_on_snow": peak(combined, snow),
    }
