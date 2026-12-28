"""Hourly weather timelines, route sampling and weather indicators.

Indicators describe the weather, not the road surface. They use only rows valid at or before
the analysis time, and forecasts only if they were issued by then.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .features import weather_features
from .profile import WeatherProfile, utc
from .sources import COLUMNS

WINDOWS_H = (1, 6, 12, 24, 48, 72)


@dataclass
class RoutePoint:
    label: str
    distance_m: float
    lat: float
    lon: float
    road_elevation_m: float
    reasons: list = field(default_factory=list)


def route_samples(distance_m, lat, lon, elevation_m, focus, spacing_m, elevation_step_m=50):
    """Named focus points, regular points every spacing_m and points where the road elevation
    has changed by elevation_step_m since the previous sample."""
    d = np.asarray(distance_m, float)
    pick = {}

    def add(i, label, reason):
        p = pick.setdefault(i, RoutePoint(label, d[i], lat[i], lon[i], float(elevation_m[i])))
        if label and not p.label:
            p.label = label
        p.reasons.append(reason)

    for label, at in focus.items():
        add(int(np.abs(d - at).argmin()), label, "focus")
    for at in np.arange(0, d[-1], spacing_m):
        add(int(np.abs(d - at).argmin()), "", "spacing")
    last = elevation_m[0]
    for i, z in enumerate(elevation_m):
        if not np.isfinite(last):  # a gap in the elevation at the start
            last = z
        if abs(z - last) >= elevation_step_m:
            add(i, "", "elevation")
            last = z
    points = [pick[i] for i in sorted(pick)]
    for p in points:
        p.label = p.label or f"km {p.distance_m / 1000:.1f}"
    return points


def group_by_cell(points, cell_of):
    """Points sharing a provider grid cell need one request: {cell: [points]}."""
    cells = {}
    for p in points:
        cells.setdefault(cell_of(p), []).append(p)
    return cells


def hourly(df, start, end):
    """Reindex to every hour in [start, end]; missing hours stay missing."""
    index = pd.date_range(utc(start).ceil("h"), utc(end).floor("h"), freq="h", name="time_utc")
    out = df.reindex(index)
    out["precipitation_type"] = out["precipitation_type"].fillna("unknown")
    out["kind"] = out["kind"].fillna("missing")
    out.attrs = dict(df.attrs)
    return out


def timeline(history, forecast, analysis_time, history_hours=72, forecast_hours=72):
    """History up to the analysis time, then forecast hours after it."""
    if not 1 <= history_hours <= 7 * 24:
        raise ValueError("History must be between 1 hour and 7 days")
    t = utc(analysis_time).floor("h")
    past = hourly(history[history.index <= t], t - pd.Timedelta(hours=history_hours), t)
    parts = [past]
    if forecast is not None:
        issued = forecast.attrs.get("issued_utc") or forecast.attrs.get("retrieved_utc")
        if issued is None or pd.Timestamp(issued) > utc(analysis_time):
            raise ValueError("Forecast issued after the analysis time")
        future = forecast[forecast.index > t]
        parts.append(
            hourly(future, t + pd.Timedelta(hours=1), t + pd.Timedelta(hours=forecast_hours))
        )
    out = pd.concat(parts)[list(COLUMNS)]
    out.attrs = {
        "history": dict(history.attrs),
        "forecast": dict(forecast.attrs) if forecast is not None else None,
    }
    return out


def window_sum(series, end, hours):
    """Total over (end - hours, end] and the share of hours present. NaN unless complete."""
    end = utc(end).floor("h")
    window = series[(series.index > end - pd.Timedelta(hours=hours)) & (series.index <= end)]
    present = int(window.notna().sum())
    coverage = present / hours
    return (float(window.sum()) if present == hours else np.nan), coverage


def profile(df):
    """WeatherProfile for the existing feature code. Precipitation type and total are left out:
    real sources do not satisfy its fixed 10:1 snow-to-liquid consistency check."""
    return WeatherProfile(
        timestamp=df.index,
        air_temperature_c=df.temperature_c.to_numpy(),
        relative_humidity_pct=df.relative_humidity_pct.clip(0, 100).to_numpy(),
        snowfall_rate_cm_h=df.snowfall_cm.to_numpy(),
        rainfall_rate_mm_h=df.rain_mm.to_numpy(),
        max_temperature_gap_hours=3,
    )


THERMAL = (
    "freezing_degree_hours",
    "thawing_degree_hours",
    "hours_below_freezing",
    "hours_above_freezing",
    "freeze_thaw_cycle_count",
    "freezing_crossing_count",
    "thawing_crossing_count",
    "hours_since_last_freezing_crossing",
    "rainfall_before_freezing_mm",
    "rainfall_before_freezing_mm_coverage_ratio",
    "min_temperature_c",
    "max_temperature_c",
    "temperature_coverage_ratio",
)


def indicators(df, analysis_time, history_hours=72):
    """Weather indicators from hours valid at or before the analysis time."""
    t = utc(analysis_time).floor("h")
    past = hourly(df[df.index <= t], t - pd.Timedelta(hours=history_hours), t)
    out = {"analysis_time_utc": t.isoformat(), "history_hours": history_hours}
    for name, unit in (("snowfall", "cm"), ("rain", "mm"), ("precipitation", "mm")):
        for h in (h for h in WINDOWS_H if h <= history_hours):
            total, coverage = window_sum(past[f"{name}_{unit}"], t, h)
            out[f"{name}_{h}h_{unit}"] = total
            out[f"{name}_{h}h_coverage"] = coverage
    snow = past.snowfall_cm
    wet = snow[snow > 0]
    out["hours_since_snowfall"] = (t - wet.index[-1]).total_seconds() / 3600 if len(wet) else np.nan
    out["snowfall_seen_in_history"] = bool(len(wet))
    out["hours_since_snowfall_complete"] = (
        bool(snow[wet.index[-1] :].notna().all()) if len(wet) else bool(snow.notna().all())
    )
    out["snow_depth_cm"] = past.snow_depth_cm.iloc[-1]
    if past.temperature_c.notna().sum() >= 2:
        f = weather_features(profile(past), t, lookback_hours=12)
        out.update({k: f[k] for k in THERMAL})
        out["rain_then_freeze"] = (
            bool(f["rainfall_before_freezing_mm"] > 0)
            if np.isfinite(f["rainfall_before_freezing_mm"])
            else None
        )
    else:
        out.update({k: np.nan for k in THERMAL})
        out["rain_then_freeze"] = None
    for column in (
        "temperature_c",
        "rain_mm",
        "snowfall_cm",
        "precipitation_mm",
        "snow_depth_cm",
        "wind_speed_mps",
        "relative_humidity_pct",
    ):
        out[f"completeness_{column}"] = float(past[column].notna().mean())
    return out


def at_departure(df, departure):
    """The hour containing the departure, with its kind (observation, forecast or missing)."""
    t = utc(departure).floor("h")
    if t not in df.index:
        return None
    return df.loc[t]


def _series(values, digits=2):
    return [None if not np.isfinite(v) else round(float(v), digits) for v in values]


def _types(values):
    return [t if isinstance(t, str) else "unknown" for t in values]


def location_series(om, nws):
    """Hourly Open-Meteo and NWS values for one location, in the frontend layout."""
    return {
        "openMeteo": {
            "temperatureC": _series(om.temperature_c, 1),
            "snowfallCm": _series(om.snowfall_cm),
            "rainMm": _series(om.rain_mm),
            "precipitationMm": _series(om.precipitation_mm),
            "snowDepthCm": _series(om.snow_depth_cm, 1),
            "windGustMps": _series(om.wind_gust_mps, 1),
            "type": _types(om.precipitation_type),
        },
        "nws": {
            "temperatureC": _series(nws.temperature_c, 1),
            "snowfallCm": _series(nws.snowfall_cm),
            "precipitationMm": _series(nws.precipitation_mm),
            "iceMm": _series(nws.ice_accumulation_mm),
            "windGustMps": _series(nws.wind_gust_mps, 1),
            "visibilityM": _series(nws.visibility_m, 0),
            "type": _types(nws.precipitation_type),
        },
    }
