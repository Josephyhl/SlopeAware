"""Phase 10C.3A: models trained on the 20,000-configuration dynamic-speed dataset.

Stages (each cached under data/experiments/v2_dynamic_20k):
  references  dynamic-speed Monte Carlo on the development routes and the controlled grid
  models      seven models, five seeds for the strongest, cohort and subset metrics
  curves      learning curves at 25-100% of the training groups
Experimental models go to data/models/v2_dynamic_20k, never to the release.
"""

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import joblib
import model_diagnostics as md
import numpy as np
import pandas as pd
import v2_experiments as base
from catboost import CatBoostRegressor
from lightgbm import LGBMRegressor
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from slopeaware.dataset.kinematics import GEOMETRY, KINEMATIC
from slopeaware.dataset.schema import CATEGORIES
from slopeaware.friction.evidence import registry
from slopeaware.friction.model import friction_profile
from slopeaware.friction.tires import TireConfiguration
from slopeaware.ml import v2 as ex
from slopeaware.pipeline import model as mi
from slopeaware.research import live_routes
from slopeaware.risk.monte_carlo import Settings, simulate
from slopeaware.surface.local import COMPACT, CURVES, RUNS
from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration
from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION
from slopeaware.vehicle.snow_resistance import SnowModel
from slopeaware.vehicle.speed_profile import DRIVERS

ROOT = Path(__file__).resolve().parents[1]

DATA = ROOT / "data/datasets/v2_dynamic_20k"
EXP = ROOT / "data/experiments/v2_dynamic_20k"
MODELS = ROOT / "data/models/v2_dynamic_20k"
CFG = json.loads((ROOT / "configs/dataset_v2_dynamic_20k.json").read_text())
DRIVER = DRIVERS[CFG["speed_profile"]]
DYN = (
    "dyn_max_lateral_g_on_ice",
    "dyn_max_combined_g_on_ice",
    "dyn_max_lateral_g_on_snow",
    "dyn_max_combined_g_on_snow",
)
NAMES = ("dummy", "ridge", "rf", "xgb", "xgb_dyn", "lgbm", "catboost")
SEEDS = range(5)


def columns(used, interactions=False):
    """V1 and refined local inputs without width or steady-speed terms, the 20 m geometry and
    the kinematic summary; the dynamic-speed interactions only when asked."""
    kept = [c for c in (*used, *COMPACT, *CURVES, *RUNS) if c not in ex.DYNAMIC_DROPPED]
    geometry = [c for c in GEOMETRY if "30m" not in c]
    kinematic = [c for c in KINEMATIC if c not in DYN]
    return [*kept, *geometry, *kinematic, *(DYN if interactions else ())]


def preprocess(cols, scale=False):
    numeric = SimpleImputer(strategy="median", add_indicator=True)
    if scale:
        numeric = Pipeline([("impute", numeric), ("scale", StandardScaler())])
    cat = Pipeline(
        [
            ("missing", SimpleImputer(strategy="constant", fill_value="__missing__")),
            ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    return ColumnTransformer(
        [
            ("numeric", numeric, [c for c in cols if c not in CATEGORIES]),
            ("category", cat, [c for c in cols if c in CATEGORIES]),
        ]
    )


def estimator(name, params, seed):
    if name == "dummy":
        return DummyRegressor()
    if name == "ridge":
        return Ridge(alpha=1.0)
    if name == "rf":
        return RandomForestRegressor(
            n_estimators=300, min_samples_leaf=2, max_features=0.33, n_jobs=6, random_state=seed
        )
    if name == "lgbm":
        return LGBMRegressor(
            objective="cross_entropy",
            n_estimators=800,
            learning_rate=0.03,
            num_leaves=63,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            random_state=seed,
            n_jobs=6,
            verbose=-1,
        )
    if name == "catboost":
        return CatBoostRegressor(
            iterations=1500,
            depth=8,
            learning_rate=0.05,
            random_seed=seed,
            thread_count=6,
            verbose=0,
        )
    return ex.pipeline([], params, seed).named_steps["model"]


def fit(name, cols, x, y, params, seed):
    """Preprocessing is part of the pipeline, so it is fitted on training rows only."""
    p = Pipeline(
        [
            ("preprocess", preprocess(cols, name == "ridge")),
            ("model", estimator(name, params, seed)),
        ]
    )
    start = time.perf_counter()
    p.fit(x[cols], y)
    return p, time.perf_counter() - start


def predict(model, cols, x):
    return np.clip(model.predict(x[cols]), 0, 1)


def load(split):
    x, y, m = ex.load_v2(DATA, split)
    k = pd.read_csv(DATA / "kinematics.csv", index_col="scenario_id").reindex(x.index)
    return x.join(k), y, m


def subsets(x, m):
    """Validation cohorts and the physical subsets the phase asks for."""
    real, rep = m.source.eq("real"), m.cohort.eq("representative")
    icy = x.estimated_icy_ratio
    out = {
        "all": np.ones(len(x), bool),
        "representative, real": real & rep,
        "representative, synthetic": ~real & rep,
        "stress, real": real & ~rep,
        "stress, synthetic": ~real & ~rep,
        "partial ice": icy.gt(0) & icy.lt(1),
        "ice under 10%": icy.gt(0) & icy.le(0.1),
        "tight junction (radius <= 15 m)": x.genuine_min_turn_radius_m.le(15),
        "steep (>= 15% over 20 m)": x.max_uphill_grade_20m_pct.ge(15),
        "driveway stratum": m.road_stratum.eq("driveway"),
        "uphill restart (stop on >= 6%)": x.max_uphill_grade_at_stop_pct.ge(6),
        "deep snow (>= 8 cm)": x.estimated_snow_depth_cm.ge(8),
    }
    return {k: np.asarray(v, bool) for k, v in out.items()}


def score(y, preds, masks, cov):
    rows = []
    for s, mask in masks.items():
        for k, p in preds.items():
            if mask.sum() >= 5:
                rows.append(
                    dict(set=s, model=k, coverage=float(cov[k][mask].mean()))
                    | ex.metrics(y[mask], p[mask])
                )
    return pd.DataFrame(rows)


# Dynamic-speed Monte Carlo references -------------------------------------------------------


def simulate_dynamic(task):
    """live_routes.simulate_rate with the frozen 10C.3A specification: evidence registry,
    typical driver."""
    road_id, ph, config, seed = task
    v = dict(zip(live_routes.KEYS, config))
    vehicle = VehicleConfiguration(
        v["vehicle_type"],
        v["drivetrain"],
        TireConfiguration(v["tire_type"], v["traction_device"]),
        v["transmission"],
        *CFG["presets"][v["vehicle_type"]],
    )
    speed = v["speed_kmh"] / 3.6
    table = registry(CFG["friction_registry"])
    sections = friction_profile(
        road_id,
        ph.surface,
        ph.states,
        vehicle.tire,
        ph.end,
        mode="synthetic",
        speed_mps=speed,
        registry=table,
    )
    r = simulate(
        vehicle,
        sections,
        ph.surface,
        ph.profile,
        ph.geometry,
        ph.end,
        speed,
        parameters=Assumptions(
            SYNTHETIC_UTILIZATION[vehicle.drivetrain], 0.012, rolling_basis="background"
        ),
        snow_model=SnowModel("synthetic_depth", k_underbody=0.1),
        mode="synthetic",
        registry=table,
        driver=DRIVER,
        mixed_surface_policy="synthetic_mixture",
        weighting="equal",
        config=Settings(CFG["samples"], seed, CFG["mc_batch_size"], CFG["uncertainty"]),
    ).route
    rate = r["route_exceedance_rate"]
    ok = (
        np.isfinite(rate)
        and r["route_evaluable_sample_count"] >= CFG["minimum_evaluable"]
        and r["route_coverage_ratio"] >= CFG["minimum_coverage"]
    )
    return dict(sim=float(rate), sim_eligible=bool(ok))


def kin(ph, speed):
    return mi.window_kinematics(ph, speed, DRIVER)


def references(workers):
    m = live_routes.routes(None)
    rows, tasks = [], []
    for name in live_routes.ROUTES:
        _, phs = live_routes.physicals(m[name])
        for (scenario, w), ph in phs.items():
            for c, cfg in enumerate(live_routes.CONFIGS):
                seed = 1000 * c + 10 * w + mi.SCENARIOS.index(scenario)
                rows.append(dict(route=name, scenario=scenario, window=w, config=c))
                tasks.append((f"{name}:{w}", ph, cfg, seed))
    points = md.controlled_points(m)
    for i, (factor, level, ph, cfg) in enumerate(points):
        rows.append(dict(route="controlled", factor=factor, level=level, config=i))
        tasks.append(("controlled", ph, cfg, 9000 + i))
    start = time.perf_counter()
    with ProcessPoolExecutor(workers) as pool:
        sims = list(pool.map(simulate_dynamic, tasks, chunksize=4))
    out = pd.DataFrame([r | s for r, s in zip(rows, sims, strict=True)])
    print(f"{len(tasks)} reference simulations in {time.perf_counter() - start:.0f}s")
    EXP.mkdir(parents=True, exist_ok=True)
    out.to_csv(EXP / "reference_sims.csv", index=False)


def development_inputs(m):
    """Development windows and the controlled grid as model inputs, with kinematics computed by
    the same function live inference uses."""
    sims = pd.read_csv(EXP / "reference_sims.csv")
    x = base.window_inputs(m).drop(columns="_unknown_state_share")
    phs = {name: live_routes.physicals(m[name])[1] for name in live_routes.ROUTES}
    frames = []
    for c, cfg in enumerate(live_routes.CONFIGS):
        xc = x.assign(**dict(zip(live_routes.KEYS, cfg))).reset_index()
        k = pd.DataFrame(
            [kin(phs[r.route][(r.scenario, r.window)], cfg[5]) for r in xc.itertuples()]
        )
        frames.append(xc.join(k).assign(config=c))
    dev = pd.concat(frames, ignore_index=True).merge(
        sims[sims.route.ne("controlled")], on=["route", "scenario", "window", "config"]
    )
    points = md.controlled_points(m)
    xs = []
    for _, _, ph, cfg in points:
        xi = mi.inputs([(0, ph)], ph.end).drop(columns="_unknown_state_share")
        xi = xi.join(
            pd.DataFrame([base.local_features(ph.surface, ph.profile, ph.geometry, ph.states)])
        )
        xs.append(
            xi.assign(**dict(zip(live_routes.KEYS, cfg))).join(pd.DataFrame([kin(ph, cfg[5])]))
        )
    ctrl = pd.concat(xs, ignore_index=True)
    ref = sims[sims.route.eq("controlled")].reset_index(drop=True)
    ctrl = ctrl.join(ref[["factor", "level", "sim", "sim_eligible"]])
    return dev, ctrl


# Models -------------------------------------------------------------------------------------


def specs(used):
    plain, dyn = columns(used), columns(used, True)
    return {k: dyn if k == "xgb_dyn" else plain for k in NAMES}


def run_models(params, used):
    xt, yt, mt = load("train")
    xv, yv, mv_ = load("validation")
    cols = specs(used)
    m = live_routes.routes(None)
    dev, ctrl = development_inputs(m)
    dev_ok = dev.sim_eligible.astype(bool).to_numpy()
    masks = subsets(xv, mv_)
    preds, dev_p, ctrl_p, cov, dev_cov, perf = {}, {}, {}, {}, {}, []
    for k in NAMES:
        model, seconds = fit(k, cols[k], xt, yt, params, 0)
        preds[k], dev_p[k], ctrl_p[k] = (predict(model, cols[k], d) for d in (xv, dev, ctrl))
        dom = ex.domain(xt, cols[k])
        cov[k] = ex.covered(xv, dom).to_numpy()
        dev_cov[k] = ex.covered(dev, dom).to_numpy()
        perf.append(dict(model=k, rows=len(xt), features=len(cols[k]), fit_s=seconds))
        MODELS.mkdir(parents=True, exist_ok=True)
        joblib.dump(dict(model=model, columns=cols[k], domain=dom), MODELS / f"{k}.joblib")
        print(k, f"{seconds:.0f}s", f"MAE {np.abs(preds[k] - yv).mean():.4f}", flush=True)
    yv_ = yv.to_numpy()
    results = score(yv_, preds, masks, cov)
    boot = []
    pairs = [
        ("xgb_dyn", "xgb"),
        ("xgb", "dummy"),
        ("lgbm", "xgb"),
        ("catboost", "xgb"),
        ("rf", "xgb"),
    ]
    for s in (
        "all",
        "representative, real",
        "stress, real",
        "representative, synthetic",
        "stress, synthetic",
    ):
        mask = masks[s]
        b = ex.bootstrap(yv_[mask], {k: p[mask] for k, p in preds.items()}, mv_.group[mask], pairs)
        boot.append(b.assign(set=s))
    regions = pd.DataFrame(
        {"region": mv_.region, "cell": mv_.region.str.rsplit("_", n=1).str[0], "y": yv_}
    ).assign(**{k: np.abs(p - yv_) for k, p in preds.items()})[mv_.source.eq("real").to_numpy()]
    geo = regions.groupby("cell").agg(
        rows=("y", "size"), mean_target=("y", "mean"), **{k: (k, "mean") for k in NAMES}
    )
    ys = dev.sim.to_numpy()
    dev_rows = []
    for route in ("all", *live_routes.ROUTES):
        sel = dev_ok & (dev.route.eq(route).to_numpy() if route != "all" else True)
        for sub, extra in (
            ("all", True),
            ("partial ice", dev.estimated_icy_ratio.between(1e-9, 1 - 1e-9).to_numpy()),
        ):
            mask = sel & extra
            for k in NAMES:
                if mask.sum() >= 5:
                    dev_rows.append(
                        dict(
                            route=route,
                            subset=sub,
                            model=k,
                            coverage=float(dev_cov[k][mask].mean()),
                        )
                        | ex.metrics(ys[mask], dev_p[k][mask])
                    )
    groups = (dev.route + ":" + dev.window.astype(str))[dev_ok]
    dev_boot = ex.bootstrap(ys[dev_ok], {k: p[dev_ok] for k, p in dev_p.items()}, groups, pairs)
    ctrl_out = ctrl[["factor", "level", "sim", "sim_eligible", "estimated_icy_ratio"]].assign(
        **ctrl_p
    )
    for name, t in (
        ("training", pd.DataFrame(perf)),
        ("metrics", results),
        ("bootstrap", pd.concat(boot)),
        ("geography", geo.reset_index()),
        ("development_metrics", pd.DataFrame(dev_rows)),
        ("development_bootstrap", dev_boot),
        ("controlled", ctrl_out),
        ("validation_predictions", pd.DataFrame(preds, index=xv.index).assign(y=yv_)),
    ):
        t.to_csv(EXP / f"{name}.csv", index=name == "validation_predictions")
    # Five seeds for the three strongest tree models on the whole validation set.
    allv = results[
        results.set.eq("all") & results.model.isin(["rf", "xgb", "xgb_dyn", "lgbm", "catboost"])
    ]
    top = allv.nsmallest(3, "mae").model.tolist()
    if "xgb_dyn" not in top:
        top.append("xgb_dyn")
    if "xgb" not in top:
        top.append("xgb")
    rows = []
    for k in top:
        for s in SEEDS:
            model, _ = fit(k, cols[k], xt, yt, params, s)
            p, pd_ = predict(model, cols[k], xv), predict(model, cols[k], dev)
            for name, mask in masks.items():
                if name in (
                    "all",
                    "representative, real",
                    "stress, real",
                    "partial ice",
                    "tight junction (radius <= 15 m)",
                    "steep (>= 15% over 20 m)",
                    "uphill restart (stop on >= 6%)",
                ):
                    rows.append(dict(model=k, seed=s, set=name) | ex.metrics(yv_[mask], p[mask]))
            rows.append(
                dict(model=k, seed=s, set="development windows")
                | ex.metrics(ys[dev_ok], pd_[dev_ok])
            )
        print("seeds", k, flush=True)
    pd.DataFrame(rows).to_csv(EXP / "seed_repeats.csv", index=False)


def curves(params, used, model="xgb_dyn", repeats=3):
    """Nested subsets of training groups (roads, real windows); validation is fixed."""
    xt, yt, mt = load("train")
    xv, yv, mv_ = load("validation")
    cols = specs(used)[model]
    m = live_routes.routes(None)
    dev, _ = development_inputs(m)
    ok = dev.sim_eligible.astype(bool).to_numpy()
    masks = subsets(xv, mv_)
    groups = mt.road_id.to_numpy()
    uniq = np.unique(groups)
    rows = []
    for r in range(repeats):
        order = np.random.default_rng(r).permutation(uniq)
        for f in (0.25, 0.5, 0.75, 1.0):
            keep = np.isin(groups, order[: int(round(f * len(uniq)))])
            fitted, seconds = fit(model, cols, xt[keep], yt[keep], params, r)
            p, pdv = predict(fitted, cols, xv), predict(fitted, cols, dev)
            for s in ("all", "representative, real", "stress, real", "partial ice"):
                mask = masks[s]
                b = ex.bootstrap(
                    yv.to_numpy()[mask], {"m": p[mask]}, mv_.group[mask], [], repeats=500
                )
                rows.append(
                    dict(repeat=r, fraction=f, rows=int(keep.sum()), set=s, lo=b.lo[0], hi=b.hi[0])
                    | ex.metrics(yv.to_numpy()[mask], p[mask])
                )
            b = ex.bootstrap(
                dev.sim[ok],
                {"m": pdv[ok]},
                (dev.route + dev.window.astype(str))[ok],
                [],
                repeats=500,
            )
            rows.append(
                dict(
                    repeat=r,
                    fraction=f,
                    rows=int(keep.sum()),
                    set="development windows",
                    lo=b.lo[0],
                    hi=b.hi[0],
                )
                | ex.metrics(dev.sim[ok], pdv[ok])
            )
            print(r, f, f"{seconds:.0f}s", flush=True)
    pd.DataFrame(rows).to_csv(EXP / f"learning_curves_{model}.csv", index=False)


def dataset_summary():
    """Composition, screening, labels and cost of the generated dataset."""
    meta = pd.read_csv(DATA / "metadata.csv", index_col="scenario_id", low_memory=False)
    labels = pd.concat(
        pd.read_csv(DATA / f"labels_{s}.csv", index_col="scenario_id")
        for s in ("train", "validation")
    )
    meta = meta.join(labels[ex.TARGET])
    ok = meta.quality.eq("eligible")
    y = meta.loc[ok, ex.TARGET]
    manifest = json.loads((DATA / "manifest.json").read_text())
    screen = pd.read_csv(DATA / "screening.csv")
    first = screen[screen.attempt.eq(0)].groupby("stratum").accepted.mean()
    final = (
        meta[meta.screen_status.ne("not screened")]
        .groupby("env_stratum")
        .screen_status.apply(lambda s: s.eq("accepted").mean())
    )
    size = sum(f.stat().st_size for f in DATA.rglob("*") if f.is_file())
    tables = sum(f.stat().st_size for f in DATA.glob("*.csv"))
    out = dict(
        rows=len(meta),
        by_source=meta.source.value_counts().to_dict(),
        by_split=meta.split.value_counts().to_dict(),
        by_cohort=pd.crosstab(meta.split, meta.cohort).to_dict(),
        quality=meta.quality.value_counts().to_dict(),
        eligible_by_split_cohort=meta.groupby(["split", "cohort"])
        .quality.apply(lambda s: s.eq("eligible").mean())
        .round(3)
        .rename(index=str)
        .to_dict(),
        eligible_by_road_stratum=meta.groupby(["source", "road_stratum"])
        .quality.apply(lambda s: s.eq("eligible").mean())
        .round(3)
        .rename(index=str)
        .to_dict(),
        eligible_by_env_stratum=meta.groupby("env_stratum")
        .quality.apply(lambda s: s.eq("eligible").mean())
        .round(3)
        .to_dict(),
        screening_first_draw=first.round(3).to_dict(),
        screening_accepted=final.round(3).to_dict(),
        regions=dict(
            train=int(meta[meta.split.eq("train")].region.nunique()),
            validation=int(meta[meta.split.eq("validation")].region.nunique()),
        ),
        real_windows=dict(
            train=int(meta[meta.source.eq("real") & meta.split.eq("train")].road_id.nunique()),
            validation=int(
                meta[meta.source.eq("real") & meta.split.eq("validation")].road_id.nunique()
            ),
        ),
        labels=dict(
            mean=float(y.mean()),
            zero_share=float(y.eq(0).mean()),
            saturated_share=float(y.gt(0.75).mean()),
            bins=pd.cut(y, [-0.01, 0, 0.05, 0.25, 0.75, 1])
            .value_counts()
            .sort_index()
            .rename(index=str)
            .to_dict(),
            mean_by_cohort=meta[ok].groupby("cohort")[ex.TARGET].mean().round(3).to_dict(),
        ),
        performance=manifest["runs"],
        storage_mib=round(size / 2**20, 1),
        tables_mib=round(tables / 2**20, 1),
    )

    def keys(d):
        if isinstance(d, dict):
            return {
                "/".join(map(str, k)) if isinstance(k, tuple) else str(k): keys(v)
                for k, v in d.items()
            }
        return d

    out = keys(out)
    (EXP / "dataset_summary.json").write_text(json.dumps(out, indent=1, default=str))
    print(
        json.dumps({k: out[k] for k in ("rows", "quality", "labels", "storage_mib")}, default=str)
    )


def plots():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig_dir = ROOT / "docs/figures/v2_dynamic_20k"
    fig_dir.mkdir(parents=True, exist_ok=True)
    order = list(NAMES)
    boot = pd.read_csv(EXP / "bootstrap.csv")
    dev = pd.read_csv(EXP / "development_bootstrap.csv").assign(set="development windows")
    b = pd.concat([boot, dev])
    b = b[b.model.isin(order)]
    sets = [
        "representative, real",
        "stress, real",
        "representative, synthetic",
        "stress, synthetic",
        "development windows",
    ]
    fig, axes = plt.subplots(1, len(sets), figsize=(15, 3.4), sharey=True)
    for ax, s in zip(axes, sets):
        g = b[b.set.eq(s)].set_index("model").reindex(order)
        ax.errorbar(
            g.estimate,
            range(len(order)),
            xerr=[g.estimate - g.lo, g.hi - g.estimate],
            fmt="o",
            color="#2563eb",
        )
        ax.set_title(s, fontsize=9)
        ax.set_xlabel("MAE (95% grouped bootstrap)")
        ax.grid(alpha=0.3)
    axes[0].set_yticks(range(len(order)), order)
    axes[0].invert_yaxis()
    fig.tight_layout()
    fig.savefig(fig_dir / "model_comparison.png", dpi=130)
    plt.close(fig)

    lc = pd.read_csv(EXP / "learning_curves_xgb_dyn.csv")
    fig, ax = plt.subplots(figsize=(6, 3.6))
    for s, g in lc.groupby("set", sort=False):
        m = g.groupby("rows")[["mae", "lo", "hi"]].mean()
        ax.plot(m.index, m.mae, "o-", label=s)
        ax.fill_between(m.index, m.lo, m.hi, alpha=0.15)
    ax.set_xlabel("training rows (eligible)")
    ax.set_ylabel("MAE")
    ax.set_title("XGBoost with dynamic-speed interactions", fontsize=10)
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(fig_dir / "learning_curves.png", dpi=130)
    plt.close(fig)

    c = pd.read_csv(EXP / "controlled.csv")
    c = c[c.factor.eq("coverage") | c.factor.eq("base")].copy()
    c["x"] = np.where(c.factor.eq("base"), 1.0, pd.to_numeric(c.level, errors="coerce"))
    c = c.sort_values("x")
    fig, ax = plt.subplots(figsize=(6, 3.6))
    ax.plot(c.x, c.sim, "ko-", lw=2, label="simulator (dynamic)")
    for k in ("xgb", "xgb_dyn", "lgbm", "catboost", "rf"):
        ax.plot(c.x, c[k], ".-", label=k)
    ax.set_xlabel("share of the road iced, ice on the 80 m curve")
    ax.set_ylabel("route exceedance rate")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(fig_dir / "controlled_ice.png", dpi=130)
    plt.close(fig)

    met = pd.read_csv(EXP / "metrics.csv")
    subs = [
        "partial ice",
        "ice under 10%",
        "tight junction (radius <= 15 m)",
        "steep (>= 15% over 20 m)",
        "driveway stratum",
        "uphill restart (stop on >= 6%)",
        "deep snow (>= 8 cm)",
    ]
    t = (
        met[met.set.isin(subs)]
        .pivot(index="set", columns="model", values="mae")
        .reindex(subs)[order]
    )
    fig, ax = plt.subplots(figsize=(8, 3.6))
    im = ax.imshow(t.to_numpy(), cmap="Blues", aspect="auto")
    ax.set_xticks(range(len(order)), order, fontsize=8)
    ax.set_yticks(range(len(subs)), subs, fontsize=8)
    for (i, j), v in np.ndenumerate(t.to_numpy()):
        ax.text(
            j,
            i,
            f"{v:.3f}",
            ha="center",
            va="center",
            fontsize=7,
            color="white" if v > t.to_numpy().max() * 0.6 else "black",
        )
    fig.colorbar(im, ax=ax, label="MAE")
    fig.tight_layout()
    fig.savefig(fig_dir / "subset_errors.png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["references", "models", "curves", "summary", "plots"])
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--model", default="xgb_dyn")
    args = p.parse_args()
    START = time.perf_counter()
    EXP.mkdir(parents=True, exist_ok=True)
    params, _, used = ex.release_spec()
    if args.stage == "references":
        references(args.workers)
    elif args.stage == "models":
        run_models(params, used)
    elif args.stage == "curves":
        curves(params, used, args.model)
    elif args.stage == "summary":
        dataset_summary()
    else:
        plots()
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20
    print(f"{args.stage}: {time.perf_counter() - START:.0f}s, peak {peak:.0f} MiB", flush=True)
