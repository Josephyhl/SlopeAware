import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, Point

from slopeaware.dataset import real_roads as rr
from slopeaware.dataset.sampling import surface_profile
from slopeaware.simulation.weather import START, generate_weather

ROOT = Path(__file__).parents[1]


def test_parse_tags():
    assert rr.parse_tags('"surface"=>"gravel","width"=>"5 m"') == {
        "surface": "gravel",
        "width": "5 m",
    }
    assert rr.parse_tags(None) == {}


def test_cells_split_and_exclude_development():
    dev = (np.array([-72.69]), np.array([44.46]))
    t = rr.cell_table(1, dev)
    assert set(t.split) == {"train", "validation", "test", "development"}
    stowe = t[(t.west <= -72.69) & (t.east > -72.69) & (t.south <= 44.46) & (t.north > 44.46)]
    assert stowe.split.item() == "development"
    assert t.cell.is_unique


def _lines():
    # A T junction: a through road east-west and a side road heading north, all tagged asphalt.
    lon0, lat0 = -72.0, 44.2
    k = 1 / 111_000
    main = LineString([(lon0 + i * 50 * k, lat0) for i in range(41)])
    side = LineString([(lon0 + 20 * 50 * k, lat0 + j * 50 * k) for j in range(21)])
    return gpd.GeoDataFrame(
        dict(
            osm_id=[1, 2],
            name=["Main Road", "Side Road"],
            highway=["secondary", "residential"],
            other_tags=['"surface"=>"asphalt"', '"surface"=>"gravel"'],
        ),
        geometry=[main, side],
        crs=4326,
    ), Point(lon0 + 20 * 50 * k, lat0)


def test_graph_splits_at_shared_vertices_and_walk_stays_in_core():
    lines, junction = _lines()
    g = rr.Graph(lines, 44.2)
    assert len(g.edges) == 3
    assert len(g.adj[rr._key(junction.x, junction.y)]) == 3
    core = (-72.1, 44.1, -71.9, 44.4)
    rng = np.random.default_rng(2)  # first draw below 0.5: walk east, toward the junction
    path, length, turned = rr.walk(g, 0, rng, 3000, set(), core, turn_p=1.0)
    assert turned and [g.edges[e]["name"] for e, _ in path] == ["Main Road", "Side Road"]
    assert length > 1400
    d, lon, lat, pieces, vertices = rr.assemble(g, path, 1500.0)
    assert d[0] == 0 and np.all(np.diff(d) > 0) and np.diff(d)[:-1].max() == pytest.approx(5)
    assert pieces[0][0] == 0 and pieces[-1][1] == pytest.approx(d[-1])
    assert all(x <= d[-1] for _, x in vertices)


def test_real_pieces_build_surface_and_keep_v1_path():
    weather = generate_weather("light_snowfall", duration_hours=6, random_seed=1)
    pieces = [
        (0.0, 300.0, "asphalt", "secondary", None, 2, False),
        (300.0, 500.0, "gravel", "track", 4.0, None, True),
    ]
    row = dict(
        pieces=json.dumps(pieces),
        material="asphalt",
        length_m=500.0,
        maintenance="after",
        maintenance_seed=3,
        transition_m=0.0,
    )
    surface, _ = surface_profile(row, (), weather, [])
    parts = surface.intervals
    assert [p.surface_material.value for p in parts] == ["asphalt", "gravel"]
    assert parts[1].attributes.is_private and parts[1].history == ()
    assert parts[0].attributes.road_width_m is None and parts[0].history
    v1 = dict(row, material="asphalt_gravel", transition_m=300.0, width_m=6.0)
    del v1["pieces"]
    old, _ = surface_profile(v1, (), weather, [])
    assert [p.attributes.road_type for p in old.intervals] == ["residential", "driveway"]
    assert old.intervals[0].attributes.road_width_m == 6.0
    assert pd.Timestamp(START).tz is not None


def test_subcells_inherit_split_and_inset():
    cells = rr.cell_table(1, (np.array([-72.69]), np.array([44.46])))
    sub = rr.subcells(cells)
    assert len(sub) == 4 * len(cells) and sub.cell.is_unique
    assert (sub.split.to_numpy() == np.repeat(cells.split.to_numpy(), 4)).all()
    core = rr._core(sub.iloc[0])
    assert sub.west[0] < core[0] < core[2] < sub.east[0]


def test_screening_reasons():
    from slopeaware.dataset.v2_screening import check

    f = dict(
        estimated_icy_ratio=0.2,
        estimated_snow_covered_ratio=0.0,
        estimated_ice_thickness_mm=0.1,
        max_curvature_on_snow_per_m=0.0,
    )
    loc = dict(
        icy_max_surface_temperature_c=-0.5,
        max_uphill_grade_on_ice_pct=6.0,
        max_icy_run_m=80.0,
        max_downhill_grade_on_snow_pct=0.0,
    )
    for stratum in ("partial_ice", "thin_ice", "icy_climb", "local_ice"):
        assert check(stratum, f, loc) == ""
    assert check("partial_ice", f | dict(estimated_icy_ratio=0.8), loc) == "ice over 50%"
    assert check("thin_ice", f, loc | dict(icy_max_surface_temperature_c=-4)) != ""
    assert check("icy_climb", f, loc | dict(max_uphill_grade_on_ice_pct=15)) != ""
    assert check("partial_snow", f, loc) == "snow not partial"
    assert check("general", f, loc) == ""


def test_streaming_write(tmp_path):
    from slopeaware.dataset.checkpoint import save_batch
    from slopeaware.dataset.v2 import write

    cfg = dict(feature_version="7C")
    plan = [
        dict(scenario_id=f"s{i}", road_id=f"r{i}", parent_id=f"r{i}", split=s)
        for i, s in enumerate(["train", "validation", "train"])
    ]

    def result(i, quality="eligible"):
        return dict(
            scenario_id=f"s{i}",
            metadata=dict(quality=quality),
            features=dict(total_distance_m=100.0 + i),
            local=dict(hazard_run_count=i),
            targets=dict(route_exceedance_rate=i / 10),
            diagnostics=dict(elapsed_s=1.0),
        )

    save_batch(tmp_path, "k", [result(0, "failed"), result(1)])
    save_batch(tmp_path, "k", [result(0), result(2)])
    write(tmp_path, "k", plan, cfg)
    meta = pd.read_csv(tmp_path / "metadata.csv")
    assert sorted(meta.scenario_id) == ["s0", "s1", "s2"]
    assert meta.set_index("scenario_id").quality["s0"] == "eligible"
    train = pd.read_csv(tmp_path / "labels_train.csv")
    assert sorted(train.scenario_id) == ["s0", "s2"]
    local = pd.read_csv(tmp_path / "local.csv").set_index("scenario_id")
    assert local.hazard_run_count["s2"] == 2
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.skipif(not (ROOT / "data/raw/v2_real/cells").exists(), reason="no real windows")
def test_expandable_plan_keeps_rows_and_validation():
    from slopeaware.dataset.configuration import digest
    from slopeaware.dataset.v2 import spec_key
    from slopeaware.dataset.v2_plan import make_plan_expandable
    from slopeaware.dataset.v2_windows import load_windows

    cfg = json.loads((ROOT / "configs/dataset_v2_dynamic_smoke.json").read_text())
    cfg |= dict(validation=dict(synthetic_roads=3, real_configurations=8))
    small = cfg | dict(train=dict(synthetic_roads=4, real_configurations=10))
    large = cfg | dict(train=dict(synthetic_roads=8, real_configurations=30), output_dir="x")
    windows = load_windows([ROOT / f for f in cfg["real_folders"]], True)
    a, _ = make_plan_expandable(small, windows)
    b, _ = make_plan_expandable(large, windows)
    by_id = {r["scenario_id"]: digest(r) for r in b}
    assert all(by_id[r["scenario_id"]] == digest(r) for r in a)
    val = sorted(r["scenario_id"] for r in a if r["split"] == "validation")
    assert val == sorted(r["scenario_id"] for r in b if r["split"] == "validation")
    assert len(b) - len(a) == 4 * cfg["per_road"] + 20
    assert spec_key(small) == spec_key(large)
    assert {r["cohort"] for r in b} <= {"train", "ordinary", "representative", "stress"}
