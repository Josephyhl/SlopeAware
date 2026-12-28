import numpy as np
import pytest

from slopeaware.surface import pavement_v2 as pv
from slopeaware.surface import surface_water as sw

CFG = pv.Config(albedo=True, longwave=True, column=True, sky="prata", albedo_asphalt=0.25)
CFG = CFG.with_(h0=13.4, h_wind=1.8)
ALL = sw.WaterConfig(condensation=True, sublimation=True)


def forcing(hours=72, runs=1, air=4.0, dew=-2.0, rain=(), snow=(), cold_after=None, seed=None):
    t = np.arange(hours + 1)
    f = dict(
        air_c=np.full((runs, hours + 1), air),
        dew_c=np.full((runs, hours + 1), dew),
        cloud=np.full((runs, hours + 1), 0.4),
        wind=np.full((runs, hours + 1), 3.0),
        solar=np.tile(np.clip(450 * np.sin(2 * np.pi * (t - 7) / 24), 0, None), (runs, 1)),
        snow_mm=np.zeros((runs, hours + 1)),
        rain_mm=np.zeros((runs, hours + 1)),
        pressure_hpa=np.full(runs, 950.0),
    )
    for h in rain:
        f["rain_mm"][:, h] = 1.5
    for h in snow:
        f["snow_mm"][:, h] = 1.0
    if cold_after is not None:
        f["air_c"][:, cold_after:] = -6.0
        f["dew_c"][:, cold_after:] = -8.0
    if seed is not None:
        rng = np.random.default_rng(seed)
        f["air_c"] = f["air_c"] + rng.normal(0, 4, f["air_c"].shape)
        f["dew_c"] = f["air_c"] - rng.uniform(0, 6, f["air_c"].shape)
        f["rain_mm"] = rng.exponential(0.6, f["air_c"].shape) * (
            rng.random(f["air_c"].shape) < 0.15
        )
        f["snow_mm"] = f["rain_mm"] * (f["air_c"] < 0)
        f["rain_mm"] = f["rain_mm"] * (f["air_c"] >= 0)
    return f


@pytest.mark.parametrize("drainage", ["exponential", "overflow"])
def test_water_mass_and_latent_energy_balance(drainage):
    f = forcing(hours=240, runs=6, seed=3)
    o = pv.simulate(f, CFG, moisture=ALL.with_(drainage=drainage))
    assert np.abs(o["water_residual_mm"]).max() < 1e-9
    for k in ("water_mm", "ice_mm", "snow_mm"):
        assert np.nanmin(o[k]) >= 0
    latent = sw.LV * (o["evaporated_mm"] - o["dew_mm"]) + sw.LS * (
        o["sublimated_mm"] - o["frost_mm"]
    )
    np.testing.assert_allclose(o["vapour_energy_j_m2"], latent, rtol=1e-12)
    assert o["energy_residual_j_m2"] < 1e-3
    assert (o["evaporated_mm"] > 0).all() and (o["runoff_mm"] > 0).all()


def test_no_water_no_flux_and_switched_off_moisture_is_a_no_op():
    f = forcing()
    plain = pv.simulate(f, CFG)
    evap = pv.simulate(f, CFG, moisture=sw.WaterConfig())
    off = pv.simulate(f, CFG, moisture=sw.WaterConfig(evaporation=False))
    np.testing.assert_array_equal(evap["surface_c"], plain["surface_c"])
    np.testing.assert_array_equal(off["surface_c"], plain["surface_c"])
    assert evap["evaporated_mm"][0] == 0 and evap["water_mm"].max() == 0


def test_evaporation_dries_retained_film_and_cools_the_wet_surface():
    f = forcing(rain=(2, 3))
    plain = pv.simulate(f, CFG)
    evap = pv.simulate(f, CFG, moisture=sw.WaterConfig())
    assert plain["water_mm"][0, -1] == pytest.approx(0.5)
    assert evap["water_mm"][0, -1] == 0
    wet = (evap["water_mm"][0] > 0) & (plain["water_mm"][0] > 0)
    assert (evap["surface_c"][0, wet] <= plain["surface_c"][0, wet] + 1e-9).all()
    assert (plain["surface_c"][0, wet] - evap["surface_c"][0, wet]).max() > 0.3


def test_saturated_air_has_no_net_exchange():
    stores = (np.array([0.3]), np.zeros(1), np.zeros(1), np.zeros(1))
    for t in (-5.0, 0.5, 8.0):
        ts = np.array([t])
        for cfg in (sw.WaterConfig(), ALL):
            _, q, ev, sb, dw, fr = sw.exchange(cfg, stores, ts, ts, 18.0, 950.0, 600)
            assert abs(q) < 1e-9 and ev == sb == dw == fr == 0 or t < 0


def test_condensation_only_when_air_is_moister_than_the_surface():
    zero = (np.zeros(1),) * 4
    warm, cold = np.array([2.0]), np.array([-3.0])
    _, q, ev, _, dw, fr = sw.exchange(ALL, zero, warm, np.array([4.0]), 18.0, 950.0, 600)
    assert dw > 0 and fr == 0 and q < 0 and ev == 0
    new, q, _, _, dw, fr = sw.exchange(ALL, zero, cold, np.array([-1.0]), 18.0, 950.0, 600)
    assert fr > 0 and dw == 0 and new[3] == fr
    new, *_ = sw.exchange(sw.WaterConfig(), zero, warm, np.array([4.0]), 18.0, 950.0, 600)
    assert all(x == 0 for x in new)


def test_evaporation_is_limited_by_available_water():
    stores = (np.array([0.002]), np.zeros(1), np.zeros(1), np.array([1.0]))
    new, q, ev, sb, *_ = sw.exchange(
        sw.WaterConfig(), stores, np.array([20.0]), np.array([-20.0]), 500.0, 950.0, 3600
    )
    assert ev == pytest.approx(0.002) and new[0] == 0 and new[3] == 1.0 and sb == 0
    assert q == pytest.approx(sw.LV * 0.002)


def test_rate_rises_with_surface_temperature_and_wind():
    stores = (np.full(3, 5.0), np.zeros(3), np.zeros(3), np.zeros(3))
    dew = np.full(3, -5.0)
    _, _, by_t, *_ = sw.exchange(
        sw.WaterConfig(), stores, np.array([0.5, 5, 15]), dew, 15, 950, 600
    )
    h = np.array([10.0, 15.0, 25.0])
    _, _, by_h, *_ = sw.exchange(sw.WaterConfig(), stores, np.full(3, 5.0), dew, h, 950, 600)
    assert (np.diff(by_t) > 0).all() and (np.diff(by_h) > 0).all()
    np.testing.assert_allclose(by_h / by_h[0], h / h[0])


def test_time_step_convergence():
    f = forcing(rain=(2, 3, 4), cold_after=40)
    runs = {m: pv.simulate(f, CFG.with_(timestep_minutes=m), moisture=ALL) for m in (1, 2, 5, 10)}
    ref = runs[1]
    first_dry = {m: int(np.argmax(r["water_mm"][0, 5:] == 0)) for m, r in runs.items()}
    worst = [np.abs(runs[m]["surface_c"] - ref["surface_c"]).max() for m in (2, 5, 10)]
    assert worst[0] < worst[1] < worst[2] < 1.0
    for m in (5, 10):
        assert np.abs(runs[m]["surface_c"] - ref["surface_c"]).mean() < 0.05
        assert abs(first_dry[m] - first_dry[1]) <= 1
        assert abs(runs[m]["evaporated_mm"][0] - ref["evaporated_mm"][0]) < 0.01


def test_freeze_thaw_conserves_water_and_ice_only_sublimates_when_enabled():
    f = forcing(hours=96, air=1.0, dew=0.5, rain=(1, 2))
    f["air_c"][:, 6:40] = -8.0
    f["dew_c"][:, 6:40] = -12.0
    f["air_c"][:, 40:] = 6.0
    f["dew_c"][:, 40:] = 0.0
    f["solar"][:] = 0
    off = pv.simulate(f, CFG, moisture=sw.WaterConfig())
    on = pv.simulate(f, CFG, moisture=sw.WaterConfig(sublimation=True))
    frozen = slice(10, 40)
    assert off["ice_mm"][0, frozen].min() > 0
    assert np.ptp(off["ice_mm"][0, frozen]) < 1e-12
    assert np.diff(on["ice_mm"][0, frozen]).max() <= 1e-12 and on["sublimated_mm"][0] > 0
    for o in (off, on):
        assert abs(o["water_residual_mm"][0]) < 1e-9
        assert o["ice_mm"][0, -1] == 0 and o["water_mm"][0, -1] < o["water_mm"][0, 45]


def test_missing_humidity_leaves_only_that_run_unknown():
    f = forcing(runs=2, rain=(2, 3))
    f["dew_c"][1, 10] = np.nan
    o = pv.simulate(f, CFG, moisture=sw.WaterConfig())
    single = pv.simulate({k: v[:1] for k, v in f.items()}, CFG, moisture=sw.WaterConfig())
    assert np.isnan(o["water_mm"][1, 11:]).all()
    np.testing.assert_array_equal(o["water_mm"][0], single["water_mm"][0])


def test_saturation_against_murphy_and_koop_and_standard_pressure():
    t = np.linspace(-40, 30, 71)
    k = t + 273.15
    water = np.exp(
        54.842763
        - 6763.22 / k
        - 4.210 * np.log(k)
        + 0.000367 * k
        + np.tanh(0.0415 * (k - 218.8))
        * (53.878 - 1331.22 / k - 9.44523 * np.log(k) + 0.014025 * k)
    )
    np.testing.assert_allclose(sw.saturation_water_hpa(t) * 100, water, rtol=4e-3)
    ti, ki = t[t <= 0], k[t <= 0]
    ice = np.exp(9.550426 - 5723.265 / ki + 3.53068 * np.log(ki) - 0.00728332 * ki)
    np.testing.assert_allclose(sw.saturation_ice_hpa(ti) * 100, ice, rtol=4e-3)
    assert sw.pressure_hpa(0) == pytest.approx(1013.25)
    assert sw.pressure_hpa(1000) == pytest.approx(898.75, abs=0.1)
