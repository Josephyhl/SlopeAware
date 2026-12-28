"""Explicit physics configuration of the label path (Phase 11D)."""

from dataclasses import replace
from pathlib import Path

import pandas as pd

from slopeaware.experimental import vehicle_dynamics as vd
from slopeaware.friction.model import friction_profile
from slopeaware.research import vehicle_scenarios as vs
from slopeaware.risk import monte_carlo
from slopeaware.risk.monte_carlo import Physics, Settings, simulate
from slopeaware.simulation.geometry import generate_geometry
from slopeaware.simulation.roads import generate_road
from slopeaware.vehicle.configuration import Assumptions
from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION

ROOT = Path(__file__).resolve().parents[1]


SEDAN = vs.vehicle("sedan", "fwd", "all_season")


def _run(physics=None, cond="packed_snow", grade=12, stops=(150.0,)):
    profile = generate_road(
        "custom", road_length_m=vs.LENGTH, sampling_interval_m=5, segments=[(vs.LENGTH, grade)],
        minimum_grade_pct=-35, maximum_grade_pct=35,
    )  # fmt: skip
    geo = generate_geometry("straight", road_length_m=vs.LENGTH, sampling_interval_m=2)
    sf = vs.surface(stops)
    secs = friction_profile(
        "r", sf, {0.0: vs.state(cond)}, SEDAN.tire, vs.T0, mode="synthetic", registry=vs.TABLE,
        speed_mps=8.0,
    )  # fmt: skip
    kw = {} if physics is None else {"physics": physics}
    return simulate(
        SEDAN, secs, sf, profile, geo, vs.T0, 8.0,
        parameters=Assumptions(SYNTHETIC_UTILIZATION["fwd"], vs.CRR, rolling_basis="background"),
        snow_model=vs.SNOW, mode="synthetic", registry=vs.TABLE,
        mixed_surface_policy="synthetic_mixture", config=Settings(300, vs.SEED, 128, "combined"),
        **kw,
    )  # fmt: skip


def test_default_physics_is_v2():
    pd.testing.assert_frame_equal(_run().trials, _run(Physics()).trials)


def test_explicit_physics_matches_the_patched_path_and_patches_nothing():
    saved = monte_carlo.operating_balance
    explicit = replace(Physics(), balance=vd._balance(vd.model("dyn-exp1"), SEDAN, 0.6))
    got = _run(explicit)
    assert monte_carlo.operating_balance is saved
    with vd.applied("dyn-exp1", SEDAN):
        patched = _run()
    pd.testing.assert_frame_equal(got.trials, patched.trials)
    assert not got.trials.equals(_run().trials)
