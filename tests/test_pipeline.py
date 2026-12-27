"""Offline route analysis on a synthetic DEM, OSM way and Open-Meteo responses."""

from collections import Counter
from concurrent.futures import Future
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin

from slopeaware.maps.client import GeoClient, GeoServiceError
from slopeaware.pipeline import Cancelled, Context, analyze
from slopeaware.roads.matching import LineFeature as Feature
from slopeaware.roads.matching import match_route, match_route_chunked

NOW = pd.Timestamp("2026-12-25T20:00Z")
WEST, NORTH, RES = -105.96, 39.66, 0.0001


def elevation(lat, lon):
    return 2800 + 3000 * (lat - 39.60) + 500 * (lon + 105.96)


@pytest.fixture
def dem(tmp_path):
    folder = tmp_path / "Elevation" / "1m"
    folder.mkdir(parents=True)
    path = folder / "USGS_1m_test.tif"
    rows = cols = 700
    lat = NORTH - RES * (np.arange(rows) + 0.5)
    lon = WEST + RES * (np.arange(cols) + 0.5)
    z = elevation(lat[:, None], lon[None, :]).astype("float32")
    with rasterio.open(
        path, "w", driver="GTiff", height=rows, width=cols, count=1, dtype="float32",
        crs="EPSG:4326", transform=from_origin(WEST, NORTH, RES, RES), nodata=-9999,
    ) as dst:  # fmt: skip
        dst.write(z, 1)
    return path


ROUTE_LAT = np.r_[np.linspace(39.605, 39.625, 40), np.full(40, 39.625)]
ROUTE_LON = np.r_[np.full(40, -105.95), np.linspace(-105.95, -105.92, 40)]


def osm_body():
    ids = list(range(1, len(ROUTE_LAT) + 1))
    geometry = [{"lat": a, "lon": b} for a, b in zip(ROUTE_LAT, ROUTE_LON)]
    way = {
        "type": "way",
        "id": 10,
        "nodes": ids,
        "geometry": geometry,
        "tags": {"highway": "secondary", "surface": "asphalt", "name": "Test Road"},
    }
    bridge = {
        "type": "way",
        "id": 11,
        "nodes": ids[50:55],
        "geometry": geometry[50:55],
        "tags": {"highway": "secondary", "bridge": "yes", "surface": "asphalt"},
    }
    return {"elements": [way, bridge], "osm3s": {"timestamp_osm_base": "2026-12-20T00:00:00Z"}}


def open_meteo(params):
    days_back, days_ahead = int(params["past_days"]), int(params["forecast_days"])
    start = NOW.floor("D") - pd.Timedelta(days=days_back)
    t = pd.date_range(start, NOW.floor("D") + pd.Timedelta(days=days_ahead), freq="h")
    hours = (t - t[0]) / pd.Timedelta(hours=1)
    temp = -3 + 4 * np.sin(hours / 24 * 2 * np.pi)
    snow = np.where((hours % 30) < 3, 0.7, 0.0)
    out = []
    for lat in params["latitude"].split(","):
        cell = round(float(lat) / 0.03) * 0.03
        hourly = {
            "time": [x.strftime("%Y-%m-%dT%H:%M") for x in t],
            "temperature_2m": (temp - (cell - 39.6) * 10).round(2).tolist(),
            "dew_point_2m": (temp - 2).tolist(),
            "relative_humidity_2m": [85.0] * len(t),
            "precipitation": (snow / 0.7).tolist(),
            "rain": [0.0] * len(t),
            "showers": [0.0] * len(t),
            "snowfall": snow.tolist(),
            "snow_depth": [0.1] * len(t),
            "weather_code": [71 if s else 0 for s in snow],
            "wind_speed_10m": [3.0] * len(t),
            "wind_direction_10m": [200.0] * len(t),
            "wind_gusts_10m": [6.0] * len(t),
            "cloud_cover": [80.0] * len(t),
            "shortwave_radiation": np.clip(300 * np.sin((hours % 24 - 12) / 24 * np.pi), 0, None)
            .round(1)
            .tolist(),
        }
        out.append({"latitude": cell, "longitude": -105.93, "elevation": 2850.0, "hourly": hourly})
    return out


class FakeClient:
    """Answers the pipeline's requests from memory; NWS fails as if outside its coverage."""

    def __init__(self, dem_path, nws_ok=False, missing_tile=None):
        self.dem_path, self.nws_ok, self.missing_tile = dem_path, nws_ok, missing_tile
        self.stats = Counter()

    def check_host(self, url):
        return urlsplit(url).hostname

    def fetched_at(self, url, params=None):
        return NOW.isoformat()

    def get_json(self, url, params=None, max_age_s=...):
        self.stats["requests"] += 1
        host = urlsplit(url).hostname
        if host == "overpass-api.de":
            return osm_body()
        if host == "elevation.nationalmap.gov":
            ring = [
                [WEST, NORTH - 0.07],
                [WEST + 0.07, NORTH - 0.07],
                [WEST + 0.07, NORTH],
                [WEST, NORTH],
            ]
            urls = [self.missing_tile] if self.missing_tile else []
            return {
                "features": [
                    {
                        "attributes": {"URL": str(url), "title": "Synthetic 1 m"},
                        "geometry": {"rings": [ring + [ring[0]]]},
                    }
                    for url in urls + [self.dem_path]
                ]
            }
        if host == "api.open-meteo.com":
            return open_meteo(params)
        if host == "api.weather.gov":
            raise GeoServiceError("api.weather.gov returned HTTP 404")
        raise AssertionError(f"unexpected request to {url}")


def run(dem, tmp_path, lat=ROUTE_LAT, lon=ROUTE_LON, departure="2026-12-26T12:00Z", **kw):
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "dem_cache", workers=2, **kw)
    return analyze(ctx, lat, lon, pd.Timestamp(departure), now=NOW)


def test_full_analysis_offline_is_partial_without_nws(dem, tmp_path):
    out = run(dem, tmp_path)
    assert set(out["errors"]) == set() and "nws" in out["availability"]["weather"]["errors"]
    t = out["terrain"]
    assert len(t["distanceM"]) == len(t["elevationM"]) == len(t["gradePct"])
    assert t["structures"] and t["structures"][0]["source"] == "osm"
    assert out["road"]["intervals"][0]["material"] == "asphalt"
    assert out["road"]["provenance"]["vtrans"]["applied"] is False
    w = out["weather"]
    assert w["timezone"] is None and w["station"] is None
    assert len(w["hours"]) == 97 and w["validTimeUtc"] == NOW.isoformat()
    assert all(v is None for loc in w["locations"] for v in loc["nws"]["temperatureC"])
    s = out["surface"]
    assert s["units"] and all(not u["nwsForecast"] for u in s["units"])
    run0 = s["runs"]["0"]["open_meteo"]["none"]
    assert len(run0["snowCm"]) == 97
    assert all(v is None for v in run0["snowCm"][:24])
    known = [v for v in run0["snowCm"] + run0["iceMm"] if v is not None]
    assert known and min(known) >= 0
    assert s["intervals"][0]["startM"] == 0
    assert s["intervals"][-1]["endM"] == pytest.approx(t["distanceM"][-1], abs=0.01)


def test_analysis_is_deterministic_and_reversal_mirrors_terrain(dem, tmp_path):
    a = run(dem, tmp_path)
    b = run(dem, tmp_path)
    for key in ("terrain", "road", "weather", "surface"):
        assert a[key] == b[key]
    back = run(dem, tmp_path, lat=ROUTE_LAT[::-1], lon=ROUTE_LON[::-1])
    fwd, rev = np.array(a["terrain"]["elevationM"]), np.array(back["terrain"]["elevationM"])
    assert len(fwd) == len(rev)
    assert np.allclose(fwd, rev[::-1], atol=0.5)
    gain = np.diff(fwd).clip(min=0).sum()
    assert gain == pytest.approx(-np.diff(rev).clip(max=0).sum(), rel=0.02)


def test_custom_events_reach_the_surface_runs(dem, tmp_path):
    events = pd.DataFrame(
        {
            "time_utc": [pd.Timestamp("2026-12-26T06:00Z")],
            "action": ["plowing"],
            "source": ["assumed"],
            "note": [""],
        }
    )
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "c", workers=1)
    out = analyze(ctx, ROUTE_LAT, ROUTE_LON, pd.Timestamp("2026-12-26T12:00Z"), events, now=NOW)
    s = out["surface"]
    assert s["customEvents"][0]["action"] == "plowing"
    runs = s["runs"]["0"]["open_meteo"]
    i = s["hours"].index("2026-12-26T06:00:00+00:00")
    assert runs["custom"]["snowCm"][i - 1] == runs["none"]["snowCm"][i - 1]
    assert runs["custom"]["snowCm"][i] <= runs["none"]["snowCm"][i]


def test_weather_window_and_cancellation_are_reported(dem, tmp_path):
    late = run(dem, tmp_path, departure="2027-01-10T12:00Z")
    assert "weather" in late["errors"] and late["surface"] is None and late["terrain"]
    with pytest.raises(Cancelled):
        run(dem, tmp_path, cancelled=lambda: True)


def test_missing_dem_coverage_fails_terrain_only(dem, tmp_path):
    out = run(dem, tmp_path, lat=ROUTE_LAT - 0.2, lon=ROUTE_LON)
    assert "terrain" in out["errors"] and out["terrain"] is None


def test_a_removed_catalog_tile_falls_back_to_the_next_source(dem, tmp_path):
    client = FakeClient(dem, missing_tile=dem.parent / "USGS_1m_removed.tif")
    ctx = Context(client=client, dem_cache=tmp_path / "c", workers=2)
    out = analyze(ctx, ROUTE_LAT, ROUTE_LON, pd.Timestamp("2026-12-26T12:00Z"), now=NOW)
    terrain = out["availability"]["terrain"]
    assert "terrain" not in out["errors"] and terrain["coverage"] == 1.0
    assert terrain["windows_failed"] > 0
    assert [d["url"] for d in out["terrain"]["provenance"]["datasets"]] == [str(dem)]


def test_client_rejects_hosts_outside_the_allowlist():
    client = GeoClient(allowed_hosts=frozenset({"api.weather.gov"}))
    with pytest.raises(GeoServiceError, match="not allowed"):
        client.get_json("https://example.com/x")


def test_concurrent_identical_requests_share_one_call(monkeypatch):
    client = GeoClient(min_interval_s=1.0, allowed_hosts=None)
    pending = Future()
    calls = Counter()

    def slow(url, params, max_age_s):
        calls["n"] += 1
        return pending.result(timeout=5)

    monkeypatch.setattr(client, "_get_json", slow)
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(4) as pool:
        futures = [pool.submit(client.get_json, "https://a.test/x", {"q": 1}) for _ in range(4)]
        import time

        time.sleep(0.2)
        pending.set_result({"ok": True})
        assert [f.result() for f in futures] == [{"ok": True}] * 4
    assert calls["n"] == 1 and client.stats["deduplicated"] == 3


def test_chunked_matching_matches_the_single_pass_on_short_routes():
    lat = np.linspace(39.6, 39.61, 200)
    lon = np.full(200, -105.9)
    way = Feature(1, tuple(lon), tuple(lat), {"highway": "secondary"}, (1, 2))
    side = Feature(2, (-105.91, -105.9001), (39.605, 39.605), {"highway": "service"}, (3, 4))
    one = match_route(lat, lon, [way, side])
    many = match_route_chunked(lat, lon, [way, side], chunk_points=37, max_work=0)
    assert np.array_equal(one.feature, many.feature)
    assert (many.feature == 0).all() and set(many.confidence) == {"high"}


def test_chunked_matching_leaves_chunks_without_nearby_lines_unmatched():
    lat = np.linspace(39.6, 39.7, 400)
    lon = np.full(400, -105.9)
    way = Feature(1, tuple(lon[:100]), tuple(lat[:100]), {"highway": "secondary"}, (1, 2))
    many = match_route_chunked(lat, lon, [way], chunk_points=50, max_work=0)
    assert (many.feature[:90] == 0).all() and (many.feature[-100:] == -1).all()
