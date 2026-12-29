"""Surface reconstruction from real hourly weather with the single-layer model.

Parameters match the v1.0 training data (no compaction, 10 min steps, dry start at the
beginning of the history). Every scenario is an explicit assumption; none is weighted.
"""

from dataclasses import dataclass, replace
from functools import cached_property

import numpy as np
import pandas as pd

from ..weather.profile import VARIABLES, WeatherProfile
from .classification import classify
from .hourly import hourly_states, supports
from .maintenance import MaintenanceEvent
from .simulation import simulate
from .state import SurfaceParameters, SurfaceState

TRAINING = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
# Open-Meteo and ERA5 snowfall is 0.7 cm per mm of water (precipitation equals rain plus
# snowfall / 0.7 to rounding). NWS publishes no ratio; 10 is the model default.
RATIO = {"open_meteo": 7.0, "era5": 7.0, "nws": 10.0}
MIN_HISTORY_H = 24
PLOW_HOURS = (1, 3, 6, 12)
STATE_COLUMNS = (
    "fresh_snow_swe_mm",
    "packed_snow_swe_mm",
    "liquid_water_mm",
    "ice_swe_mm",
    "snow_depth_cm",
    "ice_thickness_mm",
    "surface_temperature_c",
    "condition",
    "status",
)


@dataclass(frozen=True)
class Forcing:
    profile: WeatherProfile
    provider: str
    kinds: pd.Series

    @cached_property
    def hourly_rows(self):
        """Plain numbers per row for `hourly_states`, or None unless rows are whole hours apart."""
        p = self.profile
        stamps = p.timestamp.as_unit("ns").asi8
        hour = 3_600_000_000_000
        gap = p.max_temperature_gap_hours
        if stamps[0] % hour or (np.diff(stamps) != hour).any() or (gap is not None and gap < 1):
            return None
        snow = p.snowfall_rate_cm_h * 10 / p.snow_to_liquid_ratio
        rain = p.rainfall_rate_mm_h + p.freezing_rain_rate_mm_h
        columns = (p.air_temperature_c, snow, rain, p.solar_radiation_w_m2, p.wind_speed_mps)
        return list(zip(*(c.tolist() for c in columns)))

    def window(self, start, end):
        t = self.profile.timestamp
        i, j = t.searchsorted(start), t.searchsorted(end, side="right")
        if i >= len(t) or t[i] != start or j - i < 2:
            raise ValueError("Window outside the forcing")
        p = self.profile
        cut = {name: getattr(p, name)[i:j] for name in VARIABLES}
        return replace(p, timestamp=t[i:j], **cut, precipitation_type=None)


def components(df):
    """Snow water and liquid (mm per hour) from each row's own source, counted once.

    Open-Meteo and ERA5 give rain and snowfall separately. NWS gives the liquid total and
    a snowfall amount, so snow water is capped at that total and the rest is liquid.
    """
    source = df["source"]
    snow = df.snowfall_cm * 10 / source.map(RATIO)
    nws = source == "nws"
    snow = snow.where(~nws, np.minimum(df.precipitation_mm, snow))
    rain = df.rain_mm.where(~nws, df.precipitation_mm - snow)
    return snow.astype(float), rain.astype(float)


def forcing(df, solar=None):
    """Hourly rows (UTC hour-end index, `source` column) to the model's weather profile.

    The profile carries snow as water at 10:1, which the model converts straight back,
    so provider snow ratios never reach the surface. Freezing rain enters as liquid and
    the energy balance freezes it.
    """
    df = df.sort_index()
    snow, rain = components(df)
    radiation = df.shortwave_radiation_w_m2 if solar is None else solar.reindex(df.index)
    profile = WeatherProfile(
        df.index,
        df.temperature_c.to_numpy(float),
        wind_speed_mps=df.wind_speed_mps.to_numpy(float),
        precipitation_rate_mm_h=(snow + rain).to_numpy(),
        snowfall_rate_cm_h=snow.to_numpy(),
        rainfall_rate_mm_h=rain.to_numpy(),
        freezing_rain_rate_mm_h=np.where(rain.notna(), 0.0, np.nan),
        solar_radiation_w_m2=radiation.to_numpy(float),
        max_temperature_gap_hours=3,
    )
    return Forcing(profile, "+".join(sorted(df.source.unique())), df.get("kind"))


def perturb(f: Forcing, temperature_c=0.0, snowfall_factor=1.0):
    p = f.profile
    snow = p.snowfall_rate_cm_h * snowfall_factor
    return replace(
        f,
        profile=replace(
            p,
            air_temperature_c=p.air_temperature_c + temperature_c,
            snowfall_rate_cm_h=snow,
            precipitation_rate_mm_h=snow + p.rainfall_rate_mm_h,
            precipitation_type=None,
        ),
    )


def row(state: SurfaceState, status: str):
    if status != "known":
        unknown = dict.fromkeys(STATE_COLUMNS[:-2], np.nan)
        return unknown | {"condition": "unknown", "status": status}
    return {
        "fresh_snow_swe_mm": state.fresh_snow_swe_mm,
        "packed_snow_swe_mm": state.packed_snow_swe_mm,
        "liquid_water_mm": state.liquid_water_mm,
        "ice_swe_mm": state.ice_swe_mm,
        "snow_depth_cm": state.total_snow_depth_cm,
        "ice_thickness_mm": state.ice_thickness_mm,
        "surface_temperature_c": state.surface_temperature_c,
        "condition": classify(state)["condition"],
        "status": status,
    }


def run(f: Forcing, start, end, *, initial=None, params=TRAINING, events=()):
    """Hourly states from `start` to `end`. Each state uses weather up to its own hour only."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if (end - start) < pd.Timedelta(hours=1):
        raise ValueError("Need at least one hour")
    times = f.profile.timestamp
    i, j = times.searchsorted(start), times.searchsorted(end)
    if i >= len(times) or times[i] != start:
        raise ValueError("Window outside the forcing")
    if initial is None:
        air = f.profile.air_temperature_c[i]
        initial = (
            SurfaceState.dry(start, float(air), params)
            if np.isfinite(air)
            else SurfaceState.unknown(start, params)
        )
    if (
        f.hourly_rows is not None
        and j < len(times)
        and times[j] == end
        and initial.timestamp == start
        and supports(initial)
        and all(e.timestamp == start for e in events)
    ):
        states = hourly_states(f.hourly_rows, times, i, j, initial, events)
        hours = {
            t: (state, "known" if state is not None else "missing_weather")
            for t, state in zip(times[i : j + 1], states)
        }
    else:
        steps = simulate(f.window(start, end), end, initial, events=events)
        hours = {
            s.state.timestamp: (s.state, s.status) for s in steps if s.state.timestamp.minute == 0
        }
    frame = pd.DataFrame(
        [row(state, status) for state, status in hours.values()],
        index=pd.DatetimeIndex(list(hours), name="time_utc"),
    )
    frame.attrs["states"] = {t: state for t, (state, status) in hours.items() if status == "known"}
    return frame


def plowed(f: Forcing, base: pd.DataFrame, hours_ago: int, salt=False):
    """State at each hour if the road was plowed (and salted) `hours_ago` hours earlier.

    Before that pass the history equals the no-maintenance run, so it restarts from it.
    """
    states = base.attrs["states"]
    rows = {}
    for t in base.index:
        t0 = t - pd.Timedelta(hours=hours_ago)
        if t0 not in states:
            rows[t] = row(None, "insufficient_history" if t0 < base.index[0] else "unknown")
            continue
        actions = [MaintenanceEvent(t0, "plowing")]
        if salt:
            actions.append(MaintenanceEvent(t0, "salting"))
        rows[t] = run(f, t0, t, initial=states[t0], events=actions).iloc[-1].to_dict()
    return pd.DataFrame.from_dict(rows, orient="index").rename_axis("time_utc")


def scenarios(f: Forcing, start, end, *, params=TRAINING):
    """No maintenance plus a plow pass 1, 3, 6 or 12 h before each hour."""
    base = run(f, start, end, params=params)
    passes = _plow_passes(f, base) if f.hourly_rows is not None else None
    if passes is None:
        return {"none": base} | {f"plowed_{k}h": plowed(f, base, k) for k in PLOW_HOURS}
    return {"none": base} | {f"plowed_{k}h": frame for k, frame in passes.items()}


def _plow_passes(f, base):
    """`plowed` for all PLOW_HOURS at once, or None if a state needs the general simulation.

    Each state depends on the weather up to its own hour only, so the hours after one pass are
    one run, and its states 1, 3, 6 and 12 h later serve the four scenarios.
    """
    states, times = base.attrs["states"], f.profile.timestamp
    if not all(supports(s) for s in states.values()):
        return None
    first = times.searchsorted(base.index[0])
    last = first + len(base) - 1
    rows = {k: [None] * len(base) for k in PLOW_HOURS}
    for n, t0 in enumerate(base.index):
        ks = [k for k in PLOW_HOURS if n + k < len(base)]
        if not ks or t0 not in states:
            continue
        i = first + n
        after = hourly_states(
            f.hourly_rows,
            times,
            i,
            min(i + max(ks), last),
            states[t0],
            (MaintenanceEvent(t0, "plowing"),),
            keep=ks,
        )
        for k, state in zip(ks, after):
            rows[k][n + k] = row(state, "known" if state is not None else "missing_weather")
    out = {}
    for k in PLOW_HOURS:
        early = [row(None, "insufficient_history")] * min(k, len(base))
        rest = [r if r is not None else row(None, "unknown") for r in rows[k][k:]]
        out[k] = pd.DataFrame(early + rest, index=base.index.rename("time_utc"))
    return out


def load_events(path, tz="America/New_York"):
    """Maintenance events from a CSV with time_local, action, source (record or assumed), note."""
    df = pd.read_csv(path, comment="#")
    if not set(df.source) <= {"record", "assumed"}:
        raise ValueError("source must be record or assumed")
    df["time_utc"] = pd.to_datetime(df.time_local).dt.tz_localize(tz).dt.tz_convert("UTC")
    return df.sort_values("time_utc").reset_index(drop=True)


def custom(f: Forcing, start, end, events: pd.DataFrame, *, params=TRAINING):
    """No-maintenance history with the listed events applied at their own times."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    inside = events[(events.time_utc > start) & (events.time_utc <= end)]
    actions = [MaintenanceEvent(t, a) for t, a in zip(inside.time_utc, inside.action)]
    return run(f, start, end, params=params, events=actions)


def envelope(frames, columns=("snow_depth_cm", "ice_thickness_mm", "liquid_water_mm")):
    """Min and max over scenarios, per hour. Unknown in any scenario leaves the range open."""
    stack = {c: pd.concat([fr[c] for fr in frames], axis=1) for c in columns}
    out = {}
    for c, s in stack.items():
        complete = s.notna().all(axis=1)
        out[c + "_min"] = s.min(axis=1).where(complete)
        out[c + "_max"] = s.max(axis=1).where(complete)
    conditions = pd.concat([fr["condition"] for fr in frames], axis=1)
    out["conditions"] = conditions.apply(lambda r: "|".join(sorted(set(r))), axis=1)
    return pd.DataFrame(out)


CONDITIONS = ("dry", "wet", "fresh_snow", "packed_snow", "ice", "slush", "mixed", "unknown")


def units(samples):
    """Samples sharing an Open-Meteo cell and an NWS cell get one forcing unit."""
    keys = [(str(s["open_meteo_cell"]), s["nws_grid"]) for s in samples]
    ids = {k: i for i, k in enumerate(dict.fromkeys(keys))}
    return [ids[k] for k in keys], list(ids)


def assign(d, samples, unit_of):
    """Unit of each route distance from the nearest weather sample."""
    at = np.array([s["distance_m"] for s in samples])
    nearest = np.abs(np.asarray(d)[:, None] - at[None, :]).argmin(axis=1)
    return np.array(unit_of)[nearest], nearest


def series(values, digits=2):
    return [None if pd.isna(v) else round(float(v), digits) for v in values]


def run_json(fr):
    return {
        "snowCm": series(fr.snow_depth_cm, 1),
        "iceMm": series(fr.ice_thickness_mm),
        "waterMm": series(fr.liquid_water_mm, 1),
        "temperatureC": series(fr.surface_temperature_c.where(fr.snow_depth_cm.notna()), 1),
        "condition": [CONDITIONS.index(c) for c in fr.condition],
    }


def mask_spin_up(frames, start):
    """Hours with less than MIN_HISTORY_H of history become insufficient_history."""
    spin = pd.Timestamp(start) + pd.Timedelta(hours=MIN_HISTORY_H)
    for fr in frames:
        early = fr.index < spin
        fr.loc[early, ["snow_depth_cm", "ice_thickness_mm", "liquid_water_mm"]] = np.nan
        fr.loc[early, ["condition", "status"]] = ["unknown", "insufficient_history"]
