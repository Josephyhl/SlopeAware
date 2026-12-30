"""Phase 10C.6A: experimental label candidates leave the frozen label path untouched."""

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from slopeaware.experimental.label_candidates import (
    FROZEN_CANDIDATES,
    Candidate,
    applied,
    candidate_contacts,
    extend,
)
from slopeaware.friction import mixed_surface
from slopeaware.friction.evidence import registry
from slopeaware.friction.model import friction_profile
from slopeaware.friction.tires import TireConfiguration
from slopeaware.risk.monte_carlo import Physics, Settings, current, simulate
from slopeaware.roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile
from slopeaware.roads.maintenance import MaintenanceObservation, MaintenancePolicy
from slopeaware.simulation.geometry import generate_geometry
from slopeaware.simulation.roads import generate_road
from slopeaware.surface.state import SurfaceParameters, SurfaceState
from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration
from slopeaware.vehicle.snow_resistance import SnowModel

ROOT = Path(__file__).resolve().parents[1]
T0 = pd.Timestamp("2025-01-15", tz="UTC")
P = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
TABLE = registry("unpaved-v2-evidence")
STATES = {
    "wet_ice": dict(water=0.5, ice=1.0, temp=0),
    "slush": dict(fresh=2.0, water=1.0, temp=0),
    "snow_over_packed": dict(fresh=1.0, packed=3.0),
    "ice_under_snow": dict(fresh=1.0, ice=1.0),
    "dry": dict(),
    "ice": dict(ice=1.0),
}


def state(fresh=0.0, packed=0.0, water=0.0, ice=0.0, temp=-5.0):
    return SurfaceState(T0, temp, fresh, packed, water, ice, parameters=P)


def surface(material="asphalt"):
    obs = MaintenanceObservation(False, False, False, None, None, None, T0, "synthetic")
    section = RoadInterval(
        0,
        300,
        material,
        RoadAttributes("residential", 6, 2),
        MaintenancePolicy(True, "municipal", "regular"),
        obs,
    )
    return SurfaceProfile(300, (section,), (150.0,))


def section(name, tire="all_season", material="asphalt"):
    s = state(**STATES[name])
    t = TireConfiguration(tire)
    return friction_profile(
        "r", surface(material), {0.0: s}, t, T0, mode="synthetic", registry=TABLE
    )[0]


def contacts(c, sec):
    return candidate_contacts(c, sec, 8.0, registry=TABLE)


def names(cs):
    return sorted(x.condition for x in cs)


@pytest.mark.parametrize("name", list(STATES))
@pytest.mark.parametrize("tire", ["summer", "all_season", "winter", "studded_winter"])
def test_default_candidate_is_frozen(name, tire):
    sec = section(name, tire)
    assert contacts(Candidate(), sec) == FROZEN_CANDIDATES(sec, 8.0, registry=TABLE)


def test_wet_ice_uses_scaled_ice_and_no_wet_contact():
    sec = section("wet_ice")
    assert names(contacts(Candidate(), sec)) == ["ice", "wet"]
    full = contacts(Candidate(wet_ice_factor=1.0), sec)
    half = contacts(Candidate(wet_ice_factor=0.5), sec)
    assert names(full) == names(half) == ["ice"]
    assert full[0].weight == 1.0
    assert half[0].estimate.traction.central == pytest.approx(
        0.5 * full[0].estimate.traction.central
    )
    assert half[0].estimate.braking.lower_bound == pytest.approx(
        0.5 * full[0].estimate.braking.lower_bound
    )


def test_slush_row_replaces_the_mixture_only_where_a_row_exists():
    assert contacts(Candidate(slush_row=True), section("slush")) == ()
    gravel = section("slush", material="gravel")  # no gravel slush row
    assert contacts(Candidate(slush_row=True), gravel) == FROZEN_CANDIDATES(
        gravel, 8.0, registry=TABLE
    )


def test_snow_over_packed_single_contact():
    sec = section("snow_over_packed")
    assert names(contacts(Candidate(), sec)) == ["fresh_snow", "packed_snow"]
    one = contacts(Candidate(snow_over_packed="packed"), sec)
    assert names(one) == ["packed_snow"] and one[0].weight == 1.0


@pytest.mark.parametrize(
    "c, untouched",
    [
        (Candidate(wet_ice_factor=1.0), ("slush", "snow_over_packed", "ice_under_snow")),
        (Candidate(slush_row=True), ("wet_ice", "snow_over_packed", "ice_under_snow")),
        (Candidate(snow_over_packed="packed"), ("wet_ice", "slush", "ice_under_snow")),
    ],
)
def test_each_candidate_changes_only_its_sections(c, untouched):
    for name in untouched:
        sec = section(name)
        assert contacts(c, sec) == FROZEN_CANDIDATES(sec, 8.0, registry=TABLE), name


def test_applied_restores_the_frozen_functions():
    before = current()
    assert before.contacts is mixed_surface.candidates and before.compaction == 0
    with applied(Candidate(wet_ice_factor=1.0, compaction=0.02)):
        assert current().contacts is not before.contacts
        assert current().compaction == 0.02
    assert current() is before
    with pytest.raises(RuntimeError), applied(Candidate(slush_row=True)):
        raise RuntimeError
    assert current() is before
    assert mixed_surface.candidates is FROZEN_CANDIDATES
    assert extend(Physics(), Candidate()) == Physics()  # the frozen logic changes nothing


@pytest.mark.parametrize(
    "kw",
    [
        dict(wet_ice_factor=0),
        dict(wet_ice_factor=1.5),
        dict(snow_over_packed="ice"),
        dict(compaction=-0.1),
        dict(compaction=1.0),
    ],
)
def test_invalid_candidates(kw):
    with pytest.raises(ValueError):
        Candidate(**kw)


def route(name, tire="all_season"):
    v = VehicleConfiguration("sedan", "fwd", TireConfiguration(tire), "automatic", 1500, 140)
    profile = generate_road("custom", road_length_m=300, sampling_interval_m=5, segments=[(300, 8)])
    geometry = generate_geometry("straight", road_length_m=300, sampling_interval_m=5)
    sf = surface()
    secs = friction_profile(
        "r", sf, {0.0: state(**STATES[name])}, v.tire, T0, mode="synthetic", registry=TABLE
    )
    return simulate(
        v,
        secs,
        sf,
        profile,
        geometry,
        T0,
        8.0,
        parameters=Assumptions(0.6, 0.012, rolling_basis="background"),
        snow_model=SnowModel("synthetic_depth", k_underbody=0.1),
        mode="synthetic",
        registry=TABLE,
        mixed_surface_policy="synthetic_mixture",
        config=Settings(400, 7, 128, "combined"),
    ).route


def test_route_labels_frozen_under_default_and_shift_under_wet_ice():
    frozen = route("wet_ice")
    with applied(Candidate()):
        same = route("wet_ice")
    assert same["route_exceedance_rate"] == frozen["route_exceedance_rate"]
    assert same["expected_min_traction_margin"] == frozen["expected_min_traction_margin"]
    with applied(Candidate(wet_ice_factor=1.0)):
        ice = route("wet_ice")
    assert ice["expected_min_traction_margin"] < frozen["expected_min_traction_margin"] - 0.05
    assert np.isfinite(ice["route_exceedance_rate"])


def _imports(path, package):
    """Absolute names of the slopeaware modules and names a file imports, relative ones resolved."""
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            module = ".".join([*base, *([node.module] if node.module else [])])
            yield from (f"{module}.{a.name}" for a in node.names)


def test_only_the_opt_in_paths_import_experimental():
    """The optional physics mode, the integrated dataset and the research helpers; nothing else."""
    src = ROOT / "src"
    hits = set()
    for f in src.rglob("*.py"):
        parts = f.relative_to(src).parts
        if "experimental" not in parts and any(
            name.startswith("slopeaware.experimental") for name in _imports(f, parts[:-1])
        ):
            hits.add("/".join(parts[1:]))
    assert hits == {
        "api/simulation.py",
        "dataset/integrated_generation.py",
        "research/vehicle_scenarios.py",
        "research/window_trials.py",
    }


def script():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "ls10c6a", ROOT / "scripts/physics/label_sensitivity_10c6a.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_evidence_rows_map_to_registry_rows():
    from slopeaware.friction.parameters import REGISTRY

    keys = {(p.condition, p.tire_type, p.direction) for p in REGISTRY}
    for row in script().EVIDENCE:
        assert (row[1], row[2], row[4]) in keys, row
        assert 0 < row[5] <= row[6] < 1.5


def test_categories_and_weighted_summary():
    s = script()
    assert list(s.category(pd.Series([0.0, 0.249, 0.25, 0.449, 0.45, 1.0]))) == [
        "low",
        "low",
        "moderate",
        "moderate",
        "high",
        "high",
    ]
    p = pd.DataFrame(
        dict(
            variant=["v", "v"],
            both_eligible=[True, True],
            delta=[0.5, 0.0],
            weight=[3.0, 1.0],
            frozen_cat=s.category(pd.Series([0.2, 0.6])).to_numpy(),
            cand_cat=s.category(pd.Series([0.7, 0.6])).to_numpy(),
        )
    )
    r = s.summary(p).iloc[0]
    assert r.mean_signed_change == pytest.approx(0.375)
    assert r.high_risk_underestimated == pytest.approx(0.75)
    assert r.est_routes_into_high == pytest.approx(3.0)
