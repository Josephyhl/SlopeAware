"""Phase 10C.4A: simulator outputs against closed forms derived here, not from slopeaware.

Rigid vehicle on a plane at atan(G/100) (Gillespie 1992; Wong 2008): per unit mass the tractive
need is a + g sin + (Crr + c) g cos, the driven axle offers eta mu g cos, all wheels brake with
mu_b g cos, and an unbanked curve needs v² kappa against mu_l g cos.
"""

import json
from math import atan, cos, exp, hypot, sin, sqrt, tan
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from slopeaware.friction.model import FrictionEstimate, FrictionInterval
from slopeaware.friction.parameters import Band
from slopeaware.risk.monte_carlo import Settings, simulate
from slopeaware.roads.attributes import RoadInterval, SurfaceProfile
from slopeaware.simulation.geometry import generate_geometry
from slopeaware.simulation.roads import generate_road
from slopeaware.simulation.weather import START
from slopeaware.surface.simulation import simulate as surface
from slopeaware.surface.state import SurfaceParameters, SurfaceState
from slopeaware.vehicle.configuration import Assumptions
from slopeaware.vehicle.dynamics import dynamics
from slopeaware.vehicle.parameters import synthetic_vehicle
from slopeaware.vehicle.speed_profile import DRIVERS, speed_profile
from slopeaware.vehicle.traction import maximum_grade_pct
from slopeaware.weather.profile import WeatherProfile

G = 9.80665
CAR = synthetic_vehicle("sedan", "fwd", "all_season")
ROOT = Path(__file__).resolve().parents[1]


def friction(mt, mb, ml, width=0.0):
    bands = [Band(m, m * (1 - width), m * (1 + width)) for m in (mt, mb, ml)]
    return FrictionEstimate(*bands, "test input", "synthetic", "fixed", "10C.4A")


@pytest.mark.parametrize("grade", [-25, -15, -5, 0, 5, 15, 25])
@pytest.mark.parametrize("mu", [(0.12, 0.13, 0.10), (0.80, 0.83, 0.75)])
@pytest.mark.parametrize("v,kappa,a", [(15, 0, 0), (12, 1 / 60, 1.2), (12, 1 / 60, -2.5)])
def test_force_balance(grade, mu, v, kappa, a):
    eta, crr = 0.6, 0.012
    out = dynamics(
        CAR, friction(*mu), Assumptions(eta, crr), grade, kappa, v, requested_acceleration_mps2=a
    )
    th = atan(grade / 100)
    n = G * cos(th)
    need = a + G * sin(th) + crr * n
    decel = (mu[1] + crr) * n + G * sin(th)
    ux = need / (eta * mu[0] * n) if need >= 0 else -need / (mu[1] * n)
    uy = v * v * kappa / (mu[2] * n)
    assert out["operating_traction_margin"] == pytest.approx(eta * mu[0] - need / n, abs=1e-12)
    assert out["braking_deceleration_mps2"] == pytest.approx(decel, rel=1e-12)
    assert out["combined_utilization"] == pytest.approx(hypot(ux, uy), rel=1e-12)
    if decel > 0:
        assert out["braking_distance_m"] == pytest.approx(v * v / (2 * decel), rel=1e-12)
    if kappa:
        assert out["theoretical_lateral_speed_mps"] == pytest.approx(sqrt(mu[2] * n / kappa))


@pytest.mark.parametrize("force", [0, 150, 600])
def test_gradeability_closed_form(force):
    # eta mu cos = sin + Crr cos + F/mg  =>  th = atan(A) - asin(d / sqrt(1 + A²)).
    a, d = 0.8 * 0.3 - 0.012, force / (1500 * G)
    expected = 100 * tan(atan(a) - np.arcsin(d / hypot(1, a)))
    assert maximum_grade_pct(0.3, 0.8, 0.012, snow_resistance_n=force, mass_kg=1500) == (
        pytest.approx(expected, abs=1e-9)
    )


def road(length, grade, stops=(), mu=(0.24, 0.26, 0.21)):
    geometry = generate_geometry("straight", road_length_m=length, sampling_interval_m=1)
    profile = generate_road(
        "custom", segments=[(length, grade)], road_length_m=length, sampling_interval_m=5
    )
    state = SurfaceState.dry(START, -5)
    section = FrictionInterval("t", 0, length, CAR.tire, "asphalt", state, friction(*mu, 0.3))
    surf = SurfaceProfile(length, (RoadInterval(0, length, "asphalt"),), tuple(stops))
    return CAR, [section], surf, profile, geometry, START


def exact_traction(threshold, mu, eta=0.6, crr=0.012, grid=1001):
    """P(mu' eta' < tan + Crr') with mu' ~ U[0.7, 1.3] mu, eta' ~ eta + 0.1 U[-1, 1] and
    Crr' ~ Crr (1 + 0.2 U[-1, 1]): closed form in mu', midpoint grid over the others."""
    u = (np.arange(grid) + 0.5) / grid * 2 - 1
    e, c = eta + 0.1 * u[:, None], crr * (1 + 0.2 * u[None, :])
    return float(np.clip(((threshold + c) / e - 0.7 * mu) / (0.6 * mu), 0, 1).mean())


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_monte_carlo_matches_exact_probability(seed):
    p = exact_traction(0.12, 0.24)
    out = simulate(
        *road(200, 12),
        15,
        parameters=Assumptions(0.6, 0.012, rolling_basis="background"),
        mode="synthetic",
        config=Settings(2000, seed, 128, "combined"),
    ).route
    assert abs(out["traction_exceedance_rate"] - p) < 4 * sqrt(p * (1 - p) / 2000)


def test_hill_start_matches_exact_probability():
    p = exact_traction(0.15, 0.29)
    out = simulate(
        *road(300, 15, (150,), (0.29, 2, 2)),
        10,
        parameters=Assumptions(0.6, 0.012, rolling_basis="background"),
        mode="synthetic",
        config=Settings(4000, 3, 128, "combined"),
        driver=DRIVERS["typical"],
    ).route
    assert abs(out["hill_start_exceedance_rate"] - p) < 4 * sqrt(p * (1 - p) / 4000)


def test_speeds_ignore_friction():
    runs = [
        simulate(
            *road(400, 8, (250,), mu),
            15,
            parameters=Assumptions(0.6, 0.012),
            mode="synthetic",
            config=Settings(64, 1),
            driver=DRIVERS["typical"],
        )
        for mu in ((0.12, 0.13, 0.1), (0.8, 0.83, 0.75))
    ]
    a, b = (r.segments.local_speed_mps.to_numpy() for r in runs)
    np.testing.assert_array_equal(a, b)


def envelope(edges, cap, accel, decel):
    x = edges[:, None] - edges[None, :]
    c2 = cap[None] ** 2
    ahead = np.where(x >= 0, c2 + 2 * accel * x, np.inf).min(1)
    behind = np.where(x <= 0, c2 - 2 * decel * x, np.inf).min(1)
    return np.sqrt(np.minimum(ahead, behind))


@pytest.mark.parametrize("seed", range(5))
def test_speed_profile_is_the_kinematic_envelope(seed):
    rng = np.random.default_rng(seed)
    n = 120
    edges = np.r_[0, np.cumsum(rng.uniform(1, 40, n))]
    k = np.where(rng.random(n) < 0.4, 1 / rng.uniform(15, 400, n), 0.0)
    stops = rng.uniform(0, edges[-1], 3)
    d = DRIVERS["typical"]
    target = np.minimum(
        25, np.maximum(np.sqrt(d.lateral_g * G / np.where(k, k, 1e-300)), d.creep_mps)
    )
    cap = np.r_[target[0], np.minimum(target[:-1], target[1:]), target[-1]]
    for x in stops:
        cap[np.argmin(abs(edges - x))] = 0
    out = speed_profile(edges, k, 25, stops, d)
    np.testing.assert_allclose(
        out.edge_mps, envelope(edges, cap, d.accel_mps2, d.decel_mps2), atol=1e-9
    )


def weather(hours, air, snow=0.0, rain=0.0):
    t = pd.date_range(START, periods=hours + 1, freq="h")
    full = lambda x: np.broadcast_to(np.asarray(x, float), hours + 1).copy()  # noqa: E731
    return WeatherProfile(
        t,
        full(air),
        wind_speed_mps=full(2),
        wind_gust_mps=full(2),
        precipitation_rate_mm_h=full(snow) + full(rain),
        snowfall_rate_cm_h=full(snow),
        rainfall_rate_mm_h=full(rain),
        freezing_rain_rate_mm_h=full(0),
        solar_radiation_w_m2=full(0),
    )


def run_surface(w, hours, state):
    p = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
    state = SurfaceState(
        w.timestamp[0],
        *[
            getattr(state, f)
            for f in (
                "surface_temperature_c",
                "fresh_snow_swe_mm",
                "packed_snow_swe_mm",
                "liquid_water_mm",
                "ice_swe_mm",
            )
        ],
        parameters=p,
    )
    return surface(w, w.timestamp[0] + pd.Timedelta(hours=hours), state)[-1].state


def test_melt_relaxation_and_drainage_closed_forms():
    p = SurfaceParameters()
    h = p.air_exchange  # W/m²K
    t0 = START
    melted = run_surface(weather(1, 4.0), 1, SurfaceState(t0, 0.0, 5.0, 0, 0, 0))
    assert 5.0 - melted.fresh_snow_swe_mm == pytest.approx(3600 * h * 4 / 334_000, abs=1e-12)
    cooled = run_surface(weather(3, -5.0), 3, SurfaceState(t0, 5.0, 0, 0, 0, 0))
    tau = p.heat_capacity_j_m2_k / h
    assert cooled.surface_temperature_c == pytest.approx(-5 + 10 * (1 + 600 / tau) ** -18, abs=1e-9)
    assert (
        abs(cooled.surface_temperature_c - (-5 + 10 * exp(-3 * 3600 / tau))) < 600 / (2 * tau) * 10
    )
    drained = run_surface(weather(2, 5.0), 2, SurfaceState(t0, 5.0, 0, 0, 3.0, 0))
    assert drained.liquid_water_mm == pytest.approx(0.5 + 2.5 * exp(-1.0), abs=1e-12)


def test_surface_water_balance_and_leakage():
    rng = np.random.default_rng(3)
    air = -4 + 5 * np.sin(np.arange(49) / 4)
    snow, rain = rng.uniform(0, 2, 49) * (air < 0), rng.uniform(0, 1, 49) * (air > 0)
    w = weather(48, air, snow, rain)
    end = run_surface(w, 48, SurfaceState(START, -4.0, 0, 0, 0, 0))
    inputs = (snow[1:] + rain[1:]).sum()
    outputs = (
        end.cumulative_runoff_mm + end.cumulative_infiltration_mm + end.cumulative_plowed_swe_mm
    )
    assert end.total_surface_water_equivalent_mm + outputs == pytest.approx(inputs, abs=1e-9)
    later = weather(48, np.r_[air[:25], air[25:] + 20], np.r_[snow[:25], snow[25:] * 0 + 9], rain)
    a = run_surface(w, 24, SurfaceState(START, -4.0, 0, 0, 0, 0))
    b = run_surface(later, 24, SurfaceState(START, -4.0, 0, 0, 0, 0))
    assert a.total_surface_water_equivalent_mm == b.total_surface_water_equivalent_mm


def test_sectioned_slowed_share_is_distance_weighted(monkeypatch):
    """Regression: the share of slowed distance across sections was an unweighted mean of
    per-section shares over padded windows (0.50 here instead of 0.35)."""
    from slopeaware.pipeline import model, section_estimates

    def stub(source, cruise_kmh, driver):
        d = np.linspace(0, source["length"], source["n"])
        v = np.where(np.arange(source["n"]) < source["n"] * source["share"], 40.0, cruise_kmh)
        return dict(
            distance_m=d,
            local_kmh=v,
            stops_m=[],
            min_local_speed_mps=v.min() / 3.6,
            slowed_distance_ratio=float(np.mean(v < 0.9 * cruise_kmh)),
        )

    monkeypatch.setattr(model, "route_speed", stub)
    parts = [
        dict(
            lo=0.0, core=(0.0, 30_000.0), inputs=dict(source=dict(n=3001, length=30_000, share=0.2))
        ),
        dict(
            lo=30_000.0,
            core=(30_000.0, 40_000.0),
            inputs=dict(source=dict(n=1001, length=10_000, share=0.8)),
        ),
    ]
    out = section_estimates.speed(parts, 100, None, 40_000.0)
    assert out["slowed_distance_ratio"] == pytest.approx(0.35, abs=1e-3)


@pytest.mark.xfail(
    strict=True,
    reason="10C.4A: grade_window_m in the dataset configs is not "
    "passed to the simulator, whose stop grade uses a 10 m window",
)
def test_configured_stop_grade_window_reaches_simulator():
    import inspect

    from slopeaware.dataset import generation

    cfg = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    assert cfg["grade_window_m"] == 20
    assert "grade_window_m" in inspect.getsource(generation.run_one)
