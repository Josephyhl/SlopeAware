import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from slopeaware.elevation.dem import (
    DemSource,
    DemUnavailableError,
    bilinear,
    sample_corridor,
    usgs_3dep_sources,
)
from slopeaware.elevation.processing import (
    ElevationGapError,
    despike,
    detect_dips,
    fill_gaps,
    process_profile,
    smooth,
    window_grade,
)
from slopeaware.elevation.structures import merge_spans, structure_spans
from slopeaware.elevation.terrain import (
    chord_radius,
    combined_sections,
    compare_windows,
    curvature_statistics,
    grade_statistics,
    reliable_radius,
)

D = np.arange(0, 2000.01, 5.0)


def stats(d, z, **kw):
    p = process_profile(d, z, **kw)
    return p, grade_statistics(d, p["elevation_m"], p["grade_pct"])


# Raster sampling


def test_bilinear_is_exact_on_a_plane_and_rejects_nodata():
    transform = from_origin(1000, 2000, 1, 1)
    rows, cols = np.mgrid[0:20, 0:20]
    x, y = 1000 + cols + 0.5, 2000 - rows - 0.5
    plane = 100 + 0.05 * x - 0.02 * y
    px, py = np.array([1003.2, 1010.75]), np.array([1990.4, 1985.1])
    assert np.allclose(bilinear(plane, transform, px, py), 100 + 0.05 * px - 0.02 * py)
    plane[9, 3] = -999999.0
    out = bilinear(plane, transform, [1003.2, 1030.0], [1990.4, 1990.0], nodata=-999999.0)
    assert np.isnan(out).all()


@pytest.fixture
def dem_tile(tmp_path):
    """A 1 m UTM 18N tile near Stowe holding a known plane, with a nodata hole."""
    west, north = 690_000.0, 4_928_000.0
    rows, cols = np.mgrid[0:400, 0:400]
    z = (200 + 0.1 * cols - 0.05 * rows).astype("float32")
    z[300:310, 300:310] = -999999.0
    path = tmp_path / "tile.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=400,
        height=400,
        count=1,
        dtype="float32",
        crs="EPSG:26918",
        transform=from_origin(west, north, 1, 1),
        nodata=-999999.0,
    ) as dst:
        dst.write(z, 1)
    return path, west, north


def to_lonlat(x, y):
    from pyproj import Transformer

    return Transformer.from_crs("EPSG:26918", "EPSG:4326", always_xy=True).transform(x, y)


def test_corridor_sampling_caches_windows_and_runs_offline(dem_tile, tmp_path):
    path, west, north = dem_tile
    x = west + np.linspace(50, 250, 41)
    y = north - np.linspace(50, 150, 41)
    lon, lat = to_lonlat(x, y)
    source = DemSource("tile", "1m", str(path), vertical_datum="NAVD88")
    cache = tmp_path / "cache"
    online = sample_corridor(lon, lat, [source], cache, chunk_points=10)
    expected = 200 + 0.1 * (x - west - 0.5) - 0.05 * (north - y - 0.5)
    assert np.allclose(online.elevation_m, expected, atol=1e-3)
    assert online.metadata["missing_points"] == 0
    assert online.metadata["sources"][0]["crs"] == "EPSG:26918"
    assert len(list(cache.glob("*.tif"))) == 5

    path.unlink()
    offline = sample_corridor(lon, lat, [source], cache, chunk_points=10, offline=True)
    assert np.array_equal(offline.elevation_m, online.elevation_m)
    with pytest.raises(DemUnavailableError):
        sample_corridor(lon[:3], lat[:3], [source], cache, offline=True)


def test_missing_coverage_and_nodata_are_reported(dem_tile, tmp_path):
    path, west, north = dem_tile
    x = np.array([west + 100, west + 305, west + 2000])
    lon, lat = to_lonlat(x, np.full(3, north - 305))
    result = sample_corridor(lon, lat, [DemSource("tile", "1m", str(path))], tmp_path / "c")
    assert np.isfinite(result.elevation_m[0])
    assert np.isnan(result.elevation_m[1:]).all()
    assert result.metadata["missing_points"] == 2
    assert list(result.source_index) == [0, -1, -1]


class FakeClient:
    def __init__(self, body):
        self.body = body

    def get_json(self, url, params=None):
        return self.body


def test_catalog_prefers_best_product_then_newest_survey():
    def item(url, end):
        return {"attributes": {"URL": url, "VerticalDatum": "NAVD 88", "EndDate": end}}

    base = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation"
    body = {
        "features": [
            item(f"{base}/13/TIFF/current/n45w073/USGS_13_n45w073.tif", 20240616),
            item(f"{base}/1m/Projects/VT_2014/TIFF/old.tif", 20151104),
            item(f"{base}/1m/Projects/VT_A23/TIFF/new.tif", 20230513),
            item(f"{base}/1m/Projects/VT_A23/metadata.xml", 20230513),
        ]
    }
    sources = usgs_3dep_sources(FakeClient(body), (-72.8, 44.4, -72.6, 44.6))
    assert [s.name for s in sources] == ["new", "old", "USGS_13_n45w073"]
    assert sources[0].acquisition_end == "2023-05-13"
    with pytest.raises(DemUnavailableError):
        usgs_3dep_sources(FakeClient({"error": "busy"}), (0, 0, 1, 1))


# Profiles


def test_flat_road():
    p, s = stats(D, np.full(len(D), 300.0))
    assert np.allclose(p["grade_pct"], 0)
    assert s["elevation_gain_m"] == pytest.approx(0, abs=1e-9)
    assert s["elevation_loss_m"] == pytest.approx(0, abs=1e-9)
    assert s["longest_steep_uphill"] is None
    assert all(
        v == {"uphill_m": 0, "downhill_m": 0} for v in s["distance_at_or_above_pct"].values()
    )


def test_constant_slope_is_exact_for_every_window_and_at_the_ends():
    z = 200 + 0.06 * D
    p, s = stats(D, z)
    assert np.allclose(p["elevation_m"], z)
    for w in (10, 20, 30, 50, 100):
        assert np.allclose(window_grade(D, z, w), 6.0)
    assert s["elevation_gain_m"] == pytest.approx(120)
    assert s["net_grade_pct"] == pytest.approx(6)
    assert s["mean_uphill_grade_pct"] == pytest.approx(6)
    assert s["distance_at_or_above_pct"]["5"]["uphill_m"] == pytest.approx(2000)
    assert s["distance_at_or_above_pct"]["8"]["uphill_m"] == 0
    assert s["grade_distribution_m"]["5 to 8"] == pytest.approx(2000)


def test_changing_slopes():
    z = np.interp(D, [0, 1000, 1500, 2000], [200, 240, 290, 265])
    p, s = stats(D, z)
    g = p["grade_pct"]
    assert g[D == 500][0] == pytest.approx(4)
    assert g[D == 1250][0] == pytest.approx(10)
    assert g[D == 1750][0] == pytest.approx(-5)
    assert s["max_uphill_grade_pct"] == pytest.approx(10)
    assert s["max_downhill_grade_pct"] == pytest.approx(-5)
    # Smoothing rounds the summit at 1500 m, which trims a little from both totals.
    assert s["elevation_gain_m"] == pytest.approx(90, abs=0.5)
    assert s["elevation_loss_m"] == pytest.approx(25, abs=0.5)
    steep = s["longest_steep_uphill"]
    assert steep["length_m"] == pytest.approx(500, abs=40)
    assert steep["mean_grade_pct"] == pytest.approx(10, abs=0.3)
    # Independent check: distance-weighted uphill mean over the two climbing legs.
    assert s["mean_uphill_grade_pct"] == pytest.approx((4 * 1000 + 10 * 500) / 1500, abs=0.1)


def test_noisy_profile_keeps_grade_and_gain_close_to_truth():
    rng = np.random.default_rng(3)
    truth = 200 + 0.05 * D
    noisy = truth + rng.normal(0, 0.3, len(D))
    raw_gain = np.diff(noisy).clip(min=0).sum()
    p, s = stats(D, noisy)
    assert raw_gain > 120
    assert s["elevation_gain_m"] == pytest.approx(100, abs=8)
    interior = (D > 50) & (D < 1950)
    error = p["grade_pct"] - 5
    assert np.sqrt(np.mean(error[interior] ** 2)) < 0.8
    assert np.abs(error).max() < 3.5
    rows = compare_windows(D, p["elevation_m"])
    spread = [r["max_uphill_grade_pct"] - 5 for r in rows]
    assert spread == sorted(spread, reverse=True)


def test_spike_is_replaced_but_raw_value_kept():
    z = 200 + 0.02 * D
    z[100] += 3
    p = process_profile(D, z)
    assert p["elevation_spike"].sum() == 1 and p["elevation_spike"][100]
    assert p["elevation_raw_m"][100] == z[100]
    assert p["elevation_corrected_m"][100] == pytest.approx(200 + 0.02 * D[100])


def test_missing_values():
    z = 200 + 0.03 * D
    short = z.copy()
    short[40:43] = np.nan
    filled, missing = fill_gaps(D, short)
    assert missing.sum() == 3 and np.allclose(filled, z)
    p = process_profile(D, short)
    assert p["elevation_filled"].sum() == 3
    long = z.copy()
    long[40:60] = np.nan
    with pytest.raises(ElevationGapError, match="Missing elevation"):
        process_profile(D, long)
    with pytest.raises(ElevationGapError):
        fill_gaps(D, np.full(len(D), np.nan))


def test_bridge_dip_is_detected_and_bridged():
    z = 200 + 0.03 * D
    dip = (D >= 600) & (D <= 640)
    z[dip] -= 6
    spans = detect_dips(D, z)
    assert len(spans) == 1 and spans[0]["kind"] == "dip"
    assert 590 <= spans[0]["start_m"] <= 600 and 640 <= spans[0]["end_m"] <= 650
    p, s = stats(D, z)
    assert np.allclose(p["elevation_corrected_m"], 200 + 0.03 * D, atol=1e-9)
    assert len(p["remaining_discontinuities"]) == 0
    assert s["max_uphill_grade_pct"] == pytest.approx(3)


def test_known_structures_are_bridged_without_a_dem_signal():
    z = 200 + 0.03 * D
    z[(D >= 1000) & (D <= 1010)] += 0.8
    span = {"start_m": 995.0, "end_m": 1015.0, "kind": "bridge", "source": "osm"}
    p = process_profile(D, z, [span])
    assert p["elevation_structure"].sum() == len(D[(D >= 990) & (D <= 1020)])
    assert np.allclose(p["elevation_corrected_m"], 200 + 0.03 * D)


def test_a_cut_that_begins_before_the_mapped_bridge_leaves_no_wall():
    road = 200 + 0.03 * D
    z = np.where((D >= 980) & (D <= 1060), road - 6, road)
    bridge = {"start_m": 995.0, "end_m": 1045.0, "kind": "bridge", "source": "osm"}
    p = process_profile(D, z, [bridge])
    assert np.allclose(p["elevation_corrected_m"], road)
    assert p["spans"][0]["start_m"] <= 980 and p["spans"][0]["end_m"] >= 1060
    # A step farther away belongs to something else and stays.
    z = np.where(D >= 900, road - 6, road)
    assert len(process_profile(D, z, [bridge])["remaining_discontinuities"]) == 1


def test_repaired_spikes_do_not_hide_the_rest_of_a_dip():
    road = 200 - 0.02 * D
    z = road.copy()
    z[(D >= 1005) & (D <= 1015)] -= [2.6, 7.2, 7.4]
    p = process_profile(D, z)
    assert p["elevation_spike"].any() and p["spans"][0]["kind"] == "dip"
    assert np.allclose(p["elevation_corrected_m"], road)


def test_reversed_route_flips_profile_grades_and_gain():
    z = np.interp(D, [0, 700, 1300, 2000], [200, 260, 230, 300]) + 0.3 * np.sin(D / 37)
    forward = process_profile(D, z)
    backward = process_profile(D[-1] - D[::-1], z[::-1])
    assert np.allclose(backward["elevation_m"], forward["elevation_m"][::-1])
    assert np.allclose(backward["grade_pct"], -forward["grade_pct"][::-1])
    f = grade_statistics(D, forward["elevation_m"], forward["grade_pct"])
    b = grade_statistics(D, backward["elevation_m"], backward["grade_pct"])
    assert b["elevation_gain_m"] == pytest.approx(f["elevation_loss_m"])
    assert b["elevation_loss_m"] == pytest.approx(f["elevation_gain_m"])
    assert b["max_uphill_grade_pct"] == pytest.approx(-f["max_downhill_grade_pct"])
    assert b["net_grade_pct"] == pytest.approx(-f["net_grade_pct"])


def test_smoothing_rejects_invalid_distance():
    with pytest.raises(ValueError):
        process_profile([0, 5, 5, 10], [1, 2, 3, 4])
    assert np.allclose(smooth(D, D * 0.1, 0), D * 0.1)
    out, spikes = despike(D, D * 0.1)
    assert not spikes.any()


# Geometry


def arc_route(radius, arc_m, straight_m=150.0, step=1.0):
    """Straight, then a left arc, then straight, sampled every step metres along the road."""
    s = np.arange(0, 2 * straight_m + arc_m + step / 2, step)
    x, y = np.empty(len(s)), np.empty(len(s))
    for i, t in enumerate(s):
        if t <= straight_m:
            x[i], y[i] = t, 0
        elif t <= straight_m + arc_m:
            a = (t - straight_m) / radius
            x[i], y[i] = straight_m + radius * np.sin(a), radius * (1 - np.cos(a))
        else:
            a = arc_m / radius
            u = t - straight_m - arc_m
            x[i] = straight_m + radius * np.sin(a) + u * np.cos(a)
            y[i] = radius * (1 - np.cos(a)) + u * np.sin(a)
    return s, x, y


def test_genuine_arc_gives_a_reliable_radius():
    s, x, y = arc_route(80, 150)
    radius, _, _ = reliable_radius(s, x, y)
    middle = (s > 190) & (s < 260)
    assert np.allclose(radius[middle], 80, rtol=0.01)
    assert np.isnan(radius[s < 100]).all()
    stats_, r = curvature_statistics(s, x, y, np.zeros(len(s)), sharp_radius_m=100)
    assert stats_["min_reliable_radius_m"] == pytest.approx(80, rel=0.01)
    assert stats_["sharpest_reliable_curves"][0]["turn"] == "left"


def test_single_vertex_kink_is_not_a_reliable_curve():
    s = np.arange(0, 301.0)
    x = np.where(s <= 150, s, 150 + (s - 150) * np.cos(np.radians(30)))
    y = np.where(s <= 150, 0, -(s - 150) * np.sin(np.radians(30)))
    raw = chord_radius(s, x, y, 5.0)
    assert np.nanmin(np.abs(raw)) < 20
    radius, _, _ = reliable_radius(s, x, y)
    assert np.isnan(radius).all()


def test_steep_on_sharp_overlap_and_combined_ranking():
    s, x, y = arc_route(40, 100)
    grade = np.where((s > 140) & (s < 260), 10.0, 0.0)
    grade[s > 330] = 12.0
    curves, radius = curvature_statistics(s, x, y, grade)
    assert curves["steep_on_sharp_distance_m"] > 50
    top = combined_sections(s, grade, radius, length_m=60, count=2)
    assert 140 <= top[0]["peak_at_m"] <= 260
    assert top[0]["min_reliable_radius_m"] == pytest.approx(40, rel=0.02)


def test_structure_spans_keep_parallel_bridges_and_drop_crossings():
    lat = np.full(201, 44.5)
    lon = np.linspace(-72.70, -72.70 + 200 / 79_480, 201)
    d = np.arange(201.0)

    def way(i, coords, **tags):
        geometry = [{"lat": a, "lon": b} for a, b in coords]
        return {"id": i, "tags": {"highway": "secondary", **tags}, "geometry": geometry}

    along = way(1, [(44.5, lon[50]), (44.5, lon[90])], bridge="yes", name="Mountain Road")
    crossing = way(2, [(44.4995, lon[150]), (44.5005, lon[150])], bridge="yes")
    footway = way(3, [(44.50002, lon[50]), (44.50002, lon[90])], highway="footway", bridge="yes")
    spans = structure_spans(lat, lon, d, [along, crossing, footway])
    assert len(spans) == 1
    assert spans[0]["start_m"] == pytest.approx(50, abs=2)
    assert spans[0]["end_m"] == pytest.approx(90, abs=2)
    merged = merge_spans(
        [spans[0], {"start_m": 85.0, "end_m": 95.0, "kind": "dip", "source": "dem"}]
    )
    assert merged[0]["end_m"] == 95 and merged[0]["source"] == "osm+dem"


def test_a_bridge_that_the_route_also_passes_elsewhere_keeps_its_length():
    # East over the bridge, mapped 3 m beside the route, then a loop that comes back across it and
    # is nearer to the middle of the bridge than the first pass.
    x = np.r_[
        np.arange(0, 301.0), np.full(100, 300.0), np.arange(300, 70, -1.0), np.full(200, 70.0)
    ]
    y = np.r_[np.zeros(301), np.arange(1, 101.0), np.full(230, 100.0), np.arange(100, -100, -1.0)]
    lat, lon = 44.5 + y / 111_120, -72.7 + x / 79_480
    ends = [{"lat": 44.5 + 3 / 111_120, "lon": -72.7 + v / 79_480} for v in (50, 100)]
    way = {"id": 1, "tags": {"highway": "motorway_link", "bridge": "yes"}, "geometry": ends}
    spans = structure_spans(lat, lon, np.arange(len(x), dtype=float), [way])
    assert spans[0]["start_m"] == pytest.approx(50, abs=2)
    assert spans[0]["end_m"] == pytest.approx(100, abs=2)
    assert all(s["end_m"] - s["start_m"] < 15 for s in spans[1:])


def test_summary_is_json_serialisable():
    p, s = stats(D, 200 + 0.04 * D)
    json.dumps(s)
