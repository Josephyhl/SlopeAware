"""SlopeAware HTTP API. Run with: uvicorn slopeaware.api.app:create_app --factory --port 8000"""

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from ..maps.client import GeoClient
from .config import Settings
from .errors import add_handlers, error_response
from .jobs import JobStore
from .limits import LIMITS, RateLimiter
from .providers import make_client
from .routers import analysis, geocoding, health, routes, simulation
from .simulation import SimulationStore
from .workers import Workers, load_model


class QuietAccessLog(logging.Filter):
    """Drop query strings from access logs so searched addresses are not written to disk."""

    def filter(self, record):
        if record.args and len(record.args) >= 3:
            args = list(record.args)
            args[2] = str(args[2]).split("?", 1)[0]
            record.args = tuple(args)
        return True


def create_app(settings: Settings | None = None, client: GeoClient | None = None, pool=None):
    settings = settings or Settings()
    client = client or make_client(settings)
    routes_dir = Path(settings.data_dir) / "routes"
    routes_dir.mkdir(parents=True, exist_ok=True)
    state = {}

    @asynccontextmanager
    async def lifespan(app):
        logging.getLogger("uvicorn.access").addFilter(QuietAccessLog())
        own = pool is None and settings.workers > 1
        state["pool"] = Workers(settings.workers) if own else pool
        if settings.warm_start:
            if own:
                state["pool"].warm()
            threading.Thread(target=load_model, name="load-model", daemon=True).start()
        state["jobs"] = JobStore(settings, client, state["pool"])
        state["sims"] = SimulationStore(settings.sim_workers, settings.sim_timeout_s)
        yield
        state["sims"].shutdown()
        state["jobs"].executor.shutdown(wait=False, cancel_futures=True)
        if own:
            state["pool"].shutdown()

    app = FastAPI(
        title="SlopeAware API",
        version="0.1.0",
        summary="Terrain, road attributes, weather and road-surface estimates for US routes.",
        lifespan=lifespan,
    )
    # Results are 0.2-5 MB of repetitive JSON. The fastest level already removes about 80 % of it.
    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=1)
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
            return error_response(
                413, "too_large", f"Request body over {settings.max_body_bytes} bytes"
            )
        return await call_next(request)

    add_handlers(app)
    for module in (health, geocoding, routes, analysis, simulation):
        app.include_router(module.router)
    app.state.settings, app.state.client, app.state.runtime = settings, client, state
    app.state.limiter, app.state.routes_dir = RateLimiter(LIMITS), routes_dir
    return app
