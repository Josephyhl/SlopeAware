"""Development regression cases from two live routes, stored as window inputs only."""

import json
from pathlib import Path

import pandas as pd
import pytest

from slopeaware.ml import frozen
from slopeaware.pipeline import model as mi
from slopeaware.roads.osm import attributes, width_basis
from slopeaware.roads.route_attributes import carriageway
from tests.test_model_integration import VEHICLE, needs_both

FIXTURES = Path(__file__).parent / "fixtures/route_domain"


def load(name):
    f = json.loads((FIXTURES / f"{name}.json").read_text())
    rows = pd.DataFrame(f["rows"]["data"], columns=f["rows"]["columns"])
    rows = rows.set_index(["provider", "scenario", "smoothing_m", "window"])
    wins = [
        mi.Window(w["index"], w["start_m"], w["end_m"], [], [], [], (), w["info"])
        for w in f["windows"]
    ]
    return rows, wins


def outside(scenario):
    return [(w["status"] == "outside") for w in scenario["window_values"]]


def test_width_basis_separates_massgis_right_of_way():
    massgis = {"width": "19.8", "source": "massgis_import_v0.1_20071008"}
    assert width_basis(massgis) == "right_of_way"
    assert width_basis({"width": "6", "massgis:way_id": "1"}) == "right_of_way"
    assert width_basis({"width": "6.5"}) == "carriageway"
    assert width_basis({"highway": "residential"}) is None
    row = attributes({"highway": "primary", **massgis})
    assert row["width_m"] == 19.8 and carriageway(row) is None
    assert carriageway({"width_m": 6.5, "width_basis": "carriageway"}) == 6.5


@needs_both
def test_boston_urban_width_does_not_reject_the_route():
    rows, wins = load("boston_urban")
    assert all(w.info["right_of_way_width_share"] > 0.9 for w in wins)
    assert rows["avg_road_width_m"].isna().all()
    result = frozen.estimate(rows, wins, [VEHICLE])["results"][0]
    for s in result["scenarios"]:
        assert outside(s) == [False, True, False]
        assert s["lower"] is None
        part = s["partial"]
        assert part["covered_share"] == pytest.approx(2 / 3, abs=0.01)
        [gap] = part["excluded"]
        assert all("turn_radius" in r or "curvature" in r for r in gap["reasons"])
        assert "at km 3.7" in gap["reasons"][0]
        assert not any("width" in r["message"] for r in s["reasons"] if r["status"] == "outside")


@needs_both
def test_out_of_range_width_is_a_warning():
    rows, wins = load("boston_urban")
    row = rows.xs(("open_meteo", "none", 10.0, 0)).copy()
    row["avg_road_width_m"] = 20.2
    status, reasons = frozen.check(row, wins[0].info, frozen.domain())
    width = [r for r in reasons if r["feature"] == "avg_road_width_m"]
    assert status == "limited" and width[0]["status"] == "limited"
    assert "no simulator limit uses road width" in width[0]["message"]
    row["min_turn_radius_m"] = 5.0
    assert frozen.check(row, wins[0].info, frozen.domain())[0] == "outside"


@needs_both
def test_stowe_driveway_keeps_grade_and_junction_windows_outside():
    rows, wins = load("stowe_driveway")
    result = frozen.estimate(rows, wins, [VEHICLE])["results"][0]
    for s in result["scenarios"]:
        assert outside(s) == [False] * 8 + [True, True]
        part = s["partial"]
        assert part["covered_share"] == pytest.approx(0.8, abs=0.01)
        assert 0 <= part["lower"] <= part["upper"] <= 1
        values = [w["value"] for w in s["window_values"]]
        assert values[-2:] == [None, None] and part["lower"] == max(values[:8])
        last = " ".join(part["excluded"][-1]["reasons"])
        assert "max_uphill_grade_pct = 24.81 at km 19.1" in last
        assert "min_turn_radius_m = 6.733 at km 19.0" in last
