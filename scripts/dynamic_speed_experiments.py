"""Phase 10C.2.3 controlled experiments: constant against dynamic speed on the same roads.

Six synthetic roads and the two development routes (replayed offline from the cache) are run
under forced surface states, tires, cruising speeds and driver assumptions, with the
unpaved-v2-evidence registry and the dataset generator's simulator settings.

    python scripts/dynamic_speed_experiments.py
"""

import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.friction.evidence import registry
from slopeaware.friction.model import friction_profile
from slopeaware.friction.tires import TireConfiguration
from slopeaware.risk.constraints import PHYSICAL
from slopeaware.risk.monte_carlo import Settings, simulate
from slopeaware.roads.attributes import RoadInterval, SurfaceProfile
from slopeaware.simulation.geometry import generate_geometry
from slopeaware.simulation.roads import generate_road
from slopeaware.simulation.weather import START
from slopeaware.surface.state import SurfaceState
from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration
from slopeaware.vehicle.forces import G, kmh_to_mps
from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION
from slopeaware.vehicle.snow_resistance import SnowModel
from slopeaware.vehicle.speed_profile import DRIVERS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/experiments/dynamic_speed"
REGISTRY = "unpaved-v2-evidence"
SAMPLES = 2000
SPEEDS = (15, 30, 40)
TIRES = ("all_season", "winter", "studded_winter")
MODES = ("constant", "typical", "cautious", "assertive")
CONDITIONS = {
    "dry": lambda t: SurfaceState.dry(t, 2.0),
    "wet": lambda t: SurfaceState(t, 2.0, 0, 0, 0.5, 0),
    "packed_snow": lambda t: SurfaceState(t, -6.0, 0, 6.0, 0, 0),
    "ice": lambda t: SurfaceState(t, -3.0, 0, 0, 0, 1.0),
}


def road(geometry_type, segments, length, material="asphalt", stops=(), **geo):
    g = generate_geometry(geometry_type, road_length_m=length, sampling_interval_m=1, **geo)
    p = generate_road(
        "custom", road_length_m=length, sampling_interval_m=5, segments=segments,
        minimum_grade_pct=-30, maximum_grade_pct=30,
    )  # fmt: skip
    surface = SurfaceProfile(length, (RoadInterval(0, length, material),), stops)
    return g, p, surface


SYNTHETIC = {
    "flat_straight": lambda: road("straight", [(400, 0)], 400),
    "urban_junction": lambda: road(
        "sharp_curve", [(300, 0)], 300, stops=(140.0,), turn_radius_m=6.0, turn_angle_deg=90
    ),
    "steep_icy_climb": lambda: road("straight", [(50, 0), (300, 12), (50, 0)], 400),
    "downhill_curve": lambda: road(
        "sharp_curve", [(400, -10)], 400, turn_radius_m=25, turn_angle_deg=90
    ),
    "uphill_restart": lambda: road("straight", [(400, 10)], 400, stops=(200.0,)),
    "private_driveway": lambda: road(
        "sharp_curve",
        [(160, 0), (40, 10), (60, 25), (40, 15)],
        300,
        material="gravel",
        turn_radius_m=6.7,
        turn_angle_deg=110,
    ),
}


def run(task):
    name, (geometry, profile, surface), states, tire, speed_kmh, mode, *rest = task
    vehicle = VehicleConfiguration(
        "sedan", "fwd", TireConfiguration(tire, "none"), "automatic", 1500, 140
    )
    speed = kmh_to_mps(speed_kmh)
    table = registry(rest[0] if rest else REGISTRY)
    sections = friction_profile(
        name, surface, states, vehicle.tire, START, mode="synthetic", speed_mps=speed,
        registry=table,
    )  # fmt: skip
    r = simulate(
        vehicle,
        sections,
        surface,
        profile,
        geometry,
        START,
        speed,
        parameters=Assumptions(SYNTHETIC_UTILIZATION["fwd"], 0.012, rolling_basis="background"),
        snow_model=SnowModel("synthetic_depth", k_underbody=0.1),
        mode="synthetic",
        mixed_surface_policy="synthetic_mixture",
        registry=table,
        driver=None if mode == "constant" else DRIVERS[mode],
        config=Settings(SAMPLES, 7, 128, "combined"),
    )
    route, seg = r.route, r.segments
    v = seg.get("local_speed_mps", pd.Series(speed, index=seg.index))
    lateral = v**2 * seg.curvature_per_m.abs() / G
    rate = route["route_exceedance_rate"]
    return dict(
        road=name,
        tire=tire,
        cruise_kmh=speed_kmh,
        mode=mode,
        rate=rate,
        eligible=bool(
            np.isfinite(rate)
            and route["route_evaluable_sample_count"] >= 0.9 * SAMPLES
            and route["route_coverage_ratio"] >= 0.9
        ),
        min_speed_kmh=float(v.min() * 3.6),
        max_lateral_g=float(lateral.max()),
        max_decel_g=float(max(-seg.get("acceleration_mps2", pd.Series([0.0])).min(), 0) / G),
        p95_combined=route.get("p95_max_combined_utilization", np.nan),
    ) | {k: route[f"{k}_exceedance_rate"] for k in PHYSICAL}


def real_windows():
    """The flagged windows of the two development routes, as the live pipeline builds them."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "investigation", ROOT / "scripts/route_domain_investigation.py"
    )
    inv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inv)
    from slopeaware.pipeline import model as mi

    out = {}
    for name, route_id, picks in (
        ("stowe_driveway", "b959b088eb130691", (7, 8, 9)),
        ("boston_urban", "2dd129cbd549b372", (0, 1)),
    ):
        _, res = inv.replay(route_id)
        src = res["model_inputs"]["source"]
        items = mi.physical(
            src["points"], src["frame"], src["z"], res["model_inputs"]["windows"], src["units"],
            res["model_inputs"]["departure"], src["events"],
        )  # fmt: skip
        for k, ph in items:
            if k[0] == "open_meteo" and k[1] == "none" and k[2] == 10.0 and k[3] in picks:
                out[f"{name}_w{k[3]}"] = (ph.geometry, ph.profile, ph.surface)
    return out


def stowe_sensitivity():
    """Stowe windows 8-9 under the extrapolated registry, unknown material taken as gravel.

    Both are assumptions (docs/unpaved_friction_10c22.md): the result is a sensitivity, not an
    evidence-based label.
    """
    roads = {k: v for k, v in real_windows().items() if k.startswith("stowe")}
    tasks = []
    for name, (g, p, surface) in roads.items():
        gravel = tuple(
            replace(i, surface_material="gravel") if i.surface_material == "unknown" else i
            for i in surface.intervals
        )
        r = (g, p, replace(surface, intervals=gravel))
        for cond, make in CONDITIONS.items():
            states = {i.start_distance_m: make(START) for i in gravel}
            for tire, speed, mode in product(("all_season", "winter"), (15, 30), MODES):
                tasks.append(((name, cond), (name, r, states, tire, speed, mode, "unpaved-v2")))
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(run, [t for _, t in tasks], chunksize=4))
    frame = pd.DataFrame(rows)
    frame.insert(1, "condition", [n[1] for n, _ in tasks])
    frame.to_csv(OUT / "stowe_sensitivity.csv", index=False)
    print(frame.groupby(["road", "condition", "mode"])[["rate", "cornering", "traction"]].mean())


def main():
    if "--stowe" in __import__("sys").argv:
        return stowe_sensitivity()
    if "--summary" in __import__("sys").argv:
        frame = pd.read_csv(OUT / "runs.csv")
        (OUT / "summary.json").write_text(json.dumps(summarize(frame), indent=1, default=float))
        return
    roads = {k: f() for k, f in SYNTHETIC.items()} | real_windows()
    tasks = []
    for name, r in roads.items():
        starts = [s.start_distance_m for s in r[2].intervals]
        for cond, make in CONDITIONS.items():
            states = {a: make(START) for a in starts}
            for tire, speed, mode in product(TIRES, SPEEDS, MODES):
                tasks.append(((name, cond), r, states, tire, speed, mode))
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(run, [(n[0], *t) for n, *t in tasks], chunksize=8))
    frame = pd.DataFrame(rows)
    frame.insert(1, "condition", [n[1] for n, *_ in tasks])
    OUT.mkdir(parents=True, exist_ok=True)
    frame.to_csv(OUT / "runs.csv", index=False)
    summary = summarize(frame)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=float))
    print(json.dumps(summary["by_road"], indent=1, default=float))


def summarize(frame):
    key = ["road", "condition", "tire", "cruise_kmh"]
    wide = frame.pivot_table(index=key, columns="mode", values="rate")
    base = frame[frame["mode"] == "constant"].set_index(key)
    typ = frame[frame["mode"] == "typical"].set_index(key)
    by_road = (
        frame.groupby(["road", "mode"])
        .agg(
            rate=("rate", "mean"),
            cornering=("cornering", "mean"),
            braking=("braking", "mean"),
            traction=("traction", "mean"),
            hill_start=("hill_start", "mean"),
            max_lateral_g=("max_lateral_g", "max"),
            min_speed_kmh=("min_speed_kmh", "min"),
            eligible=("eligible", "mean"),
        )
        .round(4)
        .reset_index()
        .to_dict("records")
    )
    return dict(
        runs=len(frame),
        by_road=by_road,
        rate_change_typical=dict(
            mean=float((wide.typical - wide.constant).mean()),
            lower=int((wide.typical < wide.constant - 0.01).sum()),
            higher=int((wide.typical > wide.constant + 0.01).sum()),
            pairs=int(wide.typical.notna().sum()),
        ),
        rate_bins={
            m: pd.cut(frame[frame["mode"] == m].rate, [-0.01, 0, 0.05, 0.25, 0.75, 1])
            .value_counts(sort=False)
            .rename(str)
            .astype(int)
            .to_dict()
            for m in MODES
        },
        eligibility=frame.groupby("mode").eligible.mean().to_dict(),
        constant_infeasible_lateral=int((base.max_lateral_g > 0.5).sum()),
        typical_max_lateral_g=float(typ.max_lateral_g.max()),
    )


if __name__ == "__main__":
    main()
