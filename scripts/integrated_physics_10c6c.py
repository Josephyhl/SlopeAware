"""Phase 10C.6C: integrated vehicle physics validation (experimental "phys-exp1").

    integrity   composition order, restoration, double-counting probes, determinism
    controlled  paired Monte Carlo labels: 8 vehicle/drivetrain pairs x 7 tyres x 15 surfaces
                x 10 grade/curve/stop cases under v2, each module alone, phys-exp1 and
                phys-exp1 with the traction sensitivity bounds
    monotone    monotonicity and unknown-handling audit of the controlled grid
    evidence    integrated model against published vehicle tests (reuse marked)
    pilot       stratified paired run of about 4,000 50k train/validation configurations
    report      pilot summary: changes, severity, eligibility, unknowns, interactions
    schema      feature-schema gap table for the next dataset
    plots       figures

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
from itertools import product
from pathlib import Path
from unittest import mock

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import label_sensitivity_10c6a as ls  # noqa: E402

from slopeaware.dataset.generation import RATES, TARGETS, quality, run_one  # noqa: E402
from slopeaware.experimental import ice_friction as ice  # noqa: E402
from slopeaware.experimental import integrated as it  # noqa: E402
from slopeaware.experimental import snow_resistance as sr  # noqa: E402
from slopeaware.experimental import snow_traction as st  # noqa: E402
from slopeaware.experimental import vehicle_dynamics as vd  # noqa: E402
from slopeaware.friction import mixed_surface  # noqa: E402
from slopeaware.friction.model import friction_profile  # noqa: E402
from slopeaware.risk import monte_carlo  # noqa: E402
from slopeaware.surface.state import SurfaceState  # noqa: E402
from slopeaware.vehicle.configuration import Assumptions  # noqa: E402
from slopeaware.vehicle.dynamics import operating_balance  # noqa: E402
from slopeaware.vehicle.sensitivity import parameter_draws  # noqa: E402


def _module(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vv = _module("vv", "vehicle_validation_10c6b.py")
ds = _module("ds", "deep_snow_10c6b3.py")

OUT = ROOT / "data/experiments/integrated_physics_10c6c"
FIG = ROOT / "docs/figures/integrated_physics_10c6c"
CONFIG = ROOT / "configs/experimental/phys_exp1.json"
PHYS = it.PHYSICS["phys-exp1"]
VARIANTS = {
    "v2": it.V2,
    "rules": it.V2 | {"label_rules": "v3-exp1"},
    "dyn": it.V2 | {"vehicle_dynamics": "dyn-exp1"},
    "ice": it.V2 | {"ice_friction": "ice-exp1"},
    "snow": it.V2 | {"snow_resistance": "snow-exp1"},
    "phys": PHYS,
    "phys+low": PHYS | {"snow_traction": "trac-sens-low"},
    "phys+high": PHYS | {"snow_traction": "trac-sens-high"},
}
MODULES = ("rules", "dyn", "ice", "snow")
SEVERITY = [0.0, 0.01, 0.1, 0.5, 0.9, 1.0 + 1e-9]
SEVERITY_NAMES = ["none", "low", "moderate", "high", "severe"]


def table(names, base=None):
    """The label registry under the ice and snow-traction versions of `names`."""
    t = ice.registry_for(vv.TABLE if base is None else base, names["ice_friction"])
    return st.registry_for(t, names["snow_traction"])


def severity(rate, q):
    if q != "eligible" or not np.isfinite(rate):
        return "ineligible"
    return SEVERITY_NAMES[int(np.searchsorted(SEVERITY, rate, side="right")) - 1]


# ---------------------------------------------------------------- integrity


def _chain(fn):
    """Names of the closures wrapped by a patched operating_balance, outermost first."""
    names = []
    while fn is not None:
        names.append(f"{fn.__module__}.{fn.__qualname__}")
        cells = [c.cell_contents for c in (fn.__closure__ or ()) if callable(c.cell_contents)]
        fn = next((c for c in cells if c.__name__ == "operating"), None)
        if fn is None and cells and names[-1].endswith("bounded.<locals>.operating"):
            fn = cells[0]
    return names


def integrity(_):
    OUT.mkdir(parents=True, exist_ok=True)
    out = {}
    v = vv.vehicle("sedan", "fwd", "all_season")
    saved = it.patched() | {"candidates": mixed_surface.candidates}
    with it.applied(PHYS, v):
        inside = it.patched() | {"candidates": mixed_surface.candidates}
        out["composition"] = {
            "operating_balance_chain": _chain(inside["operating_balance"]),
            "patched": {k: inside[k] is not saved[k] for k in inside},
        }
    after = it.patched() | {"candidates": mixed_surface.candidates}
    out["restored"] = all(after[k] is saved[k] for k in saved)
    # Reversed order: snow-exp1 first, then dyn-exp1, loses the lower-bound wrapper.
    with sr.applied("snow-exp1", v), vd.applied("dyn-exp1", v):
        out["reversed_order_chain"] = _chain(monte_carlo.operating_balance)

    # Double counting. 1. Driven share replaces eta: FWD sedan on the level, u = 0.
    geo = vd.geometry("sedan", "fwd")
    with vd.applied("dyn-exp1", v):
        r = monte_carlo.operating_balance(
            np.zeros(1), 0.012, np.zeros(1), np.array([0.6]), np.array([0.3]),
            np.array([0.3]), np.array([0.3]), np.ones(1), np.zeros(1),
        )  # fmt: skip
    out["available_over_mu_fwd_level"] = float(r[1][0] / 0.3)
    out["expected_front_share"] = geo.front_share
    v2 = operating_balance(0.0, 0.012, 0.0, 0.6, 0.3, 0.3, 0.3, 1.0, 0.0)
    out["v2_available_over_mu"] = float(v2[1] / 0.3)
    # 2. Snow drag: the Monte Carlo draw equals the closed-form snow-exp1 drag, no v2 term.
    gen = parameter_draws(Assumptions(0.6, 0.012), vv.SNOW, "none", 1, 0)
    draws = [next(gen)]
    s = ds.loose_state(20.0, 200.0)
    iv = [type("I", (), {"state": s})()]
    got = sr.snow_draws(sr.model("snow-exp1"), "sedan")(draws, iv, 140.0)
    exp = ds.exp_drag(20.0, 200.0, 140.0, sr.RADIUS_M["sedan"])
    out["snow_draw"] = dict(
        mc=float(np.asarray(got)[0, 0, 0]),
        start=float(np.asarray(got)[0, 0, 1]),
        closed_form=exp.value,
        v2=ds.v2_drag(20.0, 200.0, 140.0),
        start_factor=vv.SNOW.start_factor,
        remaining_mm=float(np.asarray(got)[0, 0, 2]),
        sinkage_cm=exp.sinkage_cm,
    )
    # 3. Wet ice: under phys-exp1 the only ice contact is the ice-exp1 row (no wet contact,
    # no extra wet factor) at the section temperature.
    wet = vv.state("wet_ice")
    reg = table(PHYS)
    sec = friction_profile(
        "r", vv.surface(), {0.0: wet}, v.tire, vv.T0, mode="synthetic", registry=reg, speed_mps=8
    )[0]
    ice_sec = friction_profile(
        "r", vv.surface(), {0.0: SurfaceState(vv.T0, 0, 0, 0, 0, 1.0, parameters=vv.SURFACE)},
        v.tire, vv.T0, mode="synthetic", registry=reg, speed_mps=8,
    )[0]  # fmt: skip
    with it.applied(PHYS, v):
        contacts = mixed_surface.candidates(sec, 8.0, "equal", None, reg)
    out["wet_ice"] = dict(
        contacts=[c.condition for c in contacts],
        braking=[c.estimate.mu_braking for c in contacts],
        dry_ice_braking_at_0C=ice_sec.estimate.mu_braking,
    )
    # 4. Braking on ice does not depend on the drivetrain model.
    s_ice = vv.state("ice")
    rows = {}
    for kind, dt in (("sedan", "fwd"), ("pickup", "rwd"), ("crossover", "awd")):
        w = vv.vehicle(kind, dt, "summer")
        for name in ("ice", "phys"):
            names = VARIANTS[name]
            with mock.patch.object(vv, "TABLE", table(names)), it.applied(names, w):
                r = vv.label(w, s_ice, -15, stops=(150.0,), samples=200)
            rows[f"{kind} {dt} | {name}"] = [
                r["braking_exceedance_rate"],
                r["no_finite_stop_rate"],
            ]
    out["ice_braking_and_no_stop_rate_-15pct"] = rows
    # 5. Determinism: the same scenario twice.
    a = [label("sedan", "fwd", "all_season", "fresh_15_250", (15, True, None), "phys")]
    b = [label("sedan", "fwd", "all_season", "fresh_15_250", (15, True, None), "phys")]
    out["deterministic"] = json.dumps(a, default=repr) == json.dumps(b, default=repr)
    (OUT / "integrity.json").write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


# ---------------------------------------------------------------- controlled grid

PAIRS = (
    ("sedan", "fwd"),
    ("hatchback", "fwd"),
    ("crossover", "fwd"),
    ("crossover", "awd"),
    ("suv", "four_wd"),
    ("pickup", "rwd"),
    ("pickup", "four_wd"),
    ("van", "fwd"),
)
TIRES = tuple(vv.TIRES)
SURFACES = (
    "dry",
    "wet",
    "fresh_5_100",
    "fresh_15_100",
    "fresh_30_100",
    "fresh_5_250",
    "fresh_15_250",
    "fresh_30_250",
    "packed_snow",
    "slush",
    "ice_-10",
    "ice_-3",
    "ice_-1",
    "ice_0",
    "wet_ice",
)
# (grade %, stop at 150 m, curve radius m)
CASES = (
    (0, False, None),
    (8, False, None),
    (15, False, None),
    (8, True, None),
    (15, True, None),
    (25, True, None),
    (-8, True, None),
    (-15, True, None),
    (0, False, 30.0),
    (-8, False, 30.0),
)
SAMPLES = 400
KEEP = (*RATES.values(), "route_coverage_ratio", "route_evaluable_sample_count")
KEEP += ("route_unknown_sample_count",)
SMALL = {"minimum_evaluable": 0.9 * SAMPLES, "minimum_coverage": 0.9}


def state(name):
    if name.startswith("fresh_"):
        _, depth, rho = name.split("_")
        return ds.loose_state(float(depth), float(rho))
    if name.startswith("ice_"):
        t = float(name.split("_")[1])
        return SurfaceState(vv.T0, t, 0, 0, 0, 1.0, parameters=vv.SURFACE)
    return vv.state(name)


def label(kind, dt, tire, surf, case, variant, samples=SAMPLES):
    names = VARIANTS[variant]
    grade, stop, radius = case
    v = vv.vehicle(kind, dt, tire)
    try:
        with mock.patch.object(vv, "TABLE", table(names)), it.applied(names, v):
            r = vv.label(
                v,
                state(surf),
                grade,
                stops=(150.0,) if stop else (),
                geometry="hairpin_turn" if radius else "straight",
                radius=radius,
                samples=samples,
            )
        err = ""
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
    for (kind, dt), tire, surf, case in cells:
        rec = dict(vehicle=kind, drivetrain=dt, tire=tire, surface=surf, grade=case[0])
        rec |= dict(stop=case[1], radius=case[2] or 0.0)
        for variant in VARIANTS:
            out.append(rec | dict(variant=variant) | label(kind, dt, tire, surf, case, variant))
    return out


def controlled(args):
    OUT.mkdir(parents=True, exist_ok=True)
    cells = list(product(PAIRS, TIRES, SURFACES, CASES))
    d = ds._run(_grid_task, cells, args.workers, size=6)
    d.to_csv(OUT / "controlled.csv", index=False)
    p = d.pivot_table(
        index="surface", columns="variant", values="route_exceedance_rate", aggfunc="mean"
    )
    print(p[list(VARIANTS)].round(3).to_string())


# ---------------------------------------------------------------- monotonicity and unknowns

SWEEPS = {
    "uphill grade, no stop": ("grade", [0, 8, 15], dict(stop=False, radius=0.0)),
    "uphill grade, hill start": ("grade", [8, 15, 25], dict(stop=True, radius=0.0)),
    "downhill grade, stop": ("grade", [-8, -15], dict(stop=True, radius=0.0)),
    "light snow depth": ("surface", ["fresh_5_100", "fresh_15_100", "fresh_30_100"], {}),
    "dense snow depth": ("surface", ["fresh_5_250", "fresh_15_250", "fresh_30_250"], {}),
    "density 5 cm": ("surface", ["fresh_5_100", "fresh_5_250"], {}),
    "density 15 cm": ("surface", ["fresh_15_100", "fresh_15_250"], {}),
    "density 30 cm": ("surface", ["fresh_30_100", "fresh_30_250"], {}),
    "ice temperature": ("surface", ["ice_-10", "ice_-3", "ice_-1", "ice_0"], {}),
    "tyre, ice": (
        "tire",
        ["studded", "winter", "all_weather", "all_season", "summer"],
        dict(surface="ice_-3"),
    ),
    "tyre, packed": (
        "tire",
        ["winter", "all_weather", "all_season", "summer"],
        dict(surface="packed_snow"),
    ),
    "chains vs bare, fresh": ("tire", ["all_season+chains", "all_season"], {}),
}
TOL = 0.02


def _counts(d):
    n = SAMPLES
    exc = d.route_exceedance_rate * d.route_evaluable_sample_count
    return exc.fillna(0), d.route_unknown_sample_count.fillna(n), n


def monotone(_):
    d = pd.read_csv(OUT / "controlled.csv")
    d["case"] = d.grade.astype(str) + "|" + d.stop.astype(str) + "|" + d.radius.astype(str)
    rows = []
    for name, (axis, order, fixed) in SWEEPS.items():
        x = d.copy()
        for k, val in fixed.items():
            x = x[x[k] == val]
        if axis == "surface" and name.startswith(("light", "dense", "density")):
            x = x[~x.tire.str.contains("chains|socks")]
        if name == "chains vs bare, fresh":
            x = x[x.surface.str.startswith("fresh")]
        x = x[x[axis].isin(order)]
        keys = [c for c in ("vehicle", "drivetrain", "tire", "surface", "case", "variant")]
        keys = [k for k in keys if k != axis and not (axis == "grade" and k == "case")]
        if axis == "grade":
            keys += ["stop", "radius"]
        for key, g in x.groupby(keys):
            g = g.set_index(axis).reindex(order)
            for col in ("route_exceedance_rate",):
                vals = g[col].to_numpy(float)
                ok = np.isfinite(vals)
                for a, b in zip(range(len(order) - 1), range(1, len(order)), strict=True):
                    if not (ok[a] and ok[b]):
                        continue
                    drop = vals[a] - vals[b]
                    if drop > TOL:
                        rows.append(
                            dict(
                                sweep=name,
                                **dict(zip(keys, key, strict=True)),
                                frm=order[a],
                                to=order[b],
                                before=vals[a],
                                after=vals[b],
                                drop=drop,
                                cov_before=g.route_coverage_ratio.iloc[a],
                                cov_after=g.route_coverage_ratio.iloc[b],
                                q_after=g.quality.iloc[b],
                            )  # fmt: skip
                        )
    v = pd.DataFrame(rows)
    v.to_csv(OUT / "monotone_violations.csv", index=False)
    summary = {}
    if len(v):
        summary["violations_by_sweep_variant"] = (
            v.groupby(["sweep", "variant"]).size().unstack(fill_value=0).to_dict()
        )
    # Unknown handling: reported rate against the bounds that treat unknown trials as passes
    # or as failures; and routes where a module lowers the exceeded count while raising
    # unknowns (possible masking).
    exc, unk, n = _counts(d)
    d["lower_bound"] = exc / n
    d["upper_bound"] = (exc + unk) / n
    d["inside"] = (d.route_exceedance_rate >= d.lower_bound - 1e-12) & (
        d.route_exceedance_rate <= d.upper_bound + 1e-12
    )
    finite = d[np.isfinite(d.route_exceedance_rate)]
    summary["reported_inside_bounds"] = f"{int(finite.inside.sum())} / {len(finite)}"
    elig = finite[finite.quality == "eligible"]
    summary["eligible_max_bound_width"] = float((elig.upper_bound - elig.lower_bound).max())
    keys = ["vehicle", "drivetrain", "tire", "surface", "case"]
    w = d.pivot_table(
        index=keys,
        columns="variant",
        values=["route_exceedance_rate", "route_unknown_sample_count"],
        aggfunc="first",
    )
    e = w["route_exceedance_rate"]
    u = w["route_unknown_sample_count"]
    masking = {}
    for var in ("snow", "phys", "phys+low", "phys+high"):
        ex_v2 = (e["v2"] * (SAMPLES - u["v2"])).fillna(0)
        ex_m = (e[var] * (SAMPLES - u[var])).fillna(0)
        hit = (ex_m < ex_v2 - 0.02 * SAMPLES) & (u[var] > u["v2"])
        masking[var] = int(hit.sum())
    summary["possible_masking_cells"] = masking
    summary["cells"] = int(len(w))
    (OUT / "monotone_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))
    if len(v):
        print(v.groupby(["sweep", "variant"]).drop.describe().round(3).to_string())


# ---------------------------------------------------------------- published evidence


def evidence(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    # JAF 2017 hill tests (reused: dyn-exp1 validation, 10C.6B.1). FWD compact on packed snow.
    jaf = pd.read_csv(ROOT / "data/experiments/vehicle_dynamics_10c6b1/evidence.csv")
    tyre = {"studless": "winter", "summer": "summer", "all_season": "all_season"}
    for r in jaf.itertuples():
        if r.tyre not in tyre or r.surface != "packed":
            continue
        stop = r.mode == "restart"
        case = (int(r.grade), stop, None)
        rec = dict(source="JAF 2017 hill test", reuse="REUSED (10C.6B.1 dyn-exp1)",
                   vehicle="hatchback fwd", tyre=r.tyre, condition=f"packed {r.grade} %",
                   mode=r.mode, observed=r.observed)  # fmt: skip
        for var in ("v2", "phys"):
            lab = label("hatchback", "fwd", tyre[r.tyre], "packed_snow", case, var)
            rate = lab["hill_start_exceedance_rate" if stop else "traction_exceedance_rate"]
            rec[f"{var}_rate"] = rate
            rec[f"{var}_predicted"] = "fail" if rate >= 0.5 else "pass"
        rows.append(rec)
    # Richmond 1993 (independent): standing starts, 4x4, 10-15 cm of 80 kg/m3.
    for grade, obs in ((19, "pass"), (25, "pass"), (30, "fail")):
        rec = dict(source="Richmond 1993 HMMWV slopes", reuse="independent",
                   vehicle="suv four_wd (proxy)", tyre="all_season", mode="restart",
                   condition=f"12.5 cm, 80 kg/m3, {grade} %", observed=obs)  # fmt: skip
        for var in ("v2", "phys"):
            lab = _custom_label(var, "suv", "four_wd", "all_season", 12.5, 80.0, grade)
            rec[f"{var}_rate"] = lab
            rec[f"{var}_predicted"] = "fail" if lab >= 0.5 else "pass"
        rows.append(rec)
    # CRREL 95-7 set 5 (reused: snow-exp1 calibration): FWD light truck, bare, 34 cm of 160,
    # immobilised on the level.
    rec = dict(source="CRREL 95-7 set 5", reuse="REUSED (10C.6B.3 snow-exp1)",
               vehicle="pickup fwd (proxy)", tyre="all_season",
               condition="34 cm, 160 kg/m3, level", mode="restart", observed="fail")  # fmt: skip
    for var in ("v2", "phys"):
        lab = _custom_label(var, "pickup", "fwd", "all_season", 34.0, 160.0, 0)
        rec[f"{var}_rate"] = lab
        rec[f"{var}_predicted"] = "fail" if lab >= 0.5 else ("unknown" if np.isnan(lab) else "pass")
    rows.append(rec)
    e = pd.DataFrame(rows)
    e.to_csv(OUT / "evidence_labels.csv", index=False)
    print(e.round(3).to_string())
    prior = dict(
        ice_braking_independent_n23=json.loads(
            (ROOT / "data/experiments/ice_friction_10c6b2/evidence_summary.json").read_text()
        )["independent"],
        msp_awd_rwd=pd.read_csv(ROOT / "data/experiments/vehicle_dynamics_10c6b1/evidence_msp.csv")[
            ["ratio_measured", "ratio_exp", "ratio_v2"]
        ]
        .median()
        .to_dict(),
        snow_traction_independent=pd.read_csv(
            ROOT / "data/experiments/snow_traction_10c6b4/independent.csv"
        )[["case", "reuse", "implied_low", "implied_high", "registry_central"]].to_dict("records"),
        crrel_90_9=pd.read_csv(ROOT / "data/experiments/snow_traction_10c6b4/crrel_90_9.csv")[
            ["site", "measured_resistance", "exp1_drag", "v2_drag"]
        ].to_dict("records"),
        agreement={v: int((e[f"{v}_predicted"] == e.observed).sum()) for v in ("v2", "phys")},
        brier={
            f"{v}|{g}": float(((x[f"{v}_rate"] - (x.observed == "fail")) ** 2).mean())
            for v in ("v2", "phys")
            for g, x in [("all", e), *e.groupby("reuse")]
        },
        n=len(e),
    )
    (OUT / "evidence_summary.json").write_text(json.dumps(prior, indent=2, default=str))
    print(json.dumps(prior["agreement"]), json.dumps(prior["brier"], indent=1), len(e))


def _custom_label(var, kind, dt, tire, depth, rho, grade):
    names = VARIANTS[var]
    v = vv.vehicle(kind, dt, tire)
    with mock.patch.object(vv, "TABLE", table(names)), it.applied(names, v):
        r = vv.label(v, ds.loose_state(depth, rho), grade, stops=(150.0,), samples=SAMPLES)
    return r["hill_start_exceedance_rate"]


# ---------------------------------------------------------------- paired pilot

PILOT_SEED = 20366
PRIORITY = ("mountain_access", "hairpin", "climb", "long_climb", "driveway", "private", "unpaved",
            "uphill_stop")  # fmt: skip
PER_PRIORITY, PER_OTHER = 110, 45
PILOT_RUNS = ("rules", "dyn", "ice", "snow", "phys", "phys+low", "phys+high")
IDENTITY_EVERY = 8
EXTRA = ("route_coverage_ratio", "route_evaluable_sample_count", "route_unknown_sample_count")
_STATE = {}


def strata():
    m = pd.read_csv(
        ls.DATA / "metadata.csv",
        usecols=["scenario_id", "split", "design", "road_stratum", "maintenance", "source"]
        + ["vehicle_type", "drivetrain", "tire_type", "traction_device", "material"]
        + ["preset_clearance_mm", "quality"],
        index_col=0,
    )
    m = m[m.split.isin(["train", "validation"])].copy()
    f = pd.read_csv(
        ls.DATA / "features.csv",
        usecols=["scenario_id", "estimated_snow_depth_cm", "estimated_ice_thickness_mm"],
        index_col=0,
    )
    m = m.join(f, how="inner")
    m["env"] = np.select(
        [m.design.str.contains("snow"), m.design.str.contains("ice|thaw")],
        ["snow", "ice"],
        "general",
    )
    m["priority"] = m.road_stratum.isin(PRIORITY)
    m["cell"] = m.road_stratum + "|" + m.env
    return m


def _load():
    _STATE["plan"] = pickle.loads(ls.PLAN.read_bytes())
    base = json.loads(ls.CONFIG.read_text())
    phys = it.load_config(CONFIG)
    _STATE["cfg"] = {"production": base} | {
        k: base | VARIANTS[k] | {"physics": k} for k in ("v2", *PILOT_RUNS)
    }
    assert {k: phys[k] for k in it.NAMES} == VARIANTS["phys"]


def canonical(out):
    meta = {k: v for k, v in out["metadata"].items() if k not in (*it.NAMES, "physics")}
    diag = {k: v for k, v in out["diagnostics"].items() if k != "runtime_s"}
    return json.dumps(out | {"metadata": meta, "diagnostics": diag}, sort_keys=True, default=repr)


def _pilot_task(ids):
    (by_id, roads), cfgs = _STATE["plan"], _STATE["cfg"]
    rows = []
    for pos, i in ids:
        row = by_id[i]
        road = roads[row["road_id"]]
        prod = run_one(cfgs["production"], row, road)
        rec = dict(scenario_id=i)
        feats = json.dumps(prod["features"], sort_keys=True, default=repr)
        runs = {"v2": prod}
        if pos % IDENTITY_EVERY == 0:
            out = it.run_one(cfgs["v2"], row, road)
            rec["v2_identical_to_production"] = canonical(prod) == canonical(out)
        for k in PILOT_RUNS:
            runs[k] = it.run_one(cfgs[k], row, road)
        for k, out in runs.items():
            rec[f"{k}_features_identical"] = (
                json.dumps(out["features"], sort_keys=True, default=repr) == feats
            )
            rec[f"{k}_quality"] = out["metadata"]["quality"]
            rec[f"{k}_runtime_s"] = out["diagnostics"].get("runtime_s", np.nan)
            rec |= {f"{k}_{t}": out["targets"][t] for t in TARGETS}
            rec |= {f"{k}_{t}": out["diagnostics"][t] for t in EXTRA}
        rows.append(rec)
    return rows


def pilot(args):
    OUT.mkdir(parents=True, exist_ok=True)
    by_id, _ = pickle.loads(ls.PLAN.read_bytes())
    d = strata()
    d = d[d.index.isin(by_id)]
    rng = np.random.default_rng(PILOT_SEED)
    picked = []
    for key, g in d.groupby("cell"):
        k = PER_PRIORITY if g.priority.iloc[0] else PER_OTHER
        take = rng.choice(np.array(sorted(g.index)), min(k, len(g)), replace=False)
        picked.append(d.loc[sorted(take)].assign(weight=len(g) / len(take)))
    s = pd.concat(picked)
    s.drop(columns=["split"]).to_csv(OUT / "pilot_sample.csv")
    print(len(s), "routes")
    ids = list(enumerate(s.index))
    chunks = [ids[k : k + 8] for k in range(0, len(ids), 8)]
    rows = []
    with ProcessPoolExecutor(args.workers, initializer=_load) as pool:
        for part in pool.map(_pilot_task, chunks):
            rows += part
            if len(rows) % 200 < 8:
                print(len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "pilot_runs.csv", index=False)


# ---------------------------------------------------------------- report


def _wmean(x, w):
    m = np.isfinite(x)
    return float(np.sum(x[m] * w[m]) / np.sum(w[m])) if m.any() else np.nan


def _boot(dl, w, rng, n=1000):
    m = np.isfinite(dl)
    dl, w = dl[m], w[m]
    if not len(dl):
        return [np.nan, np.nan]
    idx = rng.integers(0, len(dl), (n, len(dl)))
    means = (dl[idx] * w[idx]).sum(1) / w[idx].sum(1)
    return [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))]


def report(_):
    s = pd.read_csv(OUT / "pilot_sample.csv", index_col=0)
    r = pd.read_csv(OUT / "pilot_runs.csv", index_col=0).join(s).copy()
    stored = pd.concat(
        pd.read_csv(ls.DATA / f"labels_{k}.csv", index_col=0) for k in ("train", "validation")
    ).loc[r.index]
    diffs = {}
    for k in TARGETS:
        a, b = r[f"v2_{k}"].to_numpy(float), stored[k].to_numpy(float)
        diffs[k] = (
            float("inf")
            if (np.isnan(a) ^ np.isnan(b)).any()
            else float(np.nanmax(np.abs(np.where(np.isnan(a), 0, a - b)), initial=0))
        )
    runs = ("v2", *PILOT_RUNS)
    rng = np.random.default_rng(1)
    w = r.weight.to_numpy(float)
    ident = r.v2_identical_to_production.dropna()
    out = dict(
        routes=len(r),
        weighted_population=float(w.sum()),
        v2_identical_to_production=f"{int(ident.sum())} / {len(ident)}",
        max_abs_diff_v2_vs_stored_labels=max(diffs.values()),
        features_identical={k: int(r[f"{k}_features_identical"].sum()) for k in runs},
        runtime_s_mean={k: float(r[f"{k}_runtime_s"].mean()) for k in runs},
        runtime_s_p95={k: float(r[f"{k}_runtime_s"].quantile(0.95)) for k in runs},
        quality_weighted={
            k: {
                q: float(w[r[f"{k}_quality"] == q].sum() / w.sum())
                for q in ("eligible", "partial", "unresolved")
            }
            for k in runs
        },  # fmt: skip
        unknown_share_weighted={
            k: _wmean(r[f"{k}_route_unknown_sample_count"].to_numpy(float) / 2000, w) for k in runs
        },
        changes={},
    )
    for k in PILOT_RUNS:
        both = (r.v2_quality == "eligible") & (r[f"{k}_quality"] == "eligible")
        dl = (r[f"{k}_{ls.PRIMARY}"] - r[f"v2_{ls.PRIMARY}"]).to_numpy(float)
        sub = both.to_numpy()
        out["changes"][k] = dict(
            both_eligible=int(sub.sum()),
            weighted_mean=_wmean(dl[sub], w[sub]),
            ci95=_boot(dl[sub], w[sub], rng),
            weighted_mean_abs=_wmean(np.abs(dl[sub]), w[sub]),
            share_up=float(w[sub][dl[sub] > 1e-9].sum() / w[sub].sum()),
            share_down=float(w[sub][dl[sub] < -1e-9].sum() / w[sub].sum()),
            share_abs_over_0_1=float(w[sub][np.abs(dl[sub]) > 0.1].sum() / w[sub].sum()),
            by_rate={
                t: _wmean((r[f"{k}_{t}"] - r[f"v2_{t}"]).to_numpy(float)[sub], w[sub])
                for t in RATES.values()
            },
            eligibility={
                f"{a}->{b}": int(n)
                for (a, b), n in pd.crosstab(r.v2_quality, r[f"{k}_quality"]).stack().items()
            },
        )
    # Severity transitions v2 -> phys (weighted shares of routes).
    sev = pd.DataFrame(
        {
            k: [
                severity(a, q)
                for a, q in zip(r[f"{k}_{ls.PRIMARY}"], r[f"{k}_quality"], strict=True)
            ]
            for k in ("v2", "phys", "phys+low", "phys+high")
        },  # fmt: skip
        index=r.index,
    )
    trans = pd.crosstab(sev.v2, sev.phys, values=r.weight, aggfunc="sum").fillna(0)
    trans = trans / r.weight.sum()
    trans.to_csv(OUT / "severity_v2_phys.csv")
    out["severity_changed_weighted"] = float(r.weight[(sev.v2 != sev.phys)].sum() / r.weight.sum())
    out["severity_up_two_or_more"] = float(
        r.weight[_rank(sev.phys) - _rank(sev.v2) >= 2].sum() / r.weight.sum()
    )
    # Module interactions on routes eligible in all five runs.
    allq = np.logical_and.reduce([r[f"{k}_quality"] == "eligible" for k in ("v2", *MODULES)]
                                 + [r.phys_quality == "eligible"])  # fmt: skip
    sub = r[allq]
    total = sub[f"phys_{ls.PRIMARY}"] - sub[f"v2_{ls.PRIMARY}"]
    parts = {k: sub[f"{k}_{ls.PRIMARY}"] - sub[f"v2_{ls.PRIMARY}"] for k in MODULES}
    inter = total - sum(parts.values())
    ws = sub.weight.to_numpy(float)
    out["interactions"] = dict(
        routes=int(allq.sum()),
        total=_wmean(total.to_numpy(float), ws),
        modules={k: _wmean(v.to_numpy(float), ws) for k, v in parts.items()},
        interaction_mean=_wmean(inter.to_numpy(float), ws),
        interaction_mean_abs=_wmean(np.abs(inter.to_numpy(float)), ws),
        share_abs_interaction_over_0_05=float(ws[np.abs(inter) > 0.05].sum() / ws.sum()),
    )
    r2 = sub.assign(interaction=inter, total=total)
    r2[["interaction", "total", "road_stratum", "env", "drivetrain", "tire_type"]].to_csv(
        OUT / "interactions.csv"
    )
    # Sensitivity spread.
    lo = r[f"phys+low_{ls.PRIMARY}"] - r[f"phys_{ls.PRIMARY}"]
    hi = r[f"phys+high_{ls.PRIMARY}"] - r[f"phys_{ls.PRIMARY}"]
    out["traction_sensitivity"] = dict(
        low=_wmean(lo.to_numpy(float), w),
        high=_wmean(hi.to_numpy(float), w),
        snow_routes_low=_wmean(lo[r.env == "snow"].to_numpy(float), w[r.env == "snow"]),
    )

    # Possible masking: fewer exceeded trials and more unknown trials than v2.
    def exceeded(k):
        n_eval = r[f"{k}_route_evaluable_sample_count"]
        return (r[f"{k}_{ls.PRIMARY}"] * n_eval).fillna(0)

    out["possible_masking"] = {
        k: int(((exceeded(k) < exceeded("v2") - 40)
                & (r[f"{k}_route_unknown_sample_count"] > r.v2_route_unknown_sample_count)).sum())
        for k in PILOT_RUNS
    }  # fmt: skip

    # Unknown bounds: every unknown trial an exceedance (upper) or not (lower).
    def bounds(k):
        n, u = r[f"{k}_route_evaluable_sample_count"], r[f"{k}_route_unknown_sample_count"]
        e = exceeded(k)
        return e / (n + u), (e + u) / (n + u)

    def unk(k):
        return r[f"{k}_route_unknown_sample_count"]

    v2_rate = r[f"v2_{ls.PRIMARY}"]
    out["unknown_bounds"] = {}
    for k in PILOT_RUNS:
        lo_k, hi_k = bounds(k)
        el = (r[f"{k}_quality"] == "eligible") & (r.v2_quality == "eligible")
        down = el & (r[f"{k}_{ls.PRIMARY}"] < v2_rate - 1e-9)
        out["unknown_bounds"][k] = dict(
            eligible_max_bound_width=float((hi_k - lo_k)[el].max()),
            eligible_mean_bound_width=_wmean((hi_k - lo_k)[el].to_numpy(float), w[el]),
            decreases=int(down.sum()),
            decreases_explained_by_unknown=int((down & (hi_k >= v2_rate - 1e-9)).sum()),
            more_unknown_than_v2=int((el & (unk(k) > unk("v2"))).sum()),
            ineligible_by_coverage=int(
                ((r[f"{k}_quality"] == "partial") & (r.v2_quality == "eligible")).sum()
            ),
        )
    groups = []
    for k in ("phys", "phys+low", "phys+high", *MODULES):
        both = r[(r.v2_quality == "eligible") & (r[f"{k}_quality"] == "eligible")]
        dlt = both[f"{k}_{ls.PRIMARY}"] - both[f"v2_{ls.PRIMARY}"]
        b2 = both.assign(delta=dlt, base=both[f"v2_{ls.PRIMARY}"],
                         hill=both[f"{k}_hill_start_exceedance_rate"]
                         - both["v2_hill_start_exceedance_rate"])  # fmt: skip
        for keys in (["road_stratum"], ["env"], ["drivetrain"], ["tire_type"], ["maintenance"],
                     ["road_stratum", "env"]):  # fmt: skip
            g = b2.groupby(keys).apply(
                lambda x: pd.Series(
                    dict(
                        routes=len(x),
                        base=np.average(x.base, weights=x.weight),
                        mean=np.average(x.delta, weights=x.weight),
                        mean_abs=np.average(x.delta.abs(), weights=x.weight),
                        hill=np.average(x.hill.fillna(0), weights=x.weight),
                    )
                ),
                include_groups=False,
            )
            q = r.groupby(keys).apply(
                lambda x, k=k: pd.Series(
                    dict(
                        sampled=len(x),
                        eligible_v2=np.average(x.v2_quality == "eligible", weights=x.weight),
                        eligible_exp=np.average(x[f"{k}_quality"] == "eligible", weights=x.weight),
                    )
                ),
                include_groups=False,
            )
            groups.append(q.join(g).reset_index().assign(run=k, by="+".join(keys)))
    (OUT / "pilot_summary.json").write_text(json.dumps(out, indent=2, default=str))
    pd.concat(groups).to_csv(OUT / "pilot_by_group.csv", index=False)
    print(json.dumps(out, indent=2, default=str))


def _rank(x):
    order = {n: i for i, n in enumerate(SEVERITY_NAMES)} | {"ineligible": -9}
    return x.map(order)


# ---------------------------------------------------------------- schema

# (input, physics that uses it, 50k features, dataset source, live inference now, recommendation)
SCHEMA = [
    ("snow density (fresh, settled)", "snow-exp1 drag, sinkage, clearance", "absent",
     "constant 100 fresh / 300 packed (surface/state.py), no compaction",
     "absent: same constants; no observation exists",
     "keep a density-class sampling axis for labels only; do not add as a live feature until a "
     "weather-derived density model is validated (new physics, out of scope)"),
    ("vehicle ground clearance", "snow-exp1 underbody, clearance category", "ground_clearance_mm",
     "preset per vehicle class; feature filled only from reported_ground_clearance_mm",
     "derivable from vehicle_type preset; live request has no clearance field",
     "fill from the class preset in both paths (same function) or keep excluded"),
    ("vehicle mass", "resistance per unit weight", "vehicle_mass_kg (dropped by v1.0 schema)",
     "preset per class", "derivable from vehicle_type preset", "class-derived; low priority"),
    ("wheel radius", "snow-exp1 sinkage multiplier", "absent", "preset per class",
     "derivable from vehicle_type preset", "class-derived; implicit in vehicle_type"),
    ("axle-load share, CG height / wheelbase", "dyn-exp1 weight transfer", "absent",
     "preset per class", "derivable from vehicle_type preset",
     "implicit in vehicle_type x drivetrain; no new input needed"),
    ("drivetrain, tyre, traction device", "all modules", "categorical inputs", "plan metadata",
     "user input (estimate endpoint overrides); default placeholder sedan/fwd/winter",
     "keep; label the placeholder default in the UI"),
    ("surface temperature", "ice-exp1 temperature curve", "estimated_surface_temperature_c",
     "surface model on synthetic weather", "surface model on GFS/HRRR + NDFD forecasts",
     "keep; oversample -3..0 C where ice-exp1 changes labels most"),
    ("stops on grades", "dyn-exp1 hill start", "stop counts, max_uphill_grade_at_stop_pct",
     "plan (stop signs, junctions)", "OSM stop signs; traffic signals are not modelled as stops",
     "keep; add signals as stops in both paths before relying on hill-start live"),
    ("fresh vs packed snow depth", "snow-exp1 contacts, drag", "total depth only",
     "surface model state (packed_snow_* in surface_state_features)",
     "available in the live surface state; not exported by features.extract",
     "export fresh and packed depth separately (no new physics)"),
    ("road class: private / driveway", "maintenance, material", "private_ratio only",
     "OSM access, service=driveway, track",
     "private only from VTrans responsibility; driveway never produced live",
     "align the live classifier with the dataset tags before training on driveway strata"),
    ("winter maintenance (plowing)", "surface state", "plowed_ratio, unknown_plowing_ratio",
     "sampled scenarios", "scenario fan-out only; never observed; request field unused",
     "keep as scenario input; report maintenance range, not a point estimate"),
    ("road width", "cornering margin context", "avg_road_width_m", "OSM width",
     "mostly missing live", "keep NaN-tolerant; do not add width-dependent physics"),
]  # fmt: skip


def schema(_):
    OUT.mkdir(parents=True, exist_ok=True)
    cols = ["input", "physics", "in_50k_features", "dataset_source", "live_now", "recommend"]
    t = pd.DataFrame(SCHEMA, columns=cols)
    f = pd.read_csv(ls.DATA / "features.csv", nrows=2000)
    t["feature_non_missing"] = ""
    for key, col in (
        ("vehicle ground clearance", "ground_clearance_mm"),
        ("vehicle mass", "vehicle_mass_kg"),
        ("surface temperature", "estimated_surface_temperature_c"),
        ("stops on grades", "max_uphill_grade_at_stop_pct"),
        ("road class: private / driveway", "private_ratio"),
        ("winter maintenance (plowing)", "plowed_ratio"),
        ("road width", "avg_road_width_m"),
    ):
        if col in f:
            share = float(f[col].notna().mean())
            t.loc[t.input == key, "feature_non_missing"] = f"{col}: {share:.0%}"
    t.to_csv(OUT / "schema.csv", index=False)
    print(t[["input", "in_50k_features", "feature_non_missing"]].to_string())


# ---------------------------------------------------------------- plots

INK, MUTED, SLOTS = ls.INK, ls.MUTED, ls.SLOTS
SHOW = ("v2", "rules", "dyn", "ice", "snow", "phys")


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / name, dpi=160)
    plt.close(fig)


def plots(_):
    d = pd.read_csv(OUT / "controlled.csv")
    p = d.pivot_table(index="surface", columns="variant", values="route_exceedance_rate")
    p = p.reindex(list(SURFACES))
    fig, ax = plt.subplots(figsize=(9, 4.6))
    x = np.arange(len(p))
    for k, var in enumerate(SHOW[1:], start=1):
        ax.plot(x, p[var], marker="o", ms=4, lw=1.5 if var != "phys" else 2.5,
                color=SLOTS[k], label=var)  # fmt: skip
    ax.plot(x, p["v2"], ls="--", lw=1.2, color=INK, label="v2 (under rules / snow where equal)")
    ax.fill_between(x, p["phys+low"], p["phys+high"], color=SLOTS[5], alpha=0.12, lw=0,
                    label="phys, traction sens-low to -high")  # fmt: skip
    ax.set_xticks(x, [s.replace("_", " ") for s in p.index], rotation=40, ha="right", fontsize=7)
    ax.set_ylabel("mean route exceedance rate (controlled grid)", fontsize=8)
    ax.set_title("Controlled grid by surface: v2, each module alone, integrated", fontsize=9)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    ls._style(ax, "y")
    _save(fig, "controlled_surfaces.png")

    r = pd.read_csv(OUT / "pilot_by_group.csv")
    g = r[(r.by == "road_stratum")]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    strata_ = list(g[g.run == "phys"].sort_values("mean").road_stratum)
    for k, run in enumerate(("rules", "dyn", "ice", "snow", "phys")):
        y = g[g.run == run].set_index("road_stratum").reindex(strata_)
        ax.plot(y["mean"], np.arange(len(strata_)) + 0.12 * (k - 2), "o", ms=5 if run != "phys"
                else 7, color=SLOTS[k + 1 if run != "phys" else 5], label=run)  # fmt: skip
    ax.axvline(0, color=MUTED, lw=1)
    ax.set_yticks(range(len(strata_)), strata_, fontsize=7)
    ax.set_xlabel("weighted mean change in route exceedance vs v2 (both eligible)", fontsize=8)
    ax.set_title("Paired pilot by road stratum", fontsize=9)
    ax.legend(frameon=False, fontsize=7)
    ls._style(ax, "x")
    _save(fig, "pilot_strata.png")

    sv = pd.read_csv(OUT / "severity_v2_phys.csv", index_col=0)
    order = ["ineligible", *SEVERITY_NAMES]
    sv = sv.reindex(index=order, columns=order).fillna(0)
    fig, ax = plt.subplots(figsize=(5.6, 4.6))
    ax.imshow(sv.to_numpy(), cmap="Blues")
    for i, j in product(range(len(order)), range(len(order))):
        val = sv.iloc[i, j]
        if val > 0.0005:
            ax.text(j, i, f"{100 * val:.1f}", ha="center", va="center", fontsize=7,
                    color="white" if val > 0.12 else INK)  # fmt: skip
    ax.set_xticks(range(len(order)), order, rotation=30, fontsize=7)
    ax.set_yticks(range(len(order)), order, fontsize=7)
    ax.set_xlabel("phys-exp1", fontsize=8)
    ax.set_ylabel("v2", fontsize=8)
    ax.set_title("Severity transitions, % of weighted routes", fontsize=9)
    _save(fig, "severity.png")

    ia = pd.read_csv(OUT / "interactions.csv")
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(ia.interaction.clip(-0.4, 0.4), bins=60, color=SLOTS[0])
    ax.set_xlabel("interaction = (phys - v2) - sum of single-module changes", fontsize=8)
    ax.set_ylabel("routes", fontsize=8)
    ax.set_title("Module interactions in the pilot (both eligible)", fontsize=9)
    ls._style(ax, "y")
    _save(fig, "interactions.png")

    c = d[d.variant.isin(["v2", "phys"]) & (d.stop) & (d.grade > 0)]
    c = c[c.surface.isin(["packed_snow", "fresh_15_100", "fresh_15_250", "ice_-3", "ice_0"])]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, var in zip(axes, ("v2", "phys"), strict=True):
        y = c[c.variant == var].pivot_table(
            index="drivetrain", columns="grade", values="hill_start_exceedance_rate"
        )
        for k, (dt, row) in enumerate(y.iterrows()):
            style = dict(ls="--", ms=3, lw=1.2, zorder=3) if dt == "awd" else {}
            label = "awd (equals four_wd)" if dt == "awd" else dt
            ax.plot(row.index, row.values, marker="o", color=SLOTS[k], label=label, **style)
        ax.set_title(f"{var}: hill-start exceedance, snow and ice surfaces", fontsize=9)
        ax.set_xlabel("grade at the stop (%)", fontsize=8)
        ls._style(ax, "y")
    axes[0].set_ylabel("mean hill-start exceedance rate", fontsize=8)
    axes[0].legend(frameon=False, fontsize=7)
    _save(fig, "hill_start_drivetrain.png")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    steps = ["integrity", "controlled", "monotone", "evidence", "pilot", "report", "schema",
             "plots"]  # fmt: skip
    p.add_argument("step", choices=steps)
    p.add_argument("--workers", type=int, default=7)
    a = p.parse_args()
    globals()[a.step](a)


if __name__ == "__main__":
    main()
