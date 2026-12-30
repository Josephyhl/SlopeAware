"""Phase 13.5: the inputs and the training rows of the Model V2 candidate."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from slopeaware.dataset import integrated_generation as ig
from slopeaware.experimental import friction_need as fn
from slopeaware.experimental import integrated
from slopeaware.experimental import route_simulation as rs
from slopeaware.experimental.direct import config
from slopeaware.risk import monte_carlo
from slopeaware.vehicle.speed_profile import DRIVERS
from tests.test_model_integration import VEHICLE, straight  # noqa: F401
from tests.test_pipeline import dem  # noqa: F401
from tests.test_route_simulation_10c6e import part, request

ROOT = Path(__file__).resolve().parents[1]
FRICTION = 0.3
STOPS = (400.0, 900.0)


def window(inputs, surface, vehicle):
    """The first window of the test road, which is asphalt, with two stops in it."""
    (_, payload), *_ = rs.tasks(*part(inputs), request(surface, [vehicle]))
    row, geometry, profile, ground, states, end, density, *_ = payload
    return row, (geometry, profile, replace(ground, stop_locations_m=STOPS), states), end, density


def need(row, road, density):
    clearance_mm = config()["presets"][row["vehicle_type"]][1]
    return fn.friction_need(row, *road, DRIVERS["typical"], density, clearance_mm)


@pytest.mark.parametrize(
    "surface, kind",
    [
        ({"mode": "manual", "condition": "ice"}, "ice"),
        ({"mode": "manual", "condition": "wet_ice"}, "ice"),
        ({"mode": "manual", "condition": "slush"}, "slush"),
        ({"mode": "manual", "condition": "wet"}, "wet_paved"),
        (
            {"mode": "manual", "condition": "fresh_snow", "depth_cm": 20, "density_kg_m3": 125},
            "snow",
        ),
    ],
)
def test_the_need_is_the_simulators_own_utilization(straight, monkeypatch, surface, kind):  # noqa: F811
    """If every tire had the same friction, the largest need would be what the simulator reports."""

    def same(intervals, config, groups=None):
        yield np.full((config.n_samples, len(intervals), 3), FRICTION)

    monkeypatch.setattr(monte_carlo, "_tire_draws", same)
    for drivetrain in ("fwd", "rwd", "awd", "four_wd"):
        vehicle = VEHICLE | {"drivetrain": drivetrain, "tire_type": "all_season"}
        row, road, end, density = window(straight, surface, vehicle)
        once = config() | dict(samples=1, minimum_evaluable=1, uncertainty="none")
        prepared = ({}, end, *road[2:], "[]", "live")
        ids = dict.fromkeys(("road_id", "geometry_hash", "vehicle_id"), "x")
        row |= ids | {"simulation_seed": 0, "length_m": road[1].distance_m[-1]}
        _, result = integrated.label(once, row, (*road[:2], None), prepared, (None, density))
        found = need(row, road, density)
        [used] = result.trials.max_combined_utilization
        assert found[f"need_combined_on_{kind}"] == pytest.approx(used * FRICTION, abs=1e-5)
        start = found[f"need_start_on_{kind}"]
        assert start > 0 and (start > FRICTION) == result.trials.hill_start_exceeded.item()
        others = {k: v for k, v in found.items() if k.startswith("need") and kind not in k}
        assert set(others.values()) == {0.0}


def test_a_stretch_with_an_unknown_surface_has_no_need(straight):  # noqa: F811
    surface = {"mode": "manual", "condition": "ice"}
    row, road, _, density = window(straight, surface, VEHICLE)
    assert np.isnan([*need(row, (*road[:3], {}), density).values()]).all()


def test_paved_rows_in_icy_weather_are_repeated_with_chains_and_socks():
    row = dict(material="asphalt", weather_family="freezing_rain", traction_device="none",
               tire_type="winter", vehicle_type="suv", drivetrain="awd",
               transmission="automatic", split="train")  # fmt: skip
    plan = [
        row | {"scenario_id": "a"},
        row | {"scenario_id": "b"},
        row | {"scenario_id": "c", "material": "gravel"},
        row | {"scenario_id": "d", "weather_family": "clear_cold"},
        row | {"scenario_id": "e", "traction_device": "snow_socks"},
    ]
    chains, socks = ig.devices_on_ice(plan)
    assert chains["scenario_id"] == "a-snow_chains" and socks["scenario_id"] == "b-snow_socks"
    assert chains["tire_type"] == "all_season" and chains["traction_device"] == "snow_chains"
    assert chains["vehicle_id"] == "suv-awd-all_season-snow_chains-automatic"
    changed = {"scenario_id", "tire_type", "traction_device", "vehicle_id"}
    assert {k: v for k, v in socks.items() if k not in changed} == {
        k: v for k, v in row.items() if k not in changed
    }


def test_the_candidates_dataset_extends_the_50k_plan(tmp_path):
    spec = json.loads((ROOT / "configs/experimental/dataset_phys_exp2_v2.json").read_text())
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec | {"signal_positions": None}))  # that file is not in Git
    cfg = ig.load(path, ROOT)
    assert cfg["physics"] == "phys-exp2" and cfg["devices_on_ice"]
    [tier] = [t for t in cfg["tiers"] if t["name"] == "x1"]
    assert tier["train"] == {"synthetic_roads": 4000, "real_configurations": 24000}
