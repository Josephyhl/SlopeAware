"""The hourly surface kernel must equal the general simulation to the last bit (Phase 12D)."""

from dataclasses import fields, replace

import numpy as np
import pandas as pd
import pytest

from slopeaware.surface import reconstruction as rc
from slopeaware.surface.hourly import hourly_states, supports
from slopeaware.surface.maintenance import MaintenanceEvent
from slopeaware.surface.simulation import simulate
from slopeaware.surface.state import SurfaceParameters, SurfaceState

HOURS = pd.date_range("2026-01-10T00:00Z", periods=40, freq="h")


def frame(seed, missing=None):
    """Hourly weather with thaws, rain, snow and night cooling."""
    rng = np.random.default_rng(seed)
    n = len(HOURS)
    temperature = np.cumsum(rng.normal(0, 1.5, n)) + rng.uniform(-6, 4)
    df = pd.DataFrame(
        {
            "temperature_c": temperature,
            "wind_speed_mps": rng.uniform(0, 9, n),
            "snowfall_cm": np.where(rng.random(n) < 0.4, rng.exponential(0.6, n), 0.0),
            "rain_mm": np.where(rng.random(n) < 0.3, rng.exponential(0.8, n), 0.0),
            "shortwave_radiation_w_m2": np.maximum(0, rng.normal(60, 120, n)),
            "source": "open_meteo",
        },
        index=HOURS,
    )
    df["precipitation_mm"] = df.rain_mm + df.snowfall_cm / 0.7
    if missing is not None:
        df.loc[HOURS[missing], "snowfall_cm"] = np.nan
    return df


def same(a, b):
    assert a.timestamp == b.timestamp and a.parameters == b.parameters
    for f in fields(SurfaceState):
        if f.name not in ("timestamp", "parameters"):
            x, y = getattr(a, f.name), getattr(b, f.name)
            assert x is y is None or float(x).hex() == float(y).hex(), f.name


PARAMETERS = {
    "training": rc.TRAINING,
    "defaults": SurfaceParameters(),
    "all_sinks": SurfaceParameters(
        infiltration_per_hour=0.3,
        frozen_infiltration_fraction=0.2,
        salt_washoff_fraction=0.4,
        wind_exchange_w_s_m3_k=1.5,
        extra_flux_w_m2=-20,
        freezing_point_c=-0.5,
        timestep_minutes=20,
    ),
    "no_exchange": SurfaceParameters(air_exchange_w_m2_k=0, drainage_per_hour=0),
}


@pytest.mark.parametrize("name", PARAMETERS)
@pytest.mark.parametrize("seed", range(6))
def test_states_equal_the_general_simulation(name, seed):
    f = rc.forcing(frame(seed))
    initial = SurfaceState(HOURS[0], -1.5, 4.0, 2.0, 0.7, 1.5, 3.0, parameters=PARAMETERS[name])
    events = [MaintenanceEvent(HOURS[0], a) for a in ("plowing", "salting")] if seed % 2 else []
    expected = [
        s.state
        for s in simulate(f.profile, HOURS[-1], initial, events=events)
        if s.state.timestamp.minute == 0
    ]
    times = f.profile.timestamp
    got = hourly_states(f.hourly_rows, times, 0, len(times) - 1, initial, events)
    assert len(got) == len(expected) == len(HOURS)
    for a, b in zip(got, expected):
        same(a, b)
    few = hourly_states(f.hourly_rows, times, 0, len(times) - 1, initial, events, keep=[1, 6])
    same(few[0], expected[1])
    same(few[1], expected[6])


@pytest.mark.parametrize("missing", [None, 0, 1, 17, 39])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_scenarios_equal_the_general_simulation(monkeypatch, seed, missing):
    f = rc.forcing(frame(seed, missing))
    fast = rc.scenarios(f, HOURS[0], HOURS[-1])
    with monkeypatch.context() as m:
        m.setattr(rc.Forcing, "hourly_rows", None)
        slow = rc.scenarios(rc.forcing(frame(seed, missing)), HOURS[0], HOURS[-1])
    assert list(fast) == list(slow)
    for k in fast:
        pd.testing.assert_frame_equal(fast[k], slow[k], check_exact=True, check_freq=False)
    a, b = fast["none"].attrs["states"], slow["none"].attrs["states"]
    assert list(a) == list(b)
    for t in a:
        same(a[t], b[t])


def test_unusual_weather_uses_the_general_simulation():
    df = frame(3)
    gap = rc.forcing(df.drop(HOURS[5]))
    assert gap.hourly_rows is None
    assert len(rc.run(gap, HOURS[0], HOURS[-1])) == len(HOURS)
    half = df.set_axis(HOURS + pd.Timedelta(minutes=30))
    assert rc.forcing(half).hourly_rows is None
    assert not supports(SurfaceState.unknown(HOURS[0]))
    uneven = replace(rc.TRAINING, timestep_minutes=7)
    assert not supports(SurfaceState.dry(HOURS[0], 0.0, uneven))
    f = rc.forcing(df)
    late = [MaintenanceEvent(HOURS[4] + pd.Timedelta(minutes=10), "salting")]
    states = rc.run(f, HOURS[0], HOURS[-1], events=late).attrs["states"]
    assert states[HOURS[5]].cumulative_salt_applied_g_m2 == rc.TRAINING.salt_dose_g_m2
