"""Long routes in sections: planning, merged fixtures, estimates and coverage."""

import numpy as np
import pandas as pd
import pytest

from slopeaware.ml import frozen
from slopeaware.pipeline import Context, merging, section_estimates, sections
from slopeaware.pipeline import segmented as sg
from slopeaware.pipeline.wording import describe
from tests.test_model_integration import STRAIGHT, VEHICLE, needs_release
from tests.test_pipeline import NOW, FakeClient, dem  # noqa: F401

DEPARTURE = pd.Timestamp("2026-12-26T12:00Z")


@pytest.mark.parametrize("length_m, n", [(330_000.0, 9), (500_000.0, 13)])
def test_full_mode_splits_into_equal_sections_of_at_most_40_km(length_m, n):
    cores = sections.plan(length_m, "full")
    assert len(cores) == n and cores[0][0] == 0 and cores[-1][1] == length_m
    assert max(b - a for a, b in cores) <= sections.SECTION_M
    assert all(b == c for (_, b), (c, _) in zip(cores, cores[1:]))


def test_last_mile_takes_the_end_of_the_route():
    assert sections.plan(80_000.0, "last_mile", 3) == [(77_000.0, 80_000.0)]
    assert sections.plan(800.0, "last_mile", 10) == [(0.0, 800.0)]


def test_mountain_mode_keeps_steep_stretches_and_the_approach():
    d = np.arange(0, 100_001, 50.0)
    grade = np.where((d > 30_000) & (d < 33_000), 12.0, 1.0)
    s = dict(d=d, z=np.cumsum(grade) * 0.5, grade=grade, radius=np.full(len(d), np.inf))
    cores = sections.mountain_cores(s, 100_000.0)
    assert any(a <= 30_000 and b >= 33_000 for a, b in cores)
    assert cores[-1][1] == 100_000.0 and cores[-1][0] <= 100_000.0 - sections.APPROACH_M
    assert sum(b - a for a, b in cores) < 20_000
    # Stretches the screen could not sample get the full analysis rather than none.
    cores = sections.mountain_cores(s | {"unknown": (d > 60_000) & (d < 61_000)}, 100_000.0)
    assert any(a <= 60_000 and b >= 61_000 for a, b in cores)


def test_plain_wording_names_features_and_does_not_call_straight_roads_dangerous():
    text = describe({"message": "min_turn_radius_m = 594.5 at km 8.3, training range 15.06–495"})
    assert "min_turn_radius_m" not in text and "Straighter" in text and "km 8.3" in text
    text = describe(
        {"message": "estimated_surface_temperature_c = 10.8, training range -10.93–10.38"}
    )
    assert text.startswith("Estimated road surface temperature 10.8 °C is above")
    assert describe({"message": "Surface material unknown on 40%"}).startswith("Surface material")


@pytest.fixture
def small(monkeypatch):
    """Section sizes scaled down so the 3 km test route needs two sections."""
    monkeypatch.setattr(sg, "SINGLE_M", 1000.0)
    monkeypatch.setattr(sections, "SECTION_M", 1600.0)
    monkeypatch.setattr(sg, "PAD_M", 200.0)


def _run(dem, tmp_path, **k):  # noqa: F811
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "dem_cache", workers=2)
    return sg.analyze_route(ctx, STRAIGHT["lat"], STRAIGHT["lon"], DEPARTURE, 600.0, now=NOW, **k)


def _second_section_fails(dem, tmp_path, monkeypatch):  # noqa: F811
    calls = []
    real = sg.analyze

    def flaky(ctx, lat, lon, *a, **k):
        calls.append(k["eta"])
        res = real(ctx, lat, lon, *a, **k)
        second = k["eta"] > pd.Timestamp(DEPARTURE)  # sections overlap, so not by call order
        return res | {"terrain": None, "model_inputs": None} if second else res

    monkeypatch.setattr(sg, "analyze", flaky)
    monkeypatch.setattr(sections, "RETRY_S", 0.0)
    return calls, _run(dem, tmp_path)


def test_a_section_that_fails_twice_is_reported_as_failed(dem, tmp_path, small, monkeypatch):  # noqa: F811
    calls, out = _second_section_fails(dem, tmp_path, monkeypatch)
    assert len(calls) == 3  # the second section is tried twice
    gap = out["sections"]["basic"]
    assert len(gap) == 1 and gap[0]["failed"] and not out["sections"]["analysed"][1]["ok"]


@needs_release
def test_a_failed_section_is_named_in_the_estimate_coverage(dem, tmp_path, small, monkeypatch):  # noqa: F811
    _, out = _second_section_fails(dem, tmp_path, monkeypatch)
    gap, total = section_estimates.unassessed(out["sections"]), out["sections"]["distance_m"]
    est = section_estimates.estimate(out["model_inputs"], [VEHICLE], "open_meteo", total, gap)
    cov = est["results"][0]["scenarios"][0]["coverage"]
    assert cov["sections"][-1]["reasons"] == [section_estimates.FAILED_REASON]


@needs_release
def test_sections_merge_into_one_continuous_result(dem, tmp_path, small):  # noqa: F811
    out = _run(dem, tmp_path)
    total = out["sections"]["distance_m"]
    assert len(out["sections"]["analysed"]) == 2 and not out["sections"]["basic"]
    d = np.array(out["terrain"]["distanceM"])
    assert d[0] == 0 and d[-1] == pytest.approx(total, abs=1) and (np.diff(d) > 0).all()
    rows = out["road"]["intervals"]
    assert rows[0]["start_m"] == 0 and rows[-1]["end_m"] == total
    assert all(a["end_m"] == b["start_m"] for a, b in zip(rows, rows[1:]))
    hours = {i["hour"] for i in out["surface"]["intervals"]}
    assert None not in hours and len(out["surface"]["units"]) >= 2

    est = section_estimates.estimate(out["model_inputs"], [VEHICLE], "open_meteo", total)
    ends = [(w["start_m"], w["end_m"]) for w in est["windows"]]
    assert all(b <= c + 1e-6 for (_, b), (c, _) in zip(ends, ends[1:]))
    s = est["results"][0]["scenarios"][0]
    cov = s["coverage"]
    assert sum(c["m"] for c in cov["classes"].values()) == pytest.approx(
        ends[-1][1] - ends[0][0], abs=1
    )
    assert cov["classes"]["basic"]["m"] == 0
    speed = section_estimates.speed(out["model_inputs"], 30.0, sg_driver(), total)
    assert (np.diff(speed["distance_m"]) > 0).all()


@needs_release
def test_last_mile_reports_the_rest_as_basic_and_gives_no_route_value(dem, tmp_path, small):  # noqa: F811
    out = _run(dem, tmp_path, mode="last_mile", last_km=1)
    total = out["sections"]["distance_m"]
    assert out["sections"]["basic"] == [{"start_m": 0.0, "end_m": total - 1000.0, "failed": False}]
    gaps = section_estimates.unassessed(out["sections"])
    est = section_estimates.estimate(out["model_inputs"], [VEHICLE], "open_meteo", total, gaps)
    for s in est["results"][0]["scenarios"]:
        assert s["lower"] is None and s["upper"] is None
        assert s["coverage"]["classes"]["basic"]["m"] == pytest.approx(total - 1000.0, abs=0.1)
        if s["partial"]:
            assert s["partial"]["covered_share"] <= 1000.0 / total + 0.01


@needs_release
def test_single_section_estimate_matches_the_frozen_release(dem, tmp_path):  # noqa: F811
    out = _run(dem, tmp_path)
    assert len(out["model_inputs"]) == 1
    m = out["model_inputs"][0]["inputs"]
    plain = frozen.estimate(m["rows"], m["windows"], [VEHICLE])["results"]
    total = out["sections"]["distance_m"]
    ours = section_estimates.estimate(out["model_inputs"], [VEHICLE], "open_meteo", total)[
        "results"
    ]
    for a, b in zip(plain[0]["scenarios"], ours[0]["scenarios"]):
        assert (a["lower"], a["upper"], a["status"]) == (b["lower"], b["upper"], b["status"])
        assert a["window_values"] == b["window_values"]


def sg_driver():
    from slopeaware.vehicle.speed_profile import DRIVERS

    return DRIVERS["typical"]


def test_long_profiles_keep_grade_peaks_and_sharp_curves():
    n = 1000
    t = {"distanceM": [5.0 * i for i in range(n)], "elevationM": [0.0] * n,
         "rawElevationM": [0.0] * n, "gradePct": [1.0] * n, "radiusM": [None] * n}  # fmt: skip
    t["gradePct"][501], t["radiusM"][503], t["radiusM"][705] = -12.0, -14.0, 300.0
    out = merging._decimate(t, limit=100)
    assert -12.0 in out["gradePct"] and -14.0 in out["radiusM"]
    assert 300.0 not in out["radiusM"] and len(out["distanceM"]) <= 102
