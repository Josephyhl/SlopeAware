"""Public weather sources normalized to hourly UTC frames.

Every hourly frame has a UTC index, the columns in COLUMNS (NaN or "unknown" where the source
has no value) and a per-row `kind`. Instantaneous values are labelled at their valid time;
accumulations at the end of the hour they cover. `frame.attrs` keeps the provider, product,
location, grid elevation, issue and retrieval times and the original units.
"""

import re
from datetime import UTC, datetime

import numpy as np
import pandas as pd

NUMERIC = (
    "temperature_c",
    "dew_point_c",
    "relative_humidity_pct",
    "precipitation_mm",
    "rain_mm",
    "snowfall_cm",
    "ice_accumulation_mm",
    "snow_depth_cm",
    "wind_speed_mps",
    "wind_direction_deg",
    "wind_gust_mps",
    "cloud_cover_pct",
    "shortwave_radiation_w_m2",
    "visibility_m",
)
COLUMNS = (*NUMERIC, "precipitation_type", "kind")

NWS = "https://api.weather.gov"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
NCEI = "https://www.ncei.noaa.gov/access/services/data/v1"


def frame(index, data, kind, **attrs):
    """Hourly frame with every column present; missing values stay missing."""
    out = pd.DataFrame(index=pd.DatetimeIndex(index, name="time_utc"))
    for name in NUMERIC:
        out[name] = np.asarray(data.get(name, np.full(len(out), np.nan)), float)
    out["precipitation_type"] = data.get("precipitation_type", "unknown")
    out["kind"] = kind
    out.attrs.update(attrs)
    return out


def iso_duration_h(text):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", text)
    if not m:
        raise ValueError(f"Unsupported duration {text}")
    days, hours, minutes = (int(x or 0) for x in m.groups())
    return days * 24 + hours + minutes / 60


# NWS unit codes -> factor to the normalized unit.
NWS_UNITS = {
    "wmoUnit:degC": 1.0,
    "wmoUnit:percent": 1.0,
    "wmoUnit:mm": 1.0,
    "wmoUnit:m": 1.0,
    "wmoUnit:km_h-1": 1 / 3.6,
    "wmoUnit:degree_(angle)": 1.0,
}
GRID_LAYERS = {
    "temperature": ("temperature_c", False),
    "dewpoint": ("dew_point_c", False),
    "relativeHumidity": ("relative_humidity_pct", False),
    "windSpeed": ("wind_speed_mps", False),
    "windGust": ("wind_gust_mps", False),
    "windDirection": ("wind_direction_deg", False),
    "skyCover": ("cloud_cover_pct", False),
    "visibility": ("visibility_m", False),
    "quantitativePrecipitation": ("precipitation_mm", True),
    "snowfallAmount": ("snowfall_cm", True),
    "iceAccumulation": ("ice_accumulation_mm", True),
}
NWS_TYPES = {
    "rain": "rain",
    "rain_showers": "rain",
    "drizzle": "rain",
    "thunderstorms": "rain",
    "snow": "snow",
    "snow_showers": "snow",
    "blowing_snow": "snow",
    "freezing_rain": "freezing_rain",
    "freezing_drizzle": "freezing_rain",
    "freezing_spray": "freezing_rain",
    "sleet": "mixed",
    "hail": "mixed",
}


def nws_types(values):
    kinds = {NWS_TYPES.get(v.get("weather")) for v in values or [] if v.get("weather")}
    kinds.discard(None)
    if not kinds:
        return "none" if values is not None else "unknown"
    return kinds.pop() if len(kinds) == 1 else "mixed"


def parse_nws_grid(body, retrieved):
    """NDFD gridded forecast. Amounts given for multi-hour periods become equal hourly shares."""
    p = body["properties"]
    start, span = p["validTimes"].split("/")
    index = pd.date_range(
        pd.Timestamp(start).tz_convert("UTC"), periods=int(iso_duration_h(span)), freq="h"
    )
    row_of = {t: i for i, t in enumerate(index)}
    spans = {}

    def covered(valid_time):
        """Index row and duration (h) of a period; layers repeat the same periods."""
        if valid_time not in spans:
            t, d = valid_time.split("/")
            when = pd.Timestamp(t).tz_convert("UTC")
            spans[valid_time] = row_of.get(when, -1), iso_duration_h(d)
        return spans[valid_time]

    data = {}
    periods = {}
    for layer, (name, accumulated) in GRID_LAYERS.items():
        values = np.full(len(index), np.nan)
        unit = p.get(layer, {}).get("uom")
        for item in p.get(layer, {}).get("values", []):
            if item["value"] is None:
                continue
            i, hours = covered(item["validTime"])
            if i < 0:
                continue
            n = int(np.ceil(hours))
            v = item["value"] * NWS_UNITS[unit]
            if name == "snowfall_cm":
                v /= 10
            if accumulated:
                periods[name] = max(periods.get(name, 0), hours)
                # An amount over (t, t + d] is labelled at each covered hour's end.
                values[i + 1 : i + 1 + n] = v / hours
            else:
                values[i : i + n] = v
        data[name] = values
    types = np.full(len(index), "unknown", dtype=object)
    for item in p.get("weather", {}).get("values", []):
        i, hours = covered(item["validTime"])
        if i >= 0:
            types[i : i + int(np.ceil(hours))] = nws_types(item["value"])
    data["precipitation_type"] = types
    return frame(
        index,
        data,
        "gridded_forecast",
        provider="NOAA National Weather Service",
        product="NDFD gridded forecast",
        grid=p["gridId"] + f"/{p['gridX']},{p['gridY']}",
        grid_elevation_m=p["elevation"]["value"],
        resolution_km=2.5,
        issued_utc=pd.Timestamp(p["updateTime"]).tz_convert("UTC").isoformat(),
        retrieved_utc=retrieved,
        accumulation_period_hours=periods,
        source_url=body.get("id"),
    )


OBS_FIELDS = {
    "temperature": "temperature_c",
    "dewpoint": "dew_point_c",
    "relativeHumidity": "relative_humidity_pct",
    "windSpeed": "wind_speed_mps",
    "windDirection": "wind_direction_deg",
    "windGust": "wind_gust_mps",
    "visibility": "visibility_m",
}


def fetch_nws_observations(client, station, start, end, max_age_s=...):
    """Raw observation features for a station between start and end (UTC), all pages."""
    url = f"{NWS}/stations/{station}/observations"
    params = {
        "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    features = []
    while url:
        body = client.get_json(url, params, max_age_s=max_age_s)
        features += body.get("features", [])
        url = body.get("pagination", {}).get("next") if body.get("features") else None
        params = {}
    return features


def parse_nws_observations(features, station, retrieved):
    """Station reports at the top of each hour: the nearest report within 30 minutes.

    Only precipitationLastHour is used for precipitation; ASOS reports without it stay NaN.
    Snowfall and snow depth are not reported.
    """
    rows = []
    for f in features:
        p = f["properties"]
        row = {"time": pd.Timestamp(p["timestamp"]).tz_convert("UTC")}
        for key, name in OBS_FIELDS.items():
            q = p.get(key) or {}
            v = q.get("value")
            row[name] = (
                np.nan
                if v is None or q.get("qualityControl") in ("X", "Q")
                else v * NWS_UNITS[q["unitCode"]]
            )
        q = p.get("precipitationLastHour") or {}
        row["precipitation_mm"] = np.nan if q.get("value") is None else q["value"]
        row["present"] = [w.get("weather") for w in p.get("presentWeather") or []]
        rows.append(row)
    obs = pd.DataFrame(rows).sort_values("time").drop_duplicates("time")
    if obs.empty:
        raise ValueError(f"No observations for {station}")
    hours = pd.date_range(obs.time.min().ceil("h"), obs.time.max().floor("h"), freq="h")
    pos = pd.DatetimeIndex(obs.time).searchsorted(hours)
    data = {
        name: np.full(len(hours), np.nan) for name in (*OBS_FIELDS.values(), "precipitation_mm")
    }
    types = np.full(len(hours), "unknown", dtype=object)
    for k, (h, i) in enumerate(zip(hours, pos)):
        near = [j for j in (i - 1, i) if 0 <= j < len(obs)]
        j = min(near, key=lambda j: abs(obs.time.iloc[j] - h))
        if abs(obs.time.iloc[j] - h) <= pd.Timedelta(minutes=30):
            for name in OBS_FIELDS.values():
                data[name][k] = obs[name].iloc[j]
            present = {NWS_TYPES.get(w) for w in obs.present.iloc[j]} - {None}
            types[k] = "none" if not present else present.pop() if len(present) == 1 else "mixed"
    # A routine report at hh:54 with precipitationLastHour covers the hour ending at hh+1:00.
    hourly = obs[obs.precipitation_mm.notna()]
    at = hours.get_indexer(hourly.time.dt.ceil("h"))
    data["precipitation_mm"][at[at >= 0]] = hourly.precipitation_mm.to_numpy()[at >= 0]
    data["precipitation_type"] = types
    return frame(
        hours,
        data,
        "station_observation",
        provider="NOAA National Weather Service",
        product=f"Station observations {station}",
        station=station,
        retrieved_utc=retrieved,
    )


OM_HOURLY = (
    "temperature_2m,dew_point_2m,relative_humidity_2m,precipitation,rain,showers,snowfall,"
    "snow_depth,weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m,cloud_cover,"
    "shortwave_radiation"
)
OM_FIELDS = {
    "temperature_2m": ("temperature_c", 1),
    "dew_point_2m": ("dew_point_c", 1),
    "relative_humidity_2m": ("relative_humidity_pct", 1),
    "precipitation": ("precipitation_mm", 1),
    "snowfall": ("snowfall_cm", 1),
    "snow_depth": ("snow_depth_cm", 100),
    "wind_speed_10m": ("wind_speed_mps", 1),
    "wind_direction_10m": ("wind_direction_deg", 1),
    "wind_gusts_10m": ("wind_gust_mps", 1),
    "cloud_cover": ("cloud_cover_pct", 1),
    "shortwave_radiation": ("shortwave_radiation_w_m2", 1),
    "visibility": ("visibility_m", 1),
}


def wmo_type(code):
    if code is None or np.isnan(code):
        return "unknown"
    code = int(code)
    if code in (56, 57, 66, 67):
        return "freezing_rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if 51 <= code <= 65 or 80 <= code <= 82 or code >= 95:
        return "rain"
    return "none"


def open_meteo_params(lats, lons, **extra):
    return {
        "latitude": ",".join(f"{x:.5f}" for x in lats),
        "longitude": ",".join(f"{x:.5f}" for x in lons),
        # Raw grid-cell values: no statistical downscaling to a 90 m DEM.
        "elevation": ",".join("nan" for _ in lats),
        "hourly": OM_HOURLY,
        "timezone": "GMT",
        "wind_speed_unit": "ms",
        **extra,
    }


def parse_open_meteo(body, product, retrieved, split_at=None, reanalysis=False):
    """Hours up to `split_at` are model history, later ones forecast (or all reanalysis)."""
    h = body["hourly"]
    index = pd.DatetimeIndex(pd.to_datetime(h["time"]), name="time_utc").tz_localize("UTC")

    def arr(k):
        return np.array([np.nan if v is None else v for v in h.get(k, [None] * len(index))], float)

    data = {name: arr(k) * f for k, (name, f) in OM_FIELDS.items()}
    data["rain_mm"] = (
        arr("rain") + np.where(np.isnan(arr("showers")), 0, arr("showers"))
        if "showers" in h
        else arr("rain")
    )
    data["precipitation_type"] = np.array([wmo_type(c) for c in arr("weather_code")], dtype=object)
    if reanalysis:
        kind = "reanalysis"
    else:
        kind = np.where(index <= split_at, "model_history", "gridded_forecast")
    out = frame(
        index,
        data,
        "",
        provider="Open-Meteo",
        product=product,
        grid_lat=body["latitude"],
        grid_lon=body["longitude"],
        grid_elevation_m=body.get("elevation"),
        retrieved_utc=retrieved,
        units=body.get("hourly_units", {}),
    )
    out["kind"] = kind
    return out


def parse_isd(rows, station, retrieved):
    """NCEI Integrated Surface Database (global-hourly) routine reports, nearest to each hour."""

    def scaled(text, i, scale, missing):
        parts = (text or "").split(",")
        if len(parts) <= i or parts[i].lstrip("+-") in (missing, ""):
            return np.nan
        return int(parts[i]) / scale

    recs = []
    for r in rows:
        # Routine hourly METARs only; specials carry partial-hour precipitation.
        if r.get("REPORT_TYPE", "").strip() != "FM-15":
            continue
        t = pd.Timestamp(r["DATE"]).tz_localize("UTC")
        aa1 = (r.get("AA1") or "").split(",")
        precip = np.nan
        if len(aa1) >= 2 and aa1[0] == "01" and aa1[1] != "9999":
            precip = int(aa1[1]) / 10
        wind = (r.get("WND") or "").split(",")
        recs.append(
            {
                "time": t,
                "hour": t.round("h"),
                "temperature_c": scaled(r.get("TMP"), 0, 10, "9999"),
                "dew_point_c": scaled(r.get("DEW"), 0, 10, "9999"),
                "wind_direction_deg": np.nan if len(wind) < 4 or wind[0] == "999" else int(wind[0]),
                "wind_speed_mps": np.nan
                if len(wind) < 4 or wind[3] == "9999"
                else int(wind[3]) / 10,
                "visibility_m": scaled(r.get("VIS"), 0, 1, "999999"),
                "precipitation_mm": precip,
            }
        )
    obs = pd.DataFrame(recs)
    obs["offset"] = (obs.time - obs.hour).abs()
    obs = obs.sort_values("offset").drop_duplicates("hour").set_index("hour").sort_index()
    # AA1 covers the hour before the report, so it belongs to the hour ending at the report.
    index = pd.date_range(obs.index.min(), obs.index.max(), freq="h")
    obs = obs.reindex(index)
    return frame(
        index,
        {k: obs[k].to_numpy() for k in obs.columns if k in NUMERIC},
        "station_observation",
        provider="NOAA NCEI",
        product=f"Integrated Surface Database (global-hourly) {station}",
        station=station,
        retrieved_utc=retrieved,
    )


DAILY = {
    "SNOW": ("snowfall_cm", 0.1),
    "SNWD": ("snow_depth_cm", 0.1),
    "PRCP": ("precipitation_mm", 1.0),
    "WESF": ("snowfall_water_mm", 1.0),
    "WESD": ("snow_water_equivalent_mm", 1.0),
    "TMAX": ("max_temperature_c", 1.0),
    "TMIN": ("min_temperature_c", 1.0),
}


def parse_ghcnd(rows):
    """GHCN-Daily station-days in metric units. Values describe the day ending at the observation
    time (about 07:00 local for CoCoRaHS and COOP observers), not the calendar day."""
    out = []
    for r in rows:
        rec = {"date": r["DATE"], "station": r["STATION"]}
        for key, (name, f) in DAILY.items():
            v = r.get(key)
            rec[name] = np.nan if v in (None, "") else float(v) * f
        out.append(rec)
    return pd.DataFrame(out)


def now_utc():
    return datetime.now(UTC).replace(microsecond=0)
