import inspect

import numpy as np
import pytest

from slopeaware.dataset.kinematics import geometry_features, turns, window_grades
from slopeaware.risk.monte_carlo import Settings
from slopeaware.simulation.accessibility import winter_case
from slopeaware.simulation.geometry import generate_geometry
from slopeaware.simulation.roads import generate_road
from slopeaware.simulation.vehicle import winter_road
from slopeaware.simulation.weather import START
from slopeaware.terrain.profile import RoadProfile
from slopeaware.vehicle.forces import G
from slopeaware.vehicle.speed_profile import DRIVERS, Driver, road_profile, speed_profile

TYPICAL = DRIVERS["typical"]


def test_straight_road_keeps_cruise():
    p = speed_profile(np.arange(0, 401, 5.0), np.zeros(80), 10.0)
    assert np.allclose(p.speed_mps, 10) and np.allclose(p.accel_mps2, 0)


def test_turn_stop_and_limits_are_respected():
    edges = np.arange(0, 301, 5.0)
    k = np.zeros(60)
    k[30:33] = 1 / 6.0
    p = speed_profile(edges, k, 11.0, stops=(50.0,), limits=np.full(60, 10.0))
    assert p.edge_mps[10] == 0 and p.speed_mps.max() <= 10 + 1e-9
    assert (p.speed_mps**2 * k).max() <= TYPICAL.lateral_g * G + 1e-9
    assert p.accel_mps2.max() <= TYPICAL.accel_mps2 + 1e-9
    assert -p.accel_mps2.min() <= TYPICAL.decel_mps2 + 1e-9
    assert p.speed_mps[29] < 10 and p.speed_mps[40] > p.speed_mps[31]


def test_profile_never_reads_friction_or_surface():
    names = set(inspect.signature(speed_profile).parameters)
    assert names == {"edges", "curvature", "cruise_mps", "stops", "driver", "limits"}
    with pytest.raises(ValueError):
        speed_profile([0, 5, 5], [0, 0], 10)


def test_cautious_driver_is_slower_in_turns():
    edges = np.arange(0, 201, 5.0)
    k = np.r_[np.zeros(18), np.full(4, 0.1), np.zeros(18)]
    slow = speed_profile(edges, k, 11, driver=DRIVERS["cautious"]).speed_mps.min()
    fast = speed_profile(edges, k, 11, driver=DRIVERS["assertive"]).speed_mps.min()
    assert slow < speed_profile(edges, k, 11).speed_mps.min() < fast


def test_dynamic_straight_flat_matches_constant():
    road = winter_road()
    surface, profile, geometry, time, states = road
    flat = RoadProfile(profile.distance_m, np.full(len(profile.distance_m), 300.0))
    straight = generate_geometry("straight", road_length_m=geometry.distance_m[-1])
    case = winter_case(
        (surface.__class__(surface.road_length_m, surface.intervals, ()), flat, straight, time,
         states),
        config=Settings(n_samples=200, batch_size=50),
    )  # fmt: skip
    base = case.run()
    vehicle, sections, surf, prof, geo, t = case.inputs
    from slopeaware.risk.monte_carlo import simulate

    dyn = simulate(
        vehicle, sections, surf, prof, geo, t, case.speed / 3.6, parameters=case.parameters,
        snow_model=case.model, mode="synthetic", config=case.config, driver=TYPICAL,
    )  # fmt: skip
    assert dyn.route["route_exceedance_rate"] == base.route["route_exceedance_rate"]
    assert np.allclose(dyn.segments.local_speed_mps, case.speed / 3.6)


def test_grade_windows_and_turn_reliability():
    profile = generate_road(
        "custom", road_length_m=300, sampling_interval_m=5,
        segments=[(160, 0), (40, 10), (60, 25), (40, 15)], maximum_grade_pct=30,
    )  # fmt: skip
    up20, _ = window_grades(profile, 20)
    up30, _ = window_grades(profile, 30)
    assert up20 == pytest.approx(25) and up30 == pytest.approx(25)
    turn = generate_geometry(
        "sharp_curve", road_length_m=300, sampling_interval_m=1, turn_radius_m=6.7,
        turn_angle_deg=110,
    )  # fmt: skip
    [(radius, heading, ok)] = turns(turn)
    assert radius == pytest.approx(6.7, rel=0.05) and heading == pytest.approx(110, abs=3) and ok
    kink = generate_geometry(
        "sharp_curve", road_length_m=300, sampling_interval_m=1, turn_radius_m=3,
        turn_angle_deg=20,
    )  # fmt: skip
    f = geometry_features(kink, profile)
    assert f["artifact_turn_count"] == 1 and f["tight_turn_count"] == 0
    assert np.isnan(f["genuine_min_turn_radius_m"])


def test_road_profile_uses_the_simulator_grid():
    g = generate_geometry("sharp_curve", road_length_m=300, turn_radius_m=10, turn_angle_deg=90)
    p = generate_road("flat", road_length_m=300, sampling_interval_m=5)
    prof = road_profile(g, p, (100.0,), 11.0, Driver())
    assert 100.0 in prof.edges_m and prof.edge_mps[list(prof.edges_m).index(100.0)] == 0
    assert START is not None


def test_dynamic_inputs_drop_width_and_steady_speed_terms():
    import pandas as pd

    from slopeaware.dataset.kinematics import GEOMETRY, KINEMATIC
    from slopeaware.ml.v2 import INTERACTIONS, dynamic_inputs

    x = pd.DataFrame(
        {"avg_road_width_m": [6.0], "speed_kmh": [30], **{c: [0.1] for c in INTERACTIONS}}
    )
    k = pd.DataFrame({c: [1.0] for c in (*GEOMETRY, *KINEMATIC)})
    out = dynamic_inputs(x, k)
    assert "avg_road_width_m" not in out and not set(INTERACTIONS) & set(out)
    assert set(GEOMETRY) | set(KINEMATIC) <= set(out) and "speed_kmh" in out
