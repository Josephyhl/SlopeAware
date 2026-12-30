"""Concurrent simulations under different physics do not interfere (Phase 11D)."""

import random
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from slopeaware.dataset import generation
from slopeaware.experimental import integrated as it
from slopeaware.experimental import route_simulation as rs
from slopeaware.experimental import vehicle_dynamics as vd
from slopeaware.research import vehicle_scenarios as vs
from slopeaware.research import window_trials
from slopeaware.risk import monte_carlo
from slopeaware.risk.monte_carlo import Physics, current
from tests import test_physics_regression_11d as reg
from tests.test_model_integration import VEHICLE, straight  # noqa: F401
from tests.test_physics_injection_11d import SEDAN
from tests.test_pipeline import dem  # noqa: F401

CASES = (
    "generation",
    "label_candidates/compaction",  # a legacy applied() block inside the worker thread
    "vehicle_dynamics/dyn-exp1",
    "snow_resistance/snow-exp1-unbounded",
    "snow_traction/trac-sens-high",
    "integrated/phys-exp1",
    "integrated/phys-exp2/7D",
)
ROWS = [reg.ROWS[i] for i in (1, 2, 4)]


def _label(case, row):
    fn, overrides = reg.CASES[case]
    return reg._digest(fn(reg.BASE | overrides, row, reg.ROADS[row["road_id"]]))


def _validation(physics):
    names = it.PHYSICS[physics]
    density = 150.0 if physics == "phys-exp2" else None
    with it.applied(names, SEDAN, density=density):
        route = vs.label(SEDAN, vs.state("packed_snow"), 12, stops=(150.0,), samples=120)
    return reg._digest(route)


def _parallel(tasks, workers=8):
    order = list(range(len(tasks))) * 2
    random.Random(11).shuffle(order)
    with ThreadPoolExecutor(workers) as pool:
        done = list(pool.map(lambda i: (i, tasks[i]()), order))
    return done


def _check(tasks):
    serial = [t() for t in tasks]
    saved = (current(), monte_carlo.operating_balance, monte_carlo.targets)
    for i, got in _parallel(tasks):
        assert got == serial[i], i
    assert (current(), monte_carlo.operating_balance, monte_carlo.targets) == saved
    assert current() == Physics()


def test_label_path_versions_in_parallel_threads_match_serial():
    tasks = [lambda c=c, r=r: _label(c, r) for c in CASES for r in ROWS]
    tasks += [lambda p=p: _validation(p) for p in ("v2", "phys-exp1", "phys-exp2")]
    _check(tasks)


def test_one_physics_object_shared_by_threads():
    row = reg.ROWS[1]  # deep snow: the snow-exp1 lower bound masks trials
    physics = it.extend(Physics(), it.PHYSICS["phys-exp1"], vd._Vehicle(row))
    cfg = reg.BASE

    def run():  # the trial table too, without spying on generation
        road = reg.ROADS[row["road_id"]]
        prepared = generation.prepare_features(cfg, row, road, physics)
        out, result = generation.label(cfg, row, road, prepared, physics)
        return reg._digest(out), reg._frame(result.trials)

    _check([run] * 6)


def test_live_windows_in_parallel_threads_match_serial(straight):  # noqa: F811
    total = float(straight["source"]["points"].distance_m[-1])
    parts = [dict(lo=0.0, k=1.0, core=(0.0, total), eta=pd.Timestamp("2026-12-26T12:00Z"),
                  inputs=straight)]  # fmt: skip
    suv = VEHICLE | dict(vehicle_type="suv", drivetrain="awd", tire_type="winter")
    payloads = []
    for surface in (
        {"mode": "manual", "condition": "ice"},
        {"mode": "manual", "condition": "fresh_snow", "depth_cm": 20, "density_kg_m3": 220},
    ):
        req = dict(vehicles=[VEHICLE, suv], surface=surface)
        payloads += [p for _, p in rs.tasks(parts, total, req) if p is not None]

    def window(p):
        out = window_trials.run(p, 61050, 500)
        out.pop("elapsed_s")
        return reg._digest(out | {"bits": {k: v.tobytes().hex() for k, v in out["bits"].items()}})

    tasks = [lambda p=p: window(p) for p in payloads]
    tasks += [lambda c=c: _label(c, ROWS[0]) for c in ("generation", "integrated/phys-exp1")]
    _check(tasks)
