from dataclasses import replace

import numpy as np

from ..memo import direct
from ..risk.diagnostics import DEFAULT_FEATURES, deployment_features
from ..roads.features import _stops, surface_route_features
from ..roads.maintenance import MaintenanceObservation
from ..surface.features import surface_state_features
from ..weather.features import maintenance_features, weather_features
from .schema import CATEGORIES, SPATIAL_SURFACE, feature_schema

SCHEMA = feature_schema()
FULL_SCHEMA = feature_schema(spatial=True)
SCHEMA_7D = feature_schema(spatial=True, extension=True)
SPATIAL = tuple(SPATIAL_SURFACE)


def schema(cfg):
    return {"7C": FULL_SCHEMA, "7D": SCHEMA_7D}.get(cfg.get("feature_version"), SCHEMA)


def interior(positions, length_m):
    """Control positions strictly inside a route, the training rule for stops and signals."""
    if positions is None:
        return None
    return tuple(sorted({round(float(x), 3) for x in positions if 0 < x < length_m}))


def model_inputs(frame):
    x = frame.drop(columns=["scenario_id", *SPATIAL], errors="ignore")
    if not x.columns.is_unique or set(x) != set(SCHEMA) or not set(x) <= DEFAULT_FEATURES:
        raise ValueError("Unregistered, duplicate or missing feature")
    return x


def extract(row, road, surface, weather, end, states, once=direct):
    """Version 7C features. `once` may be a Memo when many rows share roads and weather."""
    features, _ = _collect(row, road, surface, weather, end, states, once)
    return deployment_features({k: features[k] for k in FULL_SCHEMA})


def extract_7d(row, road, surface, weather, end, states, signals):
    """Version 7D: 7C plus fresh/packed depth and traffic-signal features.

    `signals` are signal positions (m) along the route, or None when there is no inventory.
    """
    features, est = _collect(row, road, surface, weather, end, states)
    _, profile, _ = road
    packed = est["avg_packed_snow_depth_cm"]
    total = est["avg_snow_depth_cm"]
    features["estimated_packed_snow_depth_cm"] = packed
    features["estimated_fresh_snow_depth_cm"] = (
        max(total - packed, 0.0) if np.isfinite(total) and np.isfinite(packed) else np.nan
    )
    at = _stops(profile, interior(signals, surface.road_length_m), 8, 10)
    features["traffic_signal_count"] = at["stop_sign_count"]
    features["max_uphill_grade_at_signal_pct"] = at["max_uphill_grade_at_stop_pct"]
    return deployment_features({k: features[k] for k in SCHEMA_7D})


def _snowfall_since_plowing(weather, end, observation):
    return maintenance_features(weather, end, observation)["snowfall_since_plowing_cm"]


def _collect(row, road, surface, weather, end, states, once=direct):
    geometry, profile, _ = road
    sections = []
    accum = []
    lengths = []
    for section in surface.intervals:
        o = section.observation
        if o.observation_time is not None and o.observation_time > end:
            o = MaintenanceObservation()
        sections.append(replace(section, observation=o))
        if o.hours_since_plowing is not None:
            accum.append(once(_snowfall_since_plowing, weather, end, o))
            lengths.append(section.end_distance_m - section.start_distance_m)
    if any(s.timestamp != end for s in states.values()):
        raise ValueError("Surface cutoff mismatch")
    surface = replace(surface, intervals=tuple(sections))
    features = surface_route_features(surface, profile, geometry, once=once) | once(
        weather_features, weather, end
    )
    features["snowfall_since_plowing_cm"] = np.average(accum, weights=lengths) if accum else np.nan
    features["is_straight"] = int(features["max_abs_curvature_per_m"] == 0)
    if features["is_straight"]:
        features["min_turn_radius_m"] = np.nan
    _, est = surface_state_features(
        surface, profile, geometry, states, segment_length_m=surface.road_length_m
    )
    for key, name in (
        ("snow_depth_cm", "snow_depth_cm"),
        ("ice_thickness_mm", "ice_thickness_mm"),
        ("surface_temperature_c", "surface_temperature_c"),
        ("water_mm", "surface_water_mm"),
    ):
        features["estimated_" + key] = est["avg_" + name]
    features.update({k: est[k] for k in SPATIAL})
    for key in ("dry", "wet", "snow_covered", "icy", "slush", "unknown_surface_state"):
        features["estimated_" + key + "_ratio"] = est[key + "_distance_m"] / surface.road_length_m
    features.update({key: row[key] for key in (*CATEGORIES, "speed_kmh")})
    # Preset specifications are simulator inputs unless independently reported.
    for key in ("vehicle_mass_kg", "ground_clearance_mm"):
        features[key] = row.get("reported_" + key, np.nan)
    return features, est


UNAVAILABLE = ("ground_clearance_mm", "vehicle_mass_kg")


def pilot_inputs(frame):
    """Project the unchanged 88-column export to the Phase 7A.1 default matrix."""
    x = model_inputs(frame)
    return x.drop(columns=[*UNAVAILABLE, "is_straight"]).assign(
        has_curve=1 - x.is_straight,
        has_stop=x.stop_sign_count.astype("Float64").gt(0).astype("Int8"),
        plowing_unknown=x.unknown_plowing_ratio.astype("Float64").gt(0).astype("Int8"),
        plow_age_available=x.avg_hours_since_plowing.notna().astype("Int8"),
    )
