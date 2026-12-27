"""Phase 10C.5D: surface states and their connection to the label physics."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from slopeaware.dataset.generation import unsupported_reasons
from slopeaware.friction.evidence import registry
from slopeaware.friction.model import friction_profile
from slopeaware.friction.tires import TireConfiguration
from slopeaware.risk.monte_carlo import Settings, simulate
from slopeaware.roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile
from slopeaware.roads.maintenance import MaintenanceObservation, MaintenancePolicy
from slopeaware.simulation.geometry import generate_geometry
from slopeaware.simulation.roads import generate_road
from slopeaware.surface.classification import classify
from slopeaware.surface.state import SurfaceParameters, SurfaceState
from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration
from slopeaware.vehicle.snow_resistance import SnowModel

T0 = pd.Timestamp("2025-01-15", tz="UTC")
P = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
TABLE = registry("unpaved-v2-evidence")


def state(fresh=0.0, packed=0.0, water=0.0, ice=0.0, temp=-5.0):
    return SurfaceState(T0, temp, fresh, packed, water, ice, parameters=P)


def road(material="asphalt", length=300.0, stops=()):
    obs = MaintenanceObservation(False, False, False, None, None, None, T0, "synthetic")
    section = RoadInterval(
        0,
        length,
        material,
        RoadAttributes("residential", 6, 2),
        MaintenancePolicy(True, "municipal", "regular"),
        obs,
    )
    return SurfaceProfile(length, (section,), stops)


@pytest.mark.parametrize(
    "stores, condition",
    [
        ((0, 0, 0, 0), "dry"),
        ((0, 0, 1, 0), "wet"),
        ((1, 0, 0, 0), "fresh_snow"),
        ((0, 1, 0, 0), "packed_snow"),
        ((0, 0, 0, 1), "ice"),
        ((1, 0, 1, 0), "slush"),
        ((0, 1, 1, 0), "slush"),
        # Current label definitions: fresh over packed, and water on ice, are "mixed".
        ((1, 1, 0, 0), "mixed"),
        ((0, 0, 1, 1), "mixed"),
        ((1, 0, 0, 1), "mixed"),
    ],
)
def test_condition_table(stores, condition):
    assert classify(state(*stores))["condition"] == condition


def test_condition_threshold_is_presence_only():
    assert classify(state(ice=0.0099))["condition"] == "dry"
    assert classify(state(ice=0.01))["condition"] == "ice"


def test_slush_under_mixture_is_not_reported_unsupported():
    tire = TireConfiguration("all_season")
    sections = friction_profile(
        "r", road("gravel"), {0.0: state(fresh=1, water=1, temp=0)}, tire, T0, mode="synthetic"
    )
    assert classify(sections[0].state)["condition"] == "slush"
    assert sections[0].estimate.mu_traction is None  # no strict gravel slush row
    mixture = dict(mixed_surface_policy="synthetic_mixture", unsupported_candidate_count=0)
    assert unsupported_reasons(sections, mixture) == []
    strict = dict(mixed_surface_policy="strict", unsupported_candidate_count=0)
    assert unsupported_reasons(sections, strict)
    missing = mixture | dict(unsupported_candidate_count=1)
    assert unsupported_reasons(sections, missing) == ["unsupported dominant contact"]


def run(s, tire="all_season", policy="synthetic_mixture", samples=400):
    v = VehicleConfiguration("sedan", "fwd", TireConfiguration(tire), "automatic", 1500, 140)
    profile = generate_road("custom", road_length_m=300, sampling_interval_m=5, segments=[(300, 8)])
    geometry = generate_geometry("straight", road_length_m=300, sampling_interval_m=5)
    surface = road(stops=(150.0,))
    secs = friction_profile("r", surface, {0.0: s}, v.tire, T0, mode="synthetic", registry=TABLE)
    return simulate(
        v,
        secs,
        surface,
        profile,
        geometry,
        T0,
        8.0,
        parameters=Assumptions(0.6, 0.012, rolling_basis="background"),
        snow_model=SnowModel("synthetic_depth", k_underbody=0.1),
        mode="synthetic",
        registry=TABLE,
        mixed_surface_policy=policy,
        config=Settings(samples, 7, 128, "combined"),
    ).route


def test_explicit_packed_snow_is_evaluable_without_compaction():
    packed = run(state(packed=6.0))
    fresh = run(state(fresh=2.0))
    assert np.isfinite(packed["route_exceedance_rate"])
    assert packed["route_evaluable_sample_count"] == 400
    # Lower packed-snow friction (0.24 vs 0.30) gives a higher exceedance rate.
    assert packed["expected_min_traction_margin"] < fresh["expected_min_traction_margin"]


def test_ice_thickness_does_not_change_labels():
    thin, thick = run(state(ice=0.02)), run(state(ice=3.0))
    assert thin["route_exceedance_rate"] == thick["route_exceedance_rate"]


def test_mixture_slush_uses_wet_and_snow_contacts_not_the_slush_row():
    s = state(fresh=2.0, water=1.0, temp=0)
    mixture, strict = run(s), run(s, policy="strict")
    # Half the trials see wet pavement (0.58) instead of the slush row (0.32): more margin.
    assert mixture["expected_min_traction_margin"] > strict["expected_min_traction_margin"] + 0.03


def test_plowing_residue_keeps_snow_friction():
    before = state(fresh=6.0)
    after = replace(before, fresh_snow_swe_mm=before.fresh_snow_swe_mm * 0.2)
    assert classify(after)["condition"] == "fresh_snow"
