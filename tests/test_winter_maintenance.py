import numpy as np
import pytest

from slopeaware.surface import pavement_v2 as pv
from slopeaware.surface import surface_water as sw
from slopeaware.surface import winter_maintenance as wm

CFG = pv.Config(albedo=True, longwave=True, column=True, sky="prata", albedo_asphalt=0.25)
CFG = CFG.with_(h0=13.4, h_wind=1.8)
WATER = sw.WaterConfig(drainage="overflow", capacity_mm=0.5)
TR = wm.TreatmentConfig()
L = pv.LATENT_HEAT_J_KG


def forcing(hours=96, runs=1, air=-5.0, snow=(), rain=(), seed=None, plow=(), salt=()):
    t = np.arange(hours + 1)
    f = dict(
        air_c=np.full((runs, hours + 1), air),
        dew_c=np.full((runs, hours + 1), air - 2),
        cloud=np.full((runs, hours + 1), 0.6),
        wind=np.full((runs, hours + 1), 3.0),
        solar=np.tile(np.clip(350 * np.sin(2 * np.pi * (t - 7) / 24), 0, None), (runs, 1)),
        snow_mm=np.zeros((runs, hours + 1)),
        rain_mm=np.zeros((runs, hours + 1)),
        plow=np.zeros((runs, hours + 1)),
        salt_g_m2=np.zeros((runs, hours + 1)),
        pressure_hpa=np.full(runs, 950.0),
    )
    for h in snow:
        f["snow_mm"][:, h] = 1.0
    for h in rain:
        f["rain_mm"][:, h] = 1.0
    for h in plow:
        f["plow"][:, h] = 1
    for h, g in salt:
        f["salt_g_m2"][:, h] = g
    if seed is not None:
        rng = np.random.default_rng(seed)
        f["air_c"] = f["air_c"] + rng.normal(0, 5, f["air_c"].shape)
        f["dew_c"] = f["air_c"] - rng.uniform(0, 5, f["air_c"].shape)
        p = rng.exponential(0.7, f["air_c"].shape) * (rng.random(f["air_c"].shape) < 0.2)
        f["snow_mm"], f["rain_mm"] = p * (f["air_c"] < 0), p * (f["air_c"] >= 0)
        f["plow"] = (rng.random(f["air_c"].shape) < 0.1).astype(float)
        f["salt_g_m2"] = 15 * f["plow"] * (rng.random(f["air_c"].shape) < 0.7)
    return f


def test_freezing_point_follows_the_table_and_the_eutectic():
    w = wm.NACL_FRACTION
    assert wm.NACL_FREEZING_C[0] == 0 and np.all(np.diff(wm.NACL_FREEZING_C) < 0)
    assert len(w) > 5 and wm.TABLE_SOURCE
    water = 1.0
    salt = 1000 * water * w / (1 - w)
    np.testing.assert_allclose(
        wm.freezing_point_c(salt, np.full_like(salt, water)), wm.NACL_FREEZING_C
    )
    assert wm.freezing_point_c(np.array([0.0]), np.array([1.0]))[0] == 0
    assert wm.freezing_point_c(np.array([5.0]), np.array([0.0]))[0] == wm.EUTECTIC_C
    huge = wm.freezing_point_c(np.array([1e5]), np.array([0.1]))[0]
    assert huge == pytest.approx(wm.EUTECTIC_C)


def test_water_activity():
    assert wm.water_activity(np.array([0.0]), np.array([1.0]))[0] == 1
    # Dilute: close to ideal Raoult (1 % NaCl, two ions per formula unit).
    a = wm.water_activity(np.array([10.1]), np.array([1.0]))[0]
    raoult = (1000 / 18.015) / (1000 / 18.015 + 2 * 10.1 / 58.44)
    assert a == pytest.approx(raoult, abs=1e-3)
    # Near saturation: Greenspan (1977) gives 0.755 for saturated NaCl at 0 C.
    a = wm.water_activity(np.array([1e4]), np.array([1.0]))[0]
    assert 0.75 < a < 0.85
    salts = np.linspace(0, 300, 30)
    assert np.all(np.diff(wm.water_activity(salts, np.ones(30))) <= 0)


@pytest.mark.parametrize("t_c", [-2.0, -6.0, -12.0])
def test_brine_equilibrium_on_freezing(t_c):
    stiff = np.array([2.0e6])
    water, salt = np.array([1.0]), np.array([20.0])
    budget = t_c * stiff
    d = wm.phase_change(budget, stiff, L, water, np.array([0.0]), salt)
    t_after = (budget + L * d) / stiff
    if d[0] < water[0]:
        tf = wm.freezing_point_c(salt, water - d)
        assert t_after[0] == pytest.approx(tf[0], abs=1e-6)
    assert 0 <= d[0] <= water[0]


def test_salt_melts_ice_and_cools_the_surface():
    stiff = np.array([2.0e6])
    budget = -4.0 * stiff
    d = wm.phase_change(budget, stiff, L, np.array([0.0]), np.array([2.0]), np.array([30.0]))
    assert d[0] < 0
    t_after = (budget + L * d) / stiff
    assert t_after[0] < -4.0
    assert t_after[0] == pytest.approx(wm.freezing_point_c(np.array([30.0]), -d)[0], abs=1e-6)


def test_no_melting_below_the_eutectic():
    stiff = np.array([2.0e6])
    budget = (wm.EUTECTIC_C - 3) * stiff
    d = wm.phase_change(budget, stiff, L, np.array([0.5]), np.array([2.0]), np.array([50.0]))
    assert d[0] == pytest.approx(0.5)


def test_without_salt_the_plain_phase_change_is_kept():
    rng = np.random.default_rng(0)
    budget = rng.normal(0, 5e5, 50)
    water, ice = rng.uniform(0, 2, 50), rng.uniform(0, 2, 50)
    d = wm.phase_change(budget, np.full(50, 2e6), L, water, ice, np.zeros(50))
    np.testing.assert_allclose(d, np.clip(-budget / L, -ice, water))


def test_plow_leaves_the_residual_and_takes_fresh_snow_first():
    fresh, packed, removed = wm.plow(np.array([3.0, 0.2]), np.array([1.0, 0.1]), 0.5)
    np.testing.assert_allclose(fresh + packed, [0.5, 0.3])
    np.testing.assert_allclose(removed, [3.5, 0.0])
    np.testing.assert_allclose(packed, [0.5, 0.1])


def test_salt_losses():
    cfg = TR.with_(loss_wet_per_hour=0.2, loss_dry_per_hour=0.01)
    salt = np.array([10.0, 10.0, 10.0])
    water = np.array([0.0, 0.5, 0.5])
    runoff = np.array([0.0, 0.0, 0.5])
    left, traffic, washed = wm.salt_losses(cfg, salt, water, runoff, 3600)
    np.testing.assert_allclose(traffic, 10 * (1 - np.exp([-0.01, -0.2, -0.2])))
    np.testing.assert_allclose(washed, [0, 0, (10 - traffic[2]) / 2])
    np.testing.assert_allclose(left + traffic + washed, salt)


def test_untreated_scenario_matches_10c5b():
    f = forcing(hours=240, runs=4, seed=1)
    f["plow"][:] = 0
    f["salt_g_m2"][:] = 0
    a = pv.simulate(f, CFG, moisture=WATER)
    b = pv.simulate(f, CFG, moisture=WATER, treatment=TR)
    for k in ("surface_c", "water_mm", "ice_mm", "snow_mm"):
        np.testing.assert_allclose(b[k], a[k], rtol=0, atol=1e-12)


def test_mass_and_energy_balances_with_treatment():
    f = forcing(hours=480, runs=6, seed=2)
    o = pv.simulate(f, CFG, moisture=WATER.with_(sublimation=True), treatment=TR)
    assert np.abs(o["water_residual_mm"]).max() < 1e-9
    assert np.abs(o["salt_residual_g_m2"]).max() < 1e-9
    assert o["energy_residual_j_m2"] < 1e-3
    for k in ("water_mm", "ice_mm", "snow_mm", "salt_g_m2"):
        assert np.nanmin(o[k]) >= -1e-12
    assert (o["plowed_mm"] > 0).all() and (o["salt_washed_g_m2"] > 0).all()


def test_plow_pass_clears_snow_to_the_residual():
    f = forcing(snow=range(5, 15), plow=[16])
    o = pv.simulate(f, CFG, moisture=WATER, treatment=TR)
    assert o["snow_mm"][0, 15] > 5
    assert o["snow_mm"][0, 16] <= TR.residual_snow_mm + 1e-9


def test_salt_keeps_the_road_liquid_below_zero_and_wears_off():
    f = forcing(air=-4.0, rain=range(5, 7), salt=[(5, 30.0)], hours=200)
    f["air_c"][:, :8] = 1.0
    plain = pv.simulate(f, CFG, moisture=WATER, treatment=TR.with_(scatter_fraction=0))
    f0 = {k: v.copy() for k, v in f.items()}
    f0["salt_g_m2"][:] = 0
    bare = pv.simulate(f0, CFG, moisture=WATER, treatment=TR)
    h = 24
    assert bare["ice_mm"][0, h] > 0.1
    assert plain["ice_mm"][0, h] < bare["ice_mm"][0, h]
    assert plain["salt_g_m2"][0, -1] < plain["salt_g_m2"][0, 8]


def test_timestep_convergence_with_salt_matches_the_untreated_model():
    f = forcing(hours=120, runs=3, seed=4)
    err = {}
    for tr in (None, TR):
        ref = pv.simulate(f, CFG.with_(timestep_minutes=1), moisture=WATER, treatment=tr)
        for m in (5, 20):
            o = pv.simulate(f, CFG.with_(timestep_minutes=m), moisture=WATER, treatment=tr)
            err[tr is None, m] = np.abs(o["surface_c"] - ref["surface_c"]).mean()
            if tr is not None:
                salt = np.abs(o["salt_g_m2"] - ref["salt_g_m2"]).mean()
                assert salt < 0.1 * ref["salt_g_m2"].mean()
    assert err[False, 5] < err[False, 20] / 2
    assert err[False, 5] < 1.5 * err[True, 5]


def test_schedule_is_causal_and_follows_the_rule():
    rng = np.random.default_rng(5)
    n = 300
    air = rng.normal(-4, 5, n)
    snow = rng.exponential(0.5, n) * (rng.random(n) < 0.25)
    rain = np.zeros(n)
    plow, salt = wm.schedule(snow, rain, air, dose_g_m2=15.0, period_h=3, delay_h=1)
    for cut in (50, 120, 200):
        s2 = snow.copy()
        s2[cut:] = rng.exponential(0.5, n - cut)
        p2, q2 = wm.schedule(s2, rain, air, dose_g_m2=15.0, period_h=3, delay_h=1)
        assert (p2[: cut + 1] == plow[: cut + 1]).all() and (q2[: cut + 1] == salt[: cut + 1]).all()
    assert (salt[(air < -9.4)[np.r_[0, np.arange(n - 1)]] & (np.arange(n) > 0)] == 0).all()
    one = np.zeros(40)
    one[10] = 1.0
    p, q = wm.schedule(one, np.zeros(40), np.full(40, -3.0), dose_g_m2=15.0, gap_h=3, delay_h=0)
    # Snow in hour 10: first pass at 11; active through 12, known until 13; cleanup at 14.
    assert np.flatnonzero(p).tolist() == [11, 14]
    assert (q[p > 0] == 15).all()
    no_plow, _ = wm.schedule(one, np.zeros(40), np.full(40, -3.0), plow=False)
    assert no_plow.sum() == 0


def test_anti_icing_needs_its_lead():
    one = np.zeros(40)
    one[20] = 1.0
    _, q = wm.schedule(one, np.zeros(40), np.full(40, -3.0), dose_g_m2=15.0, pretreat_g_m2=7.0)
    assert q[14] == 7.0
