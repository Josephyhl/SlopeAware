import numpy as np
import pandas as pd
import pytest

from slopeaware.roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile
from slopeaware.roads.maintenance import MaintenanceObservation, MaintenancePolicy
from slopeaware.surface.local import LOCAL, local_features
from slopeaware.surface.state import SurfaceState
from slopeaware.terrain.geometry import RoadGeometry
from slopeaware.terrain.profile import RoadProfile

T = pd.Timestamp("2026-01-10T12:00Z")


def road(grade_pct, icy_span, temp=-3.0, length=1000.0):
    d = np.arange(0, length + 1, 5.0)
    geometry = RoadGeometry(d, d.copy(), np.zeros_like(d))
    profile = RoadProfile(d, 100 + d * grade_pct / 100)
    cuts = sorted({0.0, *icy_span, length}) if icy_span else [0.0, length]
    parts, states = [], {}
    for a, b in zip(cuts, cuts[1:]):
        parts.append(
            RoadInterval(
                a,
                b,
                "asphalt",
                RoadAttributes("residential", 6.0, 2, False),
                MaintenancePolicy(True, "municipal"),
                MaintenanceObservation(),
            )
        )
        icy = icy_span and icy_span[0] <= a < icy_span[1]
        states[a] = SurfaceState(T, temp, 0, 0, 0, 0.5 if icy else 0)
    return SurfaceProfile(length, tuple(parts), ()), profile, geometry, states


def test_short_icy_climb_is_visible_at_short_scales():
    f = local_features(*road(5.0, (400.0, 450.0)))
    assert list(f) == list(LOCAL)
    assert f["icy_climb_grade_25m"] == pytest.approx(5)
    assert f["icy_climb_grade_50m"] == pytest.approx(5)
    assert f["icy_climb_grade_100m"] == pytest.approx(2.5)
    assert f["icy_climb_grade_250m"] == pytest.approx(1)
    assert f["ice_share_50m"] == pytest.approx(1)
    assert f["climb_ice_share"] == pytest.approx(0.05)
    assert f["max_icy_climb_m"] == pytest.approx(50)
    assert f["max_icy_descent_m"] == 0
    assert f["max_uphill_grade_on_ice_pct"] == pytest.approx(5)
    assert f["max_downhill_grade_on_ice_pct"] == 0
    assert f["hazard_run_count"] == 1 and f["min_hazard_run_m"] == pytest.approx(50)
    assert f["max_uphill_grade_on_warm_ice_pct"] == 0


def test_dry_road_and_warm_descent():
    dry = local_features(*road(5.0, None))
    assert dry["icy_climb_grade_25m"] == 0 and dry["hazard_run_count"] == 0
    assert np.isnan(dry["icy_max_surface_temperature_c"])
    down = local_features(*road(-6.0, (0.0, 1000.0), temp=-0.5))
    assert down["icy_descent_grade_250m"] == pytest.approx(6)
    assert down["max_icy_descent_m"] == pytest.approx(1000)
    assert down["icy_max_surface_temperature_c"] == pytest.approx(-0.5)
    assert down["max_uphill_grade_on_warm_ice_pct"] == 0
    assert down["max_downhill_grade_on_ice_pct"] == pytest.approx(6)


def test_icy_runs_and_curves():
    f = local_features(*road(5.0, (400.0, 450.0)))
    assert f["icy_run_count"] == 1 and f["icy_climb_run_count"] == 1
    assert f["max_icy_run_m"] == pytest.approx(50) and f["min_icy_climb_m"] == pytest.approx(50)
    assert f["icy_curve_uphill_grade_pct"] == 0
    surface, profile, _, states = road(5.0, (400.0, 450.0))
    d = profile.distance_m
    radius = 100.0
    arc = RoadGeometry(d, radius * np.sin(d / radius), radius * (1 - np.cos(d / radius)))
    curved = local_features(surface, profile, arc, states)
    assert curved["icy_curve_uphill_grade_pct"] == pytest.approx(5)
    assert curved["icy_curve_downhill_grade_pct"] == 0
