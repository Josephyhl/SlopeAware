"""Real weather along the Phase 9A Stowe route: current conditions, forecasts and two past events.

Sources: NWS gridded forecasts and KMVL station observations (api.weather.gov), NCEI hourly
(ISD) and daily (GHCN-Daily, including CoCoRaHS) observations, and Open-Meteo model history,
forecasts and ERA5 reanalysis. Writes CSV, JSON, coverage reports, plots and the frontend
fixture. --offline reruns the last online run from cached responses.
"""

import argparse
import json
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from slopeaware.maps.client import GeoClient  # noqa: E402
from slopeaware.weather import sources as src  # noqa: E402
from slopeaware.weather.timeline import (  # noqa: E402
    group_by_cell,
    hourly,
    indicators,
    location_series,
    route_samples,
    timeline,
)

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "SlopeAware/0.1 (winter road accessibility research prototype)"
TZ = "America/New_York"
STATION = {"id": "KMVL", "isd": "72611454771", "ghcnd": "USW00054771"}
STATION_INFO = {
    "name": "Morrisville-Stowe State Airport",
    "lat": 44.53589,
    "lon": -72.61625,
    "elevation_m": 216.1,
}
DAILY_STATIONS = {
    "US1VTLM0001": "Stowe 0.2 SW (CoCoRaHS)",
    "US1VTLM0026": "Stowe 2.4 N (CoCoRaHS)",
    "USW00054771": "Morrisville-Stowe State Airport (ASOS)",
}
EVENTS = {
    "2025-02-heavy-snow": {
        "title": "Heavy snowfall, 15–17 February 2025",
        "analysis_local": "2025-02-17T12:00",
    },
    "2024-12-rain-freeze": {
        "title": "Rain followed by a flash freeze, 11–13 December 2024",
        "analysis_local": "2024-12-13T07:00",
    },
}


class Offline:
    def get(self, url, **_):
        raise RuntimeError(f"--offline: {url} is not cached")


def focus_points(total):
    return {
        "Stowe village": 0.0,
        "Steep climb (8.33–8.80 km)": 8565.0,
        "Steep descent (11.13–11.21 km)": 11170.0,
        "Mansfield Base Lodge parking": total,
    }


def ncei(client, dataset, stations, start, end, **extra):
    return client.get_json(
        src.NCEI,
        {
            "dataset": dataset,
            "stations": ",".join(stations),
            "startDate": start,
            "endDate": end,
            "format": "json",
            "units": "metric",
            **extra,
        },
    )


def open_meteo(client, url, points, **extra):
    """Bodies for every point and the time they were retrieved."""
    params = src.open_meteo_params([p.lat for p in points], [p.lon for p in points], **extra)
    body = client.get_json(url, params)
    return (body if isinstance(body, list) else [body]), fetched_at(client, url, params)


def fetched_at(client, url, params=None):
    path = client._cache_path(url, dict(params or {}))
    return pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC").floor("s").isoformat()


def window(values, end):
    return values[(values.index > end - pd.Timedelta(hours=24)) & (values.index <= end)]


def day_sum(values, end):
    """24 h total ending at `end`; NaN unless every hour is present."""
    w = window(values, end)
    return float(w.sum()) if len(w) == 24 and w.notna().all() else np.nan


def coverage(df, start, end, label):
    win = hourly(df, start, end)
    row = {
        "source": label,
        "start_utc": win.index[0].isoformat(),
        "end_utc": win.index[-1].isoformat(),
        "hours": len(win),
    }
    for c in src.NUMERIC:
        row[c] = round(float(win[c].notna().mean()), 4)
    row["precipitation_type"] = round(float((win.precipitation_type != "unknown").mean()), 4)
    return row


def local(ts):
    return pd.Timestamp(ts).tz_convert(TZ).isoformat()


def clean(x):
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [clean(v) for v in x]
    if isinstance(x, float | np.floating):
        return None if not np.isfinite(x) else round(float(x), 3)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def series(values, digits=2):
    return [None if not np.isfinite(v) else round(float(v), digits) for v in values]


def current_run(client, points, analysis, args):
    named = [p for p in points if not p.label.startswith("km ")]
    history = pd.Timedelta(hours=args.history_hours)

    # NWS grid cells: 2.5 km. One /points lookup per sample, one forecast per distinct cell.
    def nws_cell(p):
        body = client.get_json(f"{src.NWS}/points/{p.lat:.4f},{p.lon:.4f}")["properties"]
        return body["gridId"], body["gridX"], body["gridY"]

    nws_cells = group_by_cell(points, nws_cell)
    nws = {}
    for (office, x, y), members in nws_cells.items():
        body = client.get_json(f"{src.NWS}/gridpoints/{office}/{x},{y}")
        nws[(office, x, y)] = src.parse_nws_grid(
            body, retrieved=fetched_at(client, f"{src.NWS}/gridpoints/{office}/{x},{y}")
        )
    # Open-Meteo (NCEP GFS and HRRR): all samples in one request, grouped by returned cell.
    past_days = int(np.ceil(args.history_hours / 24)) + 1
    bodies, om_time = open_meteo(
        client, src.OPEN_METEO, points, models="gfs_seamless", past_days=past_days, forecast_days=4
    )
    om = {}
    om_cell = {}
    for p, body in zip(points, bodies):
        key = (round(body["latitude"], 4), round(body["longitude"], 4))
        om_cell[p.distance_m] = key
        om.setdefault(
            key,
            src.parse_open_meteo(
                body,
                "NCEP GFS/HRRR seamless via Open-Meteo",
                om_time,
                split_at=pd.Timestamp(om_time),
            ),
        )
    features = src.fetch_nws_observations(
        client, STATION["id"], analysis - history - pd.Timedelta(hours=1), analysis
    )
    obs = src.parse_nws_observations(features, STATION["id"], analysis.isoformat())
    obs = obs[obs.index <= analysis]

    nws_of = {p.distance_m: k for k, ms in nws_cells.items() for p in ms}
    rows, ind, locations, cover = [], [], [], []
    for key, f in nws.items():
        cover.append(
            coverage(
                f,
                analysis.floor("h") + pd.Timedelta(hours=1),
                analysis + pd.Timedelta(hours=args.forecast_hours),
                f"NWS NDFD {key[0]}/{key[1]},{key[2]} forecast",
            )
        )
    for key, f in om.items():
        cover.append(coverage(f, analysis - history, analysis, f"Open-Meteo {key} model history"))
        cover.append(
            coverage(
                f[f.kind == "gridded_forecast"],
                analysis.floor("h") + pd.Timedelta(hours=1),
                analysis + pd.Timedelta(hours=args.forecast_hours),
                f"Open-Meteo {key} forecast",
            )
        )
    cover.append(coverage(obs, analysis - history, analysis, f"NWS station {STATION['id']}"))

    for p in points:
        nk, ok = nws_of[p.distance_m], om_cell[p.distance_m]
        for source, hist, fc in (
            (
                "open_meteo",
                om[ok][om[ok].kind == "model_history"],
                om[ok][om[ok].kind == "gridded_forecast"].assign(),
            ),
            ("nws", nws[nk].iloc[0:0], nws[nk]),
        ):
            fc.attrs = dict(om[ok].attrs if source == "open_meteo" else nws[nk].attrs)
            if source == "open_meteo":
                fc.attrs["issued_utc"] = om_time
            hist.attrs = dict(fc.attrs)
            tl = timeline(hist, fc, analysis, args.history_hours, args.forecast_hours)
            out = tl.reset_index()
            out.insert(0, "scenario", "current")
            out.insert(1, "location", p.label)
            out.insert(2, "distance_m", p.distance_m)
            out.insert(3, "source", source)
            out.insert(4, "cell", str(nk if source == "nws" else ok))
            rows.append(out)
            if source == "open_meteo":
                ind.append(
                    {
                        "scenario": "current",
                        "location": p.label,
                        "distance_m": p.distance_m,
                        "source": "open_meteo_model_history",
                        **indicators(om[ok], analysis, args.history_hours),
                    }
                )
    ind.append(
        {
            "scenario": "current",
            "location": "KMVL station",
            "distance_m": None,
            "source": "nws_station_observation",
            **indicators(obs, analysis, args.history_hours),
        }
    )
    obs_out = hourly(obs, analysis - history, analysis).reset_index()
    obs_out.insert(0, "scenario", "current")
    obs_out.insert(1, "location", "KMVL station")
    obs_out.insert(2, "distance_m", np.nan)
    obs_out.insert(3, "source", "nws_station")
    obs_out.insert(4, "cell", STATION["id"])
    rows.append(obs_out)

    for p in points:
        nk, ok = nws_of[p.distance_m], om_cell[p.distance_m]
        locations.append(
            {
                "label": p.label,
                "named": p in named,
                "distance_m": p.distance_m,
                "lat": p.lat,
                "lon": p.lon,
                "road_elevation_m": round(p.road_elevation_m, 1),
                "sampling_reasons": p.reasons,
                "nws_grid": f"{nk[0]}/{nk[1]},{nk[2]}",
                "nws_grid_elevation_m": nws[nk].attrs["grid_elevation_m"],
                "open_meteo_cell": list(ok),
                "open_meteo_grid_elevation_m": om[ok].attrs["grid_elevation_m"],
            }
        )
    return {
        "nws": nws,
        "om": om,
        "obs": obs,
        "nws_of": nws_of,
        "om_cell": om_cell,
        "rows": rows,
        "indicators": ind,
        "locations": locations,
        "coverage": cover,
    }


def event_run(client, key, event, points, args):
    analysis = pd.Timestamp(event["analysis_local"]).tz_localize(TZ).tz_convert("UTC")
    start = analysis - pd.Timedelta(hours=args.history_hours)
    first, last = (start - pd.Timedelta(days=1)).date(), (analysis + pd.Timedelta(days=1)).date()
    named = [p for p in points if not p.label.startswith("km ")]
    bodies, _ = open_meteo(
        client,
        src.OPEN_METEO_ARCHIVE,
        named,
        models="era5_seamless",
        start_date=str(first),
        end_date=str(last),
    )
    era5 = [
        src.parse_open_meteo(
            b, "ERA5 / ERA5-Land reanalysis via Open-Meteo", analysis.isoformat(), reanalysis=True
        )
        for b in bodies
    ]
    isd_rows = ncei(
        client,
        "global-hourly",
        [STATION["isd"]],
        f"{first}T00:00:00",
        f"{last}T23:59:59",
        dataTypes="TMP,DEW,WND,VIS,AA1",
    )
    isd = src.parse_isd(isd_rows, STATION["isd"], analysis.isoformat())
    daily = src.parse_ghcnd(
        ncei(
            client,
            "daily-summaries",
            list(DAILY_STATIONS),
            str(first),
            str(last),
            dataTypes="PRCP,SNOW,SNWD,WESF,WESD,TMAX,TMIN",
        )
    )
    daily["station_name"] = daily.station.map(DAILY_STATIONS)

    ind, rows, cover = [], [], []
    for p, f in zip(named, era5):
        ind.append(
            {
                "scenario": key,
                "location": p.label,
                "distance_m": p.distance_m,
                "source": "era5_reanalysis",
                "grid": [f.attrs["grid_lat"], f.attrs["grid_lon"]],
                "grid_elevation_m": f.attrs["grid_elevation_m"],
                **indicators(f, analysis, args.history_hours),
            }
        )
        win = hourly(f, start, analysis + pd.Timedelta(hours=24)).reset_index()
        win.insert(0, "scenario", key)
        win.insert(1, "location", p.label)
        win.insert(2, "distance_m", p.distance_m)
        win.insert(3, "source", "era5")
        win.insert(4, "cell", str((f.attrs["grid_lat"], f.attrs["grid_lon"])))
        rows.append(win)
        cover.append(coverage(f, start, analysis, f"{key} ERA5 {p.label}"))
    ind.append(
        {
            "scenario": key,
            "location": "KMVL station",
            "distance_m": None,
            "source": "ncei_isd_observation",
            **indicators(isd, analysis, args.history_hours),
        }
    )
    cover.append(coverage(isd, start, analysis, f"{key} NCEI ISD {STATION['isd']}"))
    win = hourly(isd, start, analysis + pd.Timedelta(hours=24)).reset_index()
    win.insert(0, "scenario", key)
    win.insert(1, "location", "KMVL station")
    win.insert(2, "distance_m", np.nan)
    win.insert(3, "source", "ncei_isd")
    win.insert(4, "cell", STATION["isd"])
    rows.append(win)

    # Compare like with like: CoCoRaHS days end at about 07:00 local time, ASOS days are
    # calendar days in local standard time (UTC-5).
    compare = []
    for _, d in daily.iterrows():
        day = pd.Timestamp(d.date)
        if d.station.startswith("US1"):
            end = (day + pd.Timedelta(hours=7)).tz_localize(TZ).tz_convert("UTC")
        else:
            end = (day + pd.Timedelta(hours=29)).tz_localize("UTC")
        if end - pd.Timedelta(hours=24) < start - pd.Timedelta(hours=1):
            continue
        if end > analysis + pd.Timedelta(hours=24):
            continue
        row = {"date": d.date, "station": d.station, "station_name": d.station_name}
        row["window_end_utc"] = end.isoformat()
        for c in ("snowfall_cm", "precipitation_mm", "snowfall_water_mm", "snow_depth_cm"):
            row[c] = d[c]
        row["era5_village_snowfall_cm"] = day_sum(era5[0].snowfall_cm, end)
        row["era5_village_precipitation_mm"] = day_sum(era5[0].precipitation_mm, end)
        if not d.station.startswith("US1"):
            row["isd_precipitation_mm"] = day_sum(isd.precipitation_mm, end)
            row["isd_precipitation_hours"] = int(window(isd.precipitation_mm, end).notna().sum())
        compare.append(row)
    return {
        "analysis": analysis,
        "era5": era5,
        "isd": isd,
        "daily": daily,
        "indicators": ind,
        "rows": rows,
        "coverage": cover,
        "comparison": compare,
        "named": named,
        "start": start,
    }


def plot_current(cur, points, analysis, path):
    named = [p for p in points if not p.label.startswith("km ")]
    fig, axes = plt.subplots(len(named), 1, figsize=(11, 2.6 * len(named)), sharex=True)
    for ax, p in zip(axes, named):
        om = cur["om"][cur["om_cell"][p.distance_m]]
        nws = cur["nws"][cur["nws_of"][p.distance_m]]
        lo, hi = analysis - pd.Timedelta(hours=72), analysis + pd.Timedelta(hours=72)
        o = om[(om.index >= lo) & (om.index <= hi)]
        n = nws[(nws.index > analysis) & (nws.index <= hi)]
        ax.plot(o.index, o.temperature_c, color="#2563EB", lw=1.4, label="Open-Meteo GFS/HRRR")
        ax.plot(n.index, n.temperature_c, color="#123B68", lw=1.4, ls="--", label="NWS forecast")
        s = cur["obs"]
        ax.plot(s.index, s.temperature_c, ".", ms=3, color="#0D9488", label="KMVL observed")
        ax.axhline(0, color="#94A3B8", lw=0.8)
        ax.axvline(analysis, color="#DC2626", lw=1)
        ax.set_ylabel("°C")
        bx = ax.twinx()
        bx.bar(
            o.index, o.snowfall_cm, width=0.035, color="#93C5FD", label="Snowfall cm/h (Open-Meteo)"
        )
        bx.bar(
            n.index,
            n.snowfall_cm,
            width=0.035,
            color="#60A5FA",
            alpha=0.6,
            label="Snowfall cm/h (NWS)",
        )
        bx.set_ylim(
            0, max(1.0, float(np.nanmax([o.snowfall_cm.max(), n.snowfall_cm.max(), 0])) * 3)
        )
        bx.set_ylabel("cm/h")
        ax.set_title(
            f"{p.label}: road {p.road_elevation_m:.0f} m, "
            f"NWS grid {nws.attrs['grid_elevation_m']:.0f} m, "
            f"Open-Meteo grid {om.attrs['grid_elevation_m']:.0f} m",
            fontsize=9,
            loc="left",
        )
    axes[0].legend(loc="upper left", fontsize=7, ncol=3)
    axes[-1].set_xlabel(f"UTC; red line = analysis time {analysis:%Y-%m-%d %H:%M} UTC")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def plot_event(key, ev, title, path):
    fig, (a, b) = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    lo, hi = ev["start"], ev["analysis"] + pd.Timedelta(hours=24)
    for p, f in zip(ev["named"], ev["era5"]):
        f = f[(f.index >= lo) & (f.index <= hi)]
        a.plot(
            f.index,
            f.temperature_c,
            lw=1.2,
            label=f"ERA5 {p.label} ({f.attrs['grid_elevation_m']:.0f} m)",
        )
    isd = ev["isd"][(ev["isd"].index >= lo) & (ev["isd"].index <= hi)]
    a.plot(isd.index, isd.temperature_c, ".", ms=3, color="black", label="KMVL observed")
    a.axhline(0, color="#94A3B8", lw=0.8)
    a.axvline(ev["analysis"], color="#DC2626", lw=1)
    a.set_ylabel("°C")
    a.legend(fontsize=7, ncol=2)
    a.set_title(title, loc="left", fontsize=10)
    f = ev["era5"][0][(ev["era5"][0].index >= lo) & (ev["era5"][0].index <= hi)]
    b.bar(
        f.index, f.snowfall_cm, width=0.035, color="#60A5FA", label="ERA5 village snowfall (cm/h)"
    )
    b.bar(f.index, -f.rain_mm, width=0.035, color="#0D9488", label="ERA5 village rain (mm/h, down)")
    b.bar(
        isd.index,
        -isd.precipitation_mm,
        width=0.02,
        color="black",
        label="KMVL precipitation (mm/h, down)",
    )
    b.axvline(ev["analysis"], color="#DC2626", lw=1)
    b.axhline(0, color="black", lw=0.5)
    b.legend(fontsize=7)
    b.set_xlabel("UTC")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def fixture(cur, events, analysis, points, args, retrieved):
    named = [p for p in points if not p.label.startswith("km ")]
    hours = pd.date_range(
        analysis.floor("h") - pd.Timedelta(hours=args.history_hours),
        analysis.floor("h") + pd.Timedelta(hours=args.forecast_hours),
        freq="h",
    )
    loc = []
    for p in named:
        om = cur["om"][cur["om_cell"][p.distance_m]].reindex(hours)
        nws = cur["nws"][cur["nws_of"][p.distance_m]].reindex(hours)
        future = hours > analysis
        nws.loc[~future, src.NUMERIC] = np.nan
        info = next(x for x in cur["locations"] if x["distance_m"] == p.distance_m)
        loc.append(
            {
                "label": p.label,
                "distanceM": p.distance_m,
                "roadElevationM": round(p.road_elevation_m, 1),
                "nwsGrid": info["nws_grid"],
                "nwsElevationM": info["nws_grid_elevation_m"],
                "openMeteoCell": info["open_meteo_cell"],
                "openMeteoElevationM": info["open_meteo_grid_elevation_m"],
                **location_series(om, nws),
                "indicators": clean(next(i for i in cur["indicators"] if i["location"] == p.label)),
            }
        )
    obs = cur["obs"].reindex(hours)
    latest = cur["obs"][cur["obs"].temperature_c.notna()].iloc[-1]
    nws_attrs = next(iter(cur["nws"].values())).attrs
    return clean(
        {
            "validTimeUtc": analysis.isoformat(),
            "retrievedUtc": retrieved,
            "timezone": TZ,
            "hours": [h.isoformat() for h in hours],
            "historyHours": args.history_hours,
            "forecastHours": args.forecast_hours,
            "locations": loc,
            "station": {
                "id": STATION["id"],
                **STATION_INFO,
                "temperatureC": series(obs.temperature_c, 1),
                "precipitationMm": series(obs.precipitation_mm),
                "latest": {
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
                "indicators": next(i for i in cur["indicators"] if i["location"] == "KMVL station"),
            },
            "sources": [
                {
                    "name": "NWS gridded forecast (NDFD)",
                    "kind": "gridded_forecast",
                    "resolution": "2.5 km",
                    "issuedUtc": nws_attrs["issued_utc"],
                    "note": (
                        "Snowfall, liquid precipitation and ice come as 6 h totals, "
                        "shown as equal hourly shares."
                    ),
                },
                {
                    "name": "Open-Meteo, NCEP GFS/HRRR seamless",
                    "kind": "model_history + gridded_forecast",
                    "resolution": "3 km (HRRR) to 13 km (GFS)",
                    "issuedUtc": next(iter(cur["om"].values())).attrs["retrieved_utc"],
                    "note": (
                        "Past hours are model analyses and short-range forecasts, "
                        "not observations. Snowfall is model-derived."
                    ),
                },
                {
                    "name": f"NWS station {STATION['id']}",
                    "kind": "station_observation",
                    "resolution": (
                        f"Point at {STATION_INFO['elevation_m']:.0f} m, "
                        "about 8 km north-east of Stowe village"
                    ),
                    "issuedUtc": latest.name.isoformat(),
                    "note": (
                        "Temperature, dew point, wind and visibility. Hourly precipitation "
                        "only from routine reports; no snowfall or snow depth."
                    ),
                },
            ],
            "events": [
                {
                    "id": k,
                    "title": EVENTS[k]["title"],
                    "analysisLocal": EVENTS[k]["analysis_local"],
                    "indicators": ev["indicators"],
                    "dailyComparison": ev["comparison"],
                }
                for k, ev in events.items()
            ],
        }
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--terrain", type=Path, default=ROOT / "data/processed/stowe_terrain.csv")
    ap.add_argument("--cache", type=Path, default=ROOT / "data/raw/api_cache")
    ap.add_argument("--state", type=Path, default=ROOT / "data/raw/weather_run.json")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--history-hours", type=int, default=72)
    ap.add_argument("--forecast-hours", type=int, default=72)
    ap.add_argument("--spacing-m", type=float, default=1250, help="half the 2.5 km NWS grid")
    ap.add_argument("--fixture", type=Path, default=ROOT / "frontend/src/data/stowe_weather.json")
    args = ap.parse_args()
    if not 1 <= args.history_hours <= 168 or not 1 <= args.forecast_hours <= 72:
        ap.error("history is limited to 7 days and forecasts to 72 hours")
    t0 = time.perf_counter()

    if args.offline:
        state = json.loads(args.state.read_text())
    else:
        state = {"analysis_utc": src.now_utc().isoformat()}
        args.state.write_text(json.dumps(state))
    analysis = pd.Timestamp(state["analysis_utc"])
    client = GeoClient(
        user_agent=USER_AGENT,
        cache_dir=args.cache,
        retries=2,
        # Forecasts change hourly: an online run refreshes anything older than an hour.
        cache_max_age_s=None if args.offline else 3600,
        **({"session": Offline()} if args.offline else {}),
    )
    terrain = pd.read_csv(args.terrain)
    d = terrain.distance_m.to_numpy()
    points = route_samples(
        d,
        terrain.lat.to_numpy(),
        terrain.lon.to_numpy(),
        terrain.elevation_m.to_numpy(),
        focus_points(float(d[-1])),
        args.spacing_m,
    )

    cur = current_run(client, points, analysis, args)
    events = {k: event_run(client, k, e, points, args) for k, e in EVENTS.items()}

    out = ROOT / "data/processed"
    figs = ROOT / "outputs"
    hourly_rows = pd.concat(
        cur["rows"] + [r for ev in events.values() for r in ev["rows"]], ignore_index=True
    )
    hourly_rows["time_local"] = hourly_rows.time_utc.dt.tz_convert(TZ).astype(str)
    hourly_rows.to_csv(out / "stowe_weather_hourly.csv", index=False)
    ind = pd.DataFrame(cur["indicators"] + [i for ev in events.values() for i in ev["indicators"]])
    ind.to_csv(out / "stowe_weather_indicators.csv", index=False)
    cover = pd.DataFrame(cur["coverage"] + [c for ev in events.values() for c in ev["coverage"]])
    cover.to_csv(out / "stowe_weather_coverage.csv", index=False)
    daily = pd.concat([ev["daily"].assign(scenario=k) for k, ev in events.items()])
    daily.to_csv(out / "stowe_weather_daily_stations.csv", index=False)
    comparison = pd.DataFrame(
        [c | {"scenario": k} for k, ev in events.items() for c in ev["comparison"]]
    )
    comparison.to_csv(out / "stowe_weather_event_comparison.csv", index=False)

    plot_current(cur, points, analysis, figs / "stowe_weather_current.png")
    for k, ev in events.items():
        plot_event(k, ev, EVENTS[k]["title"], figs / f"stowe_weather_{k}.png")

    named = [p for p in points if not p.label.startswith("km ")]
    elapsed = time.perf_counter() - t0
    summary = clean(
        {
            "analysis_utc": analysis.isoformat(),
            "analysis_local": local(analysis),
            "history_hours": args.history_hours,
            "forecast_hours": args.forecast_hours,
            "sampling": {
                "spacing_m": args.spacing_m,
                "elevation_step_m": 50,
                "samples": len(points),
                "named": [p.label for p in named],
                "nws_cells": len(cur["nws"]),
                "open_meteo_cells": len(cur["om"]),
            },
            "locations": cur["locations"],
            "indicators": cur["indicators"],
            "events": {
                k: {
                    "title": EVENTS[k]["title"],
                    "analysis_utc": ev["analysis"].isoformat(),
                    "analysis_local": EVENTS[k]["analysis_local"],
                    "reanalysis_note": (
                        "ERA5 is produced days later; it was not available at the analysis time."
                    ),
                    "indicators": ev["indicators"],
                    "daily_comparison": ev["comparison"],
                }
                for k, ev in events.items()
            },
            "coverage": cur["coverage"] + [c for ev in events.values() for c in ev["coverage"]],
            "requests": dict(client.stats),
            "runtime_s": round(elapsed, 1),
        }
    )
    (out / "stowe_weather_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False)
    )
    args.fixture.write_text(
        json.dumps(
            fixture(cur, events, analysis, points, args, state["analysis_utc"]),
            separators=(",", ":"),
            ensure_ascii=False,
        )
    )
    print(
        f"Analysis {analysis} ({local(analysis)}); {len(points)} samples, "
        f"{len(cur['nws'])} NWS cells, {len(cur['om'])} Open-Meteo cells"
    )
    print(
        f"Requests {client.stats['requests']}, cache hits {client.stats['cache_hits']}, "
        f"retries {client.stats['retries']}, {elapsed:.1f} s"
    )


if __name__ == "__main__":
    main()
