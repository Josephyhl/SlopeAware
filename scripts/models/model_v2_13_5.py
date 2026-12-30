"""Phase 13.5: a candidate for Model V2 that learns from the app's own simulator (phys-exp2).

    python scripts/models/model_v2_13_5.py data        # the training configurations and labels
    python scripts/models/model_v2_13_5.py needs       # the friction each training row needs
    python scripts/models/model_v2_13_5.py benchmark   # the audit's cases with their true values
    python scripts/models/model_v2_13_5.py tune        # settings, on folds of the training roads
    python scripts/models/model_v2_13_5.py train       # the candidate
    python scripts/models/model_v2_13_5.py report      # against v1.0, on roads neither has seen
    python scripts/models/model_v2_13_5.py fresh       # the same on roads made after every choice
    python scripts/models/model_v2_13_5.py direct      # the simulator without random draws

The training data comes from `slopeaware.dataset.integrated_generation` with
configs/experimental/dataset_phys_exp2_v2.json. The benchmark reuses the cases of
scripts/benchmarks/ice_discrepancy_13_3.py. Results: docs/model_v2_13_5.md.
"""

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import optuna
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.model_selection import GroupKFold
from xgboost import XGBRegressor

from slopeaware.dataset import generation
from slopeaware.dataset import integrated_generation as ig
from slopeaware.dataset.features import FULL_SCHEMA, SPATIAL
from slopeaware.dataset.kinematics import GEOMETRY, KINEMATIC
from slopeaware.dataset.schema import CATEGORIES
from slopeaware.dataset.v2_windows import load_windows
from slopeaware.experimental import integrated, signals, snow_resistance
from slopeaware.experimental import route_simulation as rs
from slopeaware.experimental.friction_need import NAMES, SNOW, along, friction_need
from slopeaware.friction.mixed_surface import contact_indices
from slopeaware.friction.model import friction_profile
from slopeaware.friction.parameters import DIRECTIONS
from slopeaware.friction.tires import TireConfiguration
from slopeaware.ml import frozen
from slopeaware.ml import v2 as ex
from slopeaware.ml.dataset import COLUMNS
from slopeaware.pipeline import model as mi
from slopeaware.research import live_routes
from slopeaware.risk import monte_carlo
from slopeaware.surface.local import COMPACT, CURVES, RUNS, local_features
from slopeaware.vehicle.forces import kmh_to_mps
from slopeaware.vehicle.speed_profile import DRIVERS

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/experimental/dataset_phys_exp2_v2.json"
DATA = ROOT / "data/datasets/phys_exp2_v2"
AUDIT = ROOT / "data/experiments/ice_discrepancy_13_3"
STORE = ROOT / "data/benchmarks/routes"
OUT = ROOT / "data/experiments/model_v2_13_5"
FRESH = ROOT / "data/datasets/phys_exp2_v2_fresh"
MODEL = ROOT / "data/models/model_v2_13_5.json"
REPEATED = (  # say nothing that other inputs do not (Phase 10C.3C)
    "avg_grade_pct",
    "elevation_gain_m",
    "elevation_loss_m",
    "total_abs_heading_change_deg",
    "stop_sign_count",
    "uphill_stop_count",
    "downhill_stop_count",
    "transmission",
)
INPUTS = [
    *NAMES,
    "tire_type",
    "traction_device",
    "vehicle_type",
    "drivetrain",
    "speed_kmh",
    "estimated_surface_temperature_c",
    "asphalt_ratio",
    "gravel_ratio",
    "dirt_ratio",
]
CONTACTS = 12  # equal parts of the draw that decides which of its contacts a mixed surface has
LIGHTS = 8  # runs per window with traffic lights, each with its own red and green ones


# --- inputs -------------------------------------------------------------------------------------


def stopping(surface, red):
    """The surface where the vehicle also stops at the lights that are `red`."""
    stops = sorted({*(surface.stop_locations_m or ()), *red})
    return replace(surface, stop_locations_m=tuple(stops))


def need(vehicle, geometry, profile, surface, states, red, density):
    """`friction_need` of a stretch with `red` lights."""
    surface = stopping(surface, red)
    clearance_mm = rs.config(2000)["presets"][vehicle["vehicle_type"]][1]
    driver = DRIVERS["typical"]
    return friction_need(vehicle, geometry, profile, surface, states, driver, density, clearance_mm)


def row_needs(task):
    """The needs of the training rows of one road, with their lights and their snow density."""
    cfg, rows, road = task
    out = []
    for row in rows:
        prepared = generation.prepare_features(cfg, row, road, features=lambda *_: None)
        _, density = snow_resistance.density_draw(SNOW, row["simulation_seed"])
        red = signals.active(cfg["signals"], row)
        found = need(row, *road[:2], *prepared[2:4], red, density)
        out.append({"scenario_id": row["scenario_id"]} | found)
    return out


def data(args):
    print(ig.generate(ig.load(CONFIG), args.workers))


def needs(args):
    write_needs(ig.load(CONFIG), args.workers)


def write_needs(cfg, workers):
    """needs.csv of a finished dataset."""
    folder = cfg["output_dir"]
    plan, roads = ig.build_plan(cfg | {"screening_cache": [folder]}, OUT, workers)
    rows = {}
    for row in plan:
        rows.setdefault(row["road_id"], []).append(row)
    tasks = [(cfg, found, roads[road]) for road, found in rows.items()]
    with ProcessPoolExecutor(workers) as pool:
        found = [x for part in pool.map(row_needs, tasks, chunksize=8) for x in part]
    pd.DataFrame(found).to_csv(Path(folder) / "needs.csv", index=False)


# --- benchmark ----------------------------------------------------------------------------------


def as_row(case, seed):
    """The parts of a plan row that the simulator reads from a case."""
    return case["vehicle"] | dict(
        road_id=case["unit"], geometry_hash=case["unit"], vehicle_id="v", simulation_seed=seed,
        length_m=float(case["ph"].profile.distance_m[-1]),
        signal_positions=json.dumps(list(case["info"].get("signal_positions_m") or ())),
    )  # fmt: skip


def reds(case, seed):
    """The traffic lights that are red in a simulation with this seed."""
    return signals.active("sig-exp1", as_row(case, seed))


def simulator(task):
    """One case as the app simulates it."""
    case, seed, trials = task
    ph, density = case["ph"], ("typical", rs.DENSITY["typical"])
    cfg = rs.config(2000) | dict(samples=trials, minimum_evaluable=int(0.9 * trials))
    row, road = as_row(case, seed), (ph.geometry, ph.profile, ph.surface, ph.states, ph.end)
    return rs.run_window((cfg, row, *road, density))


def simulated(task):
    """The exceedance of one case, None if the simulator cannot tell."""
    out = simulator(task)
    return out["rates"]["route"] if out["quality"] == "eligible" else None


def described(task):
    """The inputs of one case, by the functions the training data used: one row per seed, which
    decides the traffic lights that are red."""
    case, seeds = task
    ph, v = case["ph"], case["vehicle"]
    x = mi.inputs([(0, ph)], ph.end).drop(columns=["_unknown_state_share", *v]).iloc[0].to_dict()
    x |= v | local_features(ph.surface, ph.profile, ph.geometry, ph.states)
    x |= mi.window_kinematics(ph, v["speed_kmh"], DRIVERS["typical"])
    road = (ph.geometry, ph.profile, ph.surface, ph.states)
    return [x | need(v, *road, reds(case, seed), rs.DENSITY["typical"]) for seed in seeds]


def drawn(rng):
    """A vehicle without a traction device, drawn at random."""
    choices = dict(
        vehicle_type=list(rs.config(500)["presets"]),
        drivetrain=["fwd", "rwd", "awd", "four_wd"],
        tire_type=["summer", "all_season", "all_weather", "winter", "studded_winter"],
        speed_kmh=[10.0, 20.0, 30.0, 40.0],
    )
    v = {k: rng.choice(values).item() for k, values in choices.items()}
    return v | dict(traction_device="none", transmission="automatic")


def recorded(groups):
    """Every window of the recorded routes in the weather recorded with it, with a vehicle each."""
    rng, out = np.random.default_rng(1305), []
    for road, _, views in pd.read_pickle(AUDIT / "replays.pkl"):
        for view in (v for v in views if v.startswith("recorded")):
            for w, ph in views[view]:
                case = dict(set="recorded weather", road=road, group=groups[road], surface=view)
                n, v = len(out), drawn(rng)
                out.append(case | dict(ph=ph, info=w.info, vehicle=v, unit=f"r{n}", seed=n))
    return out


def compared(cases, places=300, vehicles=6):
    """Windows of the audit's controlled surfaces, each with several vehicles."""
    rng = np.random.default_rng(1306)
    found = [c for c in cases if c["set"] == "controlled"]
    chosen = [found[i] for i in rng.choice(len(found), places, replace=False)]
    return [
        c | dict(set="vehicles", unit=f"v{n}", vehicle=drawn(rng))
        for n, c in enumerate(chosen)
        for _ in range(vehicles)
    ]


def benchmark(args):
    """The cases of the ice audit, and every window of the recorded routes in the recorded
    weather, with inputs and true values. None of their roads is used for training."""
    cases, runs = (pd.read_pickle(AUDIT / f"{name}.pkl") for name in ("cases", "runs"))
    cases += recorded({c["road"]: c["group"] for c in cases}) + compared(cases)
    lit = {i for i, c in enumerate(cases) if c["info"].get("signal_positions_m")}
    seeds = [
        [c["seed"] + 10**6 * k for k in range(LIGHTS if i in lit else 1)]
        for i, c in enumerate(cases)
    ]
    # The audit already simulated its cases; those with lights are repeated for their mean.
    todo = [i for i in range(len(cases)) if i in lit or i >= len(runs)]
    tasks = [(cases[i], s, 500 if i in lit else 2000) for i in todo for s in seeds[i]]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(described, zip(cases, seeds), chunksize=32))
        found = np.array(list(pool.map(simulated, tasks, chunksize=16)), float)
    x = pd.DataFrame([r for part in rows for r in part])
    x.index = np.repeat(np.arange(len(cases)), [len(s) for s in seeds])
    y = np.r_[runs.app_route, np.full(len(cases) - len(runs), np.nan)]
    y[todo] = pd.Series(found).groupby(np.repeat(todo, [len(seeds[i]) for i in todo])).mean()
    keys = ("set", "road", "group", "unit", "surface")
    meta = pd.DataFrame([{k: c[k] for k in keys} for c in cases]).assign(y=y)
    meta["v1"] = frozen_values(x[~x.index.duplicated()])
    pd.to_pickle((x, meta), OUT / "benchmark.pkl")
    print(meta.groupby("set").y.agg(["size", "count", "mean"]))
    print("same as the audit:", np.allclose(meta.v1[: len(runs)], runs.model))


def frozen_values(x):
    predictor, _, _ = frozen.release()
    return predictor.predict_batch(x[[*COLUMNS, *SPATIAL]]).prediction_clipped.to_numpy()


# --- training -----------------------------------------------------------------------------------


def old_inputs():
    """The 117 inputs of Phase 10C.3C, for comparison."""
    _, _, used = ex.release_spec()
    every = (*used, *COMPACT, *CURVES, *RUNS, *GEOMETRY, *KINEMATIC)
    return [c for c in every if c not in (*ex.DYNAMIC_DROPPED, *REPEATED) and "30m" not in c]


def load(split, folder=DATA):
    """Eligible rows without the windows that share road with a benchmark route."""
    meta = pd.read_csv(folder / "metadata.csv", index_col="scenario_id", low_memory=False)
    keep = meta.quality.eq("eligible") & meta.split.eq(split) & ~meta.geometry_id.isin(near())
    m = meta[keep]
    f, k, local, needed = (
        pd.read_csv(folder / f"{name}.csv", index_col="scenario_id").loc[m.index]
        for name in ("features", "kinematics", "local", "needs")
    )
    x = ex.model_inputs(f[list(FULL_SCHEMA)]).join([local, k, needed])
    y = pd.read_csv(folder / f"labels_{split}.csv", index_col="scenario_id").loc[m.index, ex.TARGET]
    return x, y, m.assign(group=np.where(m.source.eq("real"), m.region.astype(str), m.road_id))


def matrix(x, columns):
    """The model's table: numbers, NaN where a value is missing, and categories."""
    kinds = {c: "category" if c in CATEGORIES else float for c in columns}
    return x[columns].astype(kinds)


def fit(x, y, columns, params, **kw):
    model = XGBRegressor(
        objective="reg:logistic", enable_categorical=True, random_state=0, n_jobs=6, **params
    )
    return model.fit(matrix(x, columns), y, **kw)


def predict(model, x, columns):
    """The exceedance of every case: the mean over the rows it has."""
    p = np.clip(model.predict(matrix(x, columns)), 0, 1)
    return pd.Series(p, x.index).groupby(level=0, sort=False).mean()


def tune(args):
    """The settings with the smallest error on folds of whole training roads."""
    x, y, m = load("train")
    folds = list(GroupKFold(3).split(x, groups=m.group))
    release, _, _ = ex.release_spec()

    def error(trial):
        params = dict(
            max_depth=trial.suggest_int("max_depth", 7, 14),
            learning_rate=trial.suggest_float("learning_rate", 0.02, 0.15, log=True),
            min_child_weight=trial.suggest_float("min_child_weight", 0.1, 10, log=True),
            subsample=trial.suggest_float("subsample", 0.5, 1),
            colsample_bynode=trial.suggest_float("colsample_bynode", 0.3, 1),
            reg_lambda=trial.suggest_float("reg_lambda", 0.01, 10, log=True),
            max_bin=trial.suggest_categorical("max_bin", [256, 1024]),
        )
        errors, trees = [], []
        for n, (a, b) in enumerate(folds):
            held = x.iloc[b], y.iloc[b]
            model = fit(
                x.iloc[a], y.iloc[a], INPUTS,
                params | dict(n_estimators=4000, early_stopping_rounds=50),
                eval_set=[(matrix(held[0], INPUTS), held[1])], verbose=False,
            )  # fmt: skip
            errors.append((predict(model, held[0], INPUTS) - held[1]).abs().mean())
            trees.append(model.best_iteration + 1)
            trial.report(np.mean(errors), n)
            if trial.should_prune():
                raise optuna.TrialPruned
        trial.set_user_attr("n_estimators", round(np.mean(trees)))
        return np.mean(errors)

    study = optuna.create_study(
        sampler=optuna.samplers.TPESampler(seed=0),
        pruner=optuna.pruners.MedianPruner(n_startup_trials=5),
    )
    known = ("max_depth", "learning_rate", "min_child_weight", "subsample", "reg_lambda")
    study.enqueue_trial({k: release[k] for k in known} | dict(colsample_bynode=1.0, max_bin=256))
    study.optimize(error, n_trials=args.trials)
    best = study.best_trial
    (OUT / "params.json").write_text(json.dumps(best.params | best.user_attrs, indent=1))
    study.trials_dataframe().to_csv(OUT / "trials.csv", index=False)
    print(best.value, best.params | best.user_attrs)


def train(args):
    """The candidate, and two steps on the way to it for comparison."""
    x, y, _ = load("train")
    held, _, _ = load("validation")
    cases, meta = pd.read_pickle(OUT / "benchmark.pkl")
    release, _, _ = ex.release_spec()
    tuned = json.loads((OUT / "params.json").read_text())
    found = {"v1.0": (frozen_values(held), meta.v1.to_numpy())}
    for name, columns, params in (
        ("new labels", old_inputs(), release),
        ("new inputs", INPUTS, release),
        ("candidate", INPUTS, tuned),
    ):
        model = fit(x, y, columns, params)
        found[name] = [predict(model, data, columns).to_numpy() for data in (held, cases)]
    model.save_model(MODEL)
    pd.to_pickle(found, OUT / "predictions.pkl")


def compare(title, truth, values, groups):
    """Print the errors of every model, and of the last one against the others."""
    table = pd.DataFrame({k: ex.metrics(truth, v) for k, v in values.items()}).T
    last = [*values][-1]
    pairs = [(last, k) for k in values if k != last]
    spread = ex.bootstrap(truth, values, groups, pairs).set_index("model")
    print(f"\n## {title}\n\n{table.round(4).to_string()}\n\n{spread.round(4).to_string()}")


def report(args):
    """Every model against phys-exp2: on validation roads, and on the benchmark by group."""
    found = pd.read_pickle(OUT / "predictions.pkl")
    x, y, m = load("validation")
    cases, meta = pd.read_pickle(OUT / "benchmark.pkl")
    vehicle = cases[~cases.index.duplicated()][["tire_type", "traction_device"]]
    meta = meta.join(vehicle)
    known = meta.y.notna()
    for title, truth, groups, n in (
        ("Validation roads", y, m.group, 0),
        ("Benchmark", meta.y[known], meta.group[known], 1),
    ):
        compare(title, truth, {k: v[1][known] if n else v[0] for k, v in found.items()}, groups)
    errors = pd.DataFrame({k: np.abs(v[1] - meta.y) for k, v in found.items()})[known]
    pairs = meta.assign(sim=meta.y, **{k: v[1] for k, v in found.items()})
    pairs = pairs[known & meta.set.eq("vehicles")]
    order = pd.DataFrame({k: ex.ordering(pairs, k, "unit") for k in found}, ["share", "pairs"])
    print(f"\n## Pairs of vehicles on one road in the simulator's order\n\n{order.round(3)}")
    runs = pd.read_pickle(AUDIT / "runs.pkl")
    own = (runs.model - runs.train_route).abs().mean()
    print(f"\nv1.0 against the simulator it was trained on, on the audit's cases: {own:.3f}")
    for by in ("set", "surface", "tire_type", "traction_device"):
        mean = errors.groupby(meta[by][known]).mean()
        print(f"\n## Benchmark by {by}\n\n{mean.assign(n=meta[by][known].value_counts()).round(3)}")


def fresh(args):
    """The finished candidate on the validation plan drawn again with another seed: new generated
    roads, and new weather and vehicles on the recorded ones. No choice was made with these."""
    cfg = ig.load(CONFIG)
    none = dict(synthetic_roads=0, real_configurations=0)
    tiers = [t | dict(train=none) for t in cfg["tiers"]]
    cfg |= dict(seed=2050, output_dir=str(FRESH), train=none, tiers=tiers)
    ig.generate(cfg, args.workers)
    write_needs(cfg, args.workers)
    x, y, m = load("validation", FRESH)
    model = XGBRegressor(enable_categorical=True)
    model.load_model(MODEL)
    found = {"v1.0": frozen_values(x), "candidate": predict(model, x, INPUTS).to_numpy()}
    for source, rows in m.groupby("source"):
        at = m.index.get_indexer(rows.index)
        compare(source, y.iloc[at], {k: v[at] for k, v in found.items()}, rows.group)


def calculated(case):
    """What the simulator reports for a case, without random draws: the share of the grip range in
    which each limit is exceeded, and the mean length of road over any limit, for each contact that
    mixed surfaces can have. Every assumption but the grip has its central value. NaN where missing
    friction data could change the result."""
    ph, v = case["ph"], case["vehicle"]
    surface = stopping(ph.surface, reds(case, case["seed"]))
    speed = kmh_to_mps(v["speed_kmh"])
    tire = TireConfiguration(v["tire_type"], v["traction_device"])
    names, density, cfg = integrated.PHYSICS["phys-exp2"], rs.DENSITY["typical"], rs.config(500)
    physics = integrated.extend(monte_carlo.Physics(), names, SimpleNamespace(**v), density, {})
    registry = physics.registry(cfg["friction_registry"])
    given = dict(mode="synthetic", registry=registry, speed_mps=speed)
    sections = friction_profile(case["unit"], surface, ph.states, tire, ph.end, **given)
    contacts = [physics.contacts(s, speed, "equal", None, registry) for s in sections]
    road = (ph.geometry, ph.profile, surface, [s.state for s in sections])
    n = along(v, *road, DRIVERS["typical"], density, cfg["presets"][v["vehicle_type"]][1])

    ranks = (np.arange(CONTACTS) + 0.5) / CONTACTS if any(contacts) else np.array([0.5])
    chosen = np.array(
        [
            [c[i].estimate for i in contact_indices(c, ranks)] if c else [s.estimate] * len(ranks)
            for s, c in zip(sections, contacts)
        ]
    ).T
    low, high = (
        np.array([[[getattr(getattr(e, d), edge) for e in row] for row in chosen]
                  for d in DIRECTIONS], float)
        for edge in ("lower_bound", "upper_bound")
    )  # fmt: skip
    there, wide = n["at"], high - low

    def share(need, direction, at=there):
        """The part of the grip range below the need, at every place."""
        return np.clip((need - low[direction][:, at]) / wide[direction][:, at], 0, 1)

    under, over = np.zeros_like(low[0][:, there]), np.ones_like(low[0][:, there])
    for _ in range(12):  # combined grip has no closed form: halve the range that holds the answer
        middle = (under + over) / 2
        drive, brake, side = low[:, :, there] + wide[:, :, there] * middle
        exceeded = np.hypot(n["drive"] / drive + n["slow"] / brake, n["side"] / side) > 1
        under, over = np.where(exceeded, middle, under), np.where(exceeded, over, middle)
    shares = {
        "traction": share(n["drive"], 0),
        "braking": share(n["brake"], 1),
        "cornering": share(n["side"], 2),
        "combined": np.where(np.isnan(drive), np.nan, under.round(3)),
    }
    anywhere = np.max([*shares.values()], axis=0)
    shares["hill_start"] = share(n["start"], 0, n["at_stop"])
    shares["route"] = np.hstack([anywhere, shares["hill_start"]])

    def rate(x):
        worst = np.max(x, axis=1, initial=0, where=~np.isnan(x))
        return np.where(np.isnan(x).any(1) & (worst < 1), np.nan, worst)

    return {k: rate(x) for k, x in shares.items()} | {"exceeded_m": anywhere @ n["length"]}


def direct(args):
    """How close `calculated` comes to every result of the simulator, on single windows and on
    whole routes, and how long both take."""
    cases, rng = pd.read_pickle(AUDIT / "cases.pkl")[::7], np.random.default_rng(1307)
    single, routes = len(cases), []
    for n, (_, _, views) in enumerate(pd.read_pickle(AUDIT / "replays.pkl")):
        for windows in [*views.values()] * 3:
            route = dict(vehicle=drawn(rng), seed=len(routes))
            routes.append(range(len(cases), len(cases) + len(windows)))
            cases += [
                route | dict(ph=ph, info=w.info, unit=f"{n}-{i}")
                for i, (w, ph) in enumerate(windows)
            ]
    start = time.perf_counter()
    found = [calculated(c) for c in cases]
    print(f"{1000 * (time.perf_counter() - start) / len(cases):.1f} ms per window")
    with ProcessPoolExecutor(args.workers) as pool:
        runs = list(pool.map(simulator, [(c, c["seed"], 2000) for c in cases], chunksize=8))

    mine = pd.DataFrame([{k: np.mean(x) for k, x in f.items()} for f in found])
    truth = pd.DataFrame([r["rates"] | {"exceeded_m": r["exceeded_m"]} for r in runs]).astype(float)
    truth = truth[mine.columns].where(pd.Series([r["quality"] == "eligible" for r in runs]))
    print(f"without a value: {mine.route.isna().sum()}, simulator {truth.route.isna().sum()}")
    lit = pd.Series([bool(c["info"].get("signal_positions_m")) for c in cases])
    usable = mine.route.notna() & truth.route.notna()
    whole = []
    for route in routes:  # exceeded in a trial, or at a level of grip, if any window is
        used = [i for i in route if usable[i]]
        if used:
            levels = [np.broadcast_to(found[i]["route"], CONTACTS) for i in used]
            simulated = rs._route([(None, runs[i]) for i in used], 2000)["route"]["rate"]
            whole.append((np.max(levels, axis=0).mean(), simulated))
    whole = pd.DataFrame(whole, columns=["mine", "truth"])
    for name, a, b in (
        ("single windows", mine[:single], truth[:single]),
        ("windows with lights", mine[lit], truth[lit]),
        ("whole routes", whole[["mine"]], whole[["truth"]].set_axis(["mine"], axis=1)),
    ):
        table = (a - b).abs().describe().T[["count", "mean", "max"]]
        rates = b.drop(columns="exceeded_m", errors="ignore")
        table["random error"] = (0.8 * np.sqrt(rates * (1 - rates) / 2000)).mean()  # simulator's
        print(f"\n## {name}\n\n{table.round(4).to_string()}")
    print(f"\nroutes neither 0 nor 1: {whole.truth.between(0.01, 0.99).sum()}")
    for trials in (500, 2000):
        start = time.perf_counter()
        for c in cases[:single:15]:
            simulator((c, c["seed"], trials))
        took = 1000 * (time.perf_counter() - start) / len(cases[:single:15])
        print(f"{took:.1f} ms, {trials} trials")


def near(limit_m=15.0):
    """Training windows that come within `limit_m` of a road of the benchmark routes."""
    path = OUT / "near.json"
    if path.exists():
        return json.loads(path.read_text())
    scale = 6371e3 * np.pi / 180 * np.array([1.0, np.cos(np.radians(43.0))])
    points = [m["source"]["points"] for m in live_routes.routes(None).values()]
    tracks = [json.loads(p.read_text()) for p in STORE.glob("*/route.json")]
    roads = [np.c_[p.lat, p.lon] for p in points] + [np.c_[t["lat"], t["lon"]] for t in tracks]
    roads = [densified(r * scale) for r in roads]
    tree = cKDTree(np.concatenate(roads))
    cfg = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    out = []
    for tag, tier in (("", cfg), *((f"{t['name']}-", t) for t in cfg["tiers"])):
        for w in load_windows([ROOT / f for f in tier["real_folders"]], True):
            at = np.c_[w["lat"], w["lon"]] * scale
            if np.isfinite(tree.query(at, distance_upper_bound=limit_m)[0]).any():
                out.append(tag + w["id"])
    path.write_text(json.dumps(out))
    return out


def densified(p, step_m=10.0):
    """The points of a line, at most `step_m` apart."""
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    at = np.arange(0, d[-1], step_m)
    return np.c_[np.interp(at, d, p[:, 0]), np.interp(at, d, p[:, 1])]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument(
        "step",
        choices=("data", "needs", "benchmark", "tune", "train", "report", "fresh", "direct"),
    )
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--trials", type=int, default=40, help="settings tried by tune")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    globals()[args.step](args)


if __name__ == "__main__":
    main()
