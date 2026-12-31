"""One route analysis: route geometry in, terrain, roads, weather and surface fixtures out."""

import time
import traceback
from collections.abc import Callable
from concurrent.futures import Executor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..maps.client import GeoClient, GeoServiceError
from ..maps.route import RoutePoints
from . import model
from .corridor import fetch_osm
from .overlap import Cancelled, Tasks
from .roads import fetch_trucks, fetch_vtrans, roads
from .surface import surface
from .terrain import elevation, terrain
from .weather import WeatherWindowError, clean, early_nws, weather, window

STAGES = ("road_network", "terrain", "roads", "weather", "surface", "model")
WEIGHTS = {
    "road_network": 0.1,
    "terrain": 0.35,
    "roads": 0.15,
    "weather": 0.2,
    "surface": 0.15,
    "model": 0.05,
}


@dataclass
class Context:
    client: GeoClient
    dem_cache: Path
    workers: int = 4
    weather_max_age_s: float = 3600.0
    pool: Executor | None = None
    on_progress: Callable[[str, float], None] = lambda stage, fraction: None
    cancelled: Callable[[], bool] = lambda: False
    timings: dict = field(default_factory=dict)
    fractions: dict = field(default_factory=dict)

    def check(self):
        if self.cancelled():
            raise Cancelled()

    def progress(self, stage, fraction):
        """Record a stage's share and report the first unfinished stage with the whole share done.

        Stages overlap, so the total adds up what each has done and never goes back.
        """
        self.fractions[stage] = max(fraction, self.fractions.get(stage, 0.0))
        done = {s: self.fractions.get(s, 0.0) for s in STAGES}
        current = next((s for s in STAGES if done[s] < 1.0), STAGES[-1])
        self.on_progress(current, min(1.0, sum(WEIGHTS[s] * f for s, f in done.items())))


def _stage(ctx, name, errors, fn, *args):
    """Run a stage; record a failure instead of raising, except for cancellation."""
    ctx.check()
    ctx.progress(name, 0.0)
    start = time.perf_counter()
    try:
        return fn(*args)
    except Cancelled:
        raise
    except (GeoServiceError, WeatherWindowError, ValueError, RuntimeError, KeyError) as error:
        errors[name] = str(error) or type(error).__name__
        traceback.print_exc()
        return None
    finally:
        ctx.timings[name] = round(time.perf_counter() - start, 2)
        ctx.progress(name, 1.0)


def _in_reach(departure, now):
    try:
        window(departure, now)
    except WeatherWindowError:
        return False
    return True


def _model_inputs(ctx, source, departure):
    """Model inputs per window, the windows cut where the road alone is beyond the frozen model,
    and enough to rebuild them for the simulator."""
    from ..ml import frozen

    keys = ("points", "frame", "z", "rows", "controls", "unit_at", "units")
    rows, wins = model.build(
        *(source[k] for k in keys), departure, source["events"], ctx.pool, ctx.workers
    )
    inputs = {"rows": rows, "windows": wins, "departure": departure, "source": source}
    return model.divide(inputs, frozen.road_limits())


def analyze(ctx: Context, lat, lon, departure, events=None, now=None, eta=None):
    """Fixtures for the route through (lat, lon), resampled every 5 m.

    Terrain is required; the other stages may fail and leave a partial result with errors.
    `eta`, for one section of a longer trip, is when surface states are read; the weather window
    still follows the trip's departure so that every section shares the same hours.
    """
    departure = pd.Timestamp(departure).tz_convert("UTC")
    eta = departure if eta is None else pd.Timestamp(eta).tz_convert("UTC")
    now = pd.Timestamp(now).tz_convert("UTC") if now is not None else pd.Timestamp.now(tz="UTC")
    points = RoutePoints.from_latlon(lat, lon).resample(5.0)
    frame = points.frame()
    errors, availability = {}, {}

    with Tasks(ctx) as tasks:
        # These need only the route, and mostly wait for different services.
        osm = tasks.start(fetch_osm, ctx.client, points)
        heights = tasks.start(elevation, ctx, points)
        vtrans = tasks.start(fetch_vtrans, ctx, points)
        trucks = tasks.start(fetch_trucks, ctx, points, eta, now)
        nws = tasks.start(early_nws, ctx, points) if _in_reach(departure, now) else None

        got = _stage(ctx, "road_network", errors, tasks.result, osm)
        osm_body, osm_time = got if got else ({"elements": []}, None)

        got = _stage(
            ctx,
            "terrain",
            errors,
            lambda: terrain(ctx, points, frame, osm_body, tasks.result(heights)),
        )
        if got is None:
            return {
                "errors": errors,
                "timings": ctx.timings,
                "terrain": None,
                "availability": {},
                "model_inputs": None,
            }
        arrays, terrain_fixture, availability["terrain"] = got

        got = _stage(
            ctx,
            "roads",
            errors,
            lambda: roads(
                ctx, points, osm_body, osm_time, tasks.result(vtrans), tasks.result(trucks), eta
            ),
        )
        rows, road_fixture, availability["roads"] = got if got else (None, None, None)
        road_rows = rows
        if rows is None:
            rows = [{"start_m": 0.0, "end_m": float(points.distance_m[-1]), "bridge": False}]

        d = points.distance_m
        focus = {
            "Start": 0.0,
            "Highest point": availability["terrain"]["highest_at_m"],
            "Steepest climb": availability["terrain"]["max_uphill_at_m"],
            "Steepest descent": availability["terrain"]["max_downhill_at_m"],
            "Destination": float(d[-1]),
        }
        got = _stage(
            ctx,
            "weather",
            errors,
            weather,
            ctx,
            points,
            arrays["z"],
            focus,
            departure,
            now,
            lambda: tasks.result(nws) if nws else (None, None),
        )
    frames, valid, weather_fixture, availability["weather"] = got if got else (None,) * 4

    surface_fixture = inputs = model_inputs = None
    if frames:
        got = _stage(
            ctx,
            "surface",
            errors,
            surface,
            ctx,
            frames,
            points,
            rows,
            valid,
            events,
            eta,
            ctx.pool,
        )
        if got:
            surface_fixture, availability["surface"], inputs = got
    if inputs is None or road_rows is None:
        errors["model"] = "Needs road attributes and surface states, which are unavailable"
    else:
        source = dict(
            points=points,
            frame=frame,
            z=arrays["z"],
            rows=road_rows,
            controls=road_fixture["controls"],
            unit_at=inputs["unit_at"],
            units=inputs["units"],
            events=events,
        )
        model_inputs = _stage(ctx, "model", errors, _model_inputs, ctx, source, inputs["departure"])
        if model_inputs:
            wins, rows = model_inputs["windows"], model_inputs["rows"]
            availability["model"] = {
                "windows": len(wins),
                "window_m": round(float(np.mean([w.end_m - w.start_m for w in wins])), 1),
                "scenarios": sorted(set(rows.index.get_level_values("scenario"))),
            }
    ctx.on_progress("done", 1.0)
    return clean(
        {
            "terrain": terrain_fixture,
            "road": road_fixture,
            "weather": weather_fixture,
            "surface": surface_fixture,
            "focus": {k: float(v) for k, v in focus.items() if np.isfinite(v)},
            "availability": availability,
            "errors": errors,
            "timings": ctx.timings,
            "points": len(points),
        }
    ) | {"model_inputs": model_inputs}
