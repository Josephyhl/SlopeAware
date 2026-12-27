"""Phase 10C.6B.3: deep snow resistance and vehicle immobilisation (experimental "snow-exp1").

    curves       closed-form snow drag against depth for light, settled, dense and wet snow and
                 packed snow, by vehicle class, v2 against snow-exp1
    evidence     snow-exp1 and v2 against the CRREL instrumented-vehicle towing data
    immobilise   closed-form level immobilisation depth and climbable grade by vehicle,
                 drivetrain, tyre and snow type; clearance sensitivity; the CRREL deep-snow
                 vehicle replica; traction sensitivity
    grid         paired Monte Carlo labels: depth 0-50 cm, grade 0-30 %, vehicle classes,
                 drivetrains, tyres, light and dense snow; v2 against snow-exp1
    maintenance  paired labels for unmaintained and maintained residual snow (Nordic standards)
    pilot        paired run of snowy 50k train/validation routes under seven version combinations
    report       pilot summary
    plots        figures

Every simulator value is model output from synthetic scenarios, not an observation. Labels are
synthetic constraint-exceedance rates, not accident probabilities. Production, datasets and
frozen artifacts are unchanged.
"""

import argparse
import importlib.util
import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import label_sensitivity_10c6a as ls  # noqa: E402

from slopeaware.dataset.generation import RATES, TARGETS, quality, run_one  # noqa: E402
from slopeaware.experimental import snow_resistance as sr  # noqa: E402
from slopeaware.friction.model import friction_profile  # noqa: E402
from slopeaware.surface.state import SurfaceState  # noqa: E402
from slopeaware.vehicle.parameters import SYNTHETIC_PRESETS, SYNTHETIC_UTILIZATION  # noqa: E402
from slopeaware.vehicle.snow_resistance import estimate_snow  # noqa: E402

_spec = importlib.util.spec_from_file_location("vv", ROOT / "scripts/vehicle_validation_10c6b.py")
vv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vv)

OUT = ROOT / "data/experiments/deep_snow_10c6b3"
FIG = ROOT / "docs/figures/deep_snow_10c6b3"
CONFIG = ROOT / "configs/experimental/snow_resistance_exp1.json"
EXP = sr.model("snow-exp1")
CRR = vv.CRR
DENSITY = {"light": 100.0, "settled": 200.0, "dense": 250.0, "wet": 400.0}
DEPTHS = np.arange(0, 51, 1.0)
CLASSES = tuple(SYNTHETIC_PRESETS)
CORNERS = list(product((-1.0, 1.0), repeat=4))


def loose_state(depth_cm, density=100.0, packed_cm=0.0):
    params = replace(
        vv.SURFACE,
        fresh_density_kg_m3=density,
        packed_density_kg_m3=max(vv.SURFACE.packed_density_kg_m3, density),
    )
    packed = packed_cm * params.packed_density_kg_m3 / 100
    return SurfaceState(vv.T0, -5, depth_cm * density / 100, packed, 0, 0, parameters=params)


def v2_drag(depth, density, clearance_mm, packed_cm=0.0):
    s = loose_state(depth, density, packed_cm)
    return estimate_snow(s, None, clearance_mm, vv.SNOW).normalized_snow_resistance


def exp_drag(depth, density, clearance_mm, radius, packed_cm=0.0, u=(0.0,) * 4, m=EXP):
    return sr.drag(m, depth, packed_cm, density, clearance_mm, radius, u)


def exp_range(depth, density, clearance_mm, radius, packed_cm=0.0):
    vals = [exp_drag(depth, density, clearance_mm, radius, packed_cm, u).lower for u in CORNERS]
    return min(vals), max(vals)


# ---------------------------------------------------------------- closed form


def curves(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for kind, snow, h in product(CLASSES, DENSITY, DEPTHS):
        gap, rho = SYNTHETIC_PRESETS[kind][1], DENSITY[snow]
        d = exp_drag(h, rho, gap, sr.RADIUS_M[kind])
        lo, hi = exp_range(h, rho, gap, sr.RADIUS_M[kind])
        rows.append(
            dict(
                vehicle=kind,
                snow=snow,
                density=rho,
                depth_cm=h,
                swe_mm=h * rho / 100,
                v2=v2_drag(h, rho, gap),
                exp1=d.value,
                exp1_lower=d.lower,
                exp1_low=lo,
                exp1_high=hi,
                supported=d.supported,
                sinkage_cm=d.sinkage_cm,
                multiplier=d.multiplier,
                underbody=d.underbody,
                contact=d.remaining_mm < 0,
            )
        )
    for kind, h in product(CLASSES, DEPTHS):
        gap = SYNTHETIC_PRESETS[kind][1]
        d = exp_drag(0, 100, gap, sr.RADIUS_M[kind], packed_cm=h)
        rows.append(
            dict(
                vehicle=kind,
                snow="packed",
                density=300.0,
                depth_cm=h,
                swe_mm=h * 3,
                v2=v2_drag(0, 100, gap, packed_cm=h),
                exp1=d.value,
                exp1_lower=d.lower,
                exp1_low=EXP.packed[0] if h else 0.0,
                exp1_high=EXP.packed[1] if h else 0.0,
                supported=True,
                sinkage_cm=0.0,
                multiplier=1.0,
                underbody=0.0,
                contact=False,
            )
        )
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "curves.csv", index=False)
    pick = d[
        (d.vehicle.isin(["sedan", "crossover"])) & d.depth_cm.isin([5, 10, 20, 30, 35, 40, 50])
    ]
    print(pick.pivot_table(index=["vehicle", "depth_cm"], columns="snow", values="v2").round(3))
    print(pick.pivot_table(index=["vehicle", "depth_cm"], columns="snow", values="exp1").round(3))
    edge = d[~d.supported].groupby(["vehicle", "snow"]).depth_cm.min()
    print("first unsupported depth:\n", edge.unstack())


# CRREL 95-7 (Richmond 1995) Table 3/7 sets: depth range (cm), density (kg/m3), front and rear
# snow-only R/V ranges. Wheel loads 6800 N front, 5510 N rear. Set 5 adds the estimated
# undercarriage drag (734-770 N of 25.3 kN).
CIV = [
    ("set 7", 12.7, 16.7, 110, (0.024, 0.033), (0.015, 0.029), 0.0),
    ("sets 1-2", 13.4, 18.6, 165, (0.046, 0.082), (0.009, 0.031), 0.0),
    ("set 3", 18.0, 21.1, 220, (0.067, 0.116), (0.000, 0.010), 0.0),
    ("set 4", 20.5, 22.2, 220, (0.057, 0.072), (0.016, 0.028), 0.0),
    ("set 9 (crusty)", 10.8, 18.6, 230, (0.072, 0.127), (0.021, 0.064), 0.0),
    ("table 7, 12.7 cm", 12.7, 12.7, 110, (0.0253, 0.0253), (0.0154, 0.0154), 0.0),
    ("table 7, 15 cm", 15.0, 15.0, 230, (0.0955, 0.0955), (0.0376, 0.0376), 0.0),
    ("set 5 deep", 32.4, 36.0, 160, (0.166, 0.182), (0.064, 0.090), 0.0298),
]
CIV_CLEARANCE, CIV_RADIUS, CIV_FRONT = 140.0, 0.375, 6800 / (6800 + 5510)
CIV_LOADED = 0.345  # sensitivity: about 3 cm tyre deflection at 179 kPa (assumed)


def evidence(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    sets = [(*c, CIV_RADIUS) for c in CIV]
    sets.append(("set 5, loaded radius", *CIV[-1][1:], CIV_LOADED))
    for name, h0, h1, rho, front, rear, under, radius in sets:
        h = (h0 + h1) / 2
        whole = [CIV_FRONT * f + (1 - CIV_FRONT) * r + under for f, r in zip(front, rear)]
        d = exp_drag(h, rho, CIV_CLEARANCE, radius)
        lo, hi = exp_range(h, rho, CIV_CLEARANCE, radius)
        mid = sum(whole) / 2
        rows.append(
            dict(
                set=name,
                depth_cm=h,
                density=rho,
                measured_low=whole[0],
                measured_high=whole[1],
                measured_mid=mid,
                exp1=d.lower,
                exp1_low=lo,
                exp1_high=hi,
                exp1_supported=d.supported,
                v2=v2_drag(h, rho, CIV_CLEARANCE),
                exp1_ratio=d.lower / mid,
                v2_ratio=v2_drag(h, rho, CIV_CLEARANCE) / mid,
                overlap=lo <= whole[1] and hi >= whole[0],
            )
        )
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "evidence_civ.csv", index=False)
    print(d.round(3).to_string())
    loaded = d.iloc[-1]
    d = d.iloc[:-1]
    summary = dict(
        sets=len(CIV),
        exp1_ranges_overlapping_measured=int(d.overlap.sum()),
        exp1_ratio_median=float(d.exp1_ratio.median()),
        exp1_ratio_range=[float(d.exp1_ratio.min()), float(d.exp1_ratio.max())],
        v2_ratio_median=float(d.v2_ratio.median()),
        v2_ratio_range=[float(d.v2_ratio.min()), float(d.v2_ratio.max())],
        deep_set_loaded_radius_ratio=float(loaded.exp1_ratio),
        packed_exp1=list(EXP.packed),
        packed_measured_crawl=[0.0010, 0.0056],
        packed_v2_per_10cm=0.015,
    )
    (OUT / "evidence_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


def traction(tire, cond="fresh_snow"):
    v = vv.vehicle("sedan", "fwd", tire)
    s = vv.state(cond)
    sec = friction_profile(
        "r", vv.surface(), {0.0: s}, v.tire, vv.T0, mode="synthetic", registry=vv.TABLE, speed_mps=8
    )
    return sec[0].estimate.traction.central


def max_grade(mu, eta, drag):
    return 100 * (mu * eta - CRR - drag)


def level_limit(mu, eta, fn):
    """(depth, edge): smallest depth (cm, 0-50) with a negative level margin, else nan; edge is
    the first depth whose drag is unsupported (nan), else nan."""
    for h in np.arange(0, 50.01, 0.5):
        d = fn(h)
        if not np.isfinite(d):
            return np.nan, h
        if mu * eta - CRR - d < 0:
            return h, np.nan
    return np.nan, np.nan


IM_TIRES = ("summer", "all_season", "winter", "all_season+chains")
IM_DRIVE = ("fwd", "rwd", "awd")
ASTM_SOFT = 0.20 / 0.30  # ASTM F1805 soft-pack all-season (0.17-0.22) over the registry 0.30


def immobilise(_):
    OUT.mkdir(parents=True, exist_ok=True)
    mus = {t: traction(t) for t in IM_TIRES}
    rows, limits = [], []
    for kind, dt, tire, snow in product(CLASSES, IM_DRIVE, IM_TIRES, ("light", "dense")):
        gap, r, rho = SYNTHETIC_PRESETS[kind][1], sr.RADIUS_M[kind], DENSITY[snow]
        eta = SYNTHETIC_UTILIZATION[dt]
        for scale_name, scale in (("registry", 1.0), ("astm_soft_pack", ASTM_SOFT)):
            mu = mus[tire] * scale
            for model, fn in (
                ("v2", lambda h, g=gap, p=rho: v2_drag(h, p, g)),
                ("exp1", lambda h, g=gap, p=rho, rr=r: exp_drag(h, p, g, rr).lower),
            ):
                limit, edge = level_limit(
                    mu,
                    eta,
                    (lambda h, g=gap, p=rho, rr=r: exp_drag(h, p, g, rr).value)
                    if model == "exp1"
                    else fn,
                )
                limits.append(
                    dict(
                        vehicle=kind,
                        drivetrain=dt,
                        tire=tire,
                        snow=snow,
                        traction=scale_name,
                        model=model,
                        mu=mu,
                        level_limit_cm=limit,
                        evidence_edge_cm=edge,
                    )
                )
                if scale_name != "registry":
                    continue
                for h in DEPTHS[::5]:
                    d = fn(h)
                    sup = model == "v2" or exp_drag(h, rho, gap, r).supported
                    rows.append(
                        dict(
                            vehicle=kind,
                            drivetrain=dt,
                            tire=tire,
                            snow=snow,
                            model=model,
                            depth_cm=h,
                            drag=d,
                            supported=sup and np.isfinite(d),
                            max_grade_pct=max_grade(mu, eta, d),
                        )
                    )
    g, lim = pd.DataFrame(rows), pd.DataFrame(limits)
    g.to_csv(OUT / "immobilise_grade.csv", index=False)
    lim.to_csv(OUT / "immobilise_level.csv", index=False)
    show = lim[(lim.tire.isin(["all_season", "winter"])) & (lim.snow == "light")]
    print(
        show.pivot_table(
            index=["vehicle", "drivetrain", "tire"],
            columns=["traction", "model"],
            values="level_limit_cm",
            dropna=False,
        ).to_string()
    )
    # Clearance sensitivity: crossover geometry, clearance 100-300 mm.
    cl = []
    for gap, h, snow in product(range(100, 301, 10), (15, 20, 25, 30, 35), ("light", "dense")):
        rho = DENSITY[snow]
        d = exp_drag(h, rho, gap, sr.RADIUS_M["crossover"])
        for dt, tire in (("awd", "all_season"), ("fwd", "all_season"), ("awd", "winter")):
            eta, mu = SYNTHETIC_UTILIZATION[dt], mus[tire]
            cl.append(
                dict(
                    clearance_mm=gap,
                    depth_cm=h,
                    snow=snow,
                    drivetrain=dt,
                    tire=tire,
                    exp1=d.lower,
                    exp1_supported=d.supported,
                    v2=v2_drag(h, rho, gap),
                    exp1_grade=max_grade(mu, eta, d.lower),
                    v2_grade=max_grade(mu, eta, v2_drag(h, rho, gap)),
                )
            )
    pd.DataFrame(cl).to_csv(OUT / "clearance.csv", index=False)
    # CRREL replica: light truck, clearance 14 cm, r 0.375 m, FWD (front share 0.55),
    # 32-36 cm of 160 kg/m3 snow, chains, 1.9 deg downhill (immobilised on the level).
    h, rho, slope = 34.2, 160.0, -np.tan(np.radians(1.9))
    rep = {}
    for model in ("v2", "exp1"):
        if model == "v2":
            drags = [v2_drag(h, rho, CIV_CLEARANCE)] * 2
        else:
            drags = list(exp_range(h, rho, CIV_CLEARANCE, CIV_RADIUS))
        for name, mu in (("registry chains", mus["all_season+chains"]), ("CRREL implied", 0.22)):
            rep[f"{model} | {name}"] = {
                f"margin_{where}": [round(mu * CIV_FRONT - CRR - x - g, 3) for x in drags]
                for where, g in (("level", 0.0), ("downhill_1.9deg", slope))
            }
    (OUT / "civ_replica.json").write_text(json.dumps(dict(mu=mus, replica=rep), indent=2))
    print(json.dumps(rep, indent=2))


# ---------------------------------------------------------------- Monte Carlo grid

GRID_VEHICLES = (
    ("sedan", "fwd"),
    ("crossover", "fwd"),
    ("crossover", "awd"),
    ("suv", "four_wd"),
    ("pickup", "rwd"),
    ("van", "fwd"),
)
GRID_TIRES = ("all_season", "winter", "all_season+chains")
GRID_DEPTHS = tuple(range(0, 51, 5))
GRID_GRADES = (0, 5, 10, 15, 20, 30)
GRID_RUNS = (
    ("light", "v2"),
    ("light", "snow-exp1-trials"),
    ("light", "snow-exp1"),
    ("dense", "v2"),
    ("dense", "snow-exp1"),
)
KEEP = (
    *RATES.values(),
    "route_coverage_ratio",
    "route_evaluable_sample_count",
    "route_unknown_sample_count",
    "lower_bound",
    "upper_bound",
    "confirmed_case_rate",
)
SMALL = {"minimum_evaluable": 0.9 * vv.SAMPLES, "minimum_coverage": 0.9}


def label(kind, dt, tire, s, grade, variant):
    v = vv.vehicle(kind, dt, tire)
    try:
        with sr.applied(variant, v):
            r, err = vv.label(v, s, grade), ""
    except ValueError as exc:
        r, err = {}, str(exc)
    out = {k: r.get(k, np.nan) for k in KEEP} | dict(error=err)
    out["quality"] = quality(
        out["route_exceedance_rate"],
        out["route_evaluable_sample_count"],
        out["route_coverage_ratio"],
        SMALL,
    )
    return out


def _grid_task(cells):
    out = []
    for (kind, dt), tire, depth, grade in cells:
        for snow, variant in GRID_RUNS:
            s = loose_state(depth, DENSITY[snow]) if depth else vv.state("dry")
            rec = dict(vehicle=kind, drivetrain=dt, tire=tire, depth_cm=depth, grade=grade)
            out.append(
                rec | dict(snow=snow, variant=variant) | label(kind, dt, tire, s, grade, variant)
            )
    return out


def _run(task, cells, workers, size=6):
    chunks = [cells[k : k + size] for k in range(0, len(cells), size)]
    rows = []
    with ProcessPoolExecutor(workers) as pool:
        for part in pool.map(task, chunks):
            rows += part
            print(len(rows), flush=True)
    return pd.DataFrame(rows)


def grid(args):
    OUT.mkdir(parents=True, exist_ok=True)
    cells = list(product(GRID_VEHICLES, GRID_TIRES, GRID_DEPTHS, GRID_GRADES))
    d = _run(_grid_task, cells, args.workers)
    d.to_csv(OUT / "grid.csv", index=False)
    lvl = d[(d.grade == 0) & (d.tire == "winter")]
    print(
        lvl.pivot_table(
            index=["vehicle", "drivetrain", "depth_cm"],
            columns=["snow", "variant"],
            values="route_exceedance_rate",
        )
        .round(2)
        .to_string()
    )


# Maintained residual loose snow during and after snowfall (Finnish and Swedish standards).
EVENTS = (5, 10, 20, 30, 40, 50)
MAINTENANCE = {
    "unmaintained": lambda e: (e, 0.0),
    "low-volume, during snowfall (<= 10 cm)": lambda e: (min(e, 10.0), 0.0),
    "main road, during snowfall (<= 4 cm)": lambda e: (min(e, 4.0), 0.0),
    "low-volume, after action (2 cm + 2 cm packed)": lambda e: (min(e, 2.0), min(e, 2.0)),
}
M_VEHICLES = (("sedan", "fwd"), ("crossover", "awd"), ("pickup", "rwd"))
M_GRADES = (0, 5, 10, 15)


def _maint_task(cells):
    out = []
    for name, event, (kind, dt), tire, grade in cells:
        loose, packed = MAINTENANCE[name](event)
        s = loose_state(loose, 100.0, packed)
        for variant in ("v2", "snow-exp1"):
            rec = dict(scenario=name, event_cm=event, loose_cm=loose, packed_cm=packed)
            rec |= dict(vehicle=kind, drivetrain=dt, tire=tire, grade=grade, variant=variant)
            out.append(rec | label(kind, dt, tire, s, grade, variant))
    return out


def maintenance(args):
    OUT.mkdir(parents=True, exist_ok=True)
    cells = list(product(MAINTENANCE, EVENTS, M_VEHICLES, ("all_season", "winter"), M_GRADES))
    d = _run(_maint_task, cells, args.workers)
    d.to_csv(OUT / "maintenance.csv", index=False)
    print(
        d[d.tire == "all_season"]
        .pivot_table(
            index=["scenario", "event_cm"], columns=["variant"], values="route_exceedance_rate"
        )
        .round(3)
        .to_string()
    )


# ---------------------------------------------------------------- paired pilot

PILOT_SEED = 20364
PER_CELL = 25
BANDS = [2, 8, 15, 25, 35, np.inf]
PILOT_COMBOS = {
    "v2": ("v2", "v2", "v2", "v2"),
    "trials": ("v2", "v2", "v2", "snow-exp1-trials"),
    "drag": ("v2", "v2", "v2", "snow-exp1-drag"),
    "unbounded": ("v2", "v2", "v2", "snow-exp1-unbounded"),
    "snow": ("v2", "v2", "v2", "snow-exp1"),
    "v3+dyn+ice": ("v3-exp1", "dyn-exp1", "ice-exp1", "v2"),
    "v3+dyn+ice+snow": ("v3-exp1", "dyn-exp1", "ice-exp1", "snow-exp1"),
}
PAIRS = {
    "trials": "v2",
    "drag": "v2",
    "unbounded": "v2",
    "snow": "v2",
    "v3+dyn+ice+snow": "v3+dyn+ice",
}
TAGS = ("label_rules", "vehicle_dynamics", "ice_friction", "snow_resistance")
EXTRA = ("route_coverage_ratio", "route_evaluable_sample_count", "route_unknown_sample_count")
_STATE = {}


def snowy_strata():
    m = pd.read_csv(
        ls.DATA / "metadata.csv",
        usecols=["scenario_id", "split", "quality", "maintenance", "vehicle_type"]
        + ["drivetrain", "tire_type", "traction_device", "stop_positions", "preset_clearance_mm"],
        index_col=0,
    )
    m = m[m.split.isin(["train", "validation"])]
    f = pd.read_csv(
        ls.DATA / "features.csv",
        usecols=["scenario_id", "estimated_snow_depth_cm"],
        index_col=0,
    )
    m = m.join(f, how="inner")
    m = m[m.estimated_snow_depth_cm >= BANDS[0]].copy()
    m["band"] = pd.cut(m.estimated_snow_depth_cm, BANDS, right=False).astype(str)
    m["maintained"] = np.where(m.maintenance == "none", "unmaintained", "maintained")
    m["deeper_than_clearance"] = 10 * m.estimated_snow_depth_cm > m.preset_clearance_mm
    return m


def _load():
    _STATE["plan"] = pickle.loads(ls.PLAN.read_bytes())
    base = json.loads(ls.CONFIG.read_text())
    exp = sr.load_config(CONFIG)
    _STATE["cfg"] = {"production": base} | {
        k: exp | dict(zip(TAGS, v, strict=True)) for k, v in PILOT_COMBOS.items()
    }


def canonical(out):
    meta = {k: v for k, v in out["metadata"].items() if k not in TAGS}
    diag = {k: v for k, v in out["diagnostics"].items() if k != "runtime_s"}
    return json.dumps(out | {"metadata": meta, "diagnostics": diag}, sort_keys=True, default=repr)


def _pilot_task(ids):
    (by_id, roads), cfgs = _STATE["plan"], _STATE["cfg"]
    rows = []
    for i in ids:
        row = by_id[i]
        road = roads[row["road_id"]]
        prod = run_one(cfgs["production"], row, road)
        rec = dict(scenario_id=i)
        feats = json.dumps(prod["features"], sort_keys=True, default=repr)
        for k in PILOT_COMBOS:
            out = sr.run_one(cfgs[k], row, road)
            if k == "v2":
                rec["v2_identical_to_production"] = canonical(prod) == canonical(out)
            rec[f"{k}_features_identical"] = (
                json.dumps(out["features"], sort_keys=True, default=repr) == feats
            )
            rec[f"{k}_quality"] = out["metadata"]["quality"]
            rec |= {f"{k}_{t}": out["targets"][t] for t in TARGETS}
            rec |= {f"{k}_{t}": out["diagnostics"][t] for t in EXTRA}
        rows.append(rec)
    return rows


def pilot(args):
    OUT.mkdir(parents=True, exist_ok=True)
    by_id, _ = pickle.loads(ls.PLAN.read_bytes())
    d = snowy_strata()
    d = d[d.index.isin(by_id)]
    rng = np.random.default_rng(PILOT_SEED)
    picked = []
    for key, g in d.groupby(["band", "maintained"]):
        take = rng.choice(np.array(sorted(g.index)), min(PER_CELL, len(g)), replace=False)
        picked.append(d.loc[sorted(take)].assign(weight=len(g) / len(take)))
        print(key, len(g))
    s = pd.concat(picked)
    s.drop(columns=["split", "stop_positions"]).to_csv(OUT / "pilot_sample.csv")
    ids = list(s.index)
    chunks = [ids[k : k + 4] for k in range(0, len(ids), 4)]
    rows = []
    with ProcessPoolExecutor(args.workers, initializer=_load) as pool:
        for part in pool.map(_pilot_task, chunks):
            rows += part
            print(len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "pilot_runs.csv", index=False)


def _transitions(r, a, b):
    t = pd.crosstab(r[f"{a}_quality"], r[f"{b}_quality"])
    return {f"{i} -> {j}": int(t.loc[i, j]) for i in t.index for j in t.columns if t.loc[i, j]}


def report(_):
    s = pd.read_csv(OUT / "pilot_sample.csv", index_col=0)
    s = s.drop(columns=["quality", "deeper_than_clearance"], errors="ignore")
    strata = snowy_strata()[["preset_clearance_mm", "deeper_than_clearance"]]
    s = s.drop(columns=["preset_clearance_mm"], errors="ignore").join(strata)
    r = pd.read_csv(OUT / "pilot_runs.csv", index_col=0).join(s).copy()
    stored = pd.concat(
        pd.read_csv(ls.DATA / f"labels_{k}.csv", index_col=0) for k in ("train", "validation")
    ).loc[r.index]
    diffs = {}
    for k in TARGETS:
        a, b = r[f"v2_{k}"].to_numpy(float), stored[k].to_numpy(float)
        if (np.isnan(a) ^ np.isnan(b)).any():
            diffs[k] = float("inf")
        else:
            diffs[k] = float(np.nanmax(np.abs(np.where(np.isnan(a), 0, a - b)), initial=0))
    w_all = r.weight / r.weight.sum()
    out = dict(
        routes=len(r),
        v2_identical_to_production=int(r.v2_identical_to_production.sum()),
        max_abs_diff_v2_vs_stored_labels=diffs,
        features_identical={k: int(r[f"{k}_features_identical"].sum()) for k in PILOT_COMBOS},
        quality={k: r[f"{k}_quality"].value_counts().to_dict() for k in PILOT_COMBOS},
        weighted_quality={
            k: {
                q: float(w_all[r[f"{k}_quality"] == q].sum())
                for q in ("eligible", "partial", "unresolved")
            }
            for k in PILOT_COMBOS
        },
        weighted_mean_coverage={
            k: float((w_all * r[f"{k}_route_coverage_ratio"].fillna(0)).sum()) for k in PILOT_COMBOS
        },
        pairs={},
    )
    groups = []
    for exp, base in PAIRS.items():
        both = r[
            r[f"{exp}_route_exceedance_rate"].notna() & r[f"{base}_route_exceedance_rate"].notna()
        ]
        e = both[(both[f"{exp}_quality"] == "eligible") & (both[f"{base}_quality"] == "eligible")]
        res = dict(quality_transitions=_transitions(r, base, exp))
        for name, sub in (("both_finite", both), ("both_eligible", e)):
            w = sub.weight / sub.weight.sum()
            dl = sub[f"{exp}_{ls.PRIMARY}"] - sub[f"{base}_{ls.PRIMARY}"]
            res[name] = dict(
                routes=len(sub),
                weighted_mean_route_change=float((w * dl).sum()),
                weighted_mean_abs_route_change=float((w * dl.abs()).sum()),
                share_up=float(w[dl > 1e-12].sum()),
                share_down=float(w[dl < -1e-12].sum()),
                weighted_base_route=float((w * sub[f"{base}_{ls.PRIMARY}"]).sum()),
                weighted_exp_route=float((w * sub[f"{exp}_{ls.PRIMARY}"]).sum()),
                mean_change_by_rate={
                    k: float((w * (sub[f"{exp}_{k}"] - sub[f"{base}_{k}"])).fillna(0).sum())
                    for k in RATES.values()
                },
            )
        out["pairs"][f"{exp} vs {base}"] = res
        both = both.assign(delta=both[f"{exp}_{ls.PRIMARY}"] - both[f"{base}_{ls.PRIMARY}"])
        r2 = r.assign(
            cov_change=r[f"{exp}_route_coverage_ratio"].fillna(0)
            - r[f"{base}_route_coverage_ratio"].fillna(0),
            elig_base=r[f"{base}_quality"] == "eligible",
            elig_exp=r[f"{exp}_quality"] == "eligible",
        )
        for keys in (["band"], ["band", "maintained"], ["deeper_than_clearance"], ["vehicle_type"]):
            g = both.groupby(keys).agg(
                routes=("delta", "size"),
                mean_route=("delta", "mean"),
                mean_abs=("delta", lambda x: x.abs().mean()),
                share_up=("delta", lambda x: (x > 1e-12).mean()),
            )
            q = r2.groupby(keys).agg(
                sampled=("cov_change", "size"),
                mean_coverage_change=("cov_change", "mean"),
                eligible_base=("elig_base", "sum"),
                eligible_exp=("elig_exp", "sum"),
            )
            g = q.join(g).reset_index().assign(pair=f"{exp} vs {base}", by="+".join(keys))
            groups.append(g)
    (OUT / "pilot_summary.json").write_text(json.dumps(out, indent=2))
    pd.concat(groups).to_csv(OUT / "pilot_by_group.csv", index=False)
    print(json.dumps(out, indent=2))
    print(pd.concat(groups).round(3).to_string())


# ---------------------------------------------------------------- plots

INK, MUTED, SLOTS = ls.INK, ls.MUTED, ls.SLOTS


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / name, dpi=160)
    plt.close(fig)


def plots(_):
    c = pd.read_csv(OUT / "curves.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, kind in zip(axes, ("sedan", "crossover"), strict=True):
        x = c[c.vehicle == kind]
        for k, snow in enumerate(("light", "dense", "packed")):
            y = x[x.snow == snow]
            ax.fill_between(y.depth_cm, y.exp1_low, y.exp1_high, color=SLOTS[k], alpha=0.15, lw=0)
            sup = y[y.supported]
            ax.plot(sup.depth_cm, sup.exp1, color=SLOTS[k], lw=2, label=f"snow-exp1, {snow}")
            un = y[~y.supported]
            ax.plot(un.depth_cm, un.exp1_lower, color=SLOTS[k], lw=1.5, ls=":")
            ax.plot(y.depth_cm, y.v2, color=SLOTS[k], lw=1, ls="--", alpha=0.8)
        gap = SYNTHETIC_PRESETS[kind][1] / 10
        ax.axvline(gap, color=MUTED, lw=1)
        ax.text(gap + 0.5, 0.33, "clearance", fontsize=7, color=MUTED)
        ax.set_title(f"{kind}: snow drag per unit weight", fontsize=9, color=INK)
        ax.set_xlabel("snow depth (cm)", fontsize=8)
        ax.set_ylim(0, 0.35)
        ls._style(ax, "y")
    axes[0].set_ylabel("drag / normal force", fontsize=8)
    axes[0].plot([], [], color=MUTED, ls="--", label="v2 (no density input: light = dense)")
    axes[0].plot([], [], color=MUTED, ls=":", label="snow-exp1 lower bound (unsupported)")
    axes[0].legend(frameon=False, fontsize=7, loc="upper left")
    _save(fig, "resistance_curves.png")

    e = pd.read_csv(OUT / "evidence_civ.csv")
    fig, ax = plt.subplots(figsize=(6, 4.2))
    ax.plot([0, 0.25], [0, 0.25], color=MUTED, lw=1)
    for k, (col, lab) in enumerate((("exp1", "snow-exp1"), ("v2", "v2"))):
        ax.errorbar(
            e.measured_mid,
            e[col],
            xerr=[e.measured_mid - e.measured_low, e.measured_high - e.measured_mid],
            yerr=[e.exp1 - e.exp1_low, e.exp1_high - e.exp1] if col == "exp1" else None,
            fmt="o" if k == 0 else "s",
            color=SLOTS[k],
            ms=5,
            lw=1,
            label=lab,
        )
    offsets = [(6, -10), (6, -12), (6, 4), (-70, 6), (6, -14), (-90, -4), (-80, 8), (6, -4), (6, 0)]
    for (_, row), xy in zip(e.iterrows(), offsets, strict=False):
        ax.annotate(
            f"{row['set']} ({row.depth_cm:.0f} cm, {row.density:.0f})",
            (row.measured_mid, row.exp1),
            fontsize=6,
            color=MUTED,
            xytext=xy,
            textcoords="offset points",
        )
    ax.set_xlabel("CRREL measured whole-vehicle drag / weight", fontsize=8)
    ax.set_ylabel("model drag / weight", fontsize=8)
    ax.set_title("Light 4x4 truck towing sets (CRREL 95-7), 1:1 line", fontsize=9, color=INK)
    ax.legend(frameon=False, fontsize=7)
    ls._style(ax, "both")
    _save(fig, "evidence_civ.png")

    g = pd.read_csv(OUT / "immobilise_grade.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, snow in zip(axes, ("light", "dense"), strict=True):
        x = g[(g.snow == snow) & (g.tire == "all_season")]
        for k, (kind, dt) in enumerate((("sedan", "fwd"), ("crossover", "awd"), ("pickup", "rwd"))):
            for model, style in (("exp1", "-"), ("v2", "--")):
                y = x[(x.vehicle == kind) & (x.drivetrain == dt) & (x.model == model)]
                y = y[np.isfinite(y.drag)]
                ax.plot(
                    y.depth_cm,
                    y.max_grade_pct,
                    color=SLOTS[k],
                    ls=style,
                    lw=2 if model == "exp1" else 1,
                    label=f"{kind} {dt.upper()}, {model}" if snow == "light" else None,
                )
                un = y[~y.supported]
                if model == "exp1" and len(un):
                    ax.plot(un.depth_cm, un.max_grade_pct, "o", color=SLOTS[k], mfc="white", ms=4)
        ax.axhline(0, color=INK, lw=1)
        ax.set_ylim(-6, 24)
        ax.set_title(
            f"all-season tyres, {snow} snow ({DENSITY[snow]:.0f} kg/m³)", fontsize=9, color=INK
        )
        ax.set_xlabel("snow depth (cm)", fontsize=8)
        ls._style(ax, "y")
    axes[0].set_ylabel("climbable grade, central values (%)", fontsize=8)
    axes[0].legend(frameon=False, fontsize=7)
    axes[1].text(
        1,
        -4,
        "open circles: snow-exp1 lower bound outside the evidence range",
        fontsize=7,
        color=MUTED,
    )
    _save(fig, "immobilisation.png")

    cl = pd.read_csv(OUT / "clearance.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, snow in zip(axes, ("light", "dense"), strict=True):
        x = cl[(cl.snow == snow) & (cl.drivetrain == "awd") & (cl.tire == "all_season")]
        for k, h in enumerate((15, 25, 35)):
            y = x[x.depth_cm == h]
            ax.plot(y.clearance_mm, y.exp1, color=SLOTS[k], lw=2, label=f"{h} cm, snow-exp1")
            ax.plot(y.clearance_mm, y.v2, color=SLOTS[k], lw=1, ls="--", label=f"{h} cm, v2")
            un = y[~y.exp1_supported]
            ax.plot(un.clearance_mm, un.exp1, "o", color=SLOTS[k], mfc="white", ms=3)
        ax.set_title(
            f"crossover tyre geometry, {snow} snow (open circles: lower bound)",
            fontsize=9,
            color=INK,
        )
        ax.set_xlabel("ground clearance (mm)", fontsize=8)
        ls._style(ax, "y")
    axes[0].set_ylabel("snow drag / weight", fontsize=8)
    axes[0].legend(frameon=False, fontsize=7, ncol=2)
    _save(fig, "clearance_sensitivity.png")

    d = pd.read_csv(OUT / "grid.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    runs = (("light", "v2"), ("light", "snow-exp1"), ("dense", "snow-exp1"))
    for k, (snow, variant) in enumerate(runs):
        x = d[(d.snow == snow) & (d.variant == variant)]
        cov = x.groupby("depth_cm").route_coverage_ratio.mean()
        elig = x.groupby("depth_cm").quality.apply(lambda q: (q == "eligible").mean())
        axes[0].plot(
            cov.index, cov, color=SLOTS[k], lw=2, marker="o", ms=3, label=f"{variant}, {snow}"
        )
        axes[1].plot(elig.index, elig, color=SLOTS[k], lw=2, marker="o", ms=3)
    axes[0].set_ylabel("mean route coverage (known trials / all)", fontsize=8)
    axes[1].set_ylabel("share of scenarios eligible", fontsize=8)
    for ax in axes:
        ax.set_xlabel("snow depth (cm)", fontsize=8)
        ax.set_ylim(-0.02, 1.02)
        ls._style(ax, "y")
    axes[0].legend(frameon=False, fontsize=7)
    fig.suptitle(
        "Monte Carlo grid: 6 vehicles x 3 tyres x 6 grades per depth", fontsize=9, color=INK
    )
    _save(fig, "grid_eligibility.png")

    if (OUT / "pilot_summary.json").exists():
        p = pd.read_csv(OUT / "pilot_by_group.csv")
        p = p[p.by == "band"]
        bands = sorted(dict.fromkeys(p.band), key=lambda b: float(b[1:].split(",")[0]))
        names = [b[1:-1].replace(".0", "").replace(", inf", "+").replace(", ", "–") for b in bands]
        fig, axes = plt.subplots(1, 2, figsize=(10, 4))
        pairs = ("trials vs v2", "drag vs v2", "snow vs v2", "v3+dyn+ice+snow vs v3+dyn+ice")
        x = np.arange(len(bands))
        for k, pair in enumerate(pairs):
            y = p[p.pair == pair].set_index("band").reindex(bands)
            axes[0].bar(x + (k - 1.5) * 0.2, y.mean_route, 0.18, color=SLOTS[k], label=pair)
            axes[1].bar(x + (k - 1.5) * 0.2, y.mean_coverage_change, 0.18, color=SLOTS[k])
        for ax, lab in zip(
            axes,
            ("mean change in route rate (both finite)", "mean change in route coverage"),
            strict=True,
        ):
            ax.axhline(0, color=INK, lw=1)
            ax.set_xticks(x, [f"{b} cm" for b in names], fontsize=7)
            ax.set_ylabel(lab, fontsize=8)
            ls._style(ax, "y")
        axes[0].legend(frameon=False, fontsize=7)
        fig.suptitle(
            "Paired pilot on snowy 50k train/validation routes, by estimated depth band",
            fontsize=9,
            color=INK,
        )
        _save(fig, "pilot.png")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    steps = ["curves", "evidence", "immobilise", "grid", "maintenance", "pilot", "report", "plots"]
    p.add_argument("step", choices=steps)
    p.add_argument("--workers", type=int, default=7)
    a = p.parse_args()
    globals()[a.step](a)


if __name__ == "__main__":
    main()
