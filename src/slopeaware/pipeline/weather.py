"""Hourly weather around a departure along a route: Open-Meteo, the NWS grid and a station.

Hours up to the retrieval time are model history; later hours are forecasts. Missing values
stay missing, and a provider that fails is reported rather than replaced.
"""

import numpy as np
import pandas as pd

from ..maps.client import GeoServiceError
from ..weather import sources as src
from ..weather.timeline import hourly, indicators, location_series, route_samples

HISTORY_H = 72
AFTER_H = 24
MAX_PAST_DAYS = 85
MAX_AHEAD_H = 72
OM_PRODUCT = "NCEP GFS/HRRR seamless via Open-Meteo"
STATIC_S = 30 * 86400


class WeatherWindowError(ValueError):
    pass


def window(departure, now):
    """The analysis hours, or an explanation of why the departure is out of reach."""
    if departure > now + pd.Timedelta(hours=MAX_AHEAD_H):
        raise WeatherWindowError(
            f"Forecasts are used up to {MAX_AHEAD_H} h ahead; choose an earlier departure."
        )
    start = departure.floor("h") - pd.Timedelta(hours=HISTORY_H)
    if start < now - pd.Timedelta(days=MAX_PAST_DAYS):
        raise WeatherWindowError(
            f"The forecast archive used here reaches {MAX_PAST_DAYS} days back; "
            "older departures need reanalysis data (see scripts/routes/real_surface.py)."
        )
    return pd.date_range(start, departure.floor("h") + pd.Timedelta(hours=AFTER_H), freq="h")


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def nws_points(ctx, samples):
    """Grid cell, grid metadata and station list URL per sample; None if NWS has no data."""
    out = []
    for p in samples:
        ctx.check()
        url = f"{src.NWS}/points/{p.lat:.4f},{p.lon:.4f}"
        out.append(ctx.client.get_json(url, max_age_s=STATIC_S)["properties"])
    return out


def station_frame(ctx, stations_url, start, end):
    body = ctx.client.get_json(stations_url, max_age_s=STATIC_S)
    feature = body["features"][0]
    props = feature["properties"]
    sid = props["stationIdentifier"]
    lon, lat = feature["geometry"]["coordinates"][:2]
    info = {
        "id": sid,
        "name": props.get("name", sid),
        "lat": lat,
        "lon": lon,
        "elevation_m": (props.get("elevation") or {}).get("value"),
    }
    features = src.fetch_nws_observations(
        ctx.client, sid, start - pd.Timedelta(hours=1), end, max_age_s=ctx.weather_max_age_s
    )
    obs = src.parse_nws_observations(features, sid, end.isoformat())
    return info, obs[obs.index <= end]


def weather(ctx, points, z, focus, departure, now):
    d = points.distance_m
    hours = window(departure, now)
    spacing = max(1250.0, float(d[-1]) / 24)
    samples = route_samples(
        d, points.lat, points.lon, z, focus, spacing, elevation_step_m=50 if d[-1] < 20e3 else 100
    )
    errors = {}

    days_back = int(np.ceil((now - hours[0]) / pd.Timedelta(days=1))) + 1
    days_ahead = int(np.ceil((hours[-1] - now) / pd.Timedelta(days=1))) + 1
    params = src.open_meteo_params(
        [p.lat for p in samples],
        [p.lon for p in samples],
        models="gfs_seamless",
        past_days=int(np.clip(days_back, 1, 92)),
        forecast_days=int(np.clip(days_ahead, 1, 16)),
    )
    body = ctx.client.get_json(src.OPEN_METEO, params, max_age_s=ctx.weather_max_age_s)
    bodies = body if isinstance(body, list) else [body]
    valid = pd.Timestamp(ctx.client.fetched_at(src.OPEN_METEO, params) or now)
    om, om_cell = {}, []
    for b in bodies:
        key = (round(b["latitude"], 4), round(b["longitude"], 4))
        om_cell.append(key)
        if key not in om:
            om[key] = src.parse_open_meteo(b, OM_PRODUCT, valid.isoformat(), split_at=valid)
    ctx.progress("weather", 0.3)

    nws, nws_cell, timezone, stations_url = {}, [None] * len(samples), None, None
    try:
        props = nws_points(ctx, samples)
        timezone = props[0].get("timeZone")
        stations_url = props[0].get("observationStations")
        for i, p in enumerate(props):
            key = (p["gridId"], p["gridX"], p["gridY"])
            nws_cell[i] = key
            if key not in nws:
                ctx.check()
                url = f"{src.NWS}/gridpoints/{key[0]}/{key[1]},{key[2]}"
                grid = ctx.client.get_json(url, max_age_s=ctx.weather_max_age_s)
                nws[key] = src.parse_nws_grid(grid, retrieved=ctx.client.fetched_at(url))
    except (GeoServiceError, KeyError, ValueError) as error:
        errors["nws"] = f"NWS forecast unavailable: {error}"
        nws, nws_cell = {}, [None] * len(samples)
    ctx.progress("weather", 0.7)

    station, obs = None, None
    if stations_url and hours[0] < valid:
        try:
            station, obs = station_frame(ctx, stations_url, hours[0], min(hours[-1], valid))
        except (GeoServiceError, KeyError, IndexError, ValueError) as error:
            errors["station"] = f"Station observations unavailable: {error}"

    def nws_frame(i):
        key = nws_cell[i]
        if key is None:
            return pd.DataFrame(index=hours, columns=list(src.COLUMNS), dtype=float)
        out = nws[key].reindex(hours)
        out.loc[hours <= valid, list(src.NUMERIC)] = np.nan
        return out

    at = min(departure, valid)
    locations, frames = [], []
    for i, p in enumerate(samples):
        o = hourly(om[om_cell[i]], hours[0], hours[-1])
        n = nws_frame(i)
        grid = nws_cell[i]
        info = {
            "label": p.label,
            "distance_m": p.distance_m,
            "open_meteo_cell": list(om_cell[i]),
            "open_meteo_grid_elevation_m": om[om_cell[i]].attrs["grid_elevation_m"],
            "nws_grid": f"{grid[0]}/{grid[1]},{grid[2]}" if grid else "none",
            "nws_grid_elevation_m": nws[grid].attrs["grid_elevation_m"] if grid else None,
        }
        frames.append((info, o, n))
        if p.label.startswith("km "):
            continue
        locations.append(
            {
                "label": p.label,
                "distanceM": p.distance_m,
                "roadElevationM": round(p.road_elevation_m, 1),
                "nwsGrid": info["nws_grid"],
                "nwsElevationM": info["nws_grid_elevation_m"],
                "openMeteoCell": info["open_meteo_cell"],
                "openMeteoElevationM": info["open_meteo_grid_elevation_m"],
                **location_series(o, n),
                "indicators": indicators(om[om_cell[i]], at, HISTORY_H),
            }
        )

    station_json = None
    if station is not None:
        o = obs.reindex(hours)
        known = obs[obs.temperature_c.notna()]
        latest = known.iloc[-1] if len(known) else None
        station_json = {
            **station,
            "temperatureC": [None if pd.isna(v) else round(v, 1) for v in o.temperature_c],
            "precipitationMm": [None if pd.isna(v) else round(v, 2) for v in o.precipitation_mm],
            "latest": None
            if latest is None
            else {
                "timeUtc": latest.name.isoformat(),
                "temperatureC": latest.temperature_c,
                "dewPointC": latest.dew_point_c,
                "relativeHumidityPct": latest.relative_humidity_pct,
                "windSpeedMps": latest.wind_speed_mps,
                "windGustMps": latest.wind_gust_mps,
                "windDirectionDeg": latest.wind_direction_deg,
                "visibilityM": latest.visibility_m,
                "type": latest.precipitation_type,
            },
            "indicators": indicators(obs, at, HISTORY_H),
        }

    first_nws = next(iter(nws.values()), None)
    fixture = {
        "validTimeUtc": valid.isoformat(),
        "retrievedUtc": valid.isoformat(),
        "timezone": timezone,
        "hours": [h.isoformat() for h in hours],
        "historyHours": HISTORY_H,
        "forecastHours": AFTER_H,
        "locations": locations,
        "station": station_json,
        "sources": [
            {
                "name": "NWS gridded forecast (NDFD)",
                "kind": "gridded_forecast",
                "resolution": "2.5 km",
                "issuedUtc": first_nws.attrs["issued_utc"] if first_nws is not None else None,
                "note": errors.get(
                    "nws", "Snowfall, liquid and ice come as 6 h totals shown as hourly shares."
                ),
            },
            {
                "name": "Open-Meteo, NCEP GFS/HRRR seamless",
                "kind": "model_history + gridded_forecast",
                "resolution": "3 km (HRRR) to 13 km (GFS)",
                "issuedUtc": valid.isoformat(),
                "note": "Past hours are model analyses and short forecasts, not observations.",
            },
            {
                "name": f"NWS station {station['id']}" if station else "NWS station",
                "kind": "station_observation",
                "resolution": "Point observation nearest the start of the route",
                "issuedUtc": station_json["latest"]["timeUtc"]
                if station_json and station_json["latest"]
                else None,
                "note": errors.get("station", "Temperature, wind and visibility; no snowfall."),
            },
        ],
        "events": [],
    }
    summary = {
        "samples": len(samples),
        "open_meteo_cells": len(om),
        "nws_cells": len(nws),
        "station": station["id"] if station else None,
        "errors": errors,
    }
    return frames, valid, clean(fixture), summary
