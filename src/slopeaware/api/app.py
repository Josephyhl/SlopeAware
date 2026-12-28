"""SlopeAware HTTP API. Run with: uvicorn slopeaware.api.app:create_app --factory --port 8000"""

import hashlib
import json
import logging
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from ..maps.client import GeoClient, GeoServiceError, LatLon, RouteNotFoundError
from ..maps.route import Route
from ..ml import frozen
from ..pipeline import section_estimates, segmented
from ..vehicle.speed_profile import DRIVERS
from . import geocode
from .config import Settings
from .jobs import JobStore, now_iso
from .schemas import (
    AnalysisRequest,
    AnalysisResult,
    EstimateRequest,
    GeocodeResponse,
    JobStatus,
    RouteOut,
    RouteRequest,
    RoutesResponse,
    SimulationRequest,
    SimulationStatus,
)
from .simulation import Busy, SimulationStore

LIMITS = {
    "geocode": (20, 60),
    "suggest": (120, 60),
    "routes": (20, 60),
    "analysis": (6, 60),
    "estimate": (60, 60),
    "simulate": (12, 60),
}


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        self.status, self.code, self.message, self.details = status, code, message, details


def _error(status, code, message, details=None):
    body = {"error": {"code": code, "message": message, "details": details}}
    return JSONResponse(body, status_code=status)


class Offline:
    def get(self, url, **_):
        raise GeoServiceError("Offline mode: this request is not cached")


class RateLimiter:
    """Sliding-window request counts per client and endpoint group."""

    def __init__(self, limits):
        self.limits, self.hits, self.lock = limits, defaultdict(deque), threading.Lock()

    def check(self, client, group):
        count, window = self.limits[group]
        now = time.monotonic()
        with self.lock:
            q = self.hits[(client, group)]
            while q and q[0] < now - window:
                q.popleft()
            if len(q) >= count:
                raise ApiError(429, "rate_limited", f"Too many {group} requests; try again soon")
            q.append(now)


class QuietAccessLog(logging.Filter):
    """Drop query strings from access logs so searched addresses are not written to disk."""

    def filter(self, record):
        if record.args and len(record.args) >= 3:
            args = list(record.args)
            args[2] = str(args[2]).split("?", 1)[0]
            record.args = tuple(args)
        return True


def make_client(settings: Settings):
    return GeoClient(
        nominatim_url=settings.nominatim_url,
        osrm_url=settings.osrm_url,
        user_agent=settings.user_agent,
        timeout_s=settings.request_timeout_s,
        retries=2,
        cache_dir=settings.cache_dir,
        allowed_hosts=settings.allowed_hosts,
        host_min_interval_s={
            "api.weather.gov": 0.3,
            "api.open-meteo.com": 0.2,
            "elevation.nationalmap.gov": 0.2,
            "maps.vtrans.vermont.gov": 0.2,
            "geocoding.geo.census.gov": 0.2,
            "photon.komoot.io": 0.2,
        },
        **({"session": Offline()} if settings.offline else {}),
    )


def create_app(settings: Settings | None = None, client: GeoClient | None = None, pool=None):
    settings = settings or Settings()
    client = client or make_client(settings)
    routes_dir = Path(settings.data_dir) / "routes"
    routes_dir.mkdir(parents=True, exist_ok=True)
    limiter = RateLimiter(LIMITS)
    state = {}

    @asynccontextmanager
    async def lifespan(app):
        logging.getLogger("uvicorn.access").addFilter(QuietAccessLog())
        own = pool is None and settings.workers > 1
        state["pool"] = ProcessPoolExecutor(settings.workers) if own else pool
        state["jobs"] = JobStore(settings, client, state["pool"])
        state["sims"] = SimulationStore(settings.sim_workers, settings.sim_timeout_s)
        yield
        state["sims"].shutdown()
        state["jobs"].executor.shutdown(wait=False, cancel_futures=True)
        if own:
            state["pool"].shutdown(wait=False, cancel_futures=True)

    app = FastAPI(
        title="SlopeAware API",
        version="0.1.0",
        summary="Terrain, road attributes, weather and road-surface estimates for US routes.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def body_limit(request: Request, call_next):
        size = request.headers.get("content-length")
        if size and int(size) > settings.max_body_bytes:
            return _error(413, "too_large", f"Request body over {settings.max_body_bytes} bytes")
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(_, e: ApiError):
        return _error(e.status, e.code, e.message, e.details)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, e: RequestValidationError):
        details = [{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()]
        return _error(422, "invalid_request", "The request is not valid", details)

    @app.exception_handler(HTTPException)
    async def http_error(_, e: HTTPException):
        return _error(e.status_code, "http_error", str(e.detail))

    @app.exception_handler(GeoServiceError)
    async def provider(_, e: GeoServiceError):
        return _error(502, "provider_error", str(e))

    def who(request: Request):
        return request.client.host if request.client else "unknown"

    def time_zone(origin):
        try:
            body = client.get_json(
                f"https://api.weather.gov/points/{origin.lat:.4f},{origin.lon:.4f}",
                max_age_s=30 * 86400,
            )
            return body["properties"].get("timeZone")
        except (GeoServiceError, KeyError):
            return None

    def model_info():
        try:
            return frozen.release()[2] | {"available": True}
        except (frozen.ModelUnavailable, ValueError) as e:
            return {"available": False, "reason": str(e)}

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "time_utc": now_iso(),
            "offline": settings.offline,
            "geocoder": settings.geocoder,
            "max_route_km": settings.max_route_km,
            "providers": sorted(settings.allowed_hosts),
            "model": model_info(),
        }

    @app.get("/api/geocode", response_model=GeocodeResponse)
    def search(request: Request, q: str = Query(min_length=3, max_length=200)):
        limiter.check(who(request), "geocode")
        adapter = geocode.ADAPTERS.get(settings.geocoder)
        if adapter is None:
            raise ApiError(500, "config", f"Unknown geocoder {settings.geocoder!r}")
        candidates = adapter(client, q.strip())
        return GeocodeResponse(
            query_length=len(q),
            provider=settings.geocoder,
            candidates=candidates,
            note=geocode.NOTES[settings.geocoder],
        )

    @app.get("/api/suggest", response_model=GeocodeResponse)
    def suggest(
        request: Request,
        q: str = Query(min_length=3, max_length=200),
        lat: float | None = Query(None, ge=-90, le=90),
        lon: float | None = Query(None, ge=-180, le=180),
    ):
        """Suggestions while typing; the frontend waits for a pause before asking."""
        limiter.check(who(request), "suggest")
        near = (lat, lon) if lat is not None and lon is not None else None
        return GeocodeResponse(
            query_length=len(q),
            provider="photon",
            candidates=geocode.photon(client, settings.photon_url, q.strip(), near=near),
            note=geocode.PHOTON_NOTE,
        )

    @app.post("/api/routes", response_model=RoutesResponse)
    def routes(request: Request, body: RouteRequest):
        limiter.check(who(request), "routes")
        a = LatLon(body.origin.lat, body.origin.lon)
        b = LatLon(body.destination.lat, body.destination.lon)
        if a.distance_to(b) < 20:
            raise ApiError(422, "same_place", "Origin and destination are the same place")
        try:
            raw = client.route(a, b, alternatives=body.alternatives)
        except RouteNotFoundError as e:
            raise ApiError(404, "no_route", str(e)) from e
        retrieved = client.fetched_at(*client.route_request(a, b, body.alternatives))
        tz = time_zone(a)
        out = []
        for route in Route.all_from_osrm(raw, a, b):
            coords = np.round(np.c_[route.points.lon, route.points.lat], 6).tolist()
            rid = hashlib.sha256(json.dumps(coords).encode()).hexdigest()[:16]
            km = route.geodesic_length_m / 1000
            too_long = km > settings.max_route_km
            sectioned = km > segmented.SINGLE_M / 1000
            item = RouteOut(
                id=rid,
                coordinates=coords,
                distance_m=route.osrm_distance_m,
                duration_s=route.osrm_duration_s,
                geodesic_m=route.geodesic_length_m,
                origin=body.origin,
                destination=body.destination,
                snapped_origin=(route.snapped_origin.lon, route.snapped_origin.lat),
                snapped_destination=(route.snapped_destination.lon, route.snapped_destination.lat),
                snap_m=route.snap_m,
                analyzable=not too_long,
                sectioned=sectioned,
                limit_reason=(
                    f"This route is {km:.0f} km. Routes are analysed up to "
                    f"{settings.max_route_km:.0f} km, in sections; split the trip into legs."
                )
                if too_long
                else None,
                time_zone=tz,
                source={
                    "router": f"OSRM ({settings.osrm_url})",
                    "geocoder": settings.geocoder,
                    "license": "Route and map data © OpenStreetMap contributors, ODbL",
                    "retrieved_utc": retrieved,
                },
            )
            (routes_dir / f"{rid}.json").write_text(item.model_dump_json())
            out.append(item)
        return RoutesResponse(routes=out, max_route_km=settings.max_route_km)

    @app.post("/api/analysis", response_model=JobStatus, status_code=202)
    def start(request: Request, body: AnalysisRequest):
        limiter.check(who(request), "analysis")
        path = routes_dir / f"{body.route_id}.json"
        if not path.exists():
            raise ApiError(404, "unknown_route", "Request the route from /api/routes first")
        route = json.loads(path.read_text())
        if not route["analyzable"]:
            raise ApiError(422, "route_too_long", route["limit_reason"])
        request_dict = json.loads(body.model_dump_json())
        job, _ = state["jobs"].submit(request_dict, route)
        return job.status_dict()

    def find(id):
        found = state["jobs"].get(id)
        if found is None:
            raise ApiError(404, "unknown_analysis", f"No analysis {id}")
        return found

    @app.get("/api/analysis/{id}/status", response_model=JobStatus)
    def status(id: str):
        found = find(id)
        return {k: found[k] for k in JobStatus.model_fields}

    @app.get("/api/analysis/{id}", response_model=AnalysisResult)
    def result(id: str):
        return find(id)

    @app.delete("/api/analysis/{id}", response_model=JobStatus)
    def cancel(id: str):
        found = find(id)
        if not state["jobs"].cancel(id):
            raise ApiError(409, "not_running", f"Analysis {id} is {found['status']}")
        return {k: found[k] for k in JobStatus.model_fields}

    @app.post("/api/analysis/{id}/estimate")
    def estimate(request: Request, id: str, body: EstimateRequest):
        """Frozen v1.0 model estimates for one finished analysis and up to 24 vehicles."""
        limiter.check(who(request), "estimate")
        found = find(id)
        if found["status"] not in ("completed", "partial"):
            raise ApiError(409, "not_finished", f"Analysis {id} is {found['status']}")
        job = state["jobs"].jobs.get(id)
        if job is None or not job.model_inputs:
            reason = ((found.get("result") or {}).get("errors") or {}).get("model")
            raise ApiError(
                422,
                "model_inputs_unavailable",
                reason or "Model inputs are not in memory; run the analysis again",
            )
        info = model_info()
        if not info["available"]:
            raise ApiError(503, "model_unavailable", info["reason"])
        vehicles = [
            {
                "vehicle_type": v.vehicleType,
                "drivetrain": v.drivetrain,
                "tire_type": v.tireType,
                "traction_device": v.tractionDevice,
                "transmission": v.transmission,
                "speed_kmh": v.speedKmh,
            }
            for v in body.vehicles
        ]
        parts = job.model_inputs
        sections = found["result"]["sections"]
        try:
            out = section_estimates.estimate(
                parts, vehicles, body.provider, sections["distance_m"], sections["basic"]
            )
        except ValueError as e:
            raise ApiError(422, "model_inputs_unavailable", str(e)) from e
        departure = parts[0]["inputs"]["departure"]
        return out | {"departure_utc": departure.isoformat(), "analysis_id": id}

    @app.get("/api/analysis/{id}/speed")
    def speed(
        id: str,
        cruise_kmh: float = Query(30, ge=5, le=60),
        driver: str = Query("typical", pattern="^(typical|cautious|assertive)$"),
    ):
        """Assumed geometry-adjusted speed along the route; a simulation input, not advice."""
        job = state["jobs"].jobs.get(id)
        if job is None or not job.model_inputs:
            raise ApiError(422, "model_inputs_unavailable", "Run the analysis again")
        total = job.result["sections"]["distance_m"]
        out = section_estimates.speed(job.model_inputs, cruise_kmh, DRIVERS[driver], total)
        return {
            "cruise_kmh": cruise_kmh,
            "distance_m": [round(float(x), 1) for x in out.pop("distance_m")],
            "local_kmh": [round(float(x), 2) for x in out.pop("local_kmh")],
        } | out

    @app.post("/api/analysis/{id}/simulate", response_model=SimulationStatus, status_code=202)
    def simulate(request: Request, id: str, body: SimulationRequest):
        """Experimental phys-exp2 Monte Carlo on the analysed windows of one finished analysis."""
        limiter.check(who(request), "simulate")
        found = find(id)
        if found["status"] not in ("completed", "partial"):
            raise ApiError(409, "not_finished", f"Analysis {id} is {found['status']}")
        job = state["jobs"].jobs.get(id)
        if job is None or not job.model_inputs:
            raise ApiError(422, "model_inputs_unavailable", "Run the analysis again")
        if body.surface.mode == "reconstructed" and body.surface.scenario == "custom":
            if not found["request"].get("custom_events"):
                raise ApiError(422, "no_custom_events", "Add maintenance events first")
        req = {
            "vehicles": [
                {
                    "vehicle_type": v.vehicleType,
                    "drivetrain": v.drivetrain,
                    "tire_type": v.tireType,
                    "traction_device": v.tractionDevice,
                    "transmission": v.transmission,
                    "speed_kmh": float(v.speedKmh),
                }
                for v in body.vehicles
            ],
            "surface": body.surface.model_dump(),
            "trials": body.trials,
        }
        if body.surface.mode == "reconstructed":
            req["surface"] = {
                k: req["surface"][k] for k in ("mode", "scenario", "provider", "density")
            }
        elif body.surface.condition != "fresh_snow":
            req["surface"] = {"mode": "manual", "condition": body.surface.condition}
        sections = found["result"]["sections"]
        try:
            sim = state["sims"].submit(
                id, job.model_inputs, sections["distance_m"], sections["basic"], req
            )
        except Busy as e:
            raise ApiError(503, "simulator_busy", str(e)) from e
        return sim.as_dict() | {"result": None}

    def find_sim(sid):
        sim = state["sims"].get(sid)
        if sim is None:
            raise ApiError(404, "unknown_simulation", f"No simulation {sid}")
        return sim

    @app.get("/api/simulation/{sid}", response_model=SimulationStatus)
    def simulation(sid: str):
        """Status, and the result once completed. Simulated exceedance, not crash risk."""
        return find_sim(sid).as_dict()

    @app.delete("/api/simulation/{sid}", response_model=SimulationStatus)
    def cancel_simulation(sid: str):
        sim = find_sim(sid)
        if not state["sims"].cancel(sid):
            raise ApiError(409, "not_running", f"Simulation {sid} is {sim.status}")
        return sim.as_dict()

    app.state.settings, app.state.client, app.state.runtime = settings, client, state
    return app
