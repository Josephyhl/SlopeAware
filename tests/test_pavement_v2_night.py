import numpy as np
import pandas as pd
import pytest

from slopeaware.surface import pavement_v2 as pv

FULL = pv.Config(albedo=True, longwave=True, column=True, h0=5.8, h_wind=4.1)


def forcing(hours=72, **over):
    t = np.arange(hours + 1)
    f = dict(
        air_c=-6 + 5 * np.sin(2 * np.pi * (t % 24 - 9) / 24),
        dew_c=np.full(t.size, -10.0),
        cloud=np.zeros(t.size),
        wind=np.full(t.size, 2.0),
        solar=400 * np.clip(np.sin(2 * np.pi * (t % 24 - 6) / 24), 0, None),
        snow_mm=np.zeros(t.size),
        rain_mm=np.zeros(t.size),
    )
    f = {k: np.atleast_2d(np.asarray(over.get(k, v), float)) for k, v in f.items()}
    return f | {k: v for k, v in over.items() if k == "sky_view"}


def test_published_clear_sky_values():
    # Dilley and O'Brien at 273.16 K and 10 kg/m2 of water: 59.38 + 113.7 + 96.96 sqrt(0.4).
    e = pv.vapour_pressure_hpa(np.array(-5.0))
    t = 273.16
    w = 46.5 * e / t
    down = pv.clear_sky_emissivity(t - pv.KELVIN, -5.0, "dilley") * pv.SIGMA * t**4
    assert down == pytest.approx(59.38 + 113.7 + 96.96 * np.sqrt(10 * w / 25))
    w10 = 46.5 * pv.vapour_pressure_hpa(5.0) / 283.15
    prata = pv.clear_sky_emissivity(10.0, 5.0, "prata")
    assert prata == pytest.approx(1 - (1 + w10) * np.exp(-np.sqrt(1.2 + 3 * w10)))
    with pytest.raises(ValueError):
        pv.clear_sky_emissivity(0.0, -5.0, "unknown")


def test_formulations_agree_when_warm_and_differ_when_cold():
    warm = [float(pv.clear_sky_emissivity(10.0, 5.0, m)) for m in ("brutsaert", "prata", "dilley")]
    cold = [
        float(pv.clear_sky_emissivity(-20.0, -25.0, m)) for m in ("brutsaert", "prata", "dilley")
    ]
    assert np.ptp(warm) < 0.02
    assert cold[0] < min(cold[1:]) - 0.1


def test_defaults_reproduce_version_2_0():
    base = pv.simulate(forcing(), FULL)["surface_c"]
    same = pv.simulate(forcing(sky_view=np.ones(1)), FULL.with_(extra_flux_w_m2=0.0))
    assert np.array_equal(base, same["surface_c"])


def test_terrain_and_extra_flux_warm_the_night_and_conserve_energy():
    night = slice(48, 54)
    base = pv.simulate(forcing(), FULL)["surface_c"][0, night]
    hemmed = pv.simulate(forcing(sky_view=np.array([0.8])), FULL)
    heated = pv.simulate(forcing(), FULL.with_(extra_flux_w_m2=10.0))
    assert (hemmed["surface_c"][0, night] > base + 0.3).all()
    assert (heated["surface_c"][0, night] > base).all()
    assert max(hemmed["energy_residual_j_m2"], heated["energy_residual_j_m2"]) < 1e-3


def test_solar_position():
    t = pd.to_datetime(["2024-03-20 16:50", "2024-06-21 16:45", "2024-12-21 16:45"])
    elev, az = pv.solar_position(t, 42.36, -71.06)
    assert elev == pytest.approx([47.6, 71.1, 24.2], abs=0.3)
    assert az == pytest.approx([180, 180, 180], abs=2)
    night, _ = pv.solar_position(pd.to_datetime(["2024-12-21 05:00"]), 42.36, -71.06)
    assert night[0] < -30
