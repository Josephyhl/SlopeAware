"""Dataset V2 pilot: targeted synthetic roads and real OSM/3DEP road windows, one plan.

Each road gets a terrain stratum and each configuration an environment stratum, aimed at the
gaps found in Phase 10C.1 (thin and partial ice near freezing, icy 4–12% climbs, stop-free
roads, junction turns, gravel). Labels come from the unchanged simulator; unsupported
materials stay unresolved.
"""

import json
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..pipeline.model import geometry as window_geometry
from ..pipeline.model import smoothed
from ..roads.route_attributes import ROAD_TYPES
from ..simulation.weather import START
from ..surface.local import LOCAL, local_features
from ..terrain.curvature import aligned_intervals
from ..terrain.profile import RoadProfile
from ..vehicle.speed_profile import VERSION as SPEED_VERSION
from .checkpoint import atomic, clean, now, read, save_batch
from .configuration import digest
from .features import schema
from .generation import TARGETS, peak_mib, prepare_features
from .kinematics import GEOMETRY, KINEMATIC
from .pipeline import execute, pool
from .real_roads import BOUNDS, CELL, projected
from .sampling import COLD, build_road, choose, patches, seed, strata

ICE = (
    "freezing_rain",
    "rain_then_freeze",
    "mixed_precipitation",
    "repeated_freeze_thaw",
    "daytime_thaw_nighttime_freeze",
    "snow_then_warming",
)
PARTIAL = (
    "daytime_thaw_nighttime_freeze",
    "repeated_freeze_thaw",
    "rapid_temperature_drop",
    "snow_then_warming",
    "rain_then_freeze",
)
DEEP = ("heavy_snowfall", "prolonged_snowfall", "windy_snowstorm")
THIN = ("freezing_rain", "rain_then_freeze", "mixed_precipitation", "repeated_freeze_thaw")
FREEZE_THAW = (
    "rain_then_freeze",
    "daytime_thaw_nighttime_freeze",
    "repeated_freeze_thaw",
    "rapid_temperature_drop",
    "snow_then_warming",
)
ROADS = {
    "general": {},
    "climb": dict(
        vertical={"constant_uphill": 3, "short_steep_climb": 1, "rolling_hills": 1},
        grade_magnitude_pct=[4, 12],
    ),
    "long_climb": dict(
        vertical={"constant_uphill": 3, "sustained_steep_climb": 1},
        grade_magnitude_pct=[4, 12],
        length_m=[1200, 2000],
        stop_count=[0, 0],
    ),
    "junction": dict(
        vertical={"constant_uphill": 2, "constant_downhill": 2, "flat": 1},
        horizontal={"sharp_curve": 2, "hairpin_turn": 1},
        grade_magnitude_pct=[2, 12],
        radius_m=[8, 15],
        length_m=[200, 600],
    ),
    "gravel": dict(
        material={"gravel": 3, "dirt": 2, "asphalt_gravel": 2, "asphalt_dirt": 1, "compacted": 1}
    ),
    # Phase 10C.2.3: short steep private access, tight urban turns, mountain access roads.
    "driveway": dict(
        vertical={"short_steep_climb": 1},
        horizontal={"sharp_curve": 3, "straight": 1},
        grade_magnitude_pct=[15, 30],
        climb_m=[40, 150],
        radius_m=[5, 15],
        turn_angle_deg=[60, 135],
        length_m=[200, 400],
        stop_count=[0, 1],
        material={"asphalt": 2, "gravel": 2, "dirt": 1},
    ),
    "urban_junction": dict(
        vertical={"flat": 2, "constant_uphill": 1, "constant_downhill": 1},
        horizontal={"sharp_curve": 1},
        grade_magnitude_pct=[1, 8],
        radius_m=[5, 15],
        turn_angle_deg=[60, 135],
        length_m=[200, 600],
        stop_count=[1, 2],
    ),
    "mountain_access": dict(
        vertical={"mixed_mountain_road": 1, "sustained_steep_climb": 1},
        horizontal={"winding_road": 1, "hairpin_turn": 1, "sharp_curve": 1},
        grade_magnitude_pct=[8, 20],
        radius_m=[10, 40],
        material={"asphalt": 1, "gravel": 1},
    ),
    # Phase 10C.3B: road situations whose requested speeds are drawn by class (tiers).
    "highway": dict(
        vertical={"flat": 1, "constant_uphill": 1, "constant_downhill": 1, "rolling_hills": 2},
        horizontal={"straight": 2, "gentle_curve": 3},
        grade_magnitude_pct=[0.5, 6],
        radius_m=[400, 3000],
        length_m=[1200, 2000],
        stop_count=[0, 0],
        material={"asphalt": 1},
    ),
    "ramp": dict(
        vertical={"constant_uphill": 1, "constant_downhill": 1, "flat": 1},
        horizontal={"sharp_curve": 2, "s_curve": 1},
        grade_magnitude_pct=[1, 6],
        radius_m=[25, 120],
        turn_angle_deg=[90, 135],
        length_m=[300, 900],
        stop_count=[0, 1],
        material={"asphalt": 1},
    ),
    "state_highway": dict(
        vertical={"rolling_hills": 2, "constant_uphill": 1, "constant_downhill": 1},
        horizontal={"gentle_curve": 2, "s_curve": 1, "winding_road": 1},
        grade_magnitude_pct=[1, 9],
        radius_m=[120, 800],
        length_m=[800, 2000],
        stop_count=[0, 1],
    ),
    "hairpin": dict(
        vertical={"sustained_steep_climb": 1, "mixed_mountain_road": 1, "constant_uphill": 1},
        horizontal={"hairpin_turn": 1},
        grade_magnitude_pct=[6, 15],
        radius_m=[8, 25],
        length_m=[400, 1500],
        stop_count=[0, 0],
        material={"asphalt": 2, "gravel": 1},
    ),
    "parking": dict(
        vertical={"flat": 3, "constant_uphill": 1, "constant_downhill": 1},
        horizontal={"sharp_curve": 2, "straight": 1},
        grade_magnitude_pct=[0.5, 5],
        radius_m=[5, 12],
        turn_angle_deg=[60, 135],
        length_m=[200, 350],
        stop_count=[1, 2],
    ),
    # Phase 10C.3A: stops on climbs, for restarts.
    "uphill_stop": dict(
        vertical={"constant_uphill": 2, "short_steep_climb": 1},
        horizontal={"straight": 2, "gentle_curve": 1},
        grade_magnitude_pct=[6, 18],
        length_m=[200, 800],
        stop_count=[1, 2],
    ),
}
EXTRA = ("climb_m", "turn_angle_deg")


def _synthetic(cfg, i, stratum, used):
    w, base = cfg["weights"], cfg["seed"]
    rng = np.random.default_rng(seed(base, i, 60))
    spec = ROADS[stratum]
    vertical = choose(spec.get("vertical", w["elevation"]), rng)
    horizontal = choose(spec.get("horizontal", w["geometry"]), rng)
    road_cfg = cfg | {k: v for k, v in spec.items() if k in cfg or k in EXTRA}
    if "stop_count" not in spec and rng.random() < cfg["stop_free_share"]:
        road_cfg = road_cfg | dict(stop_count=[0, 0])
    fields, (g, profile, stops) = build_road(road_cfg, i, vertical, horizontal, used)
    material = choose(spec.get("material", cfg["synthetic_material"]), rng)
    if rng.random() < cfg["polyline_share"]:
        g, profile, stops = _polyline(g, profile, stops, rng.uniform(*cfg["vertex_m"]))
    width = round(float(rng.uniform(*cfg["width_m"])), 2)
    h = digest([a.round(6).tolist() for a in (g.distance_m, g.x_m, g.y_m)])
    fields |= dict(
        geometry_hash=h,
        geometry_id="g" + h[:20],
        length_m=float(g.distance_m[-1]),
        stop_positions=json.dumps(list(stops)),
        source="synthetic",
        road_stratum=stratum,
        material=material,
        width_m=None if rng.random() < cfg["width_missing_share"] else width,
        transition_m=round(float(g.distance_m[-1]) * rng.uniform(0.65, 0.93), 3)
        if material in ("asphalt_gravel", "asphalt_dirt")
        else 0.0,
    )
    return fields, (g, profile, tuple(stops))


def _polyline(g, profile, stops, vertex_m, sigma_m=10.0, spacing=5.0):
    """The live path for a synthetic road: sparse vertices, 5 m resampling, smoothing."""
    d = g.distance_m
    keep = np.unique(np.r_[np.searchsorted(d, np.arange(0, d[-1], vertex_m)), len(d) - 1])
    seg = np.r_[0, np.cumsum(np.hypot(np.diff(g.x_m[keep]), np.diff(g.y_m[keep])))]
    grid = np.arange(0, seg[-1], spacing)
    grid = np.r_[grid[:-1], seg[-1]] if seg[-1] - grid[-1] < spacing / 2 else np.r_[grid, seg[-1]]
    x, y = np.interp(grid, seg, g.x_m[keep]), np.interp(grid, seg, g.y_m[keep])
    geo = window_geometry(grid, *smoothed(x, y, spacing, sigma_m))
    scale = d[-1] / grid[-1]
    z = np.interp(grid * scale, profile.distance_m, profile.elevation_m)
    stops = tuple(round(s / scale, 4) for s in stops if 0 < s / scale < grid[-1])
    return geo, RoadProfile(grid, z), stops


def real_road(window):
    d = window["distance_m"]
    x, y = projected(window)
    g = window_geometry(d, *smoothed(np.asarray(x), np.asarray(y), 5.0, 10.0))
    profile = RoadProfile(d, window["z"])
    pieces = [
        (
            p["start_m"],
            p["end_m"],
            p["material"],
            p["highway"] if p["highway"] in ROAD_TYPES else "unknown",
            p["width_m"],
            p["lanes"] if p["lanes"] and p["lanes"] > 0 else None,
            p["private"],
        )
        for p in window["pieces"]
    ]
    lengths = {}
    for a, b, m, *_ in pieces:
        lengths[m] = lengths.get(m, 0) + b - a
    stops = tuple(s for s in window["stops"] if 0 < s < d[-1])
    inferred = sum(
        p["end_m"] - p["start_m"]
        for p in window["pieces"]
        if p.get("material_source") == "class_default"
    )
    fields = dict(
        length_m=float(d[-1]),
        geometry_hash=digest([a.round(6).tolist() for a in (g.distance_m, g.x_m, g.y_m)]),
        geometry_id=window["id"],
        stop_positions=json.dumps(list(stops)),
        source="real",
        road_stratum=window["stratum"],
        region=window["cell"],
        corridors=json.dumps(window["corridors"]),
        junction_turn=window["junction_turn"],
        traffic_signals=window["traffic_signals"],
        material=max(lengths, key=lengths.get),
        pieces=json.dumps(pieces),
        width_m=None,
        transition_m=0.0,
        elevation_family="real",
        geometry_family="real",
    )
    if any("material_source" in p for p in window["pieces"]):
        fields["inferred_material_share"] = round(inferred / float(d[-1]), 4)
    return fields, (g, profile, stops)


def subregion(window):
    """The 2 x 2 sub-region of a whole-cell window, by its centroid."""
    i, j = (int(v) for v in window["cell"][1:].split("_"))
    west, south = BOUNDS[0] + i * CELL[0], BOUNDS[1] + j * CELL[1]
    a = int(np.mean(window["lon"]) >= west + CELL[0] / 2)
    b = int(np.mean(window["lat"]) >= south + CELL[1] / 2)
    return f"{window['cell']}_{a}{b}"


def load_windows(folders, subregions=False):
    """Every usable real window, in inventory order."""
    rows = []
    folders = [folders] if isinstance(folders, (str, Path)) else folders
    for f in [p for folder in folders for p in sorted(Path(folder).glob("cells/*.pkl"))]:
        for k, w in enumerate(pd.read_pickle(f)["windows"]):
            z = w.get("z")
            if z is not None and np.isfinite(z).all() and w["distance_m"][-1] >= 200:
                w = w | dict(id=f"{w['cell']}-w{k:02d}")
                if subregions and w["cell"].count("_") == 1:
                    w["cell"] = subregion(w)
                rows.append(w)
    return rows


def load_real(folders, count, base, subregions=False):
    rows = load_windows(folders, subregions)
    rng = np.random.default_rng(seed(base, 0, 70))
    return [rows[i] for i in sorted(rng.choice(len(rows), min(count, len(rows)), replace=False))]


def environment(cfg, row_seed, stratum, road, length, w):
    rng = np.random.default_rng(row_seed)
    out = dict(env_stratum=stratum)
    allowed = set(w["weather"]) - {"partially_unknown_weather"}
    groups = dict(
        partial_ice=PARTIAL,
        thin_ice=THIN,
        freeze_thaw=FREEZE_THAW,
        snow=COLD,
        icy_climb=ICE,
        local_ice=PARTIAL,
        deep_snow=DEEP,
    )
    if stratum in (*groups, "partial_snow"):
        allowed &= set(groups.get(stratum, COLD))
    family = choose(w["weather"], rng, allowed)
    out["weather_family"] = family
    if stratum == "thin_ice":
        if family == "rain_then_freeze":
            out |= dict(baseline_c=rng.uniform(1, 4), temperature_change_c=rng.uniform(2, 5))
        else:
            out["baseline_c"] = rng.uniform(-3, 1)
    if stratum == "thin_ice":
        out["intensity_scale"] = rng.uniform(0.2, 1.0)
    if stratum in cfg["patches"]:
        spec = cfg["patches"][stratum]
        out |= patches(dict(spatial=spec), seed(row_seed, 0, 1), road, length)
    return out


def make_plan_v2(cfg, real_windows):
    base = cfg["seed"]
    rows, roads, used = [], {}, set()
    n_syn = cfg["synthetic_roads"]
    split_rng = np.random.default_rng(seed(base, 0, 80))
    road_strata = _strata(cfg["road_strata"], n_syn, seed(base, 0, 81))
    plan = [("synthetic", i, s) for i, s in enumerate(road_strata)]
    plan += [("real", i, w_) for i, w_ in enumerate(real_windows)]
    n_real = len(real_windows)
    per_real = [
        cfg["real_configurations"] // n_real + (i < cfg["real_configurations"] % n_real)
        for i in range(n_real)
    ]
    for kind, i, item in plan:
        if kind == "synthetic":
            rid = f"{cfg['name']}-s{i:05d}"
            fields, road = _synthetic(cfg, i, item, used)
            split = "train" if split_rng.random() < cfg["synthetic_train_share"] else "validation"
            index = i
        else:
            rid = f"{cfg['name']}-r{i:05d}"
            fields, road = real_road(item)
            split = item["split"]
            index = 100_000 + i
        if fields["geometry_hash"] in used:
            raise ValueError(f"Duplicate geometry {rid}")
        used.add(fields["geometry_hash"])
        roads[rid] = road
        erng = np.random.default_rng(seed(base, index, 82))
        count = cfg["per_road"] if kind == "synthetic" else per_real[i]
        cohorts = None
        if cfg.get("screening"):
            envs, cohorts = _cohorts(cfg, erng, count, split, road, fields["length_m"])
        else:
            envs = [choose(cfg["env_strata"], erng) for _ in range(count)]
        rows += _configs(cfg, rid, index, split, fields, road, enumerate(envs), cohorts)
    isolation(rows)
    return rows, roads


def _configs(cfg, rid, index, split, fields, road, envs, cohorts, speeds=None):
    """Plan rows for one road; envs yields (configuration index, environment stratum)."""
    base, w, rows = cfg["seed"], cfg["weights"], []
    for j, env in envs:
        weather_seed, maintenance_seed, vehicle_seed, mc_seed = [
            seed(base, index, k, j) for k in range(4, 8)
        ]
        vrng, arng = (np.random.default_rng(s) for s in (vehicle_seed, maintenance_seed))
        inputs = environment(cfg, seed(base, index, 9, j), env, road, fields["length_m"], w)
        family = inputs["weather_family"]
        maintenance = choose(w["maintenance"], arng, set(w["maintenance"]) - {"unknown"})
        if env == "deep_snow":
            maintenance = "none"
        if inputs.get("patch_mechanism") == "maintenance":
            options = set(w["maintenance"]) - {"unknown", maintenance}
            inputs["patch_maintenance"] = choose(w["maintenance"], arng, options)
        paved = fields["material"] == "asphalt"
        kind_ = choose(w["vehicle"], vrng)
        drive = choose(w["drive"], vrng)
        transmission = choose(w["transmission"], vrng)
        speed = int(choose(speeds or w["speed"], vrng))
        tire = choose(w["tire"], vrng, None if paved else set(w["tire"]) - {"summer"})
        device = "none"
        if paved and family in COLD:
            device = choose(w["device"], vrng)
            if device != "none":
                tire = "all_season"
        sid = f"{rid}-c{j}"
        rows.append(
            dict(
                scenario_id=sid,
                road_id=rid,
                parent_id=rid,
                split=split,
                design=env,
                weather_id=f"w-{sid}",
                weather_seed=weather_seed,
                maintenance_id=f"m-{sid}",
                maintenance=maintenance,
                maintenance_seed=maintenance_seed,
                vehicle_id="-".join([kind_, drive, tire, device, transmission]),
                vehicle_seed=vehicle_seed,
                vehicle_type=kind_,
                drivetrain=drive,
                tire_type=tire,
                traction_device=device,
                transmission=transmission,
                speed_kmh=speed,
                simulation_seed=mc_seed,
                analysis_time=_end(cfg),
                **inputs,
                **fields,
            )
        )
        if cohorts is not None:
            rows[-1]["cohort"] = cohorts[j]
    return rows


def make_plan_expandable(cfg, windows, tier_windows=()):
    """A plan whose rows do not depend on its size. Validation roads and configurations are
    fixed by cfg["validation"]; cfg["train"] only appends training rows, so a larger plan
    keeps every existing row, seed and identifier. Each entry of cfg["tiers"] adds its own
    roads, windows and rows with separate identifiers and seed streams."""
    rows, roads, used = [], {}, set()
    base = dict(tag="", synthetic=(0, 200_000), real=100_000, strata=cfg["road_strata"])
    _tier(cfg, base, cfg["validation"], cfg["train"], windows, rows, roads, used)
    for k, (tier, wins) in enumerate(zip(cfg.get("tiers", ()), tier_windows, strict=True)):
        offset = 1_000_000 * (k + 1)
        spec = dict(
            tag=f"{tier['name']}-",
            synthetic=(offset, offset + 200_000),
            real=offset + 100_000,
            strata=tier["road_strata"],
            speeds=tier["speeds"],
            speed_class=tier["speed_class"],
            cohort=tier["name"],
        )
        _tier(cfg, spec, tier["validation"], tier["train"], wins, rows, roads, used)
    isolation(rows)
    return rows, roads


def _tier(cfg, spec, val, train, windows, rows, roads, used):
    base, name, tag = cfg["seed"], cfg["name"], spec["tag"]
    speeds = spec.get("speeds")

    def cohort(c):
        return (
            f"{spec['cohort']}_{c}" if "cohort" in spec and c in ("representative", "stress") else c
        )

    for t, split, n, offset in (
        ("v", "validation", val["synthetic_roads"], spec["synthetic"][1]),
        ("t", "train", train["synthetic_roads"], spec["synthetic"][0]),
    ):
        for i in range(n):
            index = offset + i
            stratum = _block(spec["strata"], i, seed(base, offset, 81))
            rid = f"{name}-{tag}s{t}{i:05d}"
            fields, road = _synthetic(cfg, index, stratum, used)
            if fields["geometry_hash"] in used:
                raise ValueError(f"Duplicate geometry {rid}")
            used.add(fields["geometry_hash"])
            roads[rid] = road
            envs = [
                _environment(cfg, split, road, fields, index, j) for j in range(cfg["per_road"])
            ]
            w = speeds[spec["speed_class"][stratum]] if speeds else None
            rows += _configs(
                cfg,
                rid,
                index,
                split,
                fields,
                road,
                enumerate(e for e, _ in envs),
                [cohort(c) for _, c in envs],
                w,
            )
    for split, count in (
        ("validation", val["real_configurations"]),
        ("train", train["real_configurations"]),
    ):
        pool_ = [g for g, w in enumerate(windows) if w["split"] == split]
        if not count:
            continue
        salt = (split == "train") + (2 * spec["real"] if tag else 0)
        order = np.random.default_rng(seed(base, salt, 70)).permutation(pool_)
        per = {}
        for k in range(count):
            per.setdefault(int(order[k % len(order)]), []).append(k // len(order))
        for g in sorted(per):
            rid, index = f"{name}-{tag}r{g:05d}", spec["real"] + g
            fields, road = real_road(windows[g])
            roads[rid] = road
            envs = [_environment(cfg, split, road, fields, index, j) for j in per[g]]
            w = speeds[road_class(windows[g])] if speeds else None
            rows += _configs(
                cfg,
                rid,
                index,
                split,
                fields,
                road,
                zip(per[g], (e for e, _ in envs)),
                {j: cohort(c) for j, (_, c) in zip(per[g], envs)},
                w,
            )


CLASS_GROUPS = {
    "motorway": "motorway",
    "trunk": "main",
    "primary": "main",
    "secondary": "main",
    "tertiary": "rural",
    "unclassified": "rural",
    "residential": "residential",
    "living_street": "residential",
    "track": "unpaved",
}


def road_class(window):
    """Speed class of a real window: its longest highway class, with the window's stratum for
    service roads and unpaved surfaces."""
    length = {}
    for p in window["pieces"]:
        length[p["highway"]] = length.get(p["highway"], 0) + p["end_m"] - p["start_m"]
    h = max(length, key=length.get)
    if h.endswith("_link"):
        return "ramp"
    if h == "service":
        return "parking" if window["stratum"] == "parking" else "private"
    if window["stratum"] == "unpaved" and h not in ("motorway", "trunk", "primary"):
        return "unpaved"
    return CLASS_GROUPS.get(h, "rural")


def _block(weights, i, s, block=100):
    """Stratum of item i: balanced within each block of 100, so any prefix stays balanced."""
    b, k = divmod(i, block)
    return strata(weights, block, np.random.default_rng(seed(s, b, 0)))[k]


def _environment(cfg, split, road, fields, index, j):
    """Environment stratum and cohort of one configuration, from its own seed. Validation is half
    representative and half stress; a share of training uses ordinary weather, unscreened."""
    rng = np.random.default_rng(seed(cfg["seed"], index, 83, j))
    if split == "validation":
        if rng.random() < cfg["screening"]["representative_share"]:
            return "general", "representative"
        cohort = "stress"
    elif rng.random() < cfg["screening"]["ordinary_train_share"]:
        return "general", "ordinary"
    else:
        cohort = "train"
    blocked = feasible(road, fields["length_m"])
    return choose({k: v for k, v in cfg["env_strata"].items() if k not in blocked}, rng), cohort


def feasible(road, length):
    """Strata whose target needs terrain the road lacks (a road property, not a target)."""
    _, k, g = aligned_intervals(road[0], road[1], [0, length])
    out = set()
    if not ((g >= 4) & (g <= 12)).any():
        out.add("icy_climb")
    if not (g <= -4).any() and not (abs(k) >= 1 / 150).any():
        out.add("partial_snow")
    return out


def _cohorts(cfg, rng, count, split, road, length):
    """Validation draws a representative cohort (natural weather mix, no screening) and a
    targeted stress cohort; training uses the targeted mix. Infeasible strata are excluded."""
    blocked = feasible(road, length)
    strata_ = {k: v for k, v in cfg["env_strata"].items() if k not in blocked}
    envs, cohorts = [], []
    for _ in range(count):
        if split == "validation" and rng.random() < cfg["screening"]["representative_share"]:
            envs.append("general")
            cohorts.append("representative")
        else:
            envs.append(choose(strata_, rng))
            cohorts.append("stress" if split == "validation" else "train")
    return envs, cohorts


SCREENED = ("partial_ice", "thin_ice", "icy_climb", "local_ice", "partial_snow", "deep_snow")


def check(stratum, f, loc):
    """Why the reconstructed surface misses the stratum's target; empty when it meets it."""
    icy, snow = f["estimated_icy_ratio"], f["estimated_snow_covered_ratio"]
    if stratum in ("partial_ice", "thin_ice", "icy_climb", "local_ice") and not icy > 0:
        return "no ice"
    if stratum == "partial_ice":
        return "ice under 1%" if icy < 0.01 else "ice over 50%" if icy > 0.5 else ""
    if stratum == "thin_ice":
        if not loc["icy_max_surface_temperature_c"] >= -1:
            return "ice colder than -1 C"
        return "ice thicker than 1 mm" if f["estimated_ice_thickness_mm"] / icy > 1 else ""
    if stratum == "icy_climb":
        return "" if 4 <= loc["max_uphill_grade_on_ice_pct"] <= 12 else "icy climb outside 4-12%"
    if stratum == "local_ice":
        return "icy run over 100 m" if loc["max_icy_run_m"] > 100 else ""
    if stratum == "deep_snow":
        return "" if f["estimated_snow_depth_cm"] >= 8 else "snow under 8 cm"
    if stratum == "partial_snow":
        if not 0 < snow < 1:
            return "snow not partial"
        steep = loc["max_downhill_grade_on_snow_pct"] >= 4
        curved = f["max_curvature_on_snow_per_m"] >= 1 / 150
        return "" if steep or curved else "no snow on a descent or curve"
    return ""


def redraw(cfg, row, road, attempt):
    """A new weather and patch draw for one configuration; vehicle and road are unchanged."""
    s = seed(row["simulation_seed"], attempt, 91)
    out = environment(cfg, s, row["env_stratum"], road, row["length_m"], cfg["weights"])
    if out.get("patch_mechanism") == "maintenance":
        w = cfg["weights"]["maintenance"]
        options = set(w) - {"unknown", row["maintenance"]}
        out["patch_maintenance"] = choose(w, np.random.default_rng(seed(s, 0, 3)), options)
    return out | dict(weather_seed=seed(row["simulation_seed"], attempt, 92))


def screen_task(task):
    cfg, rows, road = task
    limit = cfg["screening"]["max_attempts"]
    out = []
    for row in rows:
        log, chosen, change = [], None, {}
        for a in range(limit):
            new = {} if a == 0 else redraw(cfg, row, road, a)
            r = row | new
            try:
                f, _, surface, states, _, _ = prepare_features(cfg, r, road)
                loc = local_features(surface, road[1], road[0], states)
                reason = check(row["env_stratum"], f, loc)
            except Exception as exc:
                f, loc, reason = {}, {}, f"error: {type(exc).__name__}"
            log.append(
                dict(
                    scenario_id=row["scenario_id"],
                    stratum=row["env_stratum"],
                    attempt=a,
                    accepted=not reason,
                    reason=reason,
                    weather_family=r["weather_family"],
                    icy_ratio=f.get("estimated_icy_ratio"),
                    snow_ratio=f.get("estimated_snow_covered_ratio"),
                    surface_temperature_c=f.get("estimated_surface_temperature_c"),
                    uphill_grade_on_ice_pct=loc.get("max_uphill_grade_on_ice_pct"),
                )
            )
            if not reason:
                chosen, change = a, new
                break
        status = "accepted" if chosen is not None else "exhausted"
        out.append(dict(scenario_id=row["scenario_id"], change=change, status=status, log=log))
    return out


def screen(cfg, plan, roads, folder, workers):
    """Reject weather and patch draws whose reconstructed surface misses the target, before any
    Monte Carlo trial runs. Exhausted rows keep their first draw and are flagged."""
    if cfg.get("expandable"):
        return _screen_rows(cfg, plan, roads, folder, workers)
    path = folder / "screening.json"
    key = digest(plan)
    if path.exists() and read(path)["plan_hash"] == key:
        decisions = read(path)["decisions"]
    else:
        todo = [r for r in plan if r["env_stratum"] in SCREENED]
        start = time.perf_counter()
        with pool(workers) as executor:
            decisions = execute_tasks(screen_task, cfg, todo, roads, executor)
        log = pd.DataFrame([e for d in decisions for e in d.pop("log")])
        atomic(folder / "screening.csv", log)
        seconds = time.perf_counter() - start
        atomic(path, dict(plan_hash=key, seconds=seconds, decisions=decisions))
    by_id = {d["scenario_id"]: d for d in decisions}
    out = []
    for r in plan:
        d = by_id.get(r["scenario_id"])
        status = d["status"] if d else "not screened"
        out.append(r | (d["change"] if d else {}) | dict(screen_status=status))
    return out


def _screen_rows(cfg, plan, roads, folder, workers):
    """Screening cached per configuration, so an expanded plan screens only its new rows."""
    folders = [*map(Path, cfg.get("reuse", ())), folder]
    cache, logs = {}, []
    for f in folders:
        if (f / "screening_rows.json").exists():
            cache |= read(f / "screening_rows.json")
            logs.append(pd.read_csv(f / "screening.csv"))
    keys = {r["scenario_id"]: digest(r) for r in plan if r["env_stratum"] in SCREENED}
    todo = [r for r in plan if keys.get(r["scenario_id"]) not in (None, *cache)]
    if todo:
        start = time.perf_counter()
        with pool(workers) as executor:
            decisions = execute_tasks(screen_task, cfg, todo, roads, executor)
        logs.append(pd.DataFrame([e for d in decisions for e in d.pop("log")]))
        cache |= {keys[d["scenario_id"]]: d for d in decisions}
        atomic(folder / "screening.csv", pd.concat(logs).drop_duplicates())
        atomic(folder / "screening_rows.json", cache)
        print(f"screened {len(todo)} in {time.perf_counter() - start:.0f}s", flush=True)
    out = []
    for r in plan:
        d = cache.get(keys.get(r["scenario_id"]))
        status = d["status"] if d else "not screened"
        out.append(r | (d["change"] if d else {}) | dict(screen_status=status))
    return out


def execute_tasks(fn, cfg, rows, roads, executor):
    groups = {}
    for r in rows:
        groups.setdefault(r["road_id"], []).append(r)
    tasks = [(cfg, g, roads[k]) for k, g in groups.items()]
    chunks = map(fn, tasks) if executor is None else executor.map(fn, tasks, chunksize=4)
    return [x for chunk in chunks for x in chunk]


def isolation(rows):
    """Raise if a road, geometry, region or corridor appears in more than one split."""
    t = pd.DataFrame(rows)
    for key in ("road_id", "geometry_hash", "weather_seed", "simulation_seed"):
        if t.groupby(key).split.nunique().gt(1).any():
            raise ValueError(f"Cross-split overlap in {key}")
    real = t[t.source.eq("real")]
    if len(real):
        if real.groupby("region").split.nunique().gt(1).any():
            raise ValueError("Region in more than one split")
        corridors = real[["split", "corridors"]].assign(c=real.corridors.map(json.loads))
        if corridors.explode("c").groupby("c").split.nunique().gt(1).any():
            raise ValueError("Corridor in more than one split")


def _strata(weights, n, s):
    return strata(weights, n, np.random.default_rng(s))


def _end(cfg):
    end = START + pd.Timedelta(hours=cfg["history_hours"])
    return pd.Timestamp(end).tz_convert("UTC").isoformat()


class MemorySampler:
    """Peak resident memory of this process and its workers, sampled with ps."""

    def __init__(self, interval=0.5):
        self.interval, self.peak_mib, self._stop = interval, 0.0, threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _tree(self):
        import os

        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss="], capture_output=True, text=True)
        rows = [tuple(map(int, line.split())) for line in out.stdout.splitlines() if line.strip()]
        children, rss = {}, {}
        for pid, ppid, kb in rows:
            children.setdefault(ppid, []).append(pid)
            rss[pid] = kb
        total, todo = 0, [os.getpid()]
        while todo:
            p = todo.pop()
            total += rss.get(p, 0)
            todo += children.get(p, [])
        return total / 1024

    def _run(self):
        while not self._stop.is_set():
            self.peak_mib = max(self.peak_mib, self._tree())
            time.sleep(self.interval)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()


def generate_v2(cfg, real_folder, workers=6):
    start = time.perf_counter()
    folder = Path(cfg["output_dir"])
    if cfg.get("speed_profile_version", SPEED_VERSION) != SPEED_VERSION:
        raise ValueError(f"Speed profile {cfg['speed_profile_version']} is not {SPEED_VERSION}")
    folders = [real_folder] if isinstance(real_folder, (str, Path)) else real_folder
    reuse = [Path(f) for f in cfg.get("reuse", ())]
    if cfg.get("expandable"):
        windows = load_windows(folders, cfg.get("subregions", False))
        # Tier builds reuse the base cell grid, so their window ids need the tier prefix.
        tiers = [
            [
                w | dict(id=f"{tier['name']}-{w['id']}")
                for w in load_windows([Path(f) for f in tier["real_folders"]], True)
            ]
            for tier in cfg.get("tiers", ())
        ]
        plan, roads = make_plan_expandable(cfg, windows, tiers)
    else:
        windows = load_real(
            folders, cfg["real_configurations"], cfg["seed"], cfg.get("subregions", False)
        )
        plan, roads = make_plan_v2(cfg, windows)
    if cfg.get("screening"):
        folder.mkdir(parents=True, exist_ok=True)
        plan = screen(cfg, plan, roads, folder, workers)
    screened_s = time.perf_counter() - start
    frame = pd.DataFrame(plan)
    key = spec_key(cfg) if cfg.get("expandable") else digest([cfg, digest(plan)])
    ids = set(frame.scenario_id)
    if len(ids) != len(plan):
        raise ValueError("Nonunique scenario")
    if (folder / "manifest.json").exists():
        if json.loads((folder / "manifest.json").read_text())["fingerprint"] != key:
            raise ValueError("Plan changed; use a new output folder")
    else:
        atomic(folder / "config.json", cfg)
        atomic(folder / "scenario_manifest.csv", frame)
        record = dict(created=now(), fingerprint=key, plan_hash=digest(plan))
        atomic(folder / "manifest.json", record)
    del frame
    where, _, bad = scan(folder, key, ids, reuse)
    retry = cfg.get("retry_failed", False)
    todo = [
        r for r in plan if r["scenario_id"] not in where or (retry and where[r["scenario_id"]][1])
    ]
    print(f"{len(where)} recovered, {len(todo)} to run, {len(bad)} bad batches", flush=True)
    batch, done = cfg["batch_size"], 0
    mc_start = time.perf_counter()
    with MemorySampler() as mem, pool(workers) as executor:
        for i in range(0, len(todo), batch):
            part = execute(cfg, todo[i : i + batch], roads, executor)
            save_batch(folder, key, part)
            done += len(part)
            elapsed = time.perf_counter() - mc_start
            print(
                f"{len(where) + done}/{len(plan)} {elapsed:.0f}s ETA "
                f"{(len(todo) - done) * elapsed / done:.0f}s peak {mem.peak_mib:.0f} MiB",
                flush=True,
            )
        mc_s = time.perf_counter() - mc_start
        write_start = time.perf_counter()
        write(folder, key, plan, cfg)
        write_s = time.perf_counter() - write_start
    elapsed = time.perf_counter() - start
    perf = dict(
        workers=workers,
        computed=done,
        seconds=elapsed,
        screening_seconds=screened_s,
        monte_carlo_seconds=mc_s,
        write_seconds=write_s,
        per_second=done / mc_s if done else None,
        peak_tree_mib=mem.peak_mib,
        parent_peak_mib=peak_mib(),
        trials=cfg["samples"],
    )
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest.setdefault("runs", []).append(perf | dict(finished=now()))
    atomic(folder / "manifest.json", manifest)
    return perf


SIZES = ("train", "output_dir", "reuse", "batch_size", "tiers", "retry_failed")


def spec_key(cfg):
    """Fingerprint of everything that defines a row, but not of how many training rows exist."""
    return digest({k: v for k, v in cfg.items() if k not in SIZES})


def scan(folder, key, ids, reuse=()):
    """Per scenario, the valid batch file holding its result (a non-failed one if any)."""
    where, diag, bad = {}, {}, []
    paths = [p for f in (*reuse, folder) for p in sorted((Path(f) / "batches").glob("*.json"))]
    for path in paths:
        try:
            data = read(path)
            rows = data["results"]
            if data["fingerprint"] != key or digest(rows) != data["checksum"]:
                raise ValueError("Invalid batch")
            names = [r["scenario_id"] for r in rows]
            if not names or len(names) != len(set(names)) or not set(names) <= ids:
                raise ValueError("Invalid identifiers")
        except (OSError, KeyError, ValueError, TypeError):
            bad.append(path.name)
            continue
        for r in rows:
            failed = r["metadata"]["quality"] == "failed"
            if r["scenario_id"] not in where or where[r["scenario_id"]][1]:
                where[r["scenario_id"]] = (path, failed)
            diag.update(dict.fromkeys(r["diagnostics"]))
    return where, list(diag), bad


META = (
    "weather_hash",
    "physical_hash",
    "maintenance_events",
    "observations",
    "surface_condition",
    "unsupported",
    "unsupported_reason",
    "preset_mass_kg",
    "preset_clearance_mm",
    "quality",
)


def write(folder, key, plan, cfg, extra_meta=()):
    """Stream the final tables from the batch files, one batch in memory at a time."""
    ids = {r["scenario_id"] for r in plan}
    where, diag_cols, _ = scan(folder, key, ids, [Path(f) for f in cfg.get("reuse", ())])
    missing = ids - where.keys()
    if missing:
        raise ValueError(f"{len(missing)} scenarios have no result")
    by_id = {r["scenario_id"]: r for r in plan}
    meta_cols = [*dict.fromkeys(c for r in plan for c in r), *META, *extra_meta]
    columns = {
        "features": list(schema(cfg)),
        "local": list(LOCAL),
        "diagnostics": diag_cols,
    }
    if cfg.get("speed_profile"):
        columns["kinematics"] = [*GEOMETRY, *KINEMATIC]
    targets = list(TARGETS)
    handles, temps = {}, []

    def append(name, frame):
        path = folder / f"{name}.csv"
        if name not in handles:
            temp = path.with_suffix(".csv.tmp")
            handles[name] = temp.open("w", encoding="utf8")
            temps.append((temp, path))
            frame.to_csv(handles[name], index=False)
        else:
            frame.to_csv(handles[name], index=False, header=False)

    try:
        for path in sorted({p for p, _ in where.values()}):
            rows = [r for r in read(path)["results"] if where[r["scenario_id"]][0] == path]
            sid = [r["scenario_id"] for r in rows]
            meta = pd.DataFrame(
                [clean(by_id[i]) | r["metadata"] for i, r in zip(sid, rows, strict=True)]
            ).reindex(columns=meta_cols)
            append("metadata", meta)
            append("splits", meta[["scenario_id", "road_id", "parent_id", "split"]])
            for name, cols in columns.items():
                t = pd.DataFrame([r.get(name, {}) for r in rows]).reindex(columns=cols)
                t.insert(0, "scenario_id", sid)
                append(name, t)
            t = pd.DataFrame([r.get("targets", {}) for r in rows]).reindex(columns=targets)
            t.insert(0, "scenario_id", sid)
            for split in sorted(set(meta.split)):
                append(f"labels_{split}", t[meta.split.eq(split).to_numpy()])
    finally:
        for h in handles.values():
            h.close()
    for temp, path in temps:
        temp.replace(path)
