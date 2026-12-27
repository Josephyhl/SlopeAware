"""Offline HTTP API tests: validation, limits, routes and the analysis job lifecycle."""

import logging
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from slopeaware.api import app as api
from slopeaware.api.config import Settings
from slopeaware.maps.client import GeoClient, Place, RouteNotFoundError
from tests.test_pipeline import NOW, ROUTE_LAT, ROUTE_LON, FakeClient, dem  # noqa: F401


class ApiClient(FakeClient):
    osrm_url = "https://router.project-osrm.org"
    profile = "driving"
    route_request = GeoClient.route_request

    def __init__(self, dem_path, long=False):
        super().__init__(dem_path)
        self.long = long

    def geocode(self, query, limit=5, countrycodes=None):
        return [
            Place(39.6, -105.95, label="Test Pass, Colorado, United States", source="nominatim"),
            Place(48.85, 2.35, label="Paris, France", source="nominatim"),
        ]

    def get_json(self, url, params=None, max_age_s=...):
        if "photon" in url:

            def feature(lon, lat, **p):
                return {"geometry": {"coordinates": [lon, lat]}, "properties": p}

            return {
                "features": [
                    feature(
                        -71.11,
                        42.30,
                        countrycode="US",
                        name="Instrumental Yoga",
                        housenumber="3611",
                        street="Washington Street",
                        city="Boston",
                        state="Massachusetts",
                        type="house",
                    ),
                    feature(
                        -76.75,
                        39.31,
                        countrycode="US",
                        housenumber="3611",
                        street="Washington Avenue",
                        city="Windsor Mill",
                        state="Maryland",
                        type="house",
                    ),
                    feature(2.35, 48.85, countrycode="FR", name="Rue de Washington", city="Paris"),
                ]
            }
        return super().get_json(url, params, max_age_s)

    def route(self, a, b, alternatives=True):
        if a.lat > 45:
            raise RouteNotFoundError("OSRM NoRoute: Impossible route")
        lat, lon = ROUTE_LAT, ROUTE_LON
        if self.long:
            lat = np.linspace(39.0, 39.6, 50)
            lon = np.full(50, -105.9)
        if a.lat > b.lat:
            lat, lon = lat[::-1], lon[::-1]
        coords = np.c_[lon, lat].tolist()
        return {
            "code": "Ok",
            "routes": [{"geometry": {"coordinates": coords}, "distance": 4800.0, "duration": 400}],
            "waypoints": [
                {"location": coords[0], "distance": 1.0, "name": "A"},
                {"location": coords[-1], "distance": 2.0, "name": "B"},
            ],
        }


@pytest.fixture
def make(tmp_path, dem):  # noqa: F811
    def build(long=False, **overrides):
        settings = Settings(
            data_dir=tmp_path / "api",
            dem_cache=tmp_path / "dem",
            workers=1,
            max_jobs=1,
            **overrides,
        )
        return TestClient(api.create_app(settings, ApiClient(dem, long)))

    return build


A = {"lat": ROUTE_LAT[0], "lon": ROUTE_LON[0]}
B = {"lat": ROUTE_LAT[-1], "lon": ROUTE_LON[-1]}


def wait(client, id, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        status = client.get(f"/api/analysis/{id}/status").json()
        if status["status"] not in ("queued", "running"):
            return status
        time.sleep(0.1)
    raise AssertionError("analysis did not finish")


def test_health_and_openapi(make):
    with make() as c:
        assert c.get("/api/health").json()["status"] == "ok"
        paths = c.get("/openapi.json").json()["paths"]
        assert {"/api/geocode", "/api/routes", "/api/analysis", "/api/analysis/{id}/status"} <= set(
            paths
        )


def test_geocode_keeps_us_candidates_only(make):
    with make() as c:
        body = c.get("/api/geocode", params={"q": "Test Pass"}).json()
        assert [x["label"] for x in body["candidates"]] == ["Test Pass"]
        assert (
            c.get("/api/geocode", params={"q": "ab"}).json()["error"]["code"] == "invalid_request"
        )


def test_suggest_lists_us_places_while_typing(make):
    with make() as c:
        body = c.get(
            "/api/suggest", params={"q": "3611 washington", "lat": 42.3, "lon": -71.1}
        ).json()
        assert body["provider"] == "photon"
        assert [(x["label"], x["detail"]) for x in body["candidates"]] == [
            ("3611 Washington Street", "Instrumental Yoga, Boston, Massachusetts"),
            ("3611 Washington Avenue", "Windsor Mill, Maryland"),
        ]
        assert (
            c.get("/api/suggest", params={"q": "36"}).json()["error"]["code"] == "invalid_request"
        )


def test_routes_validate_coordinates_and_limit_length(make):
    with make() as c:
        bad = c.post("/api/routes", json={"origin": {"lat": 95, "lon": 0}, "destination": B})
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_request"
        paris = {"lat": 48.85, "lon": 2.35}
        assert c.post("/api/routes", json={"origin": paris, "destination": B}).status_code == 422
        same = c.post("/api/routes", json={"origin": A, "destination": A})
        assert same.json()["error"]["code"] == "same_place"
        none = c.post("/api/routes", json={"origin": {"lat": 47, "lon": -110}, "destination": B})
        assert none.status_code == 404
        out = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        back = c.post("/api/routes", json={"origin": B, "destination": A}).json()["routes"][0]
        assert out["analyzable"] and out["id"] != back["id"]
        assert back["coordinates"][0] == out["coordinates"][-1]
    with make(long=True, max_route_km=10) as c:
        long = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        assert not long["analyzable"] and "analysed up to 10 km" in long["limit_reason"]
        r = c.post(
            "/api/analysis", json={"route_id": long["id"], "departure_utc": "2026-12-26T12:00Z"}
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "route_too_long"


def test_request_limits(make):
    with make() as c:
        big = c.post(
            "/api/routes",
            content=b"{" + b" " * 70_000 + b"}",
            headers={"content-type": "application/json", "content-length": "70002"},
        )
        assert big.status_code == 413
        for _ in range(20):
            c.get("/api/geocode", params={"q": "Test Pass"})
        assert c.get("/api/geocode", params={"q": "Test Pass"}).status_code == 429
        r = c.post("/api/analysis", json={"route_id": "zz", "departure_utc": "2026-12-26T12:00"})
        assert r.status_code == 422
        r = c.post(
            "/api/analysis", json={"route_id": "0" * 16, "departure_utc": "2026-12-26T12:00Z"}
        )
        assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_route"
        assert c.get("/api/analysis/nope").status_code == 404


def test_cors_allows_only_configured_origins(make):
    with make() as c:
        ok = c.options(
            "/api/health",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
        )
        assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
        bad = c.options(
            "/api/health",
            headers={"Origin": "https://evil.test", "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in bad.headers


def test_analysis_job_runs_persists_and_is_reused(make, monkeypatch):
    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    with make() as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        request = {
            "route_id": route["id"],
            "departure_utc": "2026-12-26T12:00:00Z",
            "custom_events": [{"time_utc": "2026-12-26T06:00:00Z", "action": "plowing"}],
        }
        first = c.post("/api/analysis", json=request)
        assert first.status_code == 202
        status = wait(c, first.json()["id"])
        assert status["status"] == "completed" and status["progress"] == 1.0
        body = c.get(f"/api/analysis/{status['id']}").json()
        result = body["result"]
        assert result["surface"]["customEvents"][0]["source"] == "assumed"
        assert result["weather"]["locations"] and result["road"]["intervals"]
        assert "nws" in result["availability"]["weather"]["errors"]
        again = c.post("/api/analysis", json=request).json()
        assert again["id"] == status["id"]
        assert c.delete(f"/api/analysis/{status['id']}").status_code == 409
    with make() as c:
        stored = c.get(f"/api/analysis/{status['id']}").json()
        assert stored["status"] == "completed" and stored["result"]["surface"]


def test_analysis_can_be_cancelled_and_times_out(make, monkeypatch):
    started = []

    def slow(ctx, *a, **k):
        started.append(1)
        while True:
            ctx.check()
            time.sleep(0.02)

    monkeypatch.setattr("slopeaware.api.jobs.analyze_route", slow)
    with make() as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        job = c.post(
            "/api/analysis", json={"route_id": route["id"], "departure_utc": "2026-12-26T12:00Z"}
        ).json()
        while not started:
            time.sleep(0.01)
        assert c.delete(f"/api/analysis/{job['id']}").status_code == 200
        assert wait(c, job["id"])["status"] == "cancelled"
    with make(job_timeout_s=0.2) as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        job = c.post(
            "/api/analysis", json={"route_id": route["id"], "departure_utc": "2026-12-26T13:00Z"}
        ).json()
        assert wait(c, job["id"])["status"] == "timeout"


def test_access_log_drops_query_strings():
    record = logging.LogRecord(
        "uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4", "GET",
        "/api/geocode?q=12+Main+St", "1.1", 200), None,
    )  # fmt: skip
    api.QuietAccessLog().filter(record)
    assert "Main" not in record.getMessage()
