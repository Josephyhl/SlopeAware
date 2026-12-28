"""Phase 10C.6B: the label physics as validated, including its documented limitations.

Tests marked "limitation" pin current behaviour that the report recommends changing. They are
meant to fail when a correction lands, so the change is made on purpose with a new version.
"""

from math import atan, cos, sin, sqrt
from pathlib import Path
from runpy import run_path

import numpy as np
import pytest

from slopeaware.friction.model import FrictionEstimate
from slopeaware.friction.parameters import Band
from slopeaware.research import vehicle_scenarios as vs
from slopeaware.vehicle.configuration import Assumptions
from slopeaware.vehicle.dynamics import dynamics
from slopeaware.vehicle.forces import G

SCRIPT = run_path(str(Path(__file__).parents[1] / "scripts/physics/vehicle_validation_10c6b.py"))
DRIVETRAINS, reference_grade = SCRIPT["DRIVETRAINS"], SCRIPT["reference_grade"]


def flat(mu_x, mu_y=None):
    mu_y = mu_x if mu_y is None else mu_y
    return FrictionEstimate(Band(mu_x, mu_x, mu_x), Band(mu_x, mu_x, mu_x), Band(mu_y, mu_y, mu_y))


@pytest.mark.parametrize("mu", [0.08, 0.24, 0.6])
@pytest.mark.parametrize("eta", [0.6, 0.8])
def test_maximum_grade_is_mu_eta_minus_crr(mu, eta):
    d = dynamics(vs.vehicle(), flat(mu), Assumptions(eta, 0.012), 0.0, 0.0, 8.0)
    assert d["theoretical_grade_pct"] == pytest.approx(100 * (mu * eta - 0.012))


@pytest.mark.parametrize("grade", [0, 10, 25])
def test_downhill_braking_and_cornering_closed_forms(grade):
    v = vs.vehicle()
    th = atan(grade / 100)
    d = dynamics(v, flat(0.5), Assumptions(0.6, 0.012), -grade, 0.0, 50 / 3.6)
    a = G * (0.5 * cos(th) - sin(th) + 0.012 * cos(th))
    assert d["braking_deceleration_mps2"] == pytest.approx(a)
    assert d["braking_distance_m"] == pytest.approx((50 / 3.6) ** 2 / (2 * a))
    d = dynamics(v, flat(0.3), Assumptions(0.6, 0.012), grade, 1 / 25, 5.0)
    assert d["theoretical_lateral_speed_mps"] == pytest.approx(sqrt(0.3 * G * cos(th) * 25))


def test_label_threshold_matches_closed_form_on_ice():
    v = vs.vehicle("sedan", "fwd", "all_season")
    below = vs.label(v, vs.state("ice"), 5.5, uncertainty="none", samples=20)
    above = vs.label(v, vs.state("ice"), 6.5, uncertainty="none", samples=20)
    # 0.12 * 0.6 - 0.012 = 6 %
    assert below["traction_exceedance_rate"] == 0 and above["traction_exceedance_rate"] == 1


def test_limitation_hill_start_equals_steady_climb():
    v = vs.vehicle("sedan", "fwd", "winter")
    for grade in (8.0, 10.0, 12.0):
        start = vs.label(v, vs.state("ice"), grade, 3.0, stops=(150.0,), samples=200)
        climb = vs.label(v, vs.state("ice"), grade, samples=200)
        assert start["hill_start_exceedance_rate"] == climb["traction_exceedance_rate"]


def test_limitation_rwd_equals_fwd_and_4wd_equals_awd():
    s = vs.state("packed_snow")
    rates = {
        dt: vs.label(vs.vehicle("sedan", dt, "all_season"), s, 14.0, samples=200)[
            "traction_exceedance_rate"
        ]
        for dt in DRIVETRAINS
    }
    assert rates["fwd"] == rates["rwd"] and rates["awd"] == rates["four_wd"]
    assert rates["awd"] < rates["fwd"]


def test_reference_model_weight_transfer():
    # Without CG height it reduces to the static axle share.
    assert reference_grade("fwd", 0.6, 0.0, 0.3) == pytest.approx(100 * (0.18 - 0.012))
    assert reference_grade("awd", 0.6, 0.2, 0.3) == pytest.approx(100 * (0.3 - 0.012))
    # Climbing moves load to the rear axle: FWD loses, RWD gains against the static share.
    fwd, rwd = (
        reference_grade("fwd", 0.5, 0.2, 0.3),
        reference_grade("rwd", 0.5, 0.2, 0.3),
    )
    assert fwd < 100 * (0.15 - 0.012) < rwd
    # A start acceleration lowers the reachable grade.
    assert reference_grade("fwd", 0.6, 0.2, 0.3, accel_g=0.05) < reference_grade(
        "fwd", 0.6, 0.2, 0.3
    )


def test_limitation_deep_snow_and_bare_road_devices_are_unresolved():
    deep = vs.label(vs.vehicle("suv", "four_wd", "winter"), vs.state("fresh_snow", 50), 0.0)
    assert np.isnan(deep["route_exceedance_rate"])
    chains = vs.label(vs.vehicle("sedan", "fwd", "all_season+chains"), vs.state("dry"), 5.0)
    assert np.isnan(chains["route_exceedance_rate"])


def test_v3_rules_make_wet_ice_no_easier_than_ice():
    v = vs.vehicle("sedan", "fwd", "winter")
    wet_v2 = vs.label(v, vs.state("wet_ice"), 12.0, samples=200)["traction_exceedance_rate"]
    wet_v3 = vs.label(v, vs.state("wet_ice"), 12.0, samples=200, rules="v3-exp1")[
        "traction_exceedance_rate"
    ]
    ice = vs.label(v, vs.state("ice"), 12.0, samples=200)["traction_exceedance_rate"]
    assert wet_v2 < ice <= wet_v3
