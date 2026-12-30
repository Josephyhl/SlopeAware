"""Phase 13.6: the calculated phys-exp2 results against the random trials they replace."""

from dataclasses import replace

import numpy as np
import pytest

from slopeaware.experimental import direct
from slopeaware.experimental import route_simulation as rs
from slopeaware.research import window_trials
from tests.test_model_integration import VEHICLE, straight  # noqa: F401
from tests.test_pipeline import dem  # noqa: F401
from tests.test_route_simulation_10c6e import SUV, part, request

SNOW = {"mode": "manual", "condition": "fresh_snow", "depth_cm": 30, "density_kg_m3": 200}
SURFACES = [SNOW] + [{"mode": "manual", "condition": c} for c in ("ice", "wet_ice", "packed_snow")]


def payloads(inputs, surface, vehicles=(VEHICLE, SUV)):
    return [p for _, p in rs.tasks(*part(inputs), request(surface, vehicles))]


@pytest.mark.parametrize("surface", SURFACES, ids=lambda s: s["condition"])
def test_every_result_is_that_of_the_trials(straight, surface):  # noqa: F811
    for payload in payloads(straight, surface):
        mine, trials = direct.window(payload), window_trials.run(payload, 1)
        assert (mine["rates"]["route"] is None) == (trials["quality"] != "eligible")
        if mine["rates"]["route"] is None:
            assert mine["unsupported"] == trials["unsupported"] != ""
            continue
        for k, rate in trials["rates"].items():
            if rate is not None:  # five standard errors of the trials
                assert mine["rates"][k] == pytest.approx(rate, abs=0.056), k
        assert mine["exceeded_m"] == pytest.approx(trials["exceeded_m"], abs=0.056 * 1000)
        if mine["exceeded_m"] is not None:
            assert mine["certain_m"] <= mine["exceeded_m"] + 0.01
        assert np.shape(mine["segments"]) == np.shape(trials["segments"])
        a, b = (np.nan_to_num(x["segments"]) for x in (mine, trials))
        assert a == pytest.approx(b, abs=0.056)


def test_a_traffic_light_is_red_half_of_the_time(straight):  # noqa: F811
    *road, _, seed = payloads(straight, {"mode": "manual", "condition": "ice"})[0]
    lit = direct.window((*road, (400.0, 900.0), seed))
    combinations = []
    for red in ((), (400.0,), (900.0,), (400.0, 900.0)):
        ground = replace(road[3], stop_locations_m=red)
        combinations.append(direct.window((*road[:3], ground, *road[4:], (), seed)))
    for k in ("route", "braking"):
        assert lit["rates"][k] == pytest.approx(np.mean([c["rates"][k] for c in combinations]))
    always = combinations[-1]["stops"]
    assert lit["stops"] == [[x, pytest.approx(rate / 2, abs=1e-4)] for x, rate in always]


@pytest.mark.parametrize("n", [1, 4, 8])
def test_light_patterns_are_balanced(n):
    red = [[x in p for x in range(n)] for p in direct.red_lights(range(n), 3)]
    assert np.mean(red, axis=0) == pytest.approx([0.5] * n)
    assert len({tuple(p) for p in red}) == min(2**n, direct.LIGHTS)


def test_snow_beyond_the_measurements_has_no_result(straight):  # noqa: F811
    deep = SNOW | {"depth_cm": 40, "density_kg_m3": 60}
    out = direct.window(payloads(straight, deep)[0])
    assert out["rates"]["route"] is None and out["exceeded_m"] is None and not out["unsupported"]
    assert 0 <= out["certain_m"] < out["length_m"]
    assert rs.summarize(out) == "partial"
