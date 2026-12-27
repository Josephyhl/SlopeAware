import numpy as np
import pandas as pd
import pytest

from slopeaware.maps.client import GeoClient, GeoServiceError
from slopeaware.weather import sources as src
from slopeaware.weather.timeline import (
    at_departure,
    group_by_cell,
    indicators,
    route_samples,
    timeline,
    window_sum,
)

T0 = pd.Timestamp("2025-01-10T00:00Z")


def grid_body():
    def layer(uom, values):
        return {"uom": uom, "values": [{"validTime": t, "value": v} for t, v in values]}

    return {
        "id": "https://api.weather.gov/gridpoints/BTV/1,2",
        "properties": {
            "gridId": "BTV",
            "gridX": 1,
            "gridY": 2,
            "elevation": {"value": 427.0},
            "updateTime": "2025-01-09T23:30:00+00:00",
            "validTimes": "2025-01-10T00:00:00+00:00/PT12H",
            "temperature": layer("wmoUnit:degC", [("2025-01-10T00:00:00+00:00/PT2H", -3.0)]),
            "windSpeed": layer("wmoUnit:km_h-1", [("2025-01-10T00:00:00+00:00/PT12H", 36.0)]),
            "snowfallAmount": layer("wmoUnit:mm", [("2025-01-10T00:00:00+00:00/PT6H", 60.0)]),
            "quantitativePrecipitation": layer(
                "wmoUnit:mm", [("2025-01-10T00:00:00+00:00/PT6H", 6.0)]
            ),
            "weather": {
                "values": [
                    {
                        "validTime": "2025-01-10T00:00:00+00:00/PT1H",
                        "value": [{"weather": "snow"}, {"weather": "freezing_rain"}],
                    },
                    {"validTime": "2025-01-10T01:00:00+00:00/PT1H", "value": [{"weather": None}]},
                ]
            },
        },
    }


def test_nws_grid_units_periods_and_missing_values():
    f = src.parse_nws_grid(grid_body(), "2025-01-10T00:10:00+00:00")
    assert len(f) == 12 and f.index.tz is not None
    assert f.temperature_c.iloc[:2].tolist() == [-3.0, -3.0]
    # Hours the source does not cover stay missing; nothing is filled with zero.
    assert f.temperature_c.iloc[2:].isna().all()
    assert f.wind_speed_mps.iloc[0] == pytest.approx(10.0)
    # 60 mm of snow over six hours: 1 cm per hour, labelled at each hour's end.
    assert np.isnan(f.snowfall_cm.iloc[0])
    assert f.snowfall_cm.iloc[1:7].tolist() == pytest.approx([1.0] * 6)
    assert f.snowfall_cm.iloc[1:7].sum() == pytest.approx(6.0)
    assert f.precipitation_mm.iloc[1:7].sum() == pytest.approx(6.0)
    assert f.precipitation_type.iloc[:3].tolist() == ["mixed", "none", "unknown"]
    assert f.attrs["accumulation_period_hours"]["snowfall_cm"] == 6
    assert f.attrs["grid_elevation_m"] == 427.0
    assert (f.kind == "gridded_forecast").all()


@pytest.mark.parametrize(
    ("text", "hours"), [("PT1H", 1), ("PT6H", 6), ("P1DT2H", 26), ("P7D", 168)]
)
def test_iso_durations(text, hours):
    assert src.iso_duration_h(text) == hours


def obs(ts, temp, precip=None, qc="V", weather=()):
    return {
        "properties": {
            "timestamp": ts,
            "temperature": {"value": temp, "unitCode": "wmoUnit:degC", "qualityControl": qc},
            "windSpeed": {"value": 18.0, "unitCode": "wmoUnit:km_h-1", "qualityControl": "V"},
            "precipitationLastHour": {"value": precip, "unitCode": "wmoUnit:mm"},
            "presentWeather": [{"weather": w} for w in weather],
        }
    }


def test_station_observations_hourly_and_precipitation_window():
    features = [
        obs("2025-01-10T00:05:00+00:00", 1.0),
        obs("2025-01-10T00:54:00+00:00", 0.5, precip=1.2, weather=("snow",)),
        obs("2025-01-10T02:40:00+00:00", -1.0, qc="X"),
        obs("2025-01-10T03:00:00+00:00", -2.0),
    ]
    f = src.parse_nws_observations(features, "KMVL", "x")
    assert f.index[0] == pd.Timestamp("2025-01-10T01:00Z")
    assert f.temperature_c.loc["2025-01-10T01:00Z"] == 0.5
    assert f.precipitation_type.loc["2025-01-10T01:00Z"] == "snow"
    # The 00:54 report covers 23:54-00:54, so it belongs to the hour ending at 01:00.
    assert f.precipitation_mm.loc["2025-01-10T01:00Z"] == 1.2
    assert np.isnan(f.precipitation_mm.loc["2025-01-10T03:00Z"])
    # A failed quality check and no report within 30 minutes both leave the hour missing.
    assert np.isnan(f.temperature_c.loc["2025-01-10T02:00Z"])
    assert f.wind_speed_mps.iloc[0] == pytest.approx(5.0)


def open_meteo_body():
    return {
        "latitude": 44.5,
        "longitude": -72.7,
        "elevation": 694.0,
        "hourly_units": {"snow_depth": "m"},
        "hourly": {
            "time": ["2025-01-10T00:00", "2025-01-10T01:00", "2025-01-10T02:00"],
            "temperature_2m": [-1.0, None, 0.5],
            "snowfall": [0.7, 0.0, None],
            "snow_depth": [0.25, 0.26, 0.26],
            "rain": [0.0, 0.2, 0.0],
            "showers": [0.0, 0.1, None],
            "weather_code": [73, 66, None],
        },
    }


def test_open_meteo_units_kinds_and_missing():
    f = src.parse_open_meteo(
        open_meteo_body(), "p", "x", split_at=pd.Timestamp("2025-01-10T01:00Z")
    )
    assert f.snow_depth_cm.tolist() == pytest.approx([25, 26, 26])
    assert np.isnan(f.temperature_c.iloc[1]) and np.isnan(f.snowfall_cm.iloc[2])
    assert f.rain_mm.iloc[1] == pytest.approx(0.3)
    assert f.precipitation_type.tolist() == ["snow", "freezing_rain", "unknown"]
    assert f.kind.tolist() == ["model_history", "model_history", "gridded_forecast"]
    assert f.attrs["grid_elevation_m"] == 694.0
    era5 = src.parse_open_meteo(open_meteo_body(), "p", "x", reanalysis=True)
    assert set(era5.kind) == {"reanalysis"}
    params = src.open_meteo_params([44.5, 44.6], [-72.7, -72.8])
    assert params["elevation"] == "nan,nan"


def test_isd_parsing_uses_routine_reports_and_tenths():
    rows = [
        {
            "DATE": "2024-12-11T00:40:00",
            "REPORT_TYPE": "FM-16",
            "TMP": "+0099,1",
            "AA1": "01,0050,2,1",
        },
        {
            "DATE": "2024-12-11T00:54:00",
            "REPORT_TYPE": "FM-15",
            "TMP": "+0017,1",
            "DEW": "-0006,1",
            "WND": "180,1,N,0021,1",
            "VIS": "016093,1,9,9",
            "AA1": "01,0013,2,1",
        },
        {
            "DATE": "2024-12-11T01:54:00",
            "REPORT_TYPE": "FM-15",
            "TMP": "+9999,9",
            "WND": "999,9,V,9999,9",
        },
    ]
    f = src.parse_isd(rows, "72611454771", "x")
    assert f.temperature_c.iloc[0] == pytest.approx(1.7)
    assert f.dew_point_c.iloc[0] == pytest.approx(-0.6)
    assert f.wind_speed_mps.iloc[0] == pytest.approx(2.1)
    assert f.precipitation_mm.iloc[0] == pytest.approx(1.3)
    assert np.isnan(f.temperature_c.iloc[1]) and np.isnan(f.wind_speed_mps.iloc[1])
    assert np.isnan(f.precipitation_mm.iloc[1])


def test_ghcnd_keeps_snowfall_depth_and_water_apart():
    d = src.parse_ghcnd(
        [
            {
                "DATE": "2025-02-17",
                "STATION": "US1VTLM0001",
                "SNOW": "216",
                "SNWD": "737",
                "WESF": "22.9",
                "PRCP": "",
            }
        ]
    )
    row = d.iloc[0]
    assert row.snowfall_cm == pytest.approx(21.6)
    assert row.snow_depth_cm == pytest.approx(73.7)
    assert row.snowfall_water_mm == pytest.approx(22.9)
    assert np.isnan(row.precipitation_mm)


def hourly_frame(temps, rain=None, snow=None, start=T0):
    n = len(temps)
    index = pd.date_range(start, periods=n, freq="h")
    data = {
        "temperature_c": np.asarray(temps, float),
        "rain_mm": np.zeros(n) if rain is None else np.asarray(rain, float),
        "snowfall_cm": np.zeros(n) if snow is None else np.asarray(snow, float),
        "relative_humidity_pct": np.full(n, 80.0),
    }
    data["precipitation_mm"] = data["rain_mm"] + data["snowfall_cm"]
    return src.frame(index, data, "model_history", issued_utc=start.isoformat())


def test_accumulation_windows_need_complete_coverage():
    f = hourly_frame(np.zeros(80), snow=np.ones(80))
    end = T0 + pd.Timedelta(hours=79)
    assert window_sum(f.snowfall_cm, end, 6) == (6.0, 1.0)
    assert window_sum(f.snowfall_cm, end, 72) == (72.0, 1.0)
    gap = f.copy()
    gap.loc[gap.index[-3], "snowfall_cm"] = np.nan
    total, coverage = window_sum(gap.snowfall_cm, end, 6)
    assert np.isnan(total) and coverage == pytest.approx(5 / 6)
    # Before the data starts: missing, not zero.
    total, coverage = window_sum(f.snowfall_cm, T0 + pd.Timedelta(hours=10), 24)
    assert np.isnan(total) and coverage == pytest.approx(11 / 24)


def test_indicators_ignore_rows_after_the_analysis_time():
    temps = np.r_[np.full(48, 2.0), np.linspace(2, -6, 8), np.full(30, -6.0)]
    rain = np.r_[np.zeros(40), np.full(8, 1.5), np.zeros(38)]
    f = hourly_frame(temps, rain=rain)
    at = T0 + pd.Timedelta(hours=72)
    base = indicators(f, at, history_hours=72)
    leaked = f.copy()
    leaked.loc[leaked.index > at, ["temperature_c", "rain_mm", "snowfall_cm"]] = [20.0, 50.0, 30.0]
    assert indicators(leaked, at, history_hours=72) == pytest.approx(base, nan_ok=True)
    assert base["rain_then_freeze"] is True
    assert base["rainfall_before_freezing_mm"] == pytest.approx(12.0)
    assert base["freezing_crossing_count"] == 1
    assert base["min_temperature_c"] == -6.0
    assert base["rain_24h_mm"] == pytest.approx(0.0)
    assert base["snowfall_seen_in_history"] is False and np.isnan(base["hours_since_snowfall"])


def test_freeze_thaw_cycles_and_time_since_snowfall():
    temps = np.tile(np.r_[np.full(6, -3.0), np.full(6, 3.0)], 6)
    snow = np.zeros(72)
    snow[60] = 0.5
    f = hourly_frame(temps, snow=snow)
    out = indicators(f, T0 + pd.Timedelta(hours=71), history_hours=48)
    assert out["freeze_thaw_cycle_count"] >= 3
    assert out["hours_since_snowfall"] == 11
    assert out["freezing_degree_hours"] > 0 and out["thawing_degree_hours"] > 0


def test_timeline_boundaries_and_forecast_issue_time():
    history = hourly_frame(np.zeros(100))
    forecast = hourly_frame(np.ones(76), start=T0 + pd.Timedelta(hours=90))
    forecast["kind"] = "gridded_forecast"
    at = T0 + pd.Timedelta(hours=96, minutes=20)
    forecast.attrs["issued_utc"] = (T0 + pd.Timedelta(hours=96)).isoformat()
    tl = timeline(history, forecast, at, history_hours=24, forecast_hours=72)
    assert len(tl) == 24 + 1 + 72
    assert tl.index[24] == pd.Timestamp(at).floor("h")
    assert (tl.kind.iloc[:25] == "model_history").all()
    # Forecast hours start strictly after the analysis hour; beyond the forecast they are missing.
    assert tl.kind.iloc[25] == "gridded_forecast"
    assert (tl.kind.iloc[-3:] == "missing").all() and tl.temperature_c.iloc[-3:].isna().all()
    forecast.attrs["issued_utc"] = (T0 + pd.Timedelta(hours=97)).isoformat()
    with pytest.raises(ValueError, match="issued after"):
        timeline(history, forecast, at)
    with pytest.raises(ValueError, match="7 days"):
        timeline(history, None, at, history_hours=169)


def test_departure_local_time_and_daylight_saving():
    f = hourly_frame(np.arange(72.0), start=pd.Timestamp("2025-03-08T00:00Z"))
    # 01:30 EST is before the spring-forward change, 03:30 EDT just after: one hour apart in UTC.
    before = at_departure(f, pd.Timestamp("2025-03-09T01:30").tz_localize("America/New_York"))
    after = at_departure(f, pd.Timestamp("2025-03-09T03:30").tz_localize("America/New_York"))
    assert before.name == pd.Timestamp("2025-03-09T06:00Z")
    assert after.name - before.name == pd.Timedelta(hours=1)
    # A local calendar day across the change has 23 hours.
    day = f[
        (f.index >= pd.Timestamp("2025-03-09").tz_localize("America/New_York"))
        & (f.index < pd.Timestamp("2025-03-10").tz_localize("America/New_York"))
    ]
    assert len(day) == 23
    assert at_departure(f, pd.Timestamp("2025-04-01T00:00Z")) is None
    with pytest.raises(ValueError):
        at_departure(f, pd.Timestamp("2025-03-09T03:30"))


def test_route_sampling_and_grid_deduplication():
    d = np.arange(0, 12001, 5.0)
    lat = 44.46 + d / 1e6
    lon = -72.69 - d / 1e6
    elev = np.where(d < 8000, 220 + d / 100, 300 + (d - 8000) / 25)
    focus = {"Village": 0.0, "Climb": 8565.0, "Base": 12000.0}
    points = route_samples(d, lat, lon, elev, focus, spacing_m=1250, elevation_step_m=50)
    labels = [p.label for p in points]
    assert {"Village", "Climb", "Base"} <= set(labels)
    assert all(np.diff([p.distance_m for p in points]) > 0)
    assert any("elevation" in p.reasons for p in points if p.distance_m > 8000)
    assert points[0].road_elevation_m == 220
    cells = group_by_cell(points, lambda p: int(p.distance_m // 2500))
    assert sum(len(v) for v in cells.values()) == len(points)
    assert len(cells) == 5


def clock():
    return 0.0


class Session:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = 0

    def get(self, url, **_):
        self.calls += 1
        code = self.codes.pop(0)
        r = type("R", (), {})()
        r.status_code = code
        r.json = lambda: {"ok": code}
        return r


def test_client_retries_server_errors_then_succeeds(tmp_path):
    session = Session([503, 502, 200])
    client = GeoClient(
        session=session,
        retries=2,
        retry_backoff_s=0,
        clock=clock,
        cache_dir=tmp_path,
        sleep=lambda s: None,
    )
    assert client.get_json("https://example.test/x") == {"ok": 200}
    assert session.calls == 3 and client.stats["retries"] == 2
    # Cached: an offline session is never touched.
    offline = GeoClient(session=Session([]), cache_dir=tmp_path, cache_max_age_s=None, clock=clock)
    assert offline.get_json("https://example.test/x") == {"ok": 200}
    failing = GeoClient(
        session=Session([503, 503]),
        retries=1,
        retry_backoff_s=0,
        clock=clock,
        sleep=lambda s: None,
    )
    with pytest.raises(GeoServiceError, match="503"):
        failing.get_json("https://example.test/y")
