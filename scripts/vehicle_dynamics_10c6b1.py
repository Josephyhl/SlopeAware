"""Phase 10C.6B.1: drivetrain, weight transfer and hill-start physics (experimental "dyn-exp1").

    math         closed forms against the label path and an independent force/moment balance
    tables       central maximum climb and restart grades and traction margins, v2 vs dyn-exp1
    grid         paired Monte Carlo label runs: grades 0-30 %, vehicles, drivetrains, tyres,
                 winter surfaces; steady climb and hill start; v2 and dyn-exp1, same seeds
    sensitivity  one-at-a-time ranges of the uncertain parameters
    evidence     model outputs against independent vehicle measurements
    pilot        paired run of 50k train/validation routes: production, "v2", dyn-exp1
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
from math import atan, cos, hypot, sin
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
from slopeaware.experimental import vehicle_dynamics as vd  # noqa: E402
from slopeaware.vehicle.forces import G  # noqa: E402
from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION  # noqa: E402
from slopeaware.vehicle.snow_resistance import estimate_snow  # noqa: E402

_spec = importlib.util.spec_from_file_location("vv", ROOT / "scripts/vehicle_validation_10c6b.py")
vv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vv)

OUT = ROOT / "data/experiments/vehicle_dynamics_10c6b1"
FIG = ROOT / "docs/figures/vehicle_dynamics_10c6b1"
CONFIG = ROOT / "configs/experimental/vehicle_dynamics_exp1.json"
EXP = vd.MODELS["dyn-exp1"]
MID = sum(EXP.awd_rear_max) / 2  # the coupling fraction of the central draw (u = 0)
CRR = vv.CRR
COMBOS = [
    ("sedan", "fwd"),
    ("sedan", "rwd"),
    ("sedan", "awd"),
    ("hatchback", "fwd"),
    ("crossover", "fwd"),
    ("crossover", "awd"),
    ("suv", "rwd"),
    ("suv", "awd"),
    ("suv", "four_wd"),
    ("pickup", "rwd"),
    ("pickup", "four_wd"),
    ("van", "fwd"),
    ("van", "rwd"),
]
TIRES = ("summer", "all_season", "winter", "studded", "all_season+chains")
# Single-row surfaces; slush and wet ice under v3-exp1, whose rows are single contacts.
CONDS = {
    "fresh_snow": "v2",
    "packed_snow": "v2",
    "slush": "v3-exp1",
    "ice": "v2",
    "wet_ice": "v3-exp1",
}
GRADES = np.arange(0, 31, 1.0)
STOP, START_SPEED = 150.0, 3.0
PILOT = {"stops": 40, "no_stops": 40}
PILOT_SEED = 20362
PRIMARY = "route_exceedance_rate"


def mu_snow(cond, tire):
    """Central traction mu of the single contact the label uses, and the snow coefficient."""
    (c, mu, _, _, _), *rest = vv.central(cond, tire, CONDS[cond])
    if rest:
        raise ValueError(f"{cond} is a mixture under {CONDS[cond]}")
    s = estimate_snow(vv.state(cond), None, 140, vv.SNOW).normalized_snow_resistance
    return mu, s


def v2_grade(mu, drivetrain, resist):
    t = mu * SYNTHETIC_UTILIZATION[drivetrain] - resist
    return 100 * t if t >= 0 else np.nan


def exp_label(kind, dt, tire, cond, grade, model, start=False, samples=vv.SAMPLES, unc="combined"):
    v = vv.vehicle(kind, dt, tire)
    with vd.applied(model, v):
        return vv.label(
            v,
            vv.state(cond),
            grade,
            START_SPEED if start else 8.0,
            stops=(STOP,) if start else (),
            rules=CONDS.get(cond, "v2"),
            samples=samples,
            uncertainty=unc,
        )


# ---------------------------------------------------------------- mathematical correctness


def independent_limit(mu, drivetrain, phi, chi, crr, accel, rear_max=0.5):
    """Bisection on the full force and moment balance in newtons (m = 1, L = 1, angles)."""

    def ok(t):
        th = atan(t)
        n = G * cos(th)
        nf = (n * phi - (G * sin(th) + accel) * chi) / 1.0  # moment about the rear contact
        nf = min(max(nf, 0.0), n)
        nr = n - nf
        need = G * sin(th) + accel + crr * n
        if drivetrain == "fwd":
            cap = mu * nf
        elif drivetrain == "rwd":
            cap = mu * nr
        elif drivetrain == "four_wd":
            cap = mu * n
        else:
            cap = mu * n if rear_max >= 1 else min(mu * n, mu * nf / (1 - rear_max))
        return cap >= need

    if not ok(0.0):
        return np.nan
    lo, hi = 0.0, 2.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return 100 * lo


def math(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for kind, dt in COMBOS:
        geo = vd.geometry(kind, dt)
        for mu in (0.08, 0.12, 0.18, 0.24, 0.36, 0.5, 0.8):
            for accel in (0.0, 0.3, 1.0):
                for r in (0.3, 0.5, 1.0):
                    ref = independent_limit(mu, dt, geo.front_share, geo.h_over_l, CRR, accel, r)
                    rs = vd.restart_grade_pct(mu, dt, geo, CRR, accel, rear_max=r)
                    a_n = accel * hypot(1, ref / 100) / G if np.isfinite(ref) else 0.0
                    cf = vd.max_grade_pct(mu, dt, geo, CRR, a_n, rear_max=r)
                    rows.append(
                        dict(
                            vehicle=kind,
                            drivetrain=dt,
                            mu=mu,
                            accel=accel,
                            rear_max=r,
                            reference=ref,
                            restart=rs,
                            closed_form=cf,
                            err_restart=abs(rs - ref) if np.isfinite(ref) else 0.0,
                            err_closed=abs(cf - ref) if np.isfinite(ref) else 0.0,
                            nan_agree=np.isnan(ref) == np.isnan(rs),
                        )
                    )
    m = pd.DataFrame(rows)
    checks = [
        dict(
            check="restart grade vs force/moment balance", cases=len(m), max_abs=m.err_restart.max()
        ),
        dict(check="closed form vs force/moment balance", cases=len(m), max_abs=m.err_closed.max()),
        dict(check="NaN agreement", cases=len(m), max_abs=float((~m.nan_agree).sum())),
    ]
    # Label path: steady-climb and restart 50 % crossings against the closed forms (central).
    lab = []
    for kind, dt in COMBOS:
        geo = vd.geometry(kind, dt)
        for cond in ("packed_snow", "ice"):
            mu, s = mu_snow(cond, "winter")
            for start in (False, True):
                g = np.arange(0, 35.01, 0.25)
                key = "hill_start_exceedance_rate" if start else "traction_exceedance_rate"
                y = [
                    exp_label(kind, dt, "winter", cond, x, "dyn-exp1", start, 4, "none")[key]
                    for x in g
                ]
                first = g[np.argmax(np.array(y) > 0.5)] if max(y) > 0.5 else np.nan
                ref = (
                    vd.restart_grade_pct(mu, dt, geo, CRR + s, EXP.start_accel_mps2, rear_max=MID)
                    if start
                    else vd.max_grade_pct(mu, dt, geo, CRR + s, rear_max=MID)
                )
                lab.append(
                    dict(
                        vehicle=kind,
                        drivetrain=dt,
                        cond=cond,
                        start=start,
                        closed=ref,
                        label_first_fail=first,
                        err=first - ref,
                    )
                )
    lab = pd.DataFrame(lab)
    checks.append(
        dict(
            check="label first failing grade minus closed form (0.25 % grid)",
            cases=len(lab),
            max_abs=float(lab.err.abs().max()),
        )
    )
    # v2 reproduction: under "v2" the patch is a no-op, so labels must be identical.
    same = 0
    for kind, dt in COMBOS[:4]:
        for g in (0.0, 8.0, 16.0):
            for start in (False, True):
                a = exp_label(kind, dt, "all_season", "packed_snow", g, "v2", start, 200)
                b = vv.label(
                    vv.vehicle(kind, dt, "all_season"),
                    vv.state("packed_snow"),
                    g,
                    START_SPEED if start else 8.0,
                    stops=(STOP,) if start else (),
                    samples=200,
                )
                a.pop("runtime_s"), b.pop("runtime_s")
                same += json.dumps(a, sort_keys=True, default=repr) == json.dumps(
                    b, sort_keys=True, default=repr
                )
    checks.append(dict(check="v2 patch reproduces unpatched labels", cases=24, max_abs=24 - same))
    pd.DataFrame(checks).to_csv(OUT / "math.csv", index=False)
    m.to_csv(OUT / "math_cases.csv", index=False)
    lab.to_csv(OUT / "math_label.csv", index=False)
    print(pd.DataFrame(checks).to_string())


# ---------------------------------------------------------------- deterministic tables


def tables(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for cond in CONDS:
        for tire in TIRES:
            try:
                mu, s = mu_snow(cond, tire)
            except (ValueError, TypeError):
                continue
            if mu is None:
                continue
            resist = CRR + s
            for kind, dt in COMBOS:
                geo = vd.geometry(kind, dt)
                rmid = sum(EXP.awd_rear_max) / 2
                v2c = v2_grade(mu, dt, resist)
                rows.append(
                    dict(
                        condition=cond,
                        tire=tire,
                        vehicle=kind,
                        drivetrain=dt,
                        mu=mu,
                        snow=s,
                        v2_climb=v2c,
                        v2_restart=v2c,
                        exp_climb=vd.max_grade_pct(mu, dt, geo, resist, rear_max=rmid),
                        exp_restart=vd.restart_grade_pct(
                            mu, dt, geo, resist, EXP.start_accel_mps2, rear_max=rmid
                        ),
                        exp_restart_0=vd.restart_grade_pct(mu, dt, geo, resist, 0.0, rear_max=rmid),
                        **{
                            f"{tag}_margin_{g}": (
                                mu * SYNTHETIC_UTILIZATION[dt] - g / 100 - resist
                                if tag == "v2"
                                else vd.margin(mu, dt, geo, g / 100, resist, rear_max=rmid)
                            )
                            for tag in ("v2", "exp")
                            for g in (5, 10, 15)
                        },
                    )
                )
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "tables.csv", index=False)
    print(len(t), "rows")


# ---------------------------------------------------------------- paired Monte Carlo grid


def _grid_task(args):
    kind, dt, tire, cond = args
    rows = []
    for start in (False, True):
        for model in ("v2", "dyn-exp1"):
            for g in GRADES:
                try:
                    r = exp_label(kind, dt, tire, cond, g, model, start)
                    err = ""
                except Exception as e:  # noqa: BLE001
                    r, err = {}, repr(e)
                rows.append(
                    dict(
                        experiment="hill_start" if start else "climb",
                        model=model,
                        vehicle=kind,
                        drivetrain=dt,
                        tire=tire,
                        condition=cond,
                        grade=g,
                        error=err,
                        **{k: r.get(k, np.nan) for k in vv.RATES},
                    )
                )
    return rows


def grid(args):
    OUT.mkdir(parents=True, exist_ok=True)
    tasks = [(k, d, t, c) for k, d in COMBOS for t in TIRES for c in CONDS]
    rows = []
    with ProcessPoolExecutor(args.workers) as pool:
        for i, part in enumerate(pool.map(_grid_task, tasks)):
            rows += part
            if i % 25 == 0:
                print(i, len(tasks), flush=True)
    g = pd.DataFrame(rows)
    g.to_csv(OUT / "grid.csv", index=False)
    print(len(g), "runs,", (g.error != "").sum() if "error" in g else 0, "errors")


def crossings():
    g = pd.read_csv(OUT / "grid.csv", keep_default_na=False, na_values=[""])
    out = []
    for keys, d in g.groupby(["experiment", "model", "vehicle", "drivetrain", "tire", "condition"]):
        key = (
            "hill_start_exceedance_rate" if keys[0] == "hill_start" else "traction_exceedance_rate"
        )
        d = d.sort_values("grade")
        x, y = d.grade.to_numpy(), d[key].to_numpy(float)
        out.append(
            dict(zip(["experiment", "model", "vehicle", "drivetrain", "tire", "condition"], keys))
            | {f"grade_rate_{int(q * 100):02d}": vv.crossing(x, y, q) for q in (0.05, 0.5, 0.95)}
        )
    c = pd.DataFrame(out)
    c.to_csv(OUT / "crossings.csv", index=False)
    return c


# ---------------------------------------------------------------- sensitivity


CASES = [
    ("sedan", "fwd", "packed_snow", "all_season"),
    ("sedan", "fwd", "ice", "winter"),
    ("pickup", "rwd", "packed_snow", "all_season"),
    ("crossover", "awd", "packed_snow", "all_season"),
    ("crossover", "awd", "ice", "winter"),
]


def _grades(dt, geo, mu, resist, accel, rear, phi):
    climb = vd.max_grade_pct(mu, dt, geo, resist, rear_max=rear, front_share=phi)
    restart = vd.restart_grade_pct(mu, dt, geo, resist, accel, rear_max=rear, front_share=phi)
    return climb, restart


def sensitivity(_):
    rows = []
    for kind, dt, cond, tire in CASES:
        geo = vd.geometry(kind, dt)
        mu, s = mu_snow(cond, tire)
        base = dict(
            phi=geo.front_share,
            chi=geo.h_over_l,
            mu=mu,
            crr=CRR,
            accel=EXP.start_accel_mps2,
            rear=sum(EXP.awd_rear_max) / 2,
        )
        ranges = dict(
            phi=(geo.front_share - geo.spread, geo.front_share + geo.spread),
            chi=(geo.h_over_l - 0.03, geo.h_over_l + 0.03),
            mu=(0.7 * mu, 1.3 * mu),
            crr=(0.8 * CRR, 1.2 * CRR),
            accel=(0.1, 0.6),
            rear=(0.3, 1.0),
        )

        def run(p):
            g = vd.Geometry(p["phi"], p["chi"], 0)
            return _grades(dt, g, p["mu"], p["crr"] + s, p["accel"], p["rear"], None)

        c0, r0 = run(base)
        for name, (lo, hi) in ranges.items():
            for side, val in (("low", lo), ("high", hi)):
                c, r = run(base | {name: val})
                rows.append(
                    dict(
                        case=f"{kind} {dt}, {cond.replace('_', ' ')}, {tire.replace('_', '-')}",
                        parameter=name,
                        side=side,
                        value=val,
                        climb=c,
                        restart=r,
                        climb_base=c0,
                        restart_base=r0,
                    )
                )
    pd.DataFrame(rows).to_csv(OUT / "sensitivity.csv", index=False)
    print(pd.DataFrame(rows).round(2).to_string())


# ---------------------------------------------------------------- paired pilot

_STATE = {}


def _load():
    import pickle

    _STATE["plan"] = pickle.loads(ls.PLAN.read_bytes())
    base = json.loads(ls.CONFIG.read_text())
    _STATE["cfg"] = dict(
        production=base,
        v2=base | {"label_rules": "v2", "vehicle_dynamics": "v2"},
        exp=vd.load_config(CONFIG),
    )


def canonical(out):
    meta = {
        k: v for k, v in out["metadata"].items() if k not in ("label_rules", "vehicle_dynamics")
    }
    diag = {k: v for k, v in out["diagnostics"].items() if k != "runtime_s"}
    return json.dumps(out | {"metadata": meta, "diagnostics": diag}, sort_keys=True, default=repr)


def _pilot_task(ids):
    (by_id, roads), cfgs = _STATE["plan"], _STATE["cfg"]
    rows = []
    for i in ids:
        row = by_id[i]
        road = roads[row["road_id"]]
        prod = run_one(cfgs["production"], row, road)
        v2 = vd.run_one(cfgs["v2"], row, road)
        exp = vd.run_one(cfgs["exp"], row, road)
        rec = dict(
            scenario_id=i,
            v2_identical_to_production=canonical(prod) == canonical(v2),
            exp_features_identical=json.dumps(prod["features"], sort_keys=True, default=repr)
            == json.dumps(exp["features"], sort_keys=True, default=repr),
            exp_tag=exp["metadata"]["vehicle_dynamics"],
        )
        for tag, out in (("v2", prod), ("exp", exp)):
            rec[f"{tag}_quality"] = out["metadata"]["quality"]
            rec |= {f"{tag}_{k}": out["targets"][k] for k in TARGETS}
        rows.append(rec)
    return rows


def pilot(args):
    import pickle

    OUT.mkdir(parents=True, exist_ok=True)
    by_id, _ = pickle.loads(ls.PLAN.read_bytes())
    m = ls.strata()
    d = pd.DataFrame(by_id.values()).set_index("scenario_id").join(m[["quality", "stratum"]])
    d = d[d.quality == "eligible"]
    d["stops"] = np.where(d.stop_positions != "[]", "stops", "no_stops")
    rng = np.random.default_rng(PILOT_SEED)
    picked = []
    for (dt, st), g in d.groupby(["drivetrain", "stops"]):
        take = rng.choice(np.array(sorted(g.index)), PILOT[st], replace=False)
        picked.append(d.loc[sorted(take)].assign(weight=len(g) / PILOT[st]))
    s = pd.concat(picked)
    cols = ["drivetrain", "vehicle_type", "tire_type", "stops", "stratum", "road_stratum", "weight"]
    s[cols].to_csv(OUT / "pilot_sample.csv")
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
        both = np.isnan(a) & np.isnan(b)
        diffs[k] = float(np.nanmax(np.where(both, 0, np.abs(a - b)), initial=0))
        diffs[k] = diffs[k] if not (np.isnan(a) ^ np.isnan(b)).any() else float("inf")
    e = r[(r.v2_quality == "eligible") & (r.exp_quality == "eligible")].copy()
    e["delta"] = e[f"exp_{PRIMARY}"] - e[f"v2_{PRIMARY}"]
    e["hs_delta"] = e.exp_hill_start_exceedance_rate - e.v2_hill_start_exceedance_rate
    e["tr_delta"] = e.exp_traction_exceedance_rate - e.v2_traction_exceedance_rate
    c2, c3 = ls.category(e[f"v2_{PRIMARY}"]), ls.category(e[f"exp_{PRIMARY}"])
    e["category_changed"] = c2 != c3
    by = e.groupby(["drivetrain", "stops"]).agg(
        routes=("delta", "size"),
        mean_route=("delta", "mean"),
        mean_abs_route=("delta", lambda x: x.abs().mean()),
        max_abs_route=("delta", lambda x: x.abs().max()),
        share_up=("delta", lambda x: (x > 1e-12).mean()),
        share_down=("delta", lambda x: (x < -1e-12).mean()),
        mean_traction=("tr_delta", "mean"),
        mean_hill_start=("hs_delta", "mean"),
        category_changed=("category_changed", "mean"),
    )
    w = e.weight / e.weight.sum()
    summary = dict(
        routes=len(r),
        v2_identical_to_production=int(r.v2_identical_to_production.sum()),
        max_abs_diff_v2_vs_stored_labels=diffs,
        exp_features_identical=int(r.exp_features_identical.sum()),
        quality_changed=int((r.v2_quality != r.exp_quality).sum()),
        eligible_both=len(e),
        weighted_mean_route_change=float((w * e.delta).sum()),
        weighted_mean_abs_route_change=float((w * e.delta.abs()).sum()),
        mean_change_by_rate={
            k: float((e[f"exp_{k}"] - e[f"v2_{k}"]).mean()) for k in RATES.values()
        },
        category_changed=int(e.category_changed.sum()),
    )
    (OUT / "pilot_summary.json").write_text(json.dumps(summary, indent=2))
    by.to_csv(OUT / "pilot_by_group.csv")
    print(json.dumps(summary, indent=2))
    print(by.round(3).to_string())


# ---------------------------------------------------------------- evidence and plots

V40 = 40 / 3.6


def mu_stop(d):
    """Mean ABS deceleration over a 40 km/h stop, as a fraction of g (a same-site mu proxy)."""
    return V40**2 / (2 * G * d)


# JAF user tests at Shibetsu, Hokkaido, original pages read (docs/vehicle_dynamics_10c6b1.md).
# T1 2017-02-12 climbing-test: FWD compact (Nissan Note in photos), 50 m slopes, 3 runs each,
# "flat" = start on the flat below the slope, "restart" = stop part-way up and restart.
# Same-site ABS stops 2017-02-13 (40 km/h, mean of 3) give the mu proxy per tyre.
# G1 2018-02-14 4wd-2wd-comparison: studless, flat start then steady climb; level ABS stops.
JAF = [
    # test, vehicle, preset, drivetrain, tyre, stop distance m, surface, grade, mode, outcome
    ("T1", "FWD compact", "hatchback", "fwd", "summer", 29.9, "packed", 12, "flat", False),
    ("T1", "FWD compact", "hatchback", "fwd", "summer", 29.9, "packed", 12, "restart", False),
    ("T1", "FWD compact", "hatchback", "fwd", "studless", 17.3, "packed", 12, "flat", True),
    ("T1", "FWD compact", "hatchback", "fwd", "studless", 17.3, "packed", 20, "flat", True),
    ("T1", "FWD compact", "hatchback", "fwd", "studless", 17.3, "packed", 12, "restart", True),
    ("T1", "FWD compact", "hatchback", "fwd", "studless", 17.3, "packed", 20, "restart", False),
    ("T1", "FWD compact", "hatchback", "fwd", "all-season", 22.7, "packed", 12, "flat", True),
    ("T1", "FWD compact", "hatchback", "fwd", "all-season", 22.7, "packed", 20, "flat", False),
    ("T1", "FWD compact", "hatchback", "fwd", "all-season", 22.7, "packed", 12, "restart", False),
    ("T1", "FWD compact", "hatchback", "fwd", "AutoSock", 20.1, "packed", 12, "restart", True),
    ("T1", "FWD compact", "hatchback", "fwd", "AutoSock", 20.1, "packed", 20, "flat", False),
    ("T1", "FWD compact", "hatchback", "fwd", "spray", 24.1, "packed", 12, "restart", False),
    ("T1", "FWD compact", "hatchback", "fwd", "studless", 78.5, "ice", 9, "flat", False),
    ("G1", "Suzuki Wagon R", "hatchback", "fwd", "studless", 20.6, "packed", 9, "flat", True),
    ("G1", "Suzuki Wagon R", "hatchback", "fwd", "studless", 20.6, "packed", 20, "flat", False),
    ("G1", "Toyota Prius", "sedan", "fwd", "studless", 22.0, "packed", 20, "flat", False),
    ("G1", "Toyota C-HR", "crossover", "awd", "studless", 22.0, "packed", 20, "flat", True),
    ("G1", "Toyota Prado", "suv", "four_wd", "studless", 20.0, "packed", 20, "flat", True),
]


# Michigan State Police 2015 (NIJ 250594): Dodge Charger RWD and AWD on the same packed snow, mean
# 0-30 mph full-throttle acceleration (ft/s2, 10 runs, traction control on / off).
MSP = {
    "Nokian": ((4.91, 5.00), (9.99, 9.97)),
    "Goodyear UltraGrip": ((4.73, 5.88), (10.30, 10.47)),
    "Firestone Firehawk": ((3.67, 3.72), (7.14, 7.37)),
    "Firehawk PVS": ((4.54, 5.56), (10.93, 11.27)),
}
FT = 0.3048


def msp():
    """Predict the RWD flat acceleration from the AWD one on the same tyre, both models.

    mu is inferred from the AWD run as a/g + crr (an ideal AWD); the Charger's own axle loads are
    not published, so the NHTSA RWD-car medians stand in. This tests the RWD/AWD ratio, not mu.
    """
    geo = vd.geometry("sedan", "rwd")
    rows = []
    for tyre, (rwd, awd) in MSP.items():
        for k, tc in enumerate(("on", "off")):
            mu = awd[k] * FT / G + CRR
            exp = (mu * (1 - geo.front_share) - CRR) / (1 - mu * geo.h_over_l)
            v2 = mu * SYNTHETIC_UTILIZATION["rwd"] - CRR
            v2_awd = mu * SYNTHETIC_UTILIZATION["awd"] - CRR
            rows.append(
                dict(
                    tyre=tyre,
                    traction_control=tc,
                    awd_g=awd[k] * FT / G,
                    rwd_measured_g=rwd[k] * FT / G,
                    mu_inferred=mu,
                    rwd_exp_g=exp,
                    rwd_v2_g=v2,
                    ratio_measured=awd[k] / rwd[k],
                    ratio_exp=(mu - CRR) / exp,
                    ratio_v2=v2_awd / v2,
                )
            )
    return pd.DataFrame(rows)


def evidence(_):
    rows = []
    a = EXP.start_accel_mps2
    for test, car, kind, dt, tire, dist, surf, grade, mode, ok in JAF:
        geo = vd.geometry(kind, dt)
        mu = mu_stop(dist)
        rec = dict(
            test=test,
            vehicle=car,
            drivetrain=dt,
            tyre=tire,
            surface=surf,
            grade=grade,
            mode=mode,
            observed="pass" if ok else "fail",
            mu_proxy=mu,
        )
        for tag, f in (("low", 0.85), ("mid", 1.0), ("high", 1.15)):
            m = mu * f
            v2 = v2_grade(m, dt, CRR)
            climb = vd.max_grade_pct(m, dt, geo, CRR, rear_max=sum(EXP.awd_rear_max) / 2)
            restart = vd.restart_grade_pct(m, dt, geo, CRR, a, rear_max=sum(EXP.awd_rear_max) / 2)
            rec |= {f"v2_{tag}": v2, f"exp_climb_{tag}": climb, f"exp_restart_{tag}": restart}

        def verdict(key):
            lo, mid, hi = (np.nan_to_num(rec[f"{key}_{t}"]) for t in ("low", "mid", "high"))
            pred = mid >= grade
            if lo < grade <= hi and not (pred == ok):
                return "within mu band"
            return "agrees" if pred == ok else "disagrees"

        rec["v2_verdict"] = verdict("v2")
        rec["exp_verdict"] = verdict("exp_restart" if mode == "restart" else "exp_climb")
        if mode == "flat" and ok and np.nan_to_num(rec["exp_climb_mid"]) < grade:
            rec["exp_verdict"] += " (run-up momentum)"
        rows.append(rec)
    e = pd.DataFrame(rows)
    e.to_csv(OUT / "evidence.csv", index=False)
    # Starting accelerations consistent with every T1 restart outcome, at the mid mu proxy.
    span = []
    restarts = sum(1 for j in JAF if j[0] == "T1" and j[8] == "restart")
    for acc in np.arange(0.0, 1.51, 0.05):
        good = 0
        for test, _, kind, dt, _, dist, _, grade, mode, ok in JAF:
            if test == "T1" and mode == "restart":
                r = vd.restart_grade_pct(mu_stop(dist), dt, vd.geometry(kind, dt), CRR, acc)
                good += (np.nan_to_num(r) >= grade) == ok
        span.append(dict(start_accel=round(acc, 2), consistent=good, cases=restarts))
    pd.DataFrame(span).to_csv(OUT / "evidence_accel.csv", index=False)
    msp().to_csv(OUT / "evidence_msp.csv", index=False)
    print(
        e[
            [
                "test",
                "vehicle",
                "tyre",
                "grade",
                "mode",
                "observed",
                "mu_proxy",
                "v2_mid",
                "exp_climb_mid",
                "exp_restart_mid",
                "v2_verdict",
                "exp_verdict",
            ]
        ]
        .round(3)
        .to_string()
    )
    print(pd.DataFrame(span).to_string())
    print(msp().round(3).to_string())


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    INK, GRID, MUTED, SLOTS = ls.INK, ls.GRID, ls.MUTED, ls.SLOTS
    t = pd.read_csv(OUT / "tables.csv")
    names = [
        f"{k} {d.replace('four_wd', '4wd').upper() if d != 'four_wd' else '4WD'}" for k, d in COMBOS
    ]

    # 1 maximum climb and restart grades per vehicle and drivetrain
    fig, axes = plt.subplots(1, 3, figsize=(11, 4.6), sharey=True)
    panels = (("packed_snow", "all_season"), ("packed_snow", "winter"), ("ice", "winter"))
    for ax, (cond, tire) in zip(axes, panels, strict=True):
        d = t[(t.condition == cond) & (t.tire == tire)].set_index(["vehicle", "drivetrain"])
        y = np.arange(len(COMBOS))[::-1]
        rows = d.loc[COMBOS]
        for j, (col, lab, mk) in enumerate(
            (
                ("v2_climb", "v2 (climb = restart)", "o"),
                ("exp_climb", "dyn-exp1 steady climb", "s"),
                ("exp_restart", f"dyn-exp1 restart ({EXP.start_accel_mps2} m/s²)", "D"),
            )
        ):
            ax.scatter(
                np.fmin(rows[col], 40),
                y + (1 - j) * 0.22,
                s=22,
                marker=mk,
                color=SLOTS[j],
                label=lab,
                zorder=3,
            )
        ax.set_yticks(y, names, fontsize=8)
        ax.set_xlim(0, 40)
        ax.set_xlabel("steepest grade (%)", fontsize=8)
        ax.set_title(
            f"{cond.replace('_', ' ')}, {tire.replace('_', '-')} (μ {rows.mu.iloc[0]:.2f})",
            fontsize=9,
            color=INK,
        )
        ls._style(ax, "x")
    axes[0].legend(frameon=False, fontsize=7, loc="lower right")
    fig.suptitle(
        "Central closed-form limits; model outputs, not measurements", fontsize=9, color=MUTED
    )
    fig.tight_layout()
    fig.savefig(FIG / "max_grades.png", dpi=160)
    plt.close(fig)

    # 2 JAF T1 hill starts and climbs against predictions
    e = pd.read_csv(OUT / "evidence.csv")
    e = e[e.test == "T1"].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(7.4, 4.8))
    labels = [
        f"{r.tyre}, {r.surface} {r.grade}%, {'restart' if r.mode == 'restart' else 'run-up'}"
        for r in e.itertuples()
    ]
    y = np.arange(len(e))[::-1]
    for j, (col, lab) in enumerate(
        (("v2", "v2 limit"), ("exp_climb", "dyn-exp1 climb"), ("exp_restart", "dyn-exp1 restart"))
    ):
        mid = e[f"{col}_mid"].fillna(0)
        ax.errorbar(
            mid,
            y + (1 - j) * 0.22,
            xerr=[mid - e[f"{col}_low"].fillna(0), e[f"{col}_high"].fillna(0) - mid],
            fmt="o",
            ms=4,
            lw=1,
            color=SLOTS[j],
            label=lab,
        )
    for yy, r in zip(y, e.itertuples(), strict=True):
        ax.scatter(r.grade, yy, marker="|", s=160, color=INK, zorder=4)
        ax.text(
            31,
            yy,
            r.observed,
            fontsize=7,
            va="center",
            color=INK,
        )
    ax.set_yticks(y, labels, fontsize=7)
    ax.set_xlim(0, 33)
    ax.set_xlabel("grade (%); bar = tested grade, error bar = mu proxy ±15 %", fontsize=8)
    ax.set_title(
        "JAF 2017 FWD compact: tested outcome vs predicted limit", fontsize=9, color=INK, pad=22
    )
    ax.legend(frameon=False, fontsize=7, loc="lower center", bbox_to_anchor=(0.5, 1.04), ncol=3)
    ls._style(ax, "x")
    fig.tight_layout()
    fig.savefig(FIG / "jaf_t1.png", dpi=160)
    plt.close(fig)

    # 3 restart grade against starting acceleration
    acc = pd.read_csv(OUT / "evidence_accel.csv")
    ok = acc[acc.consistent == acc.cases].start_accel
    fig, ax = plt.subplots(figsize=(6.2, 4.2))
    a = np.linspace(0, 1.5, 61)
    mu = mu_stop(22.7)
    for j, (kind, dt) in enumerate(
        (("hatchback", "fwd"), ("pickup", "rwd"), ("crossover", "awd"), ("suv", "four_wd"))
    ):
        geo = vd.geometry(kind, dt)
        r = [
            vd.restart_grade_pct(mu, dt, geo, CRR, x, rear_max=sum(EXP.awd_rear_max) / 2) for x in a
        ]
        name = f"{kind} {dt.replace('four_wd', '4WD')}"
        if dt == "four_wd":
            name += " (equal to AWD here)"
        ax.plot(a, r, "--" if dt == "four_wd" else "-", color=SLOTS[j], lw=2, label=name)
    if len(ok):
        ax.axvspan(
            ok.min(),
            ok.max(),
            color=GRID,
            alpha=0.6,
            lw=0,
            label="consistent with all JAF T1 restarts",
        )
    ax.axvline(EXP.start_accel_mps2, color=INK, lw=0.8, ls="--")
    ax.set_xlabel("starting acceleration (m/s²)", fontsize=8)
    ax.set_ylabel("steepest restart grade (%)", fontsize=8)
    ax.set_title(
        f"Restart limit at μ {mu:.2f} (JAF all-season packed-snow proxy)", fontsize=9, color=INK
    )
    ax.legend(frameon=False, fontsize=7)
    ls._style(ax, "both")
    fig.tight_layout()
    fig.savefig(FIG / "restart_vs_accel.png", dpi=160)
    plt.close(fig)

    # 4 sensitivity
    sd = pd.read_csv(OUT / "sensitivity.csv")
    cases = list(dict.fromkeys(sd.case))
    fig, axes = plt.subplots(len(cases), 2, figsize=(9, 2.0 * len(cases)), sharex="col")
    for i, c in enumerate(cases):
        d = sd[sd.case == c]
        for j, col in enumerate(("climb", "restart")):
            ax = axes[i, j]
            base = d[f"{col}_base"].iloc[0]
            params = list(dict.fromkeys(d.parameter))
            for k, p in enumerate(params):
                q = d[d.parameter == p].set_index("side")[col].fillna(0) - base
                ax.barh(k, q["high"], color=SLOTS[0], height=0.35)
                ax.barh(k + 0.36, q["low"], color=SLOTS[1], height=0.35)
            ax.set_yticks(np.arange(len(params)) + 0.18, params, fontsize=7)
            ax.axvline(0, color=INK, lw=0.8)
            ax.set_title(f"{c}: {col} {base:.1f} %", fontsize=8, color=INK)
            ls._style(ax, "x")
    axes[-1, 0].set_xlabel(
        "change in grade (points); blue = high end, orange = low end", fontsize=8
    )
    fig.tight_layout()
    fig.savefig(FIG / "sensitivity.png", dpi=160)
    plt.close(fig)

    # 5 Monte Carlo rate curves, paired
    g = pd.read_csv(OUT / "grid.csv", keep_default_na=False, na_values=[""])
    sel = [("sedan", "fwd"), ("pickup", "rwd"), ("crossover", "awd"), ("suv", "four_wd")]
    fig, axes = plt.subplots(2, 4, figsize=(12, 5.6), sharex=True, sharey=True)
    for row, exp in enumerate(("climb", "hill_start")):
        key = "hill_start_exceedance_rate" if exp == "hill_start" else "traction_exceedance_rate"
        for col, (kind, dt) in enumerate(sel):
            ax = axes[row, col]
            for j, tire in enumerate(("all_season", "winter")):
                for model, ls_ in (("v2", ":"), ("dyn-exp1", "-")):
                    d = g[
                        (g.experiment == exp)
                        & (g.model == model)
                        & (g.vehicle == kind)
                        & (g.drivetrain == dt)
                        & (g.tire == tire)
                        & (g.condition == "packed_snow")
                    ].sort_values("grade")
                    ax.plot(
                        d.grade,
                        d[key],
                        ls_,
                        color=SLOTS[j],
                        lw=1.6,
                        label=f"{tire.replace('_', '-')}, {model}",
                    )
            ax.set_title(
                f"{kind} {dt.replace('four_wd', '4WD')}: {exp.replace('_', ' ')}",
                fontsize=8,
                color=INK,
            )
            ls._style(ax, "both")
    axes[0, 0].legend(frameon=False, fontsize=6)
    for ax in axes[1]:
        ax.set_xlabel("grade (%)", fontsize=8)
    for ax in axes[:, 0]:
        ax.set_ylabel("exceedance rate (packed snow)", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "rate_vs_grade.png", dpi=160)
    plt.close(fig)

    # 6 pilot
    if (OUT / "pilot_runs.csv").exists():
        s = pd.read_csv(OUT / "pilot_sample.csv", index_col=0)
        r = pd.read_csv(OUT / "pilot_runs.csv", index_col=0).join(s)
        r = r[(r.v2_quality == "eligible") & (r.exp_quality == "eligible")]
        fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.6))
        for ax, (key, title) in zip(
            axes,
            ((PRIMARY, "route rate"), ("hill_start_exceedance_rate", "hill-start rate")),
            strict=True,
        ):
            for j, dt in enumerate(("fwd", "rwd", "awd", "four_wd")):
                d = r[r.drivetrain == dt]
                ax.scatter(
                    d[f"v2_{key}"],
                    d[f"exp_{key}"],
                    s=12,
                    alpha=0.7,
                    lw=0,
                    color=SLOTS[j],
                    label=f"{dt.replace('four_wd', '4WD')} ({len(d)})",
                )
            ax.plot([0, 1], [0, 1], color=INK, lw=0.8)
            ax.set_xlabel(f"v2 {title} (frozen)", fontsize=8)
            ax.set_ylabel(f"dyn-exp1 {title}", fontsize=8)
            ax.set_title(f"Pilot, same routes and seeds: {title}", fontsize=9, color=INK)
            ls._style(ax, "both")
        axes[0].legend(frameon=False, fontsize=7, loc="lower right")
        fig.tight_layout()
        fig.savefig(FIG / "pilot.png", dpi=160)
        plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    for name, fn in (
        ("math", math),
        ("tables", tables),
        ("sensitivity", sensitivity),
        ("evidence", evidence),
        ("plots", plots),
        ("report", report),
    ):
        sub.add_parser(name).set_defaults(fn=fn)
    for name, fn, workers in (("grid", grid, 8), ("pilot", pilot, 7)):
        q = sub.add_parser(name)
        q.add_argument("--workers", type=int, default=workers)
        q.set_defaults(fn=fn)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
