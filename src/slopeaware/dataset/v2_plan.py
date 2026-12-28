"""Dataset V2 plans: road and environment strata, cohorts, tiers and split isolation."""

import json

import numpy as np
import pandas as pd

from ..pipeline.model import geometry as window_geometry
from ..pipeline.model import smoothed
from ..simulation.weather import START
from ..terrain.curvature import aligned_intervals
from ..terrain.profile import RoadProfile
from .configuration import digest
from .sampling import COLD, build_road, choose, patches, seed, strata
from .v2_windows import real_road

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
