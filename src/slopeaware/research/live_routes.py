"""The cached Phase 10A routes, replayed offline, and the simulator on their real windows."""

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..api.config import Settings as ApiSettings
from ..api.providers import make_client
from ..friction.model import friction_profile
from ..friction.tires import TireConfiguration
from ..maps.client import GeoClient
from ..pipeline import Context, analyze
from ..pipeline import model as mi
from ..risk.constraints import PHYSICAL
from ..risk.monte_carlo import Settings, simulate
from ..vehicle.configuration import Assumptions, VehicleConfiguration
from ..vehicle.forces import kmh_to_mps
from ..vehicle.parameters import SYNTHETIC_UTILIZATION
from ..vehicle.snow_resistance import SnowModel

ROOT = Path(__file__).resolve().parents[3]
ROUTE_INPUTS = ROOT / "data/processed/diagnostics/route_inputs.pkl"
WORK = ROOT / "data/raw/api_experiments"
DEPARTURE = pd.Timestamp("2026-12-25T22:00Z")  # the Phase 10A experiment departure
NOW = DEPARTURE - pd.Timedelta(hours=1)  # any time in the original run gives the same requests
ROUTES = {
    "stowe": "27da511132e16c63",
    "app_gap": "956354ca7f14f1d6",
    "boston": "a15d0e9bacb6e9e0",
    "kancamagus": "8388c8c4c586d9f6",
    "lincoln_gap": "fec2932620a203a8",
}
CONFIGS = [
    ("sedan", "fwd", "all_season", "none", "automatic", 30.0),
    ("sedan", "fwd", "all_season", "none", "automatic", 20.0),
    ("hatchback", "fwd", "summer", "none", "automatic", 30.0),
    ("suv", "awd", "winter", "none", "automatic", 30.0),
    ("crossover", "awd", "all_weather", "snow_chains", "automatic", 30.0),
    ("van", "rwd", "winter", "snow_socks", "automatic", 30.0),
    ("pickup", "four_wd", "studded_winter", "none", "manual", 30.0),
]
KEYS = ("vehicle_type", "drivetrain", "tire_type", "traction_device", "transmission", "speed_kmh")
PRESETS = json.loads((ROOT / "configs/dataset_large_v1.json").read_text())["presets"]
SAMPLES = 2000
NOISE = 0.05  # differences below this are treated as ties when comparing vehicles


class Replay(GeoClient):
    """Serves the cached responses whatever their age; never touches the network."""

    def _get_json(self, url, params, max_age_s=...):
        return super()._get_json(url, params, None)


def prepare(route_id, pool):
    s = ApiSettings(cache_dir=WORK / "http", dem_cache=WORK / "dem", offline=True)
    client = make_client(s)
    client.__class__ = Replay
    route = json.loads((WORK / f"api/routes/{route_id}.json").read_text())
    lat = [p[1] for p in route["coordinates"]]
    lon = [p[0] for p in route["coordinates"]]
    ctx = Context(client=client, dem_cache=s.dem_cache, workers=4, pool=pool)
    t = time.perf_counter()
    res = analyze(ctx, lat, lon, DEPARTURE, now=NOW)
    if res["errors"] or client.stats.get("requests"):
        raise RuntimeError(f"Replay incomplete: {res['errors']} {dict(client.stats)}")
    return res["model_inputs"], time.perf_counter() - t, route["distance_m"]


def physical(m, window_m=mi.WINDOW_M):
    """Open-Meteo, 10 m smoothing: the inputs behind every shown estimate."""
    src = m["source"]
    wins = mi.windows(
        src["points"].distance_m, src["rows"], src["controls"], src["unit_at"], window_m
    )
    items = mi.physical(
        src["points"], src["frame"], src["z"], wins, src["units"], m["departure"], src["events"]
    )
    return {
        (k[1], k[3]): ph for k, ph in items if k[0] == "open_meteo" and k[2] == mi.SMOOTHING_M[0]
    }


def simulate_rate(task):
    """dataset.generation.run_one's simulator call, unchanged, on one real window."""
    road_id, ph, config, seed, *rest = task
    samples = rest[0] if rest else SAMPLES
    v = dict(zip(KEYS, config))
    vehicle = VehicleConfiguration(
        v["vehicle_type"],
        v["drivetrain"],
        TireConfiguration(v["tire_type"], v["traction_device"]),
        v["transmission"],
        *PRESETS[v["vehicle_type"]],
    )
    speed = kmh_to_mps(v["speed_kmh"])
    start = time.perf_counter()
    sections = friction_profile(
        road_id, ph.surface, ph.states, vehicle.tire, ph.end, mode="synthetic", speed_mps=speed
    )
    result = simulate(
        vehicle,
        sections,
        ph.surface,
        ph.profile,
        ph.geometry,
        ph.end,
        speed,
        parameters=Assumptions(
            SYNTHETIC_UTILIZATION[vehicle.drivetrain], 0.012, rolling_basis="background"
        ),
        snow_model=SnowModel("synthetic_depth", k_underbody=0.1),
        mode="synthetic",
        mixed_surface_policy="synthetic_mixture",
        weighting="equal",
        config=Settings(samples, seed, 128, "combined"),
    )
    r = result.route
    rate = r["route_exceedance_rate"]
    eligible = (
        np.isfinite(rate)
        and r["route_evaluable_sample_count"] >= 0.9 * samples
        and r["route_coverage_ratio"] >= 0.9
    )
    return {
        "sim": float(rate),
        "sim_eligible": bool(eligible),
        "sim_s": time.perf_counter() - start,
    } | {k: float(r[f"{k}_exceedance_rate"]) for k in PHYSICAL}


LIVE = ("cdfd3ddcc7a41e58", pd.Timestamp("2026-12-26T00:00Z"))  # live App Gap route, Phase 10B


def routes(pool):
    path = ROUTE_INPUTS
    if path.exists():
        return pd.read_pickle(path)
    out = {name: prepare(rid, pool)[0] for name, rid in ROUTES.items()}
    s = ApiSettings(offline=True)
    client = make_client(s)
    client.__class__ = Replay
    route = json.loads((ROOT / f"data/api/routes/{LIVE[0]}.json").read_text())
    lat, lon = ([p[i] for p in route["coordinates"]] for i in (1, 0))
    ctx = Context(client=client, dem_cache=s.dem_cache, workers=4, pool=pool)
    out["app_gap_live"] = analyze(ctx, lat, lon, LIVE[1], now=LIVE[1] - pd.Timedelta("1h"))[
        "model_inputs"
    ]
    ROUTE_INPUTS.parent.mkdir(parents=True, exist_ok=True)
    pd.to_pickle(out, path)
    return out


def physicals(m, edges=None, smoothing=10.0):
    src = m["source"]
    wins = mi.windows(
        src["points"].distance_m, src["rows"], src["controls"], src["unit_at"], edges=edges
    )
    items = mi.physical(
        src["points"], src["frame"], src["z"], wins, src["units"], m["departure"], src["events"]
    )
    keep = {(k[1], k[3]): ph for k, ph in items if k[0] == "open_meteo" and k[2] == smoothing}
    return wins, keep


def replay_saved(route_id):
    """A saved live analysis (data/api), rerun from the HTTP cache: (route, result)."""
    route = json.loads((ROOT / f"data/api/routes/{route_id}.json").read_text())
    job = next(
        json.loads(p.read_text())
        for p in sorted((ROOT / "data/api/analyses").glob("*.json"))
        if json.loads(p.read_text())["request"]["route_id"] == route_id
    )
    s = ApiSettings(offline=True)
    client = make_client(s)
    client.__class__ = Replay
    lat = [c[1] for c in route["coordinates"]]
    lon = [c[0] for c in route["coordinates"]]
    ctx = Context(client=client, dem_cache=s.dem_cache, workers=4)
    res = analyze(ctx, lat, lon, job["request"]["departure_utc"], now=job["created_utc"])
    if res["errors"] or client.stats.get("requests"):
        raise RuntimeError(f"Replay incomplete: {res['errors']} {dict(client.stats)}")
    return route, res
