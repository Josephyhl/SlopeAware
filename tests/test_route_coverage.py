"""Every stretch of a route is judged by itself and accounted for, whatever fails next to it."""

import numpy as np
import pandas as pd
import pytest
import rasterio

from slopeaware.elevation.processing import ElevationGapError, process_known, process_profile
from slopeaware.ml import frozen
from slopeaware.pipeline import Context, model, section_estimates, sections
from slopeaware.pipeline import segmented as sg
from slopeaware.pipeline.wording import cause, summary
from tests.test_model_integration import STRAIGHT, VEHICLE, needs_release
from tests.test_pipeline import NOW, ROUTE_LAT, ROUTE_LON, FakeClient, dem  # noqa: F401

DEPARTURE = pd.Timestamp("2026-12-26T12:00Z")
D = np.arange(0.0, 1000.1, 5.0)


def route(dem, tmp_path, lat, lon, **k):  # noqa: F811
    ctx = Context(client=FakeClient(dem), dem_cache=tmp_path / "dem_cache", workers=2)
    return sg.analyze_route(ctx, lat, lon, DEPARTURE, 600.0, now=NOW, **k)


def scenario(out, vehicle=VEHICLE):
    total = out["sections"]["distance_m"]
    gaps = section_estimates.unassessed(out["sections"])
    est = section_estimates.estimate(out["model_inputs"], [vehicle], "open_meteo", total, gaps)
    return est["results"][0]["scenarios"][0]


def assert_accounts_for_all(coverage, total):
    """The sections follow one another without gap or overlap from the start to the end."""
    parts = coverage["sections"]
    assert parts[0]["start_m"] == 0 and parts[-1]["end_m"] == total
    assert all(a["end_m"] == b["start_m"] for a, b in zip(parts, parts[1:]))
    assert all(p["end_m"] > p["start_m"] for p in parts)
    assert sum(c["m"] for c in coverage["classes"].values()) == pytest.approx(total, abs=0.5)


def test_a_window_cut_to_less_than_a_metre_leaves_no_gap():
    def part(lo, core, edges):
        wins = [
            model.Window(n, a, b, [], [], [], (), {})
            for n, (a, b) in enumerate(zip(edges, edges[1:]))
        ]
        return {"lo": lo, "core": core, "inputs": {"windows": wins}}

    first = part(0.0, (0.0, 1000.6), (0.0, 1000.0, 2000.0))
    second = part(500.0, (1000.6, 3000.0), (0.0, 501.0, 2500.0))
    shown = [w for p in (first, second) for w in section_estimates.section_windows(p, 3000.0)]
    assert [(w.start_m, w.end_m) for w in shown] == [(0.0, 1000.6), (1000.6, 3000.0)]


def test_a_long_gap_costs_only_its_own_length():
    z = 100 + 0.05 * D
    whole = process_profile(D, z)
    z[(D > 400) & (D < 500)] = np.nan
    with pytest.raises(ElevationGapError):
        process_profile(D, z)
    p = process_known(D, z)
    gap = (D > 400) & (D < 500)
    assert np.isnan(p["elevation_m"][gap]).all() and np.isfinite(p["elevation_m"][~gap]).all()
    np.testing.assert_allclose(p["grade_pct"][~gap], whole["grade_pct"][~gap], atol=1e-9)
    with pytest.raises(ElevationGapError):
        process_known(D, np.full(len(D), np.nan))


def test_a_complete_profile_is_processed_as_before():
    z = 100 + 3 * np.sin(D / 90)
    span = {"start_m": 300.0, "end_m": 340.0, "kind": "bridge", "source": "osm"}
    a, b = process_known(D, z, [span]), process_profile(D, z, [span])
    np.testing.assert_array_equal(a["elevation_m"], b["elevation_m"])
    assert a["spans"] == b["spans"]


def test_window_edges_give_a_gap_a_window_of_its_own():
    d = np.arange(0.0, 6000.1, 5.0)
    np.testing.assert_array_equal(model.window_edges(d), model.window_edges(d, z=np.zeros(len(d))))
    z = np.where((d > 2500) & (d < 2700), np.nan, 1.0)
    edges = d[model.window_edges(d, z=z)]
    assert {2500.0, 2700.0} <= set(edges) and np.diff(edges).max() <= model.WINDOW_M


@needs_release
def test_missing_elevation_blocks_only_its_own_stretch(dem, tmp_path):  # noqa: F811
    with rasterio.open(dem, "r+") as f:
        z = f.read(1)
        z[440:455] = -9999  # about 170 m of a road that runs north
        f.write(z, 1)
    out = route(dem, tmp_path, STRAIGHT["lat"], STRAIGHT["lon"])
    assert not out["errors"] and None in out["terrain"]["elevationM"]
    s, total = scenario(out), out["sections"]["distance_m"]
    assert_accounts_for_all(s["coverage"], total)
    gap = [c for c in s["coverage"]["sections"] if section_estimates.NO_ELEVATION in c["reasons"]]
    assert len(gap) == 1 and 100 < gap[0]["end_m"] - gap[0]["start_m"] < 250
    assert s["partial"]["covered_m"] > 900 and s["lower"] is None  # the rest is ice near freezing
    json_speed = section_estimates.speed(out["model_inputs"], 30.0, driver(), total)
    assert np.isfinite(json_speed["local_kmh"]).all()


@needs_release
def test_a_sharp_turn_blocks_only_the_road_around_it(dem, tmp_path):  # noqa: F811
    out = route(dem, tmp_path, ROUTE_LAT, ROUTE_LON)
    s, total = scenario(out), out["sections"]["distance_m"]
    assert_accounts_for_all(s["coverage"], total)
    inputs = out["model_inputs"][0]["inputs"]
    blocked = [w for w in s["window_values"] if w["status"] == "outside"]
    turn = [w for w in blocked if any(s["reasons"][i]["cause"] == "Sharp bend"
                                      for i in w["reasons"])]  # fmt: skip
    assert len(turn) == 1 and turn[0]["end_m"] - turn[0]["start_m"] < 2 * model.CUT_M
    assert s["partial"]["covered_m"] > 2000
    lengths = [w["end_m"] - w["start_m"] for w in s["window_values"] if w["value"] is not None]
    assert min(lengths) >= frozen.road_limits()["length_m"]

    # A piece is described exactly like a window that was planned there from the start.
    src, wins = inputs["source"], inputs["windows"]
    keys = ("points", "frame", "z", "rows", "controls", "unit_at", "units")
    rows, whole = model.build(*(src[k] for k in keys), inputs["departure"], None)
    again = model.rebuilt({**inputs, "rows": rows.iloc[:0], "windows": []}, wins)["rows"]
    pd.testing.assert_frame_equal(again.sort_index(), inputs["rows"].sort_index())
    kept = {w.start_m: w for w in whole}
    for w in wins:
        old = kept.get(w.start_m)
        if old and old.end_m == w.end_m:
            a = rows.xs(old.index, level="window")
            pd.testing.assert_frame_equal(a, inputs["rows"].xs(w.index, level="window"))


@needs_release
def test_a_section_without_road_data_is_reported_not_dropped(dem, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sg, "SINGLE_M", 1000.0)
    monkeypatch.setattr(sections, "SECTION_M", 1600.0)
    monkeypatch.setattr(sg, "PAD_M", 200.0)
    real = sg.analyze

    def second_has_no_roads(ctx, lat, lon, *a, **k):
        res = real(ctx, lat, lon, *a, **k)
        if k["eta"] > DEPARTURE:
            res |= {"road": None, "model_inputs": None, "errors": {"roads": "HTTP 504"}}
        return res

    monkeypatch.setattr(sg, "analyze", second_has_no_roads)
    out = route(dem, tmp_path, STRAIGHT["lat"], STRAIGHT["lon"])
    total = out["sections"]["distance_m"]
    assert not out["sections"]["basic"] and len(out["sections"]["incomplete"]) == 1
    s = scenario(out)
    assert_accounts_for_all(s["coverage"], total)
    last = s["coverage"]["sections"][-1]
    assert last["class"] == "insufficient" and "road data" in last["reasons"][0]
    assert s["lower"] is None and s["partial"]


@needs_release
def test_every_window_names_its_own_reasons(dem, tmp_path):  # noqa: F811
    s = scenario(route(dem, tmp_path, ROUTE_LAT, ROUTE_LON))
    for w in s["window_values"]:
        own = [s["reasons"][i] for i in w["reasons"]]
        where = f"km {w['start_m'] / 1000:.1f}–{w['end_m'] / 1000:.1f}"
        assert all(where in r["where"] for r in own)
        blocking = [r for r in own if r["status"] in frozen.BLOCKING]
        assert bool(blocking) == (w["value"] is None)
    fast = scenario(route(dem, tmp_path, ROUTE_LAT, ROUTE_LON), VEHICLE | {"speed_kmh": 70.0})
    assert all(
        any(fast["reasons"][i]["feature"] == "speed_kmh" for i in w["reasons"])
        for w in fast["window_values"]
    )


def test_vehicles_are_compared_on_the_road_they_share():
    def result(*values):
        reasons = [{"status": "outside", "feature": "speed_kmh", "message": "Too fast"}]
        windows = [
            {"start_m": 1000.0 * n, "end_m": 1000.0 * (n + 1), "value": v,
             "status": "limited" if v is not None else "outside",
             "reasons": [] if v is not None else [0]}
            for n, v in enumerate(values)
        ]  # fmt: skip
        return {"scenarios": [{"scenario": "none", "window_values": windows, "reasons": reasons}]}

    gaps = [(3000.0, 4000.0, "basic", "Terrain only")]
    # the second vehicle has no value on the first kilometre, where the first one is worst
    [c] = section_estimates.comparison([result(0.9, 0.2, 0.1), result(None, 0.3, 0.1)], 4000, gaps)
    assert (c["compared_m"], c["compared_share"], c["windows"]) == (2000.0, 0.5, 2)
    assert [v["lower"] for v in c["values"]] == [0.2, 0.3]
    assert [v["upper"] for v in c["values"]] == pytest.approx([0.3, 0.4])
    assert [v["status"] for v in c["values"]] == ["limited", "limited"]
    assert c["excluded"] == [
        {"start_m": 0.0, "end_m": 1000.0, "reasons": ["Too fast."]},
        {"start_m": 3000.0, "end_m": 4000.0, "reasons": ["Terrain only"]},
    ]
    [c] = section_estimates.comparison([result(None, 0.2), result(0.1, None)], 2000)
    assert c["values"] == [] and c["compared_m"] == 0


def test_a_long_section_gives_one_sentence_per_cause():
    def reason(feature, message):
        return {"status": "outside", "feature": feature, "message": message}

    water = [reason("estimated_water_mm", f"estimated_water_mm = {v}, training range 0–9.369")
             for v in (9.9, 25.7, 13.4)]  # fmt: skip
    bend = reason("min_turn_radius_m",
                  "min_turn_radius_m = 7.5 at km 337.0, training range 15.06–495")  # fmt: skip
    straight = reason("min_turn_radius_m",
                      "min_turn_radius_m = 800 at km 9.0, training range 15.06–495")  # fmt: skip
    out = summary([*water, bend, straight, "Terrain only", "Terrain only"])
    assert len(out) == 4 and "25.7 mm" in out[0] and "3 windows" in out[0]
    assert "at km" not in " ".join(out) and out[-1] == "Terrain only"
    assert cause(bend) == "Sharp bend" and cause(straight).startswith("Straighter")


def driver():
    from slopeaware.vehicle.speed_profile import DRIVERS

    return DRIVERS["typical"]


def test_sections_cut_from_one_window_keep_their_own_reasons():
    def why(text):
        return {"status": "outside", "message": text, "feature": text, "where": ""}

    def window(a, b, i):
        return {"start_m": a, "end_m": b, "status": "outside", "value": None, "reasons": [i]}

    s = {"window_values": [window(0, 100, 0), window(100, 300, 1)],
         "reasons": [why("short"), why("steep")]}  # fmt: skip
    found = [(0, 50, "physics"), (50, 100, "conditional"), (100, 300, "conditional")]
    out = section_estimates.coverage(s, 300, found=found)["sections"]
    assert [x["class"] for x in out] == ["physics", "conditional"]
    assert out[0]["reasons"] == ["Short."] and out[1]["reasons"] == ["Short.", "Steep."]
