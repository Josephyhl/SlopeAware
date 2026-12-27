"""Phase 10C.6B.2: ice friction and braking validation (experimental "ice-exp1").

    tables       central ice coefficients by tyre, device and surface temperature; dry and wet
                 ice under v2 and v3-exp1 rules; stopping distances level and downhill; climb,
                 restart (v2 and dyn-exp1) and turn limits; v2 against ice-exp1
    evidence     predictions against whole-vehicle ice measurements not used to set ice-exp1
    sensitivity  ice-exp1 outputs under the ends of its evidence ranges
    grid         paired Monte Carlo labels: tyres, temperatures, dry and wet ice, grades,
                 stops, with v3-exp1 and dyn-exp1 combinations
    pilot        paired run of icy 50k train/validation routes under seven version combinations
    report       pilot summary
    plots        figures

Every simulator value is model output from synthetic scenarios, not an observation. Labels are
synthetic constraint-exceedance rates, not accident probabilities. Production, datasets and
frozen artifacts are unchanged.
"""

import argparse
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from itertools import product
from math import atan, cos, sqrt
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import label_sensitivity_10c6a as ls  # noqa: E402

from slopeaware.dataset.generation import RATES, TARGETS, run_one  # noqa: E402
from slopeaware.experimental import ice_friction as ice  # noqa: E402
from slopeaware.experimental import vehicle_dynamics as vd  # noqa: E402
from slopeaware.experimental.label_candidates import applied as applied_rules  # noqa: E402
from slopeaware.experimental.label_rules import rule  # noqa: E402
from slopeaware.friction import mixed_surface  # noqa: E402
from slopeaware.friction.model import friction_profile  # noqa: E402
from slopeaware.surface.state import SurfaceState  # noqa: E402
from slopeaware.vehicle.forces import G  # noqa: E402
from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION  # noqa: E402

_spec = importlib.util.spec_from_file_location("vv", ROOT / "scripts/vehicle_validation_10c6b.py")
vv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vv)

OUT = ROOT / "data/experiments/ice_friction_10c6b2"
FIG = ROOT / "docs/figures/ice_friction_10c6b2"
CONFIG = ROOT / "configs/experimental/ice_friction_exp1.json"
EXP = ice.model("ice-exp1")
BASE = vv.TABLE
TABLES = {"v2": BASE, "ice-exp1": ice.table(BASE, EXP)}
CRR = vv.CRR
TIRES = tuple(vv.TIRES)
TEMPS = (-15.0, -10.0, -6.0, -5.0, -4.0, -3.0, -2.0, -1.0, -0.5, 0.0)
KMH = 1 / 3.6
MID = 0.75  # AWD coupling of the dyn-exp1 central draw
WET_WATER = 0.5


def ice_state(temp, water=0.0):
    return SurfaceState(vv.T0, temp, 0.0, 0.0, water, 1.0, parameters=vv.SURFACE)


def contacts(tire, temp, water=0.0, model="v2", rules="v2"):
    """(condition, traction, braking, lateral, braking lower, braking upper, weight) per contact."""
    tab = TABLES[model]
    v = vv.vehicle(tire=tire)
    sec = friction_profile(
        "r",
        vv.surface(),
        {0.0: ice_state(temp, water)},
        v.tire,
        vv.T0,
        mode="synthetic",
        registry=tab,
        speed_mps=8.0,
    )[0]
    with applied_rules(rule(rules)) if rules != "v2" else nullcontext():
        cs = mixed_surface.candidates(sec, 8.0, "equal", None, tab)
    pairs = [(c.condition, c.estimate, c.weight) for c in cs] or [("ice", sec.estimate, 1.0)]
    return [
        (k, e.traction.central, e.braking.central, e.lateral.central)
        + (e.braking.lower_bound, e.braking.upper_bound, w)
        for k, e, w in pairs
    ]


def mu(tire, temp, model, direction="braking"):
    c = contacts(tire, temp, 0.0, model)[0]
    return {"traction": c[1], "braking": c[2], "lateral": c[3]}[direction]


def decel_g(mu_b, grade_pct=0.0):
    """Label braking deceleration (g): cos(theta)(mu_b + tan(theta) + crr); downhill grade < 0."""
    t = grade_pct / 100
    return cos(atan(t)) * (mu_b + t + CRR)


def stop_m(mu_b, kmh, grade_pct=0.0):
    if mu_b is None or np.isnan(mu_b):
        return np.nan
    a = decel_g(mu_b, grade_pct) * G
    return (kmh * KMH) ** 2 / (2 * a) if a > 0 else np.inf


# ---------------------------------------------------------------- controlled tables


def tables(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for tire, temp, m in product(TIRES, TEMPS, TABLES):
        k, t, b, lat, lo, hi, _ = contacts(tire, temp, 0.0, m)[0]
        rows.append(
            dict(tire=tire, temp_c=temp, model=m, traction=t, braking=b, lateral=lat, lo=lo, hi=hi)
        )
    mus = pd.DataFrame(rows)
    mus.to_csv(OUT / "mu.csv", index=False)

    wet = []
    for tire, m, r in product(TIRES, TABLES, ("v2", "v3-exp1")):
        for temp, water, cond in ((0.0, 0.0, "dry ice 0 C"), (0.0, WET_WATER, "wet ice 0 C")):
            for k, t, b, lat, _, _, w in contacts(tire, temp, water, m, r):
                wet.append(
                    dict(tire=tire, model=m, rules=r, state=cond, contact=k, weight=w)
                    | dict(traction=t, braking=b, lateral=lat, stop40_m=stop_m(b, 40))
                )
    pd.DataFrame(wet).to_csv(OUT / "wet_ice.csv", index=False)

    stops = []
    for tire, temp, m in product(TIRES, (-5.0, -1.0, 0.0), TABLES):
        b = mu(tire, temp, m)
        if b is None:
            continue
        for grade, kmh in product((0, -3, -6, -9, -12), (30, 40, 50)):
            stops.append(
                dict(tire=tire, temp_c=temp, model=m, grade_pct=grade, kmh=kmh, mu_b=b)
                | dict(stop_m=stop_m(b, kmh, grade), hold_grade_pct=100 * (b + CRR))
            )
    pd.DataFrame(stops).to_csv(OUT / "stopping.csv", index=False)

    climb = []
    for tire, temp, m, dt in product(TIRES, (-5.0, 0.0), TABLES, ("fwd", "rwd", "awd")):
        t = mu(tire, temp, m, "traction")
        if t is None:
            continue
        g = vd.GEOMETRY[("sedan", vd.LAYOUT[dt])]
        x = 100 * (t * SYNTHETIC_UTILIZATION[dt] - CRR)
        climb.append(
            dict(tire=tire, temp_c=temp, model=m, drivetrain=dt, mu_t=t)
            | dict(v2_climb=x if x >= 0 else np.nan)
            | dict(
                dyn_climb=vd.max_grade_pct(t, dt, g, CRR, rear_max=MID),
                dyn_restart=vd.restart_grade_pct(t, dt, g, CRR, 0.3, rear_max=MID),
            )
        )
    pd.DataFrame(climb).to_csv(OUT / "climb.csv", index=False)

    turns = []
    for tire, temp, m, r in product(TIRES, (-5.0, 0.0), TABLES, (50, 100, 200)):
        lat = mu(tire, temp, m, "lateral")
        if lat is not None:
            turns.append(
                dict(tire=tire, temp_c=temp, model=m, radius_m=r, mu_lat=lat)
                | dict(speed_kmh=sqrt(lat * G * r) / KMH)
            )
    pd.DataFrame(turns).to_csv(OUT / "turns.csv", index=False)

    p = mus.pivot_table(index=["tire", "temp_c"], columns="model", values="braking")
    print(p.loc[(slice(None), [-5.0, -1.0, 0.0]), :].round(3).to_string())
    s = pd.DataFrame(stops)
    s = s[(s.kmh == 40)].pivot_table(
        index=["tire", "temp_c", "grade_pct"], columns="model", values="stop_m"
    )
    print(s.loc[(["all_season", "winter", "studded"], [-5.0, 0.0], [0, -6, -12]), :].round(1))


# ---------------------------------------------------------------- independent measurements

# Whole-vehicle mean ABS deceleration on ice, not used to set ice-exp1. temp None: not stated.
# Labels: [full] primary read, [secondary] reproduction, [snippet] search snippet only.
INDEPENDENT = [
    ("JAF 2017 ice slab, 40-0 km/h", "summer", None, 0.060, "secondary"),
    ("JAF 2017 ice slab, 40-0 km/h", "all_season", None, 0.062, "secondary"),
    ("JAF 2017 ice slab, 40-0 km/h (Japanese studless)", "winter", None, 0.080, "secondary"),
    ("JAF 2017 ice slab, chain on summer tyre", "all_season+chains", None, 0.107, "secondary"),
    ("JAF 2017 ice slab, AutoSock on summer tyre", "all_season+socks", None, 0.063, "secondary"),
    ("TUV 2001 AutoSock on summer tyre, Passat", "all_season+socks", -2.7, 0.144, "full"),
    ("Vi Bilagare 2010 worst studded, +1 C", "studded", 1.0, 0.098, "full"),
    ("Tire Rack 2026 near freezing, all-season", "all_season", 0.0, 0.086, "snippet"),
    ("Tire Rack 2026 near freezing, all-weather", "all_weather", 0.0, 0.093, "snippet"),
    ("Tire Rack 2026 near freezing, winter", "winter", 0.0, 0.120, "snippet"),
    ("Tire Rack 2012, all-season", "all_season", None, 0.090, "snippet"),
    ("Tire Rack 2012, winter", "winter", None, 0.137, "snippet"),
    ("Tire Rack 2008, all-season", "all_season", None, 0.084, "snippet"),
    ("Tire Rack 2008, winter", "winter", None, 0.158, "snippet"),
    ("Consumer Reports indoor rink, all-season", "all_season", None, 0.080, "snippet"),
    ("Consumer Reports indoor rink, winter", "winter", None, 0.134, "snippet"),
    ("WhatCar, summer", "summer", None, 0.077, "snippet"),
    ("WhatCar, winter", "winter", None, 0.117, "snippet"),
    ("TM 2015 Nordic studless, mean over temperatures", "winter", None, 0.165, "full"),
    ("TM 2015 studded, mean over temperatures", "studded", None, 0.206, "full"),
    ("TM 2008 CE all-season (Goodride)", "all_season", None, 0.052, "secondary"),
    ("TM 2008 Nordic studless, top-5 mean", "winter", None, 0.160, "secondary"),
    ("TM 2008 studded, top-5 mean", "studded", None, 0.189, "secondary"),
]
# The +1 C points of the pairs that set the warm ratio: level is independent, ratio is not.
PARTLY = [
    ("Vi Bilagare 2010 studded, +1 C", "studded", 1.0, 0.132, "full"),
    ("Vi Bilagare 2010 Nordic, +1 C", "winter", 1.0, 0.073, "full"),
    ("Vi Bilagare 2010 CE winter, +1 C", "winter", 1.0, 0.057, "full"),
]
# Rig, device or vehicle-reference values: context only, never compared as vehicle decel.
RIG = [
    ("NASA TP-2917 ground devices, glare ice -17..-15 C", "device", "0.13-0.24"),
    ("NASA TP-2917 B-727 anti-skid on the same ice", "aircraft", "0.10-0.12 g"),
    ("NHTSA DOT HS 809 747 wet basalt: ABS decel / trailer peak", "ratio", "0.65-0.92"),
    ("Hjort et al. 2024 snow: ABS friction / slip-curve peak", "ratio", "about 0.85"),
    ("Kurczynski & Zuska 2022 black ice: MFDD / peak decel", "ratio", "0.61"),
    ("FAA AC 25-32: ice / wet ice, aircraft anti-skid", "operational", "0.08 / nil"),
]
# Direction-specific vehicle tests (TUV 2001, -3.6..-1.8 C).
DIRECTIONAL = [
    ("TUV 2001 Passat circle, CE winter", "winter", "lateral", -2.7, 0.124),
    ("TUV 2001 Mercedes circle, CE winter", "winter", "lateral", -2.7, 0.099),
    ("TUV 2001 Passat circle, summer", "summer", "lateral", -2.7, 0.121),
    ("TUV 2001 Mercedes circle, summer", "summer", "lateral", -2.7, 0.108),
    ("TUV 2001 Passat FWD traction, CE winter (axle mu)", "winter", "traction", -2.7, 0.064),
    ("TUV 2001 Mercedes RWD traction, CE winter (axle mu)", "winter", "traction", -2.7, 0.08),
    ("TUV 2001 Passat FWD traction, summer (axle mu)", "summer", "traction", -2.7, 0.042),
    ("TUV 2001 Mercedes RWD traction, summer (axle mu)", "summer", "traction", -2.7, 0.058),
]


def predicted(tire, temp, model, tables=TABLES):
    old = TABLES.copy()
    TABLES.update(tables)
    try:
        b = mu(tire, temp, model)
    finally:
        TABLES.clear()
        TABLES.update(old)
    return np.nan if b is None else b + CRR


def score(points, tables=TABLES):
    rows = []
    for name, tire, temp, g, label in points:
        rec = dict(source=name, tire=tire, stated_temp_c=temp, measured_g=g, label=label)
        for m in ("v2", "ice-exp1"):
            if temp is None:
                warm, cold = predicted(tire, 0.0, m, tables), predicted(tire, -5.0, m, tables)
                lo, hi = min(warm, cold), max(warm, cold)
                rec |= {f"{m}_0C": warm, f"{m}_-5C": cold}
                rec[f"{m}_ratio"] = (lo if g < lo else hi if g > hi else g) / g
            else:
                p = predicted(tire, min(temp, 0.0), m, tables)
                rec |= {f"{m}_at_T": p, f"{m}_ratio": p / g}
        rows.append(rec)
    return pd.DataFrame(rows)


def summarise(d, column="ratio"):
    out = {}
    for m in ("v2", "ice-exp1"):
        r = d[f"{m}_{column}"].astype(float)
        e = np.abs(np.log(r))
        out[m] = dict(
            n=int(r.notna().sum()),
            median_ratio=float(r.median()),
            median_abs_log=float(e.median()),
            geo_mean_factor=float(np.exp(e.mean())),
            within_25pct=int((e <= np.log(1.25)).sum()),
        )
    return out


def evidence(_):
    OUT.mkdir(parents=True, exist_ok=True)
    ind, part = score(INDEPENDENT), score(PARTLY)
    ind.to_csv(OUT / "evidence_independent.csv", index=False)
    part.to_csv(OUT / "evidence_partly.csv", index=False)
    jaf = ind[ind.source.str.startswith("JAF")]
    stated = ind[ind.stated_temp_c.notna()]
    unstated = ind[ind.stated_temp_c.isna()]
    rows = []
    for name, tire, direction, temp, g in DIRECTIONAL:
        rec = dict(source=name, tire=tire, direction=direction, temp_c=temp, measured=g)
        for m in TABLES:
            rec[m] = mu(tire, temp, m, direction)
            rec[f"{m}_ratio"] = rec[m] / g
        rows.append(rec)
    pd.DataFrame(rows).to_csv(OUT / "evidence_directional.csv", index=False)
    pd.DataFrame(RIG, columns=["source", "kind", "value"]).to_csv(OUT / "rig.csv", index=False)
    # JAF ratio predicted / measured at an assumed surface temperature, as in the brief.
    jt = []
    for name, tire, _, g, _ in INDEPENDENT[:5]:
        for m, temp in product(TABLES, (-5.0, -1.0, 0.0)):
            jt.append(dict(source=name, tire=tire, model=m, temp_c=temp, g=g))
            jt[-1]["ratio"] = predicted(tire, temp, m) / g
            jt[-1]["stop40_m"] = stop_m(predicted(tire, temp, m) - CRR, 40)
            jt[-1]["measured_stop40_m"] = (40 * KMH) ** 2 / (2 * g * G)
    pd.DataFrame(jt).to_csv(OUT / "evidence_jaf.csv", index=False)
    summary = dict(
        independent=summarise(ind),
        temperature_stated=summarise(stated),
        temperature_not_stated=summarise(unstated),
        jaf=summarise(jaf),
        partly_used=summarise(part),
    )
    for temp in ("0C", "-5C"):
        u = unstated.copy()
        for m in TABLES:
            u[f"{m}_at{temp}"] = u[f"{m}_{temp}"] / u.measured_g
        summary[f"temperature_not_stated_at_{temp}"] = summarise(u, f"at{temp}")
    (OUT / "evidence_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    cols = ["source", "measured_g", "v2_ratio", "ice-exp1_ratio"]
    print(pd.concat([ind, part])[cols].round(2).to_string())
    print(pd.DataFrame(rows).round(3).to_string())
    print(pd.DataFrame(jt).pivot_table(index="tire", columns=["model", "temp_c"], values="ratio"))


# ---------------------------------------------------------------- sensitivity


def variants():
    w = EXP.warm
    out = {
        "ice-exp1": EXP,
        "warm 0.56": replace(EXP, warm=w | {"non_studded": 0.56}),
        "warm 0.65": replace(EXP, warm=w | {"non_studded": 0.65}),
        "onset -5 C": replace(EXP, onset_c=-5.0),
        "onset -2 C": replace(EXP, onset_c=-2.0),
        "cold level lower": replace(EXP, braking={k: (v[0],) * 3 for k, v in EXP.braking.items()}),
        "cold level upper": replace(EXP, braking={k: (v[2],) * 3 for k, v in EXP.braking.items()}),
        "all-season from 1 point": replace(
            EXP, braking=ice.derived_braking(minimum=1) | EXP.braking
        ),
        "no temperature curve": replace(EXP, warm={"non_studded": 1.0, "studded": 1.0}),
    }
    return out


def sensitivity(_):
    rows = []
    for name, m in variants().items():
        tab = {"ice-exp1": ice.table(BASE, m)}
        s = summarise(score(INDEPENDENT, tab))["ice-exp1"]
        j = summarise(score(INDEPENDENT[:5], tab))["ice-exp1"]
        rec = dict(variant=name, independent_factor=s["geo_mean_factor"])
        rec |= dict(independent_within_25=s["within_25pct"], jaf_factor=j["geo_mean_factor"])
        old = TABLES["ice-exp1"]
        TABLES["ice-exp1"] = tab["ice-exp1"]
        try:
            for tire, temp in product(("all_season", "winter", "studded"), (-5.0, -1.0, 0.0)):
                b = mu(tire, temp, "ice-exp1")
                rec[f"{tire}_{temp:g}C_mu_b"] = b
                rec[f"{tire}_{temp:g}C_stop40_6pct"] = stop_m(b, 40, -6)
        finally:
            TABLES["ice-exp1"] = old
        rows.append(rec)
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "sensitivity.csv", index=False)
    print(d.round(3).T.to_string())


# ---------------------------------------------------------------- Monte Carlo grid

COMBOS = {
    "v2": ("v2", "v2", "v2"),
    "ice": ("v2", "v2", "ice-exp1"),
    "v3+dyn": ("v3-exp1", "dyn-exp1", "v2"),
    "v3+dyn+ice": ("v3-exp1", "dyn-exp1", "ice-exp1"),
}
STATES = {
    "ice -8 C": (-8.0, 0.0),
    "ice -3 C": (-3.0, 0.0),
    "ice -1 C": (-1.0, 0.0),
    "ice 0 C": (0.0, 0.0),
    "wet ice 0 C": (0.0, WET_WATER),
}
GRID_GRADES = np.arange(-12, 13, 3.0)
STOP = 150.0


@contextmanager
def using(table):
    old = vv.TABLE
    vv.TABLE = table
    try:
        yield
    finally:
        vv.TABLE = old


def grid_label(tire, dt, state, grade, combo, stops, samples=vv.SAMPLES):
    rules, dyn, model = COMBOS[combo]
    temp, water = STATES[state]
    v = vv.vehicle("sedan", dt, tire)
    with using(TABLES[model]), vd.applied(dyn, v):
        return vv.label(
            v,
            ice_state(temp, water),
            grade,
            8.0,
            stops=(STOP,) if stops else (),
            rules=rules,
            samples=samples,
        )


def _grid_task(args):
    out = []
    for tire, dt, state, grade, stops in args:
        for combo in COMBOS:
            try:
                r, err = grid_label(tire, dt, state, grade, combo, stops), ""
            except Exception as e:  # noqa: BLE001
                r, err = {}, repr(e)
            rec = dict(tire=tire, drivetrain=dt, state=state, grade=grade, stops=stops)
            out.append(rec | dict(combo=combo, error=err) | {k: r.get(k, np.nan) for k in vv.RATES})
    return out


def grid(args):
    OUT.mkdir(parents=True, exist_ok=True)
    cells = list(product(TIRES, ("fwd", "awd"), STATES, GRID_GRADES, (False, True)))
    chunks = [cells[k : k + 20] for k in range(0, len(cells), 20)]
    rows = []
    with ProcessPoolExecutor(args.workers) as pool:
        for part in pool.map(_grid_task, chunks):
            rows += part
            print(len(rows), flush=True)
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "grid.csv", index=False)
    p = d.pivot_table(
        index=["state", "combo"], values="route_exceedance_rate", columns="stops", aggfunc="mean"
    )
    print(p.round(3).to_string())


# ---------------------------------------------------------------- paired pilot

PILOT_SEED = 20363
PER_CELL = 50
PILOT_COMBOS = {
    "v2": ("v2", "v2", "v2"),
    "ice": ("v2", "v2", "ice-exp1"),
    "v3": ("v3-exp1", "v2", "v2"),
    "v3+ice": ("v3-exp1", "v2", "ice-exp1"),
    "v3+dyn": ("v3-exp1", "dyn-exp1", "v2"),
    "v3+dyn+ice": ("v3-exp1", "dyn-exp1", "ice-exp1"),
}
PAIRS = {"ice": "v2", "v3+ice": "v3", "v3+dyn+ice": "v3+dyn"}
_STATE = {}


def icy_strata():
    m = pd.read_csv(
        ls.DATA / "metadata.csv",
        usecols=["scenario_id", "split", "quality", "tire_type", "traction_device"]
        + ["drivetrain", "stop_positions", "env_stratum"],
        index_col=0,
    )
    m = m[m.split.isin(["train", "validation"])]
    loc = pd.read_csv(
        ls.DATA / "local.csv",
        usecols=["scenario_id", "icy_max_surface_temperature_c", "icy_max_water_mm"],
        index_col=0,
    )
    m = m.join(loc, how="inner")
    m = m[(m.quality == "eligible") & m.icy_max_surface_temperature_c.notna()].copy()
    m["water"] = np.where(m.icy_max_water_mm >= 0.01, "wet", "dry")
    m["temp"] = np.where(m.icy_max_surface_temperature_c > ice.ONSET_C, "warm", "cold")
    m["stops"] = np.where(m.stop_positions != "[]", "stops", "no_stops")
    return m


def _load():
    import pickle

    _STATE["plan"] = pickle.loads(ls.PLAN.read_bytes())
    base = json.loads(ls.CONFIG.read_text())
    exp = ice.load_config(CONFIG)
    _STATE["cfg"] = {"production": base} | {
        k: exp | dict(zip(("label_rules", "vehicle_dynamics", "ice_friction"), v, strict=True))
        for k, v in PILOT_COMBOS.items()
    }


def canonical(out):
    tags = ("label_rules", "vehicle_dynamics", "ice_friction")
    meta = {k: v for k, v in out["metadata"].items() if k not in tags}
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
            out = ice.run_one(cfgs[k], row, road)
            if k == "v2":
                rec["v2_identical_to_production"] = canonical(prod) == canonical(out)
            rec[f"{k}_features_identical"] = (
                json.dumps(out["features"], sort_keys=True, default=repr) == feats
            )
            rec[f"{k}_quality"] = out["metadata"]["quality"]
            rec |= {f"{k}_{t}": out["targets"][t] for t in TARGETS}
        rows.append(rec)
    return rows


def pilot(args):
    import pickle

    OUT.mkdir(parents=True, exist_ok=True)
    by_id, _ = pickle.loads(ls.PLAN.read_bytes())
    d = icy_strata()
    d = d[d.index.isin(by_id)]
    rng = np.random.default_rng(PILOT_SEED)
    picked = []
    for key, g in d.groupby(["water", "temp", "stops"]):
        take = rng.choice(np.array(sorted(g.index)), min(PER_CELL, len(g)), replace=False)
        picked.append(d.loc[sorted(take)].assign(weight=len(g) / len(take)))
        print(key, len(g))
    s = pd.concat(picked)
    s.drop(columns=["split", "quality", "stop_positions"]).to_csv(OUT / "pilot_sample.csv")
    ids = list(s.index)
    chunks = [ids[k : k + 8] for k in range(0, len(ids), 8)]
    rows = []
    with ProcessPoolExecutor(args.workers, initializer=_load) as pool:
        for part in pool.map(_pilot_task, chunks):
            rows += part
            print(len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "pilot_runs.csv", index=False)


def report(_):
    s = pd.read_csv(OUT / "pilot_sample.csv", index_col=0)
    r = pd.read_csv(OUT / "pilot_runs.csv", index_col=0).join(s)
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
    out = dict(
        routes=len(r),
        v2_identical_to_production=int(r.v2_identical_to_production.sum()),
        max_abs_diff_v2_vs_stored_labels=diffs,
        features_identical={k: int(r[f"{k}_features_identical"].sum()) for k in PILOT_COMBOS},
        quality_changed={k: int((r[f"{k}_quality"] != r.v2_quality).sum()) for k in PILOT_COMBOS},
        pairs={},
    )
    groups = []
    for exp, base in PAIRS.items():
        e = r[(r[f"{exp}_quality"] == "eligible") & (r[f"{base}_quality"] == "eligible")].copy()
        w = e.weight / e.weight.sum()
        dl = e[f"{exp}_{ls.PRIMARY}"] - e[f"{base}_{ls.PRIMARY}"]
        c0, c1 = ls.category(e[f"{base}_{ls.PRIMARY}"]), ls.category(e[f"{exp}_{ls.PRIMARY}"])
        out["pairs"][f"{exp} vs {base}"] = dict(
            routes=len(e),
            weighted_mean_route_change=float((w * dl).sum()),
            weighted_mean_abs_route_change=float((w * dl.abs()).sum()),
            share_up=float(w[dl > 1e-12].sum()),
            share_down=float(w[dl < -1e-12].sum()),
            weighted_base_route=float((w * e[f"{base}_{ls.PRIMARY}"]).sum()),
            weighted_exp_route=float((w * e[f"{exp}_{ls.PRIMARY}"]).sum()),
            mean_change_by_rate={
                k: float((w * (e[f"{exp}_{k}"] - e[f"{base}_{k}"])).sum()) for k in RATES.values()
            },
            category_changed=int((c0 != c1).sum()),
            category_up=int((c1.cat.codes > c0.cat.codes).sum()),
        )
        e["delta"] = dl
        for keys in (["water", "temp", "stops"], ["tire_type"], ["traction_device"]):
            g = e.groupby(keys).agg(
                routes=("delta", "size"),
                mean_route=("delta", "mean"),
                mean_abs=("delta", lambda x: x.abs().mean()),
                share_up=("delta", lambda x: (x > 1e-12).mean()),
            )
            g = g.reset_index().assign(pair=f"{exp} vs {base}", by="+".join(keys))
            groups.append(g)
    (OUT / "pilot_summary.json").write_text(json.dumps(out, indent=2))
    pd.concat(groups).to_csv(OUT / "pilot_by_group.csv", index=False)
    print(json.dumps(out, indent=2))
    print(pd.concat(groups).round(3).to_string())


# ---------------------------------------------------------------- plots


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    INK, MUTED, SLOTS = ls.INK, ls.MUTED, ls.SLOTS
    mus = pd.read_csv(OUT / "mu.csv")

    # 1 braking coefficient against surface temperature, with temperature-stated vehicle tests
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.8), sharey=True)
    pts = [(p.tire, p.temperature_c, p.decel_g, "set ice-exp1") for p in ice.COLD]
    pts += [(t, temp, g, "independent") for _, t, temp, g, _ in INDEPENDENT + PARTLY if temp]
    for ax, tire in zip(axes, ("all_season", "winter", "studded"), strict=True):
        key = "studded_winter" if tire == "studded" else tire
        for j, m in enumerate(TABLES):
            d = mus[(mus.tire == tire) & (mus.model == m)].dropna(subset=["braking"])
            ax.plot(d.temp_c, d.braking + CRR, color=SLOTS[j], lw=2, label=f"{m} central")
            ax.fill_between(d.temp_c, d.lo + CRR, d.hi + CRR, color=SLOTS[j], alpha=0.12, lw=0)
        for k, (mk, lab) in enumerate(
            (("o", "tests that set ice-exp1"), ("D", "tests not used to set it"))
        ):
            sel = [
                (t, g)
                for tt, t, g, use in pts
                if tt in (key, tire) and (use == "set ice-exp1") == (k == 0)
            ]
            if sel:
                x, y = zip(*sel)
                ax.scatter(np.minimum(x, 0.4), y, marker=mk, s=26, color=INK, label=lab, zorder=4)
        ax.set_title(tire.replace("_", "-"), fontsize=9, color=INK)
        ax.set_xlabel("ice surface temperature (°C)", fontsize=8)
        ls._style(ax, "y")
    axes[0].set_ylabel("level ABS deceleration (g) = μ_b + crr", fontsize=8)
    handles = {}
    for ax in axes:
        for h, lab in zip(*ax.get_legend_handles_labels(), strict=True):
            handles.setdefault(lab, h)
    axes[1].legend(handles.values(), handles.keys(), frameon=False, fontsize=7, loc="upper right")
    fig.suptitle(
        "Model lines are central label values (bands shaded); points are vehicle tests at the"
        " stated temperature (+1 °C drawn at 0.4)",
        fontsize=8,
        color=MUTED,
    )
    fig.tight_layout()
    fig.savefig(FIG / "temperature.png", dpi=160)
    plt.close(fig)

    # 2 JAF 2017 ratio predicted / measured
    j = pd.read_csv(OUT / "evidence_jaf.csv")
    names = ["summer", "all_season", "winter", "all_season+chains", "all_season+socks"]
    labels = ["summer", "all-season", "studless (winter)", "chain*", "sock*"]
    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    y = np.arange(len(names))[::-1]
    for k, (m, temp, mk) in enumerate(
        (("v2", -5.0, "o"), ("v2", 0.0, "s"), ("ice-exp1", -5.0, "o"), ("ice-exp1", 0.0, "s"))
    ):
        d = j[(j.model == m) & (j.temp_c == temp)].set_index("tire").loc[names]
        ax.scatter(
            d.ratio,
            y + (1.5 - k) * 0.14,
            marker=mk,
            s=26,
            color=SLOTS[0 if m == "v2" else 1],
            alpha=1 if temp == 0 else 0.55,
            label=f"{m}, ice at {temp:g} °C",
            zorder=3,
        )
    ax.axvline(1, color=INK, lw=1)
    ax.axvspan(1.7, 2.5, color=MUTED, alpha=0.12, lw=0)
    ax.text(2.3, y[0], "reported 1.7-2.5×", fontsize=7, color=MUTED, ha="center")
    ax.set_yticks(y, labels, fontsize=8)
    ax.set_xlabel("predicted / measured level ABS deceleration (JAF 2017, 40 km/h)", fontsize=8)
    ax.legend(frameon=False, fontsize=7, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    ax.set_title(
        "*JAF fitted devices to summer tyres; the simulator rows are on all-season",
        fontsize=8,
        color=MUTED,
    )
    ls._style(ax, "x")
    fig.tight_layout()
    fig.savefig(FIG / "jaf_ratio.png", dpi=160)
    plt.close(fig)

    # 3 independent measurements: predicted vs measured
    ind = pd.read_csv(OUT / "evidence_independent.csv")
    part = pd.read_csv(OUT / "evidence_partly.csv")
    e = pd.concat([ind.assign(kind="independent"), part.assign(kind="partly")])
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.2), sharey=True)
    for ax, m, c in zip(axes, ("v2", "ice-exp1"), SLOTS[:2], strict=True):
        for kind, mk in (("independent", "o"), ("partly", "D")):
            d = e[e.kind == kind]
            stated = d.stated_temp_c.notna()
            yv = np.where(stated, d.get(f"{m}_at_T"), np.nan)
            ax.scatter(d.measured_g[stated], yv[stated], s=24, marker=mk, color=c, zorder=3)
            lo = np.minimum(d[f"{m}_0C"], d[f"{m}_-5C"])[~stated]
            hi = np.maximum(d[f"{m}_0C"], d[f"{m}_-5C"])[~stated]
            ax.vlines(d.measured_g[~stated], lo, hi, color=c, lw=2, alpha=0.6)
            for end in (lo, hi):
                ax.scatter(d.measured_g[~stated], end, marker="_", s=50, color=c, lw=1.5)
        ax.plot([0, 0.3], [0, 0.3], color=INK, lw=1)
        for f in (0.8, 1.25):
            ax.plot([0, 0.3], [0, 0.3 * f], color=MUTED, lw=0.8, ls=":")
        ax.set_xlim(0, 0.26)
        ax.set_ylim(0, 0.26)
        ax.set_aspect("equal")
        ax.set_title(m, fontsize=9, color=INK)
        ax.set_xlabel("measured mean ABS deceleration (g)", fontsize=8)
        ls._style(ax, "both")
    axes[0].set_ylabel("predicted μ_b + crr (g)", fontsize=8)
    fig.suptitle(
        "Dots: stated temperature (diamonds: +1 °C points of the pairs). Bars and ticks:"
        " temperature not stated, prediction from 0 °C to -5 °C. Dotted: ±25 %",
        fontsize=8,
        color=MUTED,
    )
    fig.tight_layout()
    fig.savefig(FIG / "evidence.png", dpi=160)
    plt.close(fig)

    # 4 downhill stopping distance from 40 km/h
    s = pd.read_csv(OUT / "stopping.csv")
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    for ax, tire in zip(axes, ("all_season", "winter", "studded"), strict=True):
        for j, m in enumerate(TABLES):
            for temp, ls_ in ((-5.0, "-"), (0.0, "--")):
                d = s[(s.tire == tire) & (s.model == m) & (s.temp_c == temp) & (s.kmh == 40)]
                if d.empty:
                    continue
                ax.plot(
                    -d.grade_pct,
                    np.fmin(d.stop_m, 400),
                    ls=ls_,
                    color=SLOTS[j],
                    lw=2,
                    marker="o",
                    ms=3,
                    label=f"{m}, {temp:g} °C",
                )
        ax.set_title(tire.replace("_", "-"), fontsize=9, color=INK)
        ax.set_xlabel("downhill grade (%)", fontsize=8)
        ax.set_ylim(0, 400)
        ls._style(ax, "y")
    axes[0].set_ylabel("label stopping distance from 40 km/h (m; 400 = no stop)", fontsize=8)
    axes[0].legend(frameon=False, fontsize=7, loc="upper left")
    fig.suptitle(
        "Grade physics with central μ_b; no measured icy downhill stop exists to check it",
        fontsize=8,
        color=MUTED,
    )
    fig.tight_layout()
    fig.savefig(FIG / "downhill.png", dpi=160)
    plt.close(fig)

    # 5 grid: route rate by state, combo
    g = pd.read_csv(OUT / "grid.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    for ax, stops in zip(axes, (False, True), strict=True):
        d = g[g.stops == stops].groupby(["state", "combo"])[ls.PRIMARY].mean().unstack()
        d = d.loc[list(STATES), list(COMBOS)]
        x = np.arange(len(d))
        for k, c in enumerate(COMBOS):
            name = c.replace("ice", "ice-exp1").replace("v3", "v3-exp1").replace("dyn", "dyn-exp1")
            ax.bar(x + (k - 1.5) * 0.2, d[c], 0.18, color=SLOTS[k], label=name)
        ax.set_xticks(x, [k.replace(" C", " °C") for k in STATES], fontsize=8)
        ax.set_title("one stop mid-route" if stops else "no stop", fontsize=9, color=INK)
        ls._style(ax, "y")
    axes[0].set_ylabel("mean route exceedance rate (grid)", fontsize=8)
    axes[0].legend(frameon=False, fontsize=7, loc="upper left")
    fig.suptitle(
        "Synthetic controlled scenarios: 7 tyres × FWD/AWD × grades -12..12 %; model outputs",
        fontsize=8,
        color=MUTED,
    )
    fig.tight_layout()
    fig.savefig(FIG / "grid.png", dpi=160)
    plt.close(fig)

    # 6 pilot: route change by stratum
    p = pd.read_csv(OUT / "pilot_by_group.csv")
    p = p[p.by == "water+temp+stops"]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    cells = p[p.pair == "ice vs v2"][["water", "temp", "stops"]].astype(str).agg(" ".join, axis=1)
    x = np.arange(len(cells))
    for k, (a, b) in enumerate(PAIRS.items()):
        d = p[p.pair == f"{a} vs {b}"]
        ax.bar(x + (k - 1) * 0.26, d.mean_route, 0.24, color=SLOTS[k], label=f"{a} − {b}")
    ax.axhline(0, color=INK, lw=1)
    ax.set_xticks(x, list(cells), fontsize=7, rotation=20)
    ax.set_ylabel("mean change in route exceedance rate", fontsize=8)
    ax.legend(frameon=False, fontsize=7)
    ax.set_title(
        "Paired pilot on icy 50k train/validation routes (cold: ice ≤ -3 °C)", fontsize=9, color=INK
    )
    ls._style(ax, "y")
    fig.tight_layout()
    fig.savefig(FIG / "pilot.png", dpi=160)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    steps = ["tables", "evidence", "sensitivity", "grid", "pilot", "report", "plots"]
    p.add_argument("step", choices=steps)
    p.add_argument("--workers", type=int, default=7)
    a = p.parse_args()
    globals()[a.step](a)


if __name__ == "__main__":
    main()
