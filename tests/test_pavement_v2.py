import numpy as np
import pandas as pd
import pytest

from slopeaware.surface import pavement_v2 as pv
from slopeaware.surface import reconstruction as rc

FULL = pv.Config(albedo=True, longwave=True, column=True, h0=6.0, h_wind=3.0)


def forcing(hours=72, **over):
    t = np.arange(hours + 1)
    f = dict(
        air_c=-4 + 5 * np.sin(2 * np.pi * (t % 24 - 9) / 24),
        dew_c=np.full(t.size, -8.0),
        cloud=np.zeros(t.size),
        wind=np.full(t.size, 3.0),
        solar=450 * np.clip(np.sin(2 * np.pi * (t % 24 - 6) / 24), 0, None),
        snow_mm=np.where((t > 10) & (t < 16), 1.0, 0.0),
        rain_mm=np.where((t > 40) & (t < 44), 0.8, 0.0),
    )
    return {k: np.atleast_2d(np.asarray(over.get(k, v), float)) for k, v in f.items()}


def test_production_settings_reproduce_the_production_model():
    f = forcing()
    idx = pd.date_range("2025-01-01", periods=f["air_c"].shape[1], freq="h", tz="UTC")
    df = pd.DataFrame(
        {
            "temperature_c": f["air_c"][0],
            "shortwave_radiation_w_m2": f["solar"][0],
            "wind_speed_mps": f["wind"][0],
            "rain_mm": f["rain_mm"][0],
            "snowfall_cm": f["snow_mm"][0] * 0.7,
            "precipitation_mm": f["rain_mm"][0] + f["snow_mm"][0],
            "source": "era5",
        },
        index=idx,
    )
    ref = rc.run(rc.forcing(df), idx[0], idx[-1])
    out = pv.simulate(forcing(), pv.PRODUCTION)
    assert np.allclose(out["surface_c"][0], ref.surface_temperature_c, atol=1e-9)
    snow = ref.fresh_snow_swe_mm + ref.packed_snow_swe_mm
    assert np.allclose(out["snow_mm"][0], snow, atol=1e-9)
    assert np.allclose(out["ice_mm"][0], ref.ice_swe_mm, atol=1e-9)


def test_energy_is_conserved_with_every_process():
    out = pv.simulate(forcing(), FULL.with_(snow_insulation=True))
    assert out["energy_residual_j_m2"] < 1e-3


def test_regression_values_are_deterministic():
    out = pv.simulate(forcing(), FULL)
    assert out["surface_c"][0, [12, 36, 60, 72]] == pytest.approx(
        [4.0194, 6.7793, 6.4513, -8.3242], abs=1e-3
    )


def test_snow_cover_reduces_the_solar_response():
    bump = forcing()
    bump["solar"][0, 37] += 100

    def response(snow):
        a, b = forcing(snow_mm=np.full(73, snow)), forcing(snow_mm=np.full(73, snow))
        b["solar"] = bump["solar"]
        cfg = FULL.with_(longwave=False)
        return pv.simulate(b, cfg)["surface_c"][0, 37] - pv.simulate(a, cfg)["surface_c"][0, 37]

    bare, covered = response(0.0), response(5.0)
    assert bare > 0
    assert covered < bare


def test_clear_nights_are_colder_than_overcast_nights():
    clear = pv.simulate(forcing(), FULL)["surface_c"][0, 48:54]
    cloudy = pv.simulate(forcing(cloud=np.ones(73)), FULL)["surface_c"][0, 48:54]
    assert (clear < cloudy - 1).all()


def test_sky_emissivity_is_physical():
    e = pv.sky_emissivity(np.array([-20.0, 0.0, 10.0]), np.array([-25.0, -5.0, 5.0]), 0.0)
    assert ((e > 0.5) & (e < 0.85)).all()
    assert (np.diff(e) > 0).all()
    assert pv.sky_emissivity(0.0, -5.0, 1.0) == pytest.approx(
        0.16 * pv.sky_emissivity(0.0, -5.0, 0.0) + 0.84
    )


def test_time_step_converges_and_hourly_steps_are_stable():
    def error(minutes, stores):
        cfg = FULL.with_(timestep_minutes=minutes)
        out = pv.simulate(forcing(), cfg, stores=stores)["surface_c"]
        ref = pv.simulate(forcing(), cfg.with_(timestep_minutes=2), stores=stores)["surface_c"]
        return np.abs(out - ref).max()

    bare = [error(m, False) for m in (5, 20, 60)]
    assert bare[0] < bare[1] < bare[2] < 1.0
    # Snowfall on warm pavement couples melt to albedo, so stores need the 10-minute step.
    assert error(10, True) < 1.5
    hard = forcing(air_c=np.full(73, -30.0), solar=np.full(73, 1000.0), wind=np.full(73, 20.0))
    out = pv.simulate(hard, FULL.with_(timestep_minutes=60))["surface_c"]
    assert np.isfinite(out).all() and np.abs(out).max() < 100


def test_missing_input_leaves_later_hours_unknown():
    f = forcing()
    f["dew_c"][0, 20] = np.nan
    out = pv.simulate(f, FULL)["surface_c"][0]
    assert np.isfinite(out[:20]).all()
    assert np.isnan(out[20:]).all()


def test_column_is_initialised_and_returns_profiles():
    f = forcing()
    init = np.full((1, len(pv.COLUMN)), 2.0)
    out = pv.simulate(f, FULL, init, stores=False, profiles=True)
    assert out["profiles"].shape == (1, 73, len(pv.COLUMN))
    assert out["profiles"][0, 0] == pytest.approx(init[0])
    assert out["snow_mm"][0].max() == 0
