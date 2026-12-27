import numpy as np
import pandas as pd
import pytest

from slopeaware.ml.readiness import compatibility
from slopeaware.surface import reconstruction as rc


def hours(temps, snow=0.0, rain=0.0, source="open_meteo", solar=0.0):
    n = len(temps)
    idx = pd.date_range("2025-01-01", periods=n, freq="h", tz="UTC", name="time_utc")
    snow = np.broadcast_to(snow, n).astype(float)
    rain = np.broadcast_to(rain, n).astype(float)
    ratio = rc.RATIO[source]
    return pd.DataFrame(
        {
            "temperature_c": temps,
            "snowfall_cm": snow,
            "rain_mm": rain,
            "precipitation_mm": rain + snow * 10 / ratio,
            "shortwave_radiation_w_m2": solar,
            "wind_speed_mps": 2.0,
            "source": source,
        },
        index=idx,
    )


def total_water(state):
    return state.accounted_water_mm


def test_components_count_snow_water_once():
    om = hours([-5] * 3, snow=0.7, rain=0.2)
    snow, rain = rc.components(om)
    assert np.allclose(snow, 1.0) and np.allclose(rain, 0.2)
    assert np.allclose(snow + rain, om.precipitation_mm)
    nws = pd.DataFrame(
        {
            "snowfall_cm": [2.0, 0.5, np.nan],
            "precipitation_mm": [1.0, 3.0, np.nan],
            "rain_mm": np.nan,
            "ice_accumulation_mm": [0.0, 1.0, 0.0],
            "source": "nws",
        }
    )
    snow, rain = rc.components(nws)
    assert snow.tolist()[:2] == [1.0, 0.5] and rain.tolist()[:2] == [0.0, 2.5]
    assert np.isnan(snow.iloc[2]) and np.isnan(rain.iloc[2])


def test_water_is_conserved_and_stores_stay_nonnegative():
    temps = [-3] * 10 + [4] * 10 + [-6] * 10
    df = hours(
        temps,
        snow=np.r_[np.full(10, 1.4), np.zeros(20)],
        rain=np.r_[np.zeros(10), np.full(10, 1.0), np.zeros(10)],
    )
    f = rc.forcing(df)
    out = rc.run(f, df.index[0], df.index[-1])
    states = out.attrs["states"]
    added = (df.precipitation_mm.iloc[1:]).sum()
    first, last = states[df.index[0]], states[df.index[-1]]
    assert total_water(last) - total_water(first) == pytest.approx(added)
    cols = ["fresh_snow_swe_mm", "packed_snow_swe_mm", "liquid_water_mm", "ice_swe_mm"]
    assert (out[cols].to_numpy() >= 0).all()


def test_rain_then_freeze_makes_ice_that_melts_again():
    temps = [3] * 6 + [-8] * 8 + [6] * 10
    df = hours(temps, rain=np.r_[np.full(6, 1.0), np.zeros(18)])
    out = rc.run(rc.forcing(df), df.index[0], df.index[-1])
    assert out.liquid_water_mm.iloc[5] > 0 and out.ice_swe_mm.iloc[5] == 0
    assert out.ice_thickness_mm.iloc[13] > 0 and out.condition.iloc[13] == "ice"
    assert out.ice_swe_mm.iloc[-1] == 0 and out.condition.iloc[-1] in ("wet", "dry")


def test_plowing_removes_snow_salt_does_not_change_ice():
    df = hours([-6] * 12, snow=1.4)
    f = rc.forcing(df)
    base = rc.run(f, df.index[0], df.index[-1])
    plowed = rc.plowed(f, base, 1)
    salted = rc.plowed(f, base, 1, salt=True)
    t = df.index[-1]
    assert plowed.loc[t, "snow_depth_cm"] < base.loc[t, "snow_depth_cm"]
    assert plowed.loc[df.index[0], "status"] == "insufficient_history"
    cols = ["snow_depth_cm", "ice_thickness_mm", "liquid_water_mm"]
    assert np.allclose(plowed[cols].to_numpy(float), salted[cols].to_numpy(float), equal_nan=True)


def test_custom_events_match_relative_plowing(tmp_path):
    df = hours([-6] * 12, snow=1.4)
    f = rc.forcing(df)
    base = rc.run(f, df.index[0], df.index[-1])
    path = tmp_path / "events.csv"
    path.write_text("time_local,action,source,note\n2024-12-31 23:00,plowing,assumed,\n")
    events = rc.load_events(path)
    assert events.time_utc[0] == df.index[4]
    own = rc.custom(f, df.index[0], df.index[-1], events)
    rel = rc.plowed(f, base, 3)
    t = df.index[7]
    assert own.loc[t, "snow_depth_cm"] == pytest.approx(rel.loc[t, "snow_depth_cm"])
    assert own.loc[df.index[3], "snow_depth_cm"] == base.loc[df.index[3], "snow_depth_cm"]
    path.write_text("time_local,action,source,note\n2024-12-31 23:00,plowing,priority,\n")
    with pytest.raises(ValueError):
        rc.load_events(path)


def test_missing_weather_is_never_filled():
    temps = [-2.0] * 5 + [np.nan] + [-2.0] * 5
    df = hours(temps, snow=0.7)
    out = rc.run(rc.forcing(df), df.index[0], df.index[-1])
    assert (out.status.iloc[:5] == "known").all()
    assert (out.status.iloc[6:] == "missing_weather").all()
    assert out.snow_depth_cm.iloc[6:].isna().all() and (out.condition.iloc[6:] == "unknown").all()
    df.loc[df.index[3], "snowfall_cm"] = np.nan
    snow, _ = rc.components(df)
    assert np.isnan(snow.iloc[3])


def test_states_do_not_see_later_weather():
    df = hours([-4] * 12, snow=0.7)
    later = df.copy()
    later.iloc[8:, later.columns.get_loc("temperature_c")] = 10.0
    later.iloc[8:, later.columns.get_loc("snowfall_cm")] = 5.0
    later["precipitation_mm"] = later.snowfall_cm * 10 / 7
    a = rc.run(rc.forcing(df), df.index[0], df.index[-1])
    b = rc.run(rc.forcing(later), df.index[0], df.index[-1])
    cut = df.index[7]
    pd.testing.assert_frame_equal(a.loc[:cut], b.loc[:cut])
    assert not a.loc[df.index[-1]].equals(b.loc[df.index[-1]])


def test_runs_are_deterministic_and_envelope_stays_open_on_unknowns():
    df = hours([-3] * 10, snow=0.7)
    f = rc.forcing(df)
    one = rc.scenarios(f, df.index[0], df.index[-1])
    two = rc.scenarios(f, df.index[0], df.index[-1])
    for k in one:
        pd.testing.assert_frame_equal(one[k], two[k])
    # A 12 h plow is undefined in a 10 h run, so the full range never closes.
    assert rc.envelope(list(one.values())).snow_depth_cm_min.isna().all()
    two_only = rc.envelope([one["none"], one["plowed_1h"]]).iloc[-1]
    assert two_only.snow_depth_cm_min < two_only.snow_depth_cm_max


def test_perturbations_keep_precipitation_consistent():
    df = hours([-1] * 6, snow=0.7, rain=0.1)
    f = rc.perturb(rc.forcing(df), temperature_c=-2, snowfall_factor=1.5)
    p = f.profile
    assert np.allclose(p.air_temperature_c, -3)
    assert np.allclose(p.precipitation_rate_mm_h, p.snowfall_rate_cm_h + p.rainfall_rate_mm_h)
    assert np.allclose(p.snowfall_rate_cm_h[1:], 1.5)


def test_feature_compatibility_statuses():
    train = pd.DataFrame({"a": [0.0, 1.0, 2.0] * 40, "b": [1.0] * 120, "tire_type": "winter"})
    train.loc[0, "a"] = -50
    report = compatibility({"a": 5.0, "b": np.nan}, train, {"a", "b", "tire_type"}).set_index(
        "feature"
    )
    assert report.loc["a", "status"] == "out_of_distribution"
    assert report.loc["b", "status"] == "missing"
    assert report.loc["tire_type", "status"] == "user_input"
    assert (
        compatibility({"a": -10.0}, train, {"a"}).set_index("feature").loc["a", "status"] == "tail"
    )
