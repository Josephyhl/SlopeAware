"""Phase 13.3: why the frozen model, its training simulator and phys-exp2 disagree on icy roads.

One road window with one surface and one vehicle is a case. Every case goes through the frozen
model, the simulator that labelled its training data and phys-exp2, with the same geometry,
surface state, vehicle, seed and trials. phys-exp2 is the training simulator with seven parts
replaced (PARTS), so runs with some of them replaced show what each part does.

  routes      recorded routes with their recorded weather, and with an icy and a mixed spell
  controlled  recorded and generated roads under fixed surfaces, every surface on every road
  generated   new scenarios of the training data's own generator (another seed)

    python scripts/benchmarks/ice_discrepancy_13_3.py replay    # recorded routes, offline
    python scripts/benchmarks/ice_discrepancy_13_3.py prepare   # cases
    python scripts/benchmarks/ice_discrepancy_13_3.py run       # model and simulators
    python scripts/benchmarks/ice_discrepancy_13_3.py ablate    # exact attribution to the parts
    python scripts/benchmarks/ice_discrepancy_13_3.py report    # tables of the report

Results: docs/ice_discrepancy_13_3.md. Nothing here is compared with real driving.
"""

import argparse
import json
import shutil
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import combinations, product
from math import factorial
from pathlib import Path

import numpy as np
import pandas as pd
import route_performance as bench

from slopeaware.dataset import generation, sampling
from slopeaware.experimental import route_simulation as rs
from slopeaware.ml import frozen
from slopeaware.pipeline import Context
from slopeaware.pipeline import model as mi
from slopeaware.pipeline.section_estimates import assessed
from slopeaware.pipeline.segmented import analyze_route
from slopeaware.research import live_routes
from slopeaware.roads.surface import SurfaceMaterial

OUT = bench.ROOT / "data/experiments/ice_discrepancy_13_3"
SEED, TRIALS, WORKERS = 1303, 2000, 6
PARTS = {
    "ice friction": {"ice_friction": "ice-exp1.1"},
    "contact rules": {"label_rules": "v3-exp1"},
    "vehicle dynamics": {"vehicle_dynamics": "dyn-exp1"},
    "snow resistance": {"snow_resistance": "snow-exp2"},
    "materials": {"friction_registry": "unpaved-v2-evidence", "material_map": "map-exp1"},
    "traffic signals": {"signals": "sig-exp1"},
    "speed profile": {"speed_profile": "typical"},
}
STEADY = tuple(k for k in PARTS if k != "speed profile")
METHODS = {"train": (), "steady": STEADY, "app": tuple(PARTS)}  # steady: the app's at steady speed
TYPES = ("sedan", "hatchback", "crossover", "suv", "pickup", "van")
DRIVES = ("fwd", "rwd", "awd", "four_wd")
TIRES = ("summer", "all_season", "all_weather", "winter", "studded_winter")
DEVICES = ("snow_chains", "snow_socks")
SPEEDS = (10.0, 20.0, 30.0, 40.0)
KINDS = ("route", "traction", "braking", "cornering", "combined", "hill_start", "no_finite_stop")


# --- cases -----------------------------------------------------------------------------------


def vehicles(rng, n, device=None):
    """n vehicles with every type, drivetrain, tire (or device) and speed equally often."""

    def cycle(values):
        return rng.permutation(np.resize(np.array(values, dtype=object), n))

    fit = [(t, "none") for t in TIRES] + [("all_season", d) for d in DEVICES]
    if device is not None:
        fit = [x for x in fit if x[1] == device]
    fits = [fit[i] for i in cycle(range(len(fit)))]
    columns = zip(cycle(TYPES), cycle(DRIVES), fits, cycle(SPEEDS), strict=True)
    return [
        dict(vehicle_type=a, drivetrain=b, tire_type=t, traction_device=d,
             transmission="automatic", speed_kmh=v)
        for a, b, (t, d), v in columns
    ]  # fmt: skip


def replayed(task):
    """The squares a recorded route runs through, and its windows by weather and provider."""
    name, weather = task
    cache = tempfile.mkdtemp(prefix="ice-13-3-")
    try:
        client, meta = bench.replay(name, cache, condition=weather)
        res = analyze_route(
            Context(client=client, dem_cache=Path(cache) / "dem", weather_max_age_s=1e9),
            meta["lat"], meta["lon"], meta["departure"], meta["duration_s"], now=meta["now"],
            mode=meta.get("mode", "full"), last_km=meta.get("last_mile_km", 5),
        )  # fmt: skip
    finally:
        shutil.rmtree(cache)
    if res["errors"]:
        raise RuntimeError(f"{name}: {res['errors']}")
    squares = {c for p in res["model_inputs"] for c in cells(p["inputs"]["source"])}
    providers = ("open_meteo", "nws") if weather is None else ("open_meteo",)
    return name, squares, {
        f"{weather or 'recorded'}, {p}": list(route_windows(res, p, "none")) for p in providers
    }  # fmt: skip


def cells(source):
    """The 30 m squares a road runs through, to find roads that two routes share."""
    p = source["points"]
    return set(zip(np.round(np.asarray(p.lat) * 3700), np.round(np.asarray(p.lon) * 2700)))


def shared_roads(places):
    """route -> group: routes with more than about 300 m of road in common are one group."""
    group = {name: name for name in places}
    for a, b in combinations(places, 2):
        if len(places[a] & places[b]) > 10:
            old, new = group[b], group[a]
            group = {k: new if g == old else g for k, g in group.items()}
    return group


def route_windows(res, provider, scenario):
    """(window in route distance, its physical inputs) of every assessed window."""
    parts = res["model_inputs"]
    shown, _ = assessed(parts, res["sections"]["distance_m"])
    for p, wins in zip(parts, shown):
        src = p["inputs"]["source"]
        own = {w.index: w for w in p["inputs"]["windows"]}
        items = mi.physical(src["points"], src["frame"], src["z"], [own[w.index] for w in wins],
                            src["units"], p["inputs"]["departure"], src["events"])  # fmt: skip
        found = {k[3]: ph for k, ph in items if k[:3] == (provider, scenario, mi.SMOOTHING_M[0])}
        yield from ((w, found[w.index]) for w in wins if w.index in found)


def icy(ph):
    return any(s.ice_swe_mm >= s.parameters.threshold_mm for s in ph.states.values())


def generated(roads, seed=SEED):
    """New roads and scenarios of the large_v1 generator: (plan row, Physical)."""
    cfg = json.loads((bench.ROOT / "configs/dataset_large_v1.json").read_text())
    cfg |= dict(name="ice-13-3", roads=roads, configurations=5 * roads, seed=seed)
    rows, geometry = sampling.make_plan(cfg)
    return cfg, rows, geometry


def scenario(task):
    cfg, row, road = task
    _, end, surface, states, _, _ = generation.prepare_features(cfg, row, road)
    weather, _, _ = sampling.weather_history(row, cfg)
    return row, mi.Physical(road[0], road[1], surface, states, weather, end, 0.0)


def road_info(ph):
    """What `frozen.check` asks about a window's road, for roads without a source."""
    length = ph.surface.road_length_m
    share = {}
    for i in ph.surface.intervals:
        m = i.surface_material.value
        share[m] = share.get(m, 0) + (i.end_distance_m - i.start_distance_m) / length
    other = {m for m in share if m not in mi.TRAINED_MATERIALS | {"unknown"}}
    return dict(
        unknown_material_share=share.get("unknown", 0.0),
        untrained_material_share=sum(share[m] for m in other),
        untrained_materials=sorted(other), traffic_signals=0, signal_positions_m=(),
    )  # fmt: skip


def on(ph, material):
    """The same road, of one material and never plowed, salted or sanded."""
    bare = mi.observation("none", ph.end, None)
    parts = tuple(
        replace(i, surface_material=SurfaceMaterial(material), observation=bare, history=())
        for i in ph.surface.intervals
    )
    return replace(ph, surface=replace(ph.surface, intervals=parts), unknown_state_share=0.0)


def under(ph, state, share=1.0, rng=None, rest=None):
    """The road under `state`, or with it on 50 m patches over `share` of its length."""
    if share == 1.0:
        return replace(ph, states={i.start_distance_m: state for i in ph.surface.intervals})
    parts = []
    for i in ph.surface.intervals:
        a, b = i.start_distance_m, i.end_distance_m
        cuts = np.linspace(a, b, max(2, int(np.ceil((b - a) / 50)) + 1))
        parts += [replace(i, start_distance_m=float(p), end_distance_m=float(q))
                  for p, q in zip(cuts, cuts[1:])]  # fmt: skip
    chosen = set(rng.permutation(len(parts))[: max(1, round(share * len(parts)))])
    states = {p.start_distance_m: state if n in chosen else rest for n, p in enumerate(parts)}
    return replace(ph, surface=replace(ph.surface, intervals=tuple(parts)), states=states)


def surfaces(ph, rng):
    """name -> the road under it. Ice thickness is varied for the model only (THICKNESS_MM)."""
    t = ph.end

    def ice(temperature=-5.0):
        return replace(rs.manual_state({"condition": "ice"}, t), surface_temperature_c=temperature)

    def fresh(cm, ice_mm=0.0):
        spec = dict(condition="fresh_snow", density_kg_m3=125.0, depth_cm=cm)
        return replace(rs.manual_state(spec, t), ice_swe_mm=ice_mm)

    packed = rs.manual_state({"condition": "packed_snow"}, t)
    dry = replace(rs.manual_state({"condition": "dry"}, t), surface_temperature_c=-5.0)
    full = {
        "bare ice, -12 °C": ice(-12.0),
        "bare ice, -5 °C": ice(),
        "bare ice, -2 °C": ice(-2.0),
        "bare ice, -0.5 °C": ice(-0.5),
        "wet ice, 0 °C": rs.manual_state({"condition": "wet_ice"}, t),
        "3 cm snow on ice": fresh(3.0, 1.0),
        "10 cm snow on ice": fresh(10.0, 1.0),
        "packed snow on ice": replace(packed, ice_swe_mm=1.0),
        "dry": dry,
        "5 cm snow": fresh(5.0),
        "packed snow": packed,
    }
    out = {name: under(ph, s) for name, s in full.items()}
    for share in (0.25, 0.5, 0.75):
        out[f"bare ice on {share:.0%}"] = under(ph, ice(), share, rng, dry)
    return out


THICKNESS_MM = (0.3, 3.0, 10.0)  # water equivalent, beside the 1 mm of every surface above


def shape(ph):
    """Steepest climb and descent (%) and largest curvature of a window."""
    g = mi.interval_grades(ph.profile)
    k = np.abs(mi.point_curvature(ph.geometry)).max()
    return max(0.0, g.max()), max(0.0, -g.min()), float(k)


def spread_over(items, n, rng):
    """Up to n of (road, info, Physical), spread over bands of the steepest grade."""
    band = np.digitize([max(shape(ph)[:2]) for _, _, ph in items], (3, 6, 10, 15))
    order = rng.permutation(len(items))
    rank = np.empty(len(items), int)
    for b in set(band):
        mine = [i for i in order if band[i] == b]
        rank[mine] = range(len(mine))
    return [items[i] for i in sorted(order, key=lambda i: rank[i])[:n]]


def judgeable(items):
    """The (road, info, Physical) whose road alone does not keep the model from a value."""
    states = [
        under(on(ph, "asphalt"), rs.manual_state({"condition": "packed_snow"}, ph.end))
        for _, _, ph in items
    ]
    x = pd.concat([mi.inputs([(0, ph)], ph.end) for ph in states]).to_dict("records")
    dom = frozen.domain()
    ok = [frozen.check(r, i | dict(unknown_material_share=0, untrained_material_share=0), dom)[0]
          not in frozen.BLOCKING for r, (_, i, _) in zip(x, items)]  # fmt: skip
    return [item for item, good in zip(items, ok) if good]


def replay(args):
    names = [p.parent.name for p in (bench.STORE / "routes").glob("*/route.json")]
    names.sort(key=lambda n: -int(n.rsplit("_", 1)[1]))  # the longest first
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(WORKERS) as pool:
        jobs = [(n, weather) for n in names for weather in (None, "ice", "mixed")]
        pd.to_pickle(list(pool.map(replayed, jobs)), OUT / "replays.pkl")


def prepare(args):
    rng = np.random.default_rng(SEED)
    cases, places, pools = [], {}, {}

    def add(kind, road, surface, ph, info, vehicle, unit):
        cases.append(dict(set=kind, road=road, surface=surface, ph=ph, info=info,
                          vehicle=vehicle, unit=unit))  # fmt: skip

    with ProcessPoolExecutor(WORKERS) as pool:
        for name, squares, views in pd.read_pickle(OUT / "replays.pkl"):
            for view, found in views.items():
                if view == "recorded, open_meteo":
                    places[name] = squares
                    pools[name] = [(name, w.info, ph) for w, ph in found]
                ours = [(w, ph) for w, ph in found if icy(ph)]
                print(name, view, len(found), "windows,", len(ours), "icy", flush=True)
                for device in ("none", *DEVICES):
                    for (w, ph), v in zip(ours, vehicles(rng, len(ours), device)):
                        add("routes", name, view, ph, w.info, v, f"{name} {w.start_m:.0f}")

        for name, m in live_routes.routes(pool).items():
            wins, found = live_routes.physicals(m)
            info = {w.index: w.info for w in wins}
            places[name] = cells(m["source"])
            pools[name] = [(name, info[w], ph) for (s, w), ph in found.items() if s == "none"]

        group = shared_roads(places)
        by_group = {}
        for name, items in pools.items():
            by_group.setdefault(group[name], []).extend(items)
        cfg, rows, geometry = generated(args.roads)
        jobs = [(cfg, r, geometry[r["road_id"]]) for r in rows]
        made = list(pool.map(scenario, jobs, chunksize=20))

    known = [
        (r, ph) for r, ph in made
        if all(None not in (s.ice_swe_mm, s.fresh_snow_swe_mm) for s in ph.states.values())
        and len(ph.states) == len(ph.surface.intervals)
    ]  # fmt: skip
    for n, (r, ph) in enumerate(known):
        if icy(ph) or n % 5 == 0:
            v = {k: r[k] for k in rs.VEHICLE_KEYS} | {"speed_kmh": float(r["speed_kmh"])}
            add("generated", r["road_id"], "as generated", ph, road_info(ph), v, r["scenario_id"])

    chosen = []
    for items in by_group.values():
        chosen += spread_over(judgeable(items), args.windows, rng)
    first = {r["road_id"]: (r["road_id"], road_info(ph), ph) for r, ph in reversed(known)}
    chosen += spread_over(judgeable(list(first.values())), args.synthetic, rng)
    materials = rng.permutation(np.resize(["asphalt"] * 4 + ["gravel", "dirt"], len(chosen)))
    for n, ((road, info, ph), material, v) in enumerate(
        zip(chosen, materials, vehicles(rng, len(chosen)), strict=True)
    ):
        ph = on(ph, str(material))
        info = road_info(ph) | {k: info[k] for k in ("traffic_signals", "signal_positions_m")}
        for surface, p in surfaces(ph, rng).items():
            add("controlled", road, surface, p, info, v, f"c{n}")

    seeds = {u: SEED * 1000 + n for n, u in enumerate(dict.fromkeys(c["unit"] for c in cases))}
    for c in cases:
        c["seed"], c["group"] = seeds[c["unit"]], group.get(c["road"], c["road"])
    pd.to_pickle(cases, OUT / "cases.pkl")
    print(pd.Series([c["set"] for c in cases]).value_counts().to_dict(), "cases;",
          len(set(group.values())), "groups of recorded routes")  # fmt: skip


# --- the three methods -------------------------------------------------------------------------


def simulated(task):
    """The rates of one case with some PARTS of the training simulator replaced by phys-exp2's."""
    case, parts, seed, trials = task
    cfg = rs.config(2000) | dict.fromkeys(rs.integrated.NAMES, "v2")
    cfg |= dict(speed_profile=None, friction_registry="v1", samples=trials,
                minimum_evaluable=int(0.9 * trials))  # fmt: skip
    for p in parts:
        cfg |= PARTS[p]
    ph = case["ph"]
    row = case["vehicle"] | dict(
        road_id=case["unit"], geometry_hash=case["unit"], vehicle_id="v", simulation_seed=seed,
        length_m=float(ph.profile.distance_m[-1]),
        signal_positions=json.dumps(list(case["info"].get("signal_positions_m") or ())),
    )  # fmt: skip
    out = rs.run_window(
        (cfg, row, ph.geometry, ph.profile, ph.surface, ph.states, ph.end,
         ("typical", rs.DENSITY["typical"]))
    )  # fmt: skip
    ok = out["quality"] == "eligible"
    return {k: out["rates"][k] if ok else None for k in KINDS}


def run(args):
    start = time.perf_counter()
    cases = pd.read_pickle(OUT / "cases.pkl")
    predictor, _, _ = frozen.release()
    dom = frozen.domain()

    def features(phs):
        return pd.concat([mi.inputs([(0, ph)], ph.end) for ph in phs], ignore_index=True)

    def predict(x):
        v = pd.DataFrame([c["vehicle"] for c in own])
        x = pd.concat([x.drop(columns=["_unknown_state_share", *v]), v], axis=1)
        return predictor.predict_batch(x).prediction_clipped.to_numpy()

    own = cases
    x = features(c["ph"] for c in cases)
    rows = []
    for c, r, value in zip(cases, x.to_dict("records"), predict(x), strict=True):
        status, reasons = frozen.check(r, c["info"], dom)
        extra = frozen.vehicle_check(c["vehicle"], r, dom)
        up, down, curve = shape(c["ph"])
        keys = ("set", "road", "group", "unit", "surface")
        rows.append({k: c[k] for k in keys} | c["vehicle"] | {
            "model": float(value), "status": frozen.worst([status, *(s for s, _ in extra)]),
            "why": "; ".join([q["message"] for q in reasons if q["status"] in frozen.BLOCKING]
                             + [m for _, m in extra]),
            "climb": up, "descent": down, "curvature": curve,
            "material": max(("asphalt", "gravel", "dirt"), key=lambda m: r[f"{m}_ratio"]),
            "signals": len(c["info"].get("signal_positions_m") or ()),
            "ice_mm": r["estimated_ice_thickness_mm"], "water_mm": r["estimated_water_mm"],
            "temperature": r["estimated_surface_temperature_c"],
            "icy": r["estimated_icy_ratio"], "snow": r["estimated_snow_covered_ratio"],
            "snow_cm": r["estimated_snow_depth_cm"], "stops": r["stop_sign_count"],
        })  # fmt: skip
    d = pd.DataFrame(rows)

    # The same bare ice, thinner and thicker. No simulator uses the thickness.
    own = [c for c in cases if c["surface"] == "bare ice, -5 °C"]
    for mm in THICKNESS_MM:
        states = [
            replace(c["ph"], states={k: replace(s, ice_swe_mm=mm)
                                     for k, s in c["ph"].states.items()})
            for c in own
        ]  # fmt: skip
        d.loc[d.surface == "bare ice, -5 °C", f"model_{mm:g}mm"] = predict(features(states))
    print(f"{len(d)} model values", round(time.perf_counter() - start), "s", flush=True)

    tasks = [(c, parts, c["seed"], TRIALS) for c in cases for parts in METHODS.values()]
    again = [i for i, c in enumerate(cases) if c["surface"] in ("bare ice, -5 °C", "wet ice, 0 °C")]
    tasks += [(cases[i], METHODS[m], cases[i]["seed"] + 10**6, TRIALS)
              for i in again for m in ("train", "app")]  # fmt: skip
    with ProcessPoolExecutor(WORKERS) as pool:
        found = list(pool.map(simulated, tasks, chunksize=8))
        # The training simulator as Phase 10B calls it must give the same rates.
        some = [c for c in cases if c["set"] != "generated"][:: max(1, len(cases) // 60)]
        old = [("w", c["ph"], tuple(c["vehicle"][k] for k in live_routes.KEYS), c["seed"], TRIALS)
               for c in some]  # fmt: skip
        old = list(pool.map(live_routes.simulate_rate, old))
        new = list(pool.map(simulated, [(c, (), c["seed"], TRIALS) for c in some]))
    same = [o["sim_eligible"] == (n["route"] is not None)
            and (n["route"] is None or abs(o["sim"] - n["route"]) < 1e-4)
            for o, n in zip(old, new, strict=True)]  # fmt: skip
    print(f"training simulator reproduced on {sum(same)} of {len(same)} cases")
    first = pd.DataFrame(found[: 3 * len(cases)]).astype(float)
    for n, m in enumerate(METHODS):
        d[[f"{m}_{k}" for k in KINDS]] = first.iloc[n::3].to_numpy()
    second = [r["route"] for r in found[3 * len(cases) :]]
    d.loc[again, "train_again"], d.loc[again, "app_again"] = second[::2], second[1::2]
    d.to_pickle(OUT / "runs.pkl")
    print(f"{len(tasks)} simulations", round(time.perf_counter() - start), "s")
    if not all(same):
        raise SystemExit("The training simulator was not reproduced")


# --- attribution --------------------------------------------------------------------------------


def active(c):
    """The PARTS that can change this case; the others are left out of its runs."""
    s = c["ph"].states.values()
    low = 0.01
    snow = any(max(x.fresh_snow_swe_mm, x.packed_snow_swe_mm) >= low for x in s)
    use = {
        "ice friction": icy(c["ph"]),
        "contact rules": any(x.liquid_water_mm >= low for x in s),
        "vehicle dynamics": True,
        "snow resistance": snow,
        "materials": any(i.surface_material.value != "asphalt" for i in c["ph"].surface.intervals),
        "traffic signals": bool(c["info"].get("signal_positions_m")),
        "speed profile": True,
    }
    return [k for k, v in use.items() if v]


def ablate(args):
    """Shapley values: each part's effect averaged over every order of replacing the parts."""
    start = time.perf_counter()
    cases, d = pd.read_pickle(OUT / "cases.pkl"), pd.read_pickle(OUT / "runs.pkl")
    ok = d[["train_route", "app_route"]].notna().all(axis=1) & (d.set != "generated")
    # up to args.each cases of every surface and route weather, no road twice until all had one
    pick = d[ok].sample(frac=1, random_state=SEED)
    pick = pick.assign(turn=pick.groupby(["surface", "group"]).cumcount())
    pick = pick.sort_values("turn", kind="stable").groupby("surface").head(args.each)
    jobs = [(i, sub) for i in pick.index for n in range(len(PARTS) + 1)
            for sub in combinations(active(cases[i]), n)]  # fmt: skip
    idle = [(i, tuple(set(PARTS) - set(active(cases[i])))) for i in pick.index[::10]]
    tasks = [(cases[i], sub, cases[i]["seed"], TRIALS) for i, sub in jobs + idle]
    with ProcessPoolExecutor(WORKERS) as pool:
        rates = [r["route"] for r in pool.map(simulated, tasks, chunksize=16)]
    value = {(i, frozenset(s)): r for (i, s), r in zip(jobs, rates)}
    worst = max(abs(r - value[i, frozenset()]) for (i, _), r in zip(idle, rates[len(jobs) :]))
    print(f"largest effect of parts called inactive, {len(idle)} cases: {worst:.4f}")
    rows = []
    for i in pick.index:
        parts = active(cases[i])
        n, own = len(parts), {}
        for p in parts:
            others = [q for q in parts if q != p]
            own[p] = sum(
                factorial(len(s)) * factorial(n - 1 - len(s)) / factorial(n)
                * (value[i, frozenset((*s, p))] - value[i, frozenset(s)])
                for k in range(n) for s in combinations(others, k)
                if value[i, frozenset((*s, p))] is not None and value[i, frozenset(s)] is not None
            )  # fmt: skip
        whole = all(value[i, frozenset(s)] is not None
                    for k in range(n + 1) for s in combinations(parts, k))  # fmt: skip
        rows.append({"case": i, "whole": whole} | {p: own.get(p, 0.0) for p in PARTS})
    out = pd.DataFrame(rows).set_index("case").join(d)
    out.to_pickle(OUT / "ablation.pkl")
    print(f"{len(pick)} cases, {len(tasks)} simulations", round(time.perf_counter() - start), "s;",
          int((~out.whole).sum()), "cases with a combination that cannot be evaluated")  # fmt: skip


# --- tables --------------------------------------------------------------------------------------

PAIRS = {
    "model - train": ("model", "train_route"),
    "model - steady": ("model", "steady_route"),
    "model - app": ("model", "app_route"),
    "train - steady": ("train_route", "steady_route"),
    "train - app": ("train_route", "app_route"),
}
SEVERE = 0.25
BARE = "ice without snow"


def interval(d, value, n=2000):
    """95 % interval of a mean over cases, from resampling whole roads."""
    g = value.groupby(d.group).agg(["sum", "size"]).to_numpy(float)
    if len(g) < 5:
        return np.nan, np.nan
    draw = np.random.default_rng(SEED).integers(len(g), size=(n, len(g)))
    total = g[draw].sum(axis=1)
    return tuple(np.percentile(total[:, 0] / total[:, 1], (2.5, 97.5)))


def errors(d, pair):
    """How far the first method is from the second, in points."""
    a, b = PAIRS[pair]
    d = d[d[a].notna() & d[b].notna()]
    e = 100 * (d[a] - d[b])
    if e.empty:
        return {"cases": 0}
    low = interval(d, e), interval(d, e.abs())
    return {
        "cases": len(e), "roads": d.group.nunique(),
        "bias": f"{e.mean():+.1f} ({low[0][0]:+.1f} to {low[0][1]:+.1f})",
        "MAE": f"{e.abs().mean():.1f} ({low[1][0]:.1f} to {low[1][1]:.1f})",
        "median": round(e.abs().median(), 1), "p95": round(e.abs().quantile(0.95), 1),
        "max": round(e.abs().max(), 1),
        "under by 25+": f"{(e < -100 * SEVERE).mean():.1%}",
        "over by 25+": f"{(e > 100 * SEVERE).mean():.1%}",
    }  # fmt: skip


def by(d, key, pairs=("model - train", "model - steady", "model - app")):
    rows = [{"": k, "pair": p} | errors(g, p) for k, g in d.groupby(key, observed=True)
            for p in pairs]  # fmt: skip
    return pd.DataFrame(rows).set_index(["", "pair"])


def labelled(d):
    """The columns the tables break results down by."""
    ice = np.select(
        [d.icy == 0, d.snow == 0, d.snow > 1 - 1e-9],
        ["no ice", BARE, "ice under snow"],
        "ice partly under snow",
    )
    fit = d.tire_type.where(d.traction_device == "none", d.traction_device)
    grade = d[["climb", "descent"]].max(axis=1)
    direction = np.select([(d.climb >= 4) & (d.climb >= d.descent), d.descent >= 4],
                          ["climb", "descent"], "flat")  # fmt: skip
    bands = pd.cut(grade, [-1, 2, 4, 8, 12, 25], labels=["0-2", "2-4", "4-8", "8-12", "12-20"])
    warm = pd.cut(d.temperature, [-99, -3, -1, 9], labels=["below -3", "-3 to -1", "above -1"])
    bend = pd.cut(1 / d.curvature.clip(1e-4), [0, 30, 100, 1e5], labels=["< 30", "30-100", "> 100"])
    surface = pd.Categorical(d.surface, d.surface.unique()) if "surface" in d else None
    return d.assign(surface=surface, ice=ice, fit=fit, grade=bands, direction=direction, warm=warm,
                    bend=bend, shown=~d.status.isin(frozen.BLOCKING))  # fmt: skip


def training():
    """Every eligible training row, with the columns the tables break results down by."""
    folder = frozen.DATASET
    keys = pd.read_csv(folder / "splits.csv", usecols=["scenario_id", "split"]).merge(
        pd.read_csv(folder / "metadata.csv", usecols=["scenario_id", "quality"]))  # fmt: skip
    ids = keys.query("split == 'train' and quality == 'eligible'").scenario_id
    x = pd.read_csv(folder / "features.csv").set_index("scenario_id").loc[ids]
    x = x.rename(columns=dict(
        estimated_icy_ratio="icy", estimated_snow_covered_ratio="snow", stop_sign_count="stops",
        max_uphill_grade_pct="climb", max_downhill_grade_pct="descent",
        max_abs_curvature_per_m="curvature", estimated_surface_temperature_c="temperature",
    ))  # fmt: skip
    return labelled(x.assign(status="supported"))


CELL = ["ice", "fit", "warm", "grade", "stopping"]


def support(d, table):
    """How many training rows share a case's kind of ice, tire, temperature, grade and stops, and
    the model's error by that number."""
    x = training()
    x, d = (y.assign(stopping=np.where(y.stops > 0, "stops", "no stop")) for y in (x, d))
    ours = d[d.set.isin(["controlled", "routes"]) & (d.ice != "no ice")]
    kinds = ["ice", "stopping", "warm"]
    table("Training rows, and icy cases here, by kind of ice, stops and temperature", pd.concat(
        {"training": x[x.ice != "no ice"].groupby(kinds, observed=True).size(),
         "cases": ours.groupby(kinds, observed=True).size()}, axis=1).fillna(0))  # fmt: skip
    table("Eligible training rows by tire or device and ice", x.groupby(["fit", "ice"]).size()
          .unstack(fill_value=0))  # fmt: skip
    same = x.groupby(CELL, observed=True).size().rename("like")
    d = d.join(same, on=CELL).fillna({"like": 0})
    d["like"] = pd.cut(d.like, [-1, 0, 4, 19, 1e6], labels=["0", "1-4", "5-19", "20+"])
    d["device"] = np.where(d.traction_device == "none", "tires", "device")
    for ice in (BARE, "ice under snow"):
        table(f"Model error on {ice} by the number of training rows of the same kind",
              by(d[(d.ice == ice) & (d.shown | (d.fit == "snow_chains"))],
                 ["set", "device", "like"], ("model - train",)))  # fmt: skip


def report(args):
    parts = []

    def table(title, frame, digits=1):
        text = frame.round(digits).to_string()
        parts.append(f"## {title}\n\n{text}\n")
        print(parts[-1])

    d = labelled(pd.read_pickle(OUT / "runs.pkl"))
    asked = d[d.shown]
    table("Cases, and how many each simulator can evaluate", d.groupby(["set", "ice"]).agg(
        cases=("model", "size"), roads=("group", "nunique"), shown=("shown", "sum"),
        train=("train_route", "count"), app=("app_route", "count")))  # fmt: skip
    table("Where the model gives a value, by set", by(asked, ["set", "ice"], PAIRS))
    table("Controlled surfaces", by(asked[asked.set == "controlled"], "surface", PAIRS))
    bare = d[(d.set == "controlled") & (d.ice == BARE) & (d.material == "asphalt")]
    table("Bare ice on asphalt, chains included, by tire or device", by(bare, "fit", PAIRS))
    ours = asked[(asked.ice == BARE) & (asked.set != "generated")]
    for key in ("fit", "vehicle_type", "drivetrain", "speed_kmh", "grade", "direction", "bend",
                "warm", "material"):  # fmt: skip
        table(f"Bare ice by {key}", by(ours, key))
    table(
        "Ice under snow by temperature", by(asked[asked.ice == "ice under snow"], ["set", "warm"])
    )
    table(
        "Speed profile (phys-exp2 in the app minus at steady speed, points) by stop signs",
        (100 * (d.app_route - d.steady_route)).groupby([d.ice, d.stops > 0]).agg(["count", "mean"]),
    )
    everywhere = d[d.ice != "no ice"].groupby(["ice", "material"])
    table("Evaluable share by material (%)", 100 * everywhere[["train_route", "app_route"]].agg(
        lambda x: x.notna().mean()))  # fmt: skip

    # Monte Carlo: a second seed for the same case. One seed draws each signal red or green once.
    noise = {}
    for m, lights in product(("train", "app"), (False, True)):
        own = d[(d.signals > 0) == lights]
        e = 100 * (own[f"{m}_route"] - own[f"{m}_again"]).dropna()
        noise[f"{m}, {'with' if lights else 'no'} signals"] = {
            "cases": len(e), "mean difference": e.mean(), "between seeds": e.abs().mean(),
            "one run (/sqrt 2)": e.abs().mean() / 2**0.5, "max": e.abs().max(),
        }  # fmt: skip
    table("Monte Carlo error of one run", pd.DataFrame(noise).T, 2)

    # The same roads and vehicles under other ice.
    wide = d[(d.set == "controlled") & (d.material == "asphalt")].pivot(
        index="unit", columns="surface", values=["model", "train_route", "app_route"])  # fmt: skip
    same = wide.dropna()
    table(f"Mean rate (%) of {len(same)} asphalt cases that all methods evaluate on every surface",
          100 * same.mean().unstack(0))  # fmt: skip
    thick = d[(d.surface == "bare ice, -5 °C") & (d.material == "asphalt")]
    table("Model on bare ice of other thickness, against 1 mm (points)", pd.DataFrame({
        mm: {"bias": e.mean(), "mean absolute": e.abs().mean(), "p95": e.abs().quantile(0.95),
             "max": e.abs().max()}
        for mm in THICKNESS_MM
        for e in [100 * (thick[f"model_{mm:g}mm"] - thick.model)]}).T)  # fmt: skip

    # Attribution of the training simulator's distance from phys-exp2.
    a = labelled(pd.read_pickle(OUT / "ablation.pkl").sort_index())
    a = a[a.whole].assign(total=lambda x: x.app_route - x.train_route)
    a["left"] = a.total - a[list(PARTS)].sum(axis=1)
    print("largest gap between the parts and the whole", a.left.abs().max())
    for key in ("ice", "warm", "fit", "surface"):
        g = a.groupby(key, observed=True)
        table(f"phys-exp2 minus training simulator by part (points), by {key}",
              (100 * g[[*PARTS, "total"]].mean()).assign(
                  cases=g.size(), roads=g.group.nunique()))  # fmt: skip
    table("Same, mean absolute effect of each part",
          100 * a.groupby("ice")[[*PARTS, "total"]].agg(lambda x: x.abs().mean()))  # fmt: skip
    a = a[a.ice != "no ice"]
    ci = {p: interval(a, 100 * a[p]) for p in (*PARTS, "total")}
    table(
        "Same, all icy cases with interval",
        pd.DataFrame(ci, index=["low", "high"]).T.assign(mean=100 * a[[*PARTS, "total"]].mean()),
    )

    support(d, table)
    policies(d[d.set.isin(["routes", "controlled"]) & (d.ice != "no ice")], table)
    (OUT / "tables.md").write_text("\n".join(parts))


POLICIES = {
    "current rules": lambda d: d.ice == "never",
    "and socks on bare ice": lambda d: (d.ice == BARE) & (d.traction_device == "snow_socks"),
    "and bare ice above -1 °C": lambda d: (d.ice == BARE) & (d.warm == "above -1"),
    "and all bare ice": lambda d: d.ice == BARE,
    "and all ice above -1 °C": lambda d: (d.ice == BARE) | (d.warm == "above -1"),
    "and all ice": lambda d: d.ice != "no ice",
}


def policies(d, table):
    """Who gives the value of an icy window under each rule, and the model error that stays."""
    rows = []
    for (where, device), own in d.groupby(["set", d.traction_device.ne("none")]):
        for name, rule in POLICIES.items():
            model = own.shown & ~rule(own)
            physics = ~model & own.app_route.notna()
            share = {"model %": model, "physics %": physics, "none %": ~model & ~physics}
            left = {
                f"{k} vs {r}": v
                for r in ("train", "steady", "app")
                for k, v in errors(own[model], f"model - {r}").items()
                if k in ("bias", "MAE", "under by 25+")
            }
            rows.append(
                {"set": where, "with": "device" if device else "tires", "rule": name}
                | {k: 100 * v.mean() for k, v in share.items()} | left
            )  # fmt: skip
    table("Icy windows under each rule", pd.DataFrame(rows).set_index(["set", "with", "rule"]))
    # The fallback simulates 100 windows of a route without being asked.
    none = d[(d.set == "routes") & (d.traction_device == "none")]
    given = pd.DataFrame({name: none.shown & ~rule(none) for name, rule in POLICIES.items()})
    table("Icy windows with a model value", given.groupby(none.surface, observed=True).sum())
    table(
        "Most icy windows of one route without one",
        (~given)
        .groupby([none.surface, none.road], observed=True)
        .sum()
        .groupby("surface", observed=True)
        .max(),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("step", choices=("replay", "prepare", "run", "ablate", "report"))
    p.add_argument("--roads", type=int, default=600, help="generated roads, five scenarios each")
    p.add_argument("--windows", type=int, default=16, help="controlled windows per recorded road")
    p.add_argument("--synthetic", type=int, default=150, help="controlled generated roads")
    p.add_argument("--each", type=int, default=25, help="attributed cases per surface")
    args = p.parse_args()
    globals()[args.step](args)


if __name__ == "__main__":
    main()
