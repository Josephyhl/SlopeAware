"""Surface reconstruction from real hourly weather with the single-layer model.

Parameters match the v1.0 training data (no compaction, 10 min steps, dry start at the
beginning of the history). Every scenario is an explicit assumption; none is weighted.
"""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from slopeaware.weather.profile import VARIABLES, WeatherProfile

from .classification import classify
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
    w = f.window(start, end)
    if initial is None:
        air = w.air_temperature_c[0]
        initial = (
            SurfaceState.dry(start, air, params)
            if np.isfinite(air)
            else SurfaceState.unknown(start, params)
        )
    steps = simulate(w, end, initial, events=events)
    hours = {s.state.timestamp: s for s in steps if s.state.timestamp.minute == 0}
    frame = pd.DataFrame(
        [row(s.state, s.status) | {"time_utc": t} for t, s in hours.items()]
    ).set_index("time_utc")
    frame.attrs["states"] = {t: s.state for t, s in hours.items() if s.status == "known"}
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
    out = {"none": base}
    for k in PLOW_HOURS:
        out[f"plowed_{k}h"] = plowed(f, base, k)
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
        "condition": [CONDITIONS.index(c) for c in fr.condition],
    }


def mask_spin_up(frames, start):
    """Hours with less than MIN_HISTORY_H of history become insufficient_history."""
    spin = pd.Timestamp(start) + pd.Timedelta(hours=MIN_HISTORY_H)
    for fr in frames:
        early = fr.index < spin
        fr.loc[early, ["snow_depth_cm", "ice_thickness_mm", "liquid_water_mm"]] = np.nan
        fr.loc[early, ["condition", "status"]] = ["unknown", "insufficient_history"]


def history_status(hours: float):
    return "known" if hours >= MIN_HISTORY_H else "insufficient_history"
