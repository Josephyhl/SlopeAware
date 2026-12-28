"""Phase 10C.4B: reliability and generalisation of the experimental V2 surrogate (xgb_dyn).

Train and validation rows of the 50k dynamic-speed dataset only; reserved test labels are never
read. Models are refitted with the frozen 10C.3A hyperparameters (no search) and kept here, not
in data/models. The simulator is only run, never changed.

  predict     five seeds of the 125- and 117-input models, grouped out-of-fold training
              predictions, development windows and the controlled grid
  integrity   alignment, preprocessing, isolation, duplicates, leakage, missingness, selection
  parity      training against live feature extraction on the same rows; 10 m vs 20 m stop grade
  perturb     one-factor changes on validation rows: simulator against model responses
  boundary    development routes cut into windows shifted by half a window
  analyse     metrics, underestimation, calibration, subgroups, applicability, uncertainty, routes
  plots       figures in docs/figures/ml_reliability_10c4b
"""

import argparse
import json
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dynamic_training as dt  # noqa: E402
import dynamic_training_50k as d50  # noqa: E402
import model_diagnostics as md  # noqa: E402
import model_validation as mv  # noqa: E402

from slopeaware.dataset.schema import CATEGORIES  # noqa: E402
from slopeaware.ml import v2 as ex  # noqa: E402

DATA = d50.DATA
OUT = ROOT / "data/experiments/ml_reliability_10c4b"
FIG = ROOT / "docs/figures/ml_reliability_10c4b"
CONFIG = ROOT / "configs/dataset_v2_dynamic_50k.json"
SEEDS = range(5)
# The eight inputs 10C.3C removed (feature_selection_10c3c.md).
DROP117 = [
    "avg_grade_pct",
    "elevation_gain_m",
    "elevation_loss_m",
    "total_abs_heading_change_deg",
    "stop_sign_count",
    "uphill_stop_count",
    "downhill_stop_count",
    "transmission",
]
THRESHOLDS = (0.25, 0.5, 0.75)
SCHEMAS = ("125", "117")


def schemas():
    params, _, used = ex.release_spec()
    c125 = dt.specs(used)["xgb_dyn"]
    return params, {"125": c125, "117": [c for c in c125 if c not in DROP117]}


def geo(m):
    """Bootstrap and fold groups: the geographic cell for real windows, the road for synthetic."""
    cell = m.region.astype(str).str.rsplit("_", n=1).str[0]
    return pd.Series(np.where(m.source.eq("real"), cell, m.road_id), index=m.index)


def data(split):
    path = OUT / f"inputs_{split}.pkl"
    if path.exists():
        return pd.read_pickle(path)
    x, y, m = d50.load(split)
    diag = pd.read_csv(DATA / "diagnostics.csv", index_col="scenario_id").reindex(x.index)
    m = m.assign(
        geo=geo(m), se=diag.route_mc_standard_error, evaluable=diag.route_evaluable_sample_count
    )
    pd.to_pickle((x, y, m), path)
    return x, y, m


def plan(cache):
    if cache and Path(cache).exists():
        return pickle.loads(Path(cache).read_bytes())
    import verify_physics_10c4a as vp

    return vp.plan_rows(None)


# ---------------------------------------------------------------- predictions


def predict(cache=None):
    from sklearn.model_selection import GroupKFold

    xt, yt, mt = data("train")
    xv, yv, mv_ = data("validation")
    params, cols = schemas()
    m = md.routes(None)
    dev, ctrl = dt.development_inputs(m)
    pd.to_pickle((dev, ctrl), OUT / "inputs_development.pkl")
    val = pd.DataFrame({"y": yv, "se": mv_.se}, index=xv.index)
    oof = pd.DataFrame({"y": yt, "se": mt.se}, index=xt.index)
    devp = dev[["route", "scenario", "window", "config", "sim", "sim_eligible"]].copy()
    ctrlp = ctrl[["factor", "level", "sim", "sim_eligible"]].copy()
    for k, c in cols.items():
        dom = ex.domain(xt, c)
        val[f"cov{k}"], devp[f"cov{k}"] = (
            ex.covered(xv, dom).to_numpy(),
            ex.covered(dev, dom).to_numpy(),
        )
        for s in SEEDS:
            fitted, seconds = dt.fit("xgb_dyn", c, xt, yt, params, s)
            val[f"p{k}_{s}"] = dt.predict(fitted, c, xv)
            devp[f"p{k}_{s}"] = dt.predict(fitted, c, dev)
            ctrlp[f"p{k}_{s}"] = dt.predict(fitted, c, ctrl)
            joblib.dump(dict(model=fitted, columns=c, domain=dom), OUT / f"model_{k}_{s}.joblib")
            print(k, s, f"{seconds:.0f}s", flush=True)
        p = np.empty(len(xt))
        for tr, te in GroupKFold(5).split(xt, yt, mt.geo):
            fitted, _ = dt.fit("xgb_dyn", c, xt.iloc[tr], yt.iloc[tr], params, 0)
            p[te] = dt.predict(fitted, c, xt.iloc[te])
        oof[f"p{k}"] = p
        oof[f"cov{k}"] = True
    stored = joblib.load(d50.MODELS / "50k xgb_dyn.joblib")
    val["stored"] = dt.predict(stored["model"], stored["columns"], xv)
    print(
        "refit seed 0 against stored 50k xgb_dyn, max |diff|:",
        np.abs(val.stored - val.p125_0).max(),
    )
    for name, t in (
        ("validation", val),
        ("oof", oof),
        ("development", devp),
        ("controlled", ctrlp),
    ):
        t.to_csv(OUT / f"pred_{name}.csv.gz")


def preds(name):
    t = pd.read_csv(OUT / f"pred_{name}.csv.gz", index_col=0)
    for k in SCHEMAS:
        seeds = [c for c in t if c.startswith(f"p{k}_")]
        if seeds:
            t[f"p{k}"] = t[seeds].mean(axis=1)
            t[f"sd{k}"] = t[seeds].std(axis=1)
    return t


def load_model(k, s=0):
    return joblib.load(OUT / f"model_{k}_{s}.joblib")


# ---------------------------------------------------------------- integrity


def integrity():
    meta = pd.read_csv(DATA / "metadata.csv", index_col="scenario_id", low_memory=False)
    feats = pd.read_csv(DATA / "features.csv", index_col="scenario_id")
    diag = pd.read_csv(DATA / "diagnostics.csv", index_col="scenario_id")
    xt, yt, mt = data("train")
    xv, yv, mv_ = data("validation")
    params, cols = schemas()
    out = {}
    # Alignment: labels, inputs and metadata index the same eligible rows; label = count ratio.
    for split, (x, y) in (("train", (xt, yt)), ("validation", (xv, yv))):
        ids = meta.index[meta.split.eq(split) & meta.quality.eq("eligible")]
        labels = pd.read_csv(DATA / f"labels_{split}.csv", index_col="scenario_id")
        d = diag.loc[ids]
        ratio = d.route_exceeded_sample_count / d.route_evaluable_sample_count
        out[f"{split}_alignment"] = dict(
            rows=len(x),
            same_ids=bool(x.index.equals(ids) and y.index.equals(ids)),
            label_rows=len(labels),
            labels_outside_eligible=int((~labels.index.isin(ids)).sum()),
            features_equal_raw=bool(
                np.allclose(
                    x[feats.columns.intersection(x.columns).difference(CATEGORIES)].astype(float),
                    feats.loc[ids, feats.columns.intersection(x.columns).difference(CATEGORIES)],
                    equal_nan=True,
                )
            ),
            label_vs_counts_max=float(np.nanmax(np.abs(y.loc[ids] - ratio))),
        )
    # Training-only preprocessing: the stored model's imputer medians equal the training medians.
    stored = joblib.load(d50.MODELS / "50k xgb_dyn.joblib")
    imp = stored["model"].named_steps["preprocess"].named_transformers_["numeric"]
    num = [c for c in stored["columns"] if c not in CATEGORIES]
    med_train = xt[num].astype(float).median().to_numpy()
    med_all = pd.concat([xt[num], xv[num]]).astype(float).median().to_numpy()
    out["preprocessing"] = dict(
        imputer_vs_train_median_max=float(np.nanmax(np.abs(imp.statistics_ - med_train))),
        columns_where_train_and_all_medians_differ=int(
            (~np.isclose(med_train, med_all, equal_nan=True)).sum()
        ),
        one_hot_categories_from_train_only=bool(
            all(
                set(cats) <= set(xt[c].astype(str)) | {"__missing__"}
                for c, cats in zip(
                    [c for c in stored["columns"] if c in CATEGORIES],
                    stored["model"]
                    .named_steps["preprocess"]
                    .named_transformers_["category"]
                    .named_steps["encode"]
                    .categories_,
                )
            )
        ),
    )
    # Isolation and duplicates across and within splits.
    tr, va = meta[meta.split.eq("train")], meta[meta.split.eq("validation")]
    real_t, real_v = tr[tr.source.eq("real")], va[va.source.eq("real")]
    cell = lambda r: set(r.region.astype(str).str.rsplit("_", n=1).str[0])  # noqa: E731
    corr = lambda r: set(c for s in r.corridors.dropna() for c in json.loads(s))  # noqa: E731
    out["isolation"] = {
        k: int(len(set(tr[k].dropna()) & set(va[k].dropna())))
        for k in (
            "road_id",
            "parent_id",
            "geometry_hash",
            "geometry_id",
            "physical_hash",
            "weather_hash",
            "simulation_seed",
        )
    } | dict(
        shared_cells=len(cell(real_t) & cell(real_v)),
        shared_corridors=len(corr(real_t) & corr(real_v)),
        shared_corridor_names=sorted(corr(real_t) & corr(real_v))[:20],
    )
    elig = meta[meta.quality.eq("eligible")]
    out["duplicates"] = (
        dict(
            train_rows_per_geometry_median=float(tr.groupby("geometry_hash").size().median()),
            train_duplicate_physical_hash=int(tr.physical_hash.duplicated().sum()),
            eligible_duplicate_physical_hash=int(elig.physical_hash.duplicated().sum()),
            identical_inputs_across_splits=identical_rows(xt, xv, cols["125"]),
        )
        | spatial_overlap()
    )
    # Target leakage: no input is a near copy of the label; diagnostic names absent.
    num125 = [c for c in cols["125"] if c not in CATEGORIES]
    rho = (
        xt[num125].astype(float).corrwith(yt, method="spearman").abs().sort_values(ascending=False)
    )
    out["target_leakage"] = dict(
        top_spearman=rho.head(5).round(3).to_dict(),
        diagnostic_columns_in_inputs=sorted(set(cols["125"]) & set(diag.columns)),
        weather_inputs=[
            c
            for c in cols["125"]
            if c.startswith(
                ("avg_temp", "total_snow", "total_rain", "max_wind", "cumulative_solar")
            )
        ],
    )
    # Missing values.
    miss = pd.DataFrame(
        {
            "train": xt[cols["125"]].isna().mean(),
            "validation": xv[cols["125"]].isna().mean(),
        }
    )
    dev, _ = pd.read_pickle(OUT / "inputs_development.pkl")
    miss["development"] = dev.reindex(columns=cols["125"]).isna().mean()
    miss = miss[(miss > 0).any(axis=1)]
    miss.to_csv(OUT / "integrity_missing.csv")
    out["missing"] = dict(
        columns_with_missing=len(miss),
        unseen_categories_validation={
            c: sorted(set(xv[c].astype(str)) - set(xt[c].astype(str)))
            for c in cols["125"]
            if c in CATEGORIES and set(xv[c].astype(str)) - set(xt[c].astype(str))
        },
    )
    out["selection"] = selection_bias(meta, feats, cols["125"])
    (OUT / "integrity.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


def identical_rows(a, b, c):
    key = lambda x: pd.util.hash_pandas_object(x[c].astype(str), index=False)  # noqa: E731
    return int(key(b).isin(set(key(a))).sum())


def spatial_overlap(tol_m=15.0):
    """Validation real windows (and development routes) whose points come within tol_m of a
    training window point."""
    from scipy.spatial import cKDTree

    from slopeaware.dataset import v2

    cfg = json.loads(CONFIG.read_text())
    folders = [*cfg["real_folders"], *[f for t in cfg["tiers"] for f in t["real_folders"]]]
    meta = pd.read_csv(DATA / "metadata.csv", index_col="scenario_id", low_memory=False)
    real = meta[meta.source.eq("real")]
    split = real.groupby("geometry_id").split.first()
    lat0 = np.radians(43.0)

    def xy(lat, lon):
        return np.c_[6371e3 * np.cos(lat0) * np.radians(lon), 6371e3 * np.radians(lat)]

    pts = {"train": [], "validation": []}
    ids = {"train": [], "validation": []}
    for f in folders:
        for w in v2.load_windows([ROOT / f], True):
            s = split.get(w["id"]) or split.get(f"x1-{w['id']}")
            if s in pts:
                p = xy(w["lat"], w["lon"])[::4]
                pts[s].append(p)
                ids[s] += [w["id"]] * len(p)
    tree = cKDTree(np.concatenate(pts["train"]))
    vp = np.concatenate(pts["validation"])
    near = tree.query(vp, distance_upper_bound=tol_m)[0] < tol_m
    vid = np.array(ids["validation"])
    shared = pd.Series(near).groupby(vid).mean()
    m = md.routes(None)
    dev = {}
    for name in mv.ROUTES:
        p = m[name]["source"]["points"]
        q = xy(np.asarray(p.lat), np.asarray(p.lon))
        dev[name] = dict(
            share_within_15m_of_train=float(
                (tree.query(q, distance_upper_bound=tol_m)[0] < tol_m).mean()
            ),
            share_within_15m_of_validation=float(
                (cKDTree(vp).query(q, distance_upper_bound=tol_m)[0] < tol_m).mean()
            ),
            share_within_2km_of_train=float(
                (tree.query(q, distance_upper_bound=2000)[0] < 2000).mean()
            ),
        )
    return dict(
        validation_windows_matched=int(shared.size),
        validation_windows_touching_train=int((shared > 0).sum()),
        validation_windows_sharing_20pct=int((shared >= 0.2).sum()),
        development_routes=dev,
    )


def selection_bias(meta, feats, cols):
    """Can inputs tell eligible rows from rows the simulator could not resolve?"""
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import GroupKFold

    from slopeaware.ml.v2 import model_inputs

    x = model_inputs(feats)
    num = [c for c in cols if c in x and c not in CATEGORIES]
    y = meta.quality.reindex(x.index).ne("eligible").to_numpy()
    grp = geo(meta.reindex(x.index))
    p = np.empty(len(x))
    from xgboost import XGBClassifier

    for tr, te in GroupKFold(5).split(x, y, grp):
        clf = XGBClassifier(n_estimators=300, max_depth=6, learning_rate=0.1, n_jobs=6, verbosity=0)
        clf.fit(x[num].iloc[tr].astype(float), y[tr])
        p[te] = clf.predict_proba(x[num].iloc[te].astype(float))[:, 1]
    q = meta.reindex(x.index)
    rows = []
    for k in ("env_stratum", "road_stratum", "material", "source"):
        t = q.groupby(k).quality.value_counts(normalize=True).unstack(fill_value=0)
        rows.append(t.assign(factor=k, rows=q.groupby(k).size()))
    pd.concat(rows).to_csv(OUT / "integrity_selection.csv")
    dev, _ = pd.read_pickle(OUT / "inputs_development.pkl")
    clf = XGBClassifier(n_estimators=300, max_depth=6, learning_rate=0.1, n_jobs=6, verbosity=0)
    clf.fit(x[num].astype(float), y)
    pdev = clf.predict_proba(dev.reindex(columns=num).astype(float))[:, 1]
    return dict(
        not_eligible_share=float(y.mean()),
        grouped_cv_auc=float(roc_auc_score(y, p)),
        development_windows_predicted_not_eligible=float((pdev > 0.5).mean()),
        development_eligible_sim_share=float(dev.sim_eligible.astype(bool).mean()),
    )


# ---------------------------------------------------------------- parity


def parity_task(task):
    """Model inputs of one plan row by the generation path and by the live window path."""
    from slopeaware.dataset import generation as gen
    from slopeaware.pipeline import model as mi
    from slopeaware.roads.features import forward_grade
    from slopeaware.surface.local import local_features
    from slopeaware.vehicle.speed_profile import DRIVERS

    cfg, row, road = task
    geometry, profile, _ = road
    end = pd.Timestamp(row["analysis_time"])
    weather, events, _ = gen.weather_history(row, cfg)
    surface, _ = gen.surface_profile(row, road[2], weather, events)
    hist = gen.simulate_route(
        surface,
        weather,
        end,
        gen.initial_states(row, surface, weather),
        local_weather=gen.local_weather(row, surface, weather),
    )
    states = {a: h[-1].state for a, h in hist.items()}
    ph = mi.Physical(geometry, profile, surface, states, weather, end, 0.0)
    live = mi.inputs([(row["scenario_id"], ph)], end).drop(columns="_unknown_state_share")
    keys = dict(zip(mv.KEYS, [row[k] for k in mv.KEYS]))
    live = live.assign(**keys)
    local = pd.DataFrame([local_features(surface, profile, geometry, states)], index=live.index)
    live = ex._with_local(live, local)
    kin = mi.window_kinematics(ph, float(row["speed_kmh"]), DRIVERS[cfg["speed_profile"]])
    live = live.join(pd.DataFrame([kin], index=live.index))
    stops = surface.stop_locations_m or ()
    g10 = [forward_grade(profile, s, 10) for s in stops]
    g20 = [forward_grade(profile, s, 20) for s in stops]
    up = lambda g: max([0.0, *[v for v in g if np.isfinite(v)]]) if stops else np.nan  # noqa: E731
    return live, dict(
        scenario_id=row["scenario_id"], stops=len(stops), stop10=up(g10), stop20=up(g20)
    )


def parity(cache=None, rows=200, workers=6):
    by_id, roads = plan(cache)
    cfg = json.loads(CONFIG.read_text())
    xv, yv, mv_ = data("validation")
    xt, yt, mt = data("train")
    pick = pd.concat(
        [
            mv_[mv_.source.eq(s)].sample(rows // 2, random_state=1).index.to_series()
            for s in ("real", "synthetic")
        ]
    )
    stop_rows = mt.index[xt.max_uphill_grade_at_stop_pct.fillna(0).gt(0)]
    stop_pick = pd.Index(np.random.default_rng(2).choice(stop_rows, 300, replace=False))
    ids = list(pick) + list(stop_pick)
    tasks = [(cfg, by_id[i], roads[by_id[i]["road_id"]]) for i in ids]
    with ProcessPoolExecutor(workers) as pool:
        res = list(pool.map(parity_task, tasks, chunksize=4))
    live = pd.concat([r[0] for r in res])
    stops = pd.DataFrame([r[1] for r in res]).set_index("scenario_id")
    _, cols = schemas()
    stored = pd.concat([xv, xt]).loc[live.index, cols["125"]]
    diff = {}
    for c in cols["125"]:
        a, b = stored[c], live[c]
        if c in CATEGORIES:
            diff[c] = float((a.astype(str) != b.astype(str)).mean())
        else:
            a, b = a.astype(float).to_numpy(), b.astype(float).to_numpy()
            both = np.isnan(a) & np.isnan(b)
            diff[c] = float(np.nanmax(np.where(both, 0, np.abs(a - b))) if len(a) else 0)
    d = pd.Series(diff, name="max_abs_difference")
    d.to_csv(OUT / "parity_columns.csv")
    # Stop grade: the training feature against a 20 m forward window, and the model's response.
    s = stops.join(stored[["max_uphill_grade_at_stop_pct"]]).dropna(subset=["stop10"])
    s["feature_vs_10m"] = s.max_uphill_grade_at_stop_pct - s.stop10
    x20 = stored.loc[s.index].copy()
    x20["max_uphill_grade_at_stop_pct"] = s.stop20
    for k in SCHEMAS:
        m = load_model(k)
        s[f"p{k}_10m"] = dt.predict(m["model"], m["columns"], stored.loc[s.index])
        s[f"p{k}_20m"] = dt.predict(m["model"], m["columns"], x20)
    s.to_csv(OUT / "parity_stop_grade.csv")
    summary = dict(
        rows=len(live),
        columns_checked=len(d),
        columns_with_difference=d[d > 1e-9].round(6).to_dict(),
        stop_rows=len(s),
        stop_feature_equals_10m_max=float(s.feature_vs_10m.abs().max()),
        stop_grade_20m_minus_10m=s.eval("stop20 - stop10").describe().round(3).to_dict(),
        prediction_change_20m_125=(s.p125_20m - s.p125_10m).abs().describe().round(4).to_dict(),
    )
    (OUT / "parity.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str))


# ---------------------------------------------------------------- perturbations

PERTURB = {
    "speed -10 km/h": lambda r: {"speed_kmh": max(5, r["speed_kmh"] - 10)},
    "speed +10 km/h": lambda r: {"speed_kmh": min(60, r["speed_kmh"] + 10)},
    "summer tyres": lambda r: {"tire_type": "summer"},
    "studded winter tyres": lambda r: {"tire_type": "studded_winter"},
    "snow chains": lambda r: {"traction_device": "snow_chains"},
    "awd": lambda r: {"drivetrain": "awd"},
    "fwd": lambda r: {"drivetrain": "fwd"},
    "no maintenance": lambda r: {"maintenance": "none"},
    "pickup": lambda r: {"vehicle_type": "pickup"},
    "hatchback": lambda r: {"vehicle_type": "hatchback"},
}


def perturb_task(task):
    from slopeaware.dataset import generation as gen

    cfg, row, road, name = task
    change = PERTURB[name](row) if name != "base" else {}
    if name != "base" and all(row[k] == v for k, v in change.items()):
        return None
    r = row | change
    out = gen.run_one(cfg, r, road)
    x = ex.model_inputs(pd.DataFrame([out["features"]], index=[row["scenario_id"]]))
    x = ex._with_local(x, pd.DataFrame([out["local"]], index=x.index))
    x = x.join(pd.DataFrame([out["kinematics"]], index=x.index))
    t = out["targets"]
    q = out["metadata"]["quality"]
    return dict(
        scenario_id=row["scenario_id"],
        change=name,
        sim=t["route_exceedance_rate"],
        eligible=q == "eligible",
        x=x,
    )


def perturb(cache=None, rows=150, workers=6):
    by_id, roads = plan(cache)
    cfg = json.loads(CONFIG.read_text())
    _, yv, mv_ = data("validation")
    bins = pd.cut(yv, [-0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 1.0])
    pick = yv.groupby(bins, observed=True).sample(rows // 6, random_state=3).index
    tasks = [
        (cfg, by_id[i], roads[by_id[i]["road_id"]], n) for i in pick for n in ("base", *PERTURB)
    ]
    start = time.perf_counter()
    with ProcessPoolExecutor(workers) as pool:
        res = [r for r in pool.map(perturb_task, tasks, chunksize=4) if r is not None]
    print(f"{len(res)} runs in {time.perf_counter() - start:.0f}s", flush=True)
    x = pd.concat([r.pop("x") for r in res])
    t = pd.DataFrame(res)
    for k in SCHEMAS:
        p = [dt.predict(m["model"], m["columns"], x) for m in (load_model(k, s) for s in SEEDS)]
        t[f"p{k}"] = np.mean(p, axis=0)
    t.to_csv(OUT / "perturbations.csv", index=False)


# ---------------------------------------------------------------- window boundaries


def boundary(workers=6):
    """Each development route cut again with edges shifted by half a window; same simulator."""
    import v2_experiments as base

    from slopeaware.pipeline import model as mi

    m = md.routes(None)
    rows, tasks, xs = [], [], []
    for name in mv.ROUTES:
        d = m[name]["source"]["points"].distance_m
        e = mi.window_edges(d)
        half = (d[e[1]] - d[e[0]]) / 2
        shifted = np.unique(np.r_[0, np.searchsorted(d, d[e[:-1]] + half), len(d) - 1])
        _, phs = md.physicals(m[name], edges=shifted)
        for (scenario, w), ph in phs.items():
            xi = mi.inputs([((name, scenario, w), ph)], ph.end).drop(columns="_unknown_state_share")
            loc = pd.DataFrame(
                [base.local_features(ph.surface, ph.profile, ph.geometry, ph.states)],
                index=xi.index,
            )
            start_m, end_m = float(d[shifted[w]]), float(d[shifted[w + 1]])
            for c, cfg in enumerate(mv.CONFIGS):
                kin = pd.DataFrame([dt.kin(ph, cfg[5])], index=xi.index)
                xs.append(xi.join(loc).assign(**dict(zip(mv.KEYS, cfg))).join(kin))
                rows.append(
                    dict(
                        route=name,
                        scenario=scenario,
                        window=w,
                        config=c,
                        start_m=start_m,
                        end_m=end_m,
                    )
                )
                seed = 1000 * c + 10 * w + mi.SCENARIOS.index(scenario) + 500_000
                tasks.append((f"{name}:s{w}", ph, cfg, seed))
    start = time.perf_counter()
    with ProcessPoolExecutor(workers) as pool:
        sims = list(pool.map(dt.simulate_dynamic, tasks, chunksize=4))
    print(
        f"{len(tasks)} shifted-window simulations in {time.perf_counter() - start:.0f}s", flush=True
    )
    x = pd.concat(xs, ignore_index=True)
    out = pd.DataFrame([r | s for r, s in zip(rows, sims, strict=True)])
    for k in SCHEMAS:
        out[f"p{k}"] = np.mean(
            [dt.predict(mm["model"], mm["columns"], x) for mm in (load_model(k, s) for s in SEEDS)],
            axis=0,
        )
    edges = {n: mi.window_edges(m[n]["source"]["points"].distance_m) for n in mv.ROUTES}
    pd.to_pickle(
        {n: m[n]["source"]["points"].distance_m[e] for n, e in edges.items()},
        OUT / "window_edges.pkl",
    )
    out.to_csv(OUT / "boundary_windows.csv", index=False)


# ---------------------------------------------------------------- analysis helpers


def metrics(y, p, se=None):
    y, p = np.asarray(y, float), np.asarray(p, float)
    e = p - y
    a = np.abs(e)
    ss = ((y - y.mean()) ** 2).sum()
    out = dict(
        n=len(y),
        mae=a.mean(),
        rmse=np.sqrt((e**2).mean()),
        r2=1 - (e**2).sum() / ss if ss > 0 else np.nan,
        median_ae=np.median(a),
        p90=np.quantile(a, 0.9),
        p95=np.quantile(a, 0.95),
        p99=np.quantile(a, 0.99),
        max_ae=a.max(),
        bias=e.mean(),
        over_010=(a > 0.10).mean(),
        over_020=(a > 0.20).mean(),
        over_025=(a > 0.25).mean(),
    )
    if se is not None:
        noise = np.nanmean(np.asarray(se, float) ** 2)
        out |= dict(
            mc_noise_rmse=np.sqrt(noise),
            rmse_noise_corrected=np.sqrt(max((e**2).mean() - noise, 0)),
        )
    return out


def draws(groups, repeats=1000, seed=0):
    """Grouped bootstrap: row index arrays for each resample of whole groups."""
    codes, uniq = pd.factorize(np.asarray(groups))
    members = [np.flatnonzero(codes == g) for g in range(len(uniq))]
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(uniq), (repeats, len(uniq)))
    return [np.concatenate([members[g] for g in row]) for row in pick]


def boot_ci(stat, idx_sets):
    v = np.array([stat(i) for i in idx_sets])
    return np.nanquantile(v, 0.025), np.nanquantile(v, 0.975)


def wilson(k, n, z=1.96):
    if n == 0:
        return np.nan, np.nan
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    r = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - r, c + r


def frame():
    """Validation rows with inputs, metadata, predictions and descriptive groupings."""
    xv, yv, mv_ = data("validation")
    v = preds("validation")
    f = pd.concat(
        [v, mv_.drop(columns=["se"]), xv.drop(columns=[c for c in xv if c in mv_])], axis=1
    )
    f = f.loc[:, ~f.columns.duplicated()]
    f["region_group"] = np.where(
        f.source.eq("synthetic"),
        "synthetic",
        np.where(f.region.astype(str).str.startswith("n"), "New York", "New England"),
    )
    f["road_class"] = f.road_stratum.map(ROAD_CLASS).fillna("other")
    f["speed_band"] = pd.cut(
        f.speed_kmh.astype(float), [0, 20, 40, 60], labels=["5-20", "21-40", "41-60"]
    )
    return f


ROAD_CLASS = {
    "residential": "urban",
    "urban_junction": "urban",
    "parking": "urban",
    "junction": "urban",
    "rural": "rural",
    "gravel": "rural",
    "unpaved": "rural",
    "general": "rural",
    "mountain_access": "mountain",
    "hairpin": "mountain",
    "climb": "mountain",
    "long_climb": "mountain",
    "uphill_stop": "mountain",
    "private": "private",
    "driveway": "private",
    "motorway": "highway",
    "highway": "highway",
    "state_highway": "highway",
    "ramp": "highway",
    "main": "highway",
    "bridge": "highway",
}


def subgroups(f):
    icy, snow = f.estimated_icy_ratio, f.estimated_snow_covered_ratio
    conds = f.surface_condition.astype(str)
    s = {
        "uphill grade >= 10% (20 m)": f.max_uphill_grade_20m_pct.ge(10),
        "downhill grade >= 10% (20 m)": f.max_downhill_grade_20m_pct.ge(10),
        "continuous steep >= 200 m": f.max_continuous_steep_distance_m.ge(200),
        "climb strata (climb, long_climb, icy_climb)": f.road_stratum.isin(["climb", "long_climb"])
        | f.env_stratum.eq("icy_climb"),
        "tight curve (radius <= 30 m)": f.genuine_min_turn_radius_m.le(30),
        "junction strata": f.road_stratum.isin(["junction", "urban_junction"]),
        "uphill stop (>= 6%)": f.max_uphill_grade_at_stop_pct.ge(6),
        "partial ice (0-100%)": icy.gt(0) & icy.lt(0.999),
        "complete ice (>= 99.9%)": icy.ge(0.999),
        "ice under 10%": icy.gt(0) & icy.le(0.1),
        "snow cover > 0, depth < 2 cm": snow.gt(0) & f.estimated_snow_depth_cm.lt(2),
        "snow depth 2-8 cm": f.estimated_snow_depth_cm.between(2, 8, inclusive="left"),
        "snow depth >= 8 cm": f.estimated_snow_depth_cm.ge(8),
        "mixed surface (several conditions)": conds.str.split("|").map(lambda c: len(set(c)) > 1)
        | conds.str.contains("mixed"),
        "rain then freeze / freezing rain": f.weather_family.isin(
            ["rain_then_freeze", "freezing_rain"]
        ),
        "packed snow": conds.str.contains("packed"),
    }
    for k in (
        "vehicle_type",
        "tire_type",
        "traction_device",
        "drivetrain",
        "material",
        "maintenance",
        "region_group",
        "road_class",
        "speed_band",
        "env_stratum",
        "road_stratum",
        "weather_family",
    ):
        for level in sorted(f[k].dropna().astype(str).unique()):
            s[f"{k} = {level}"] = f[k].astype(str).eq(level)
    return {k: np.asarray(v, bool) for k, v in s.items()}


def cohorts(f):
    c = {
        "all": np.ones(len(f), bool),
        "fixed representative": f.cohort.eq("representative"),
        "fixed stress": f.cohort.eq("stress"),
        "expansion representative": f.cohort.eq("x1_representative"),
        "expansion stress": f.cohort.eq("x1_stress"),
        "representative (fixed + expansion)": f.cohort.isin(
            ["representative", "x1_representative"]
        ),
        "stress (fixed + expansion)": f.cohort.isin(["stress", "x1_stress"]),
        "real": f.source.eq("real"),
        "synthetic": f.source.eq("synthetic"),
    }
    return {k: np.asarray(v, bool) for k, v in c.items()}


# ---------------------------------------------------------------- analysis


def analyse():
    f = frame()
    sets = cohorts(f)
    by = {}
    for k in (
        "road_stratum",
        "road_class",
        "vehicle_type",
        "tire_type",
        "traction_device",
        "drivetrain",
        "speed_band",
        "region_group",
        "env_stratum",
        "material",
        "maintenance",
    ):
        for level in sorted(f[k].dropna().astype(str).unique()):
            by[f"{k} = {level}"] = f[k].astype(str).eq(level).to_numpy()
    rows = []
    for name, mask in (sets | by).items():
        idx = np.flatnonzero(mask)
        if len(idx) < 10:
            continue
        sub = f.iloc[idx]
        bs = draws(sub.geo, 1000, 1)
        for k in SCHEMAS:
            seed_m = pd.DataFrame([metrics(sub.y, sub[f"p{k}_{s}"], sub.se) for s in SEEDS])
            row = (
                dict(
                    set=name,
                    schema=k,
                    groups=sub.geo.nunique(),
                    coverage=float(sub[f"cov{k}"].mean()),
                )
                | seed_m.mean().to_dict()
            )
            row["mae_seed_sd"] = seed_m.mae.std()
            e = np.abs(sub[f"p{k}"].to_numpy() - sub.y.to_numpy())
            row["mae_lo"], row["mae_hi"] = boot_ci(lambda i: e[i].mean(), bs)
            if k == "117":
                d = e - np.abs(sub.p125.to_numpy() - sub.y.to_numpy())
                row["diff_vs_125"], (row["diff_lo"], row["diff_hi"]) = (
                    d.mean(),
                    boot_ci(lambda i: d[i].mean(), bs),
                )
            rows.append(row)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "metrics.csv", index=False)
    underestimation(f)
    calibration(f)
    subgroup_table(f)
    ood(f)
    consistency()
    routes()
    print(res[res.set.isin(list(sets))].round(4).to_string(index=False))


def underestimation(f):
    y = f.y.to_numpy()
    rows, mats = [], []
    for k in SCHEMAS:
        p = f[f"p{k}"].to_numpy()
        for t in THRESHOLDS:
            hi, ph = y >= t, p >= t
            sure = (
                y - 1.96 * f.se.to_numpy() >= t
            )  # simulated rate above t beyond Monte Carlo noise
            rows.append(
                dict(
                    schema=k,
                    threshold=t,
                    sim_high=int(hi.sum()),
                    false_low=int((hi & ~ph).sum()),
                    false_low_rate=(hi & ~ph).sum() / hi.sum(),
                    false_low_rate_ci=wilson((hi & ~ph).sum(), hi.sum()),
                    false_low_rate_beyond_mc=(sure & ~ph).sum() / max(sure.sum(), 1),
                    false_high=int((~hi & ph).sum()),
                    false_high_rate=(~hi & ph).sum() / (~hi).sum(),
                    mean_shortfall_when_false_low=float((y - p)[hi & ~ph].mean())
                    if (hi & ~ph).any()
                    else 0.0,
                    severe_075_le_025=int(((y >= 0.75) & (p <= 0.25)).sum()),
                    severe_050_le_010=int(((y >= 0.5) & (p <= 0.10)).sum()),
                )
            )
        bins = [0, 0.25, 0.5, 0.75, 1.0001]
        lab = ["<0.25", "0.25-0.5", "0.5-0.75", ">=0.75"]
        m = pd.crosstab(
            pd.cut(y, bins, right=False, labels=lab), pd.cut(p, bins, right=False, labels=lab)
        )
        mats.append(m.rename_axis(index="simulator", columns="prediction").assign(schema=k))
    pd.DataFrame(rows).to_csv(OUT / "underestimation.csv", index=False)
    pd.concat(mats).to_csv(OUT / "confusion.csv")
    f = f.assign(under=f.y - f.p125)
    cond = f.groupby(
        pd.cut(f.y, [-0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 1.0]), observed=True
    ).under.describe(percentiles=[0.05, 0.5, 0.95])
    cond.to_csv(OUT / "conditional_errors.csv")
    keep = [
        "y",
        "p125",
        "p117",
        "sd125",
        "se",
        "cohort",
        "source",
        "road_stratum",
        "env_stratum",
        "material",
        "maintenance",
        "vehicle_type",
        "tire_type",
        "traction_device",
        "drivetrain",
        "speed_kmh",
        "weather_family",
        "estimated_icy_ratio",
        "estimated_snow_depth_cm",
        "max_uphill_grade_20m_pct",
        "max_downhill_grade_20m_pct",
        "genuine_min_turn_radius_m",
        "max_uphill_grade_at_stop_pct",
        "cov125",
    ]
    f.nlargest(30, "under")[keep].to_csv(OUT / "worst_underestimates.csv")
    # Where large underestimation (simulator - prediction > 0.2) concentrates.
    big = (f.under > 0.2).to_numpy()
    base_rate = big.mean()
    rows = []
    for k in (
        "road_stratum",
        "env_stratum",
        "material",
        "maintenance",
        "vehicle_type",
        "tire_type",
        "traction_device",
        "drivetrain",
        "weather_family",
        "speed_band",
        "region_group",
    ):
        for level, g in f.groupby(f[k].astype(str)):
            n, hit = len(g), int((g.under > 0.2).sum())
            lo, hi = wilson(hit, n)
            rows.append(
                dict(
                    factor=k,
                    level=level,
                    rows=n,
                    groups=g.geo.nunique(),
                    large_under=hit,
                    rate=hit / n,
                    lo=lo,
                    hi=hi,
                    relative=hit / n / base_rate if base_rate else np.nan,
                    above_overall=lo > base_rate,
                )
            )
    pd.DataFrame(rows).to_csv(OUT / "underestimation_by_factor.csv", index=False)


def _num(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def fractional_logit(y, p):
    """sim ~ sigmoid(a + b logit(p)) by Bernoulli quasi-likelihood; perfect is (0, 1)."""
    from scipy.optimize import minimize

    lp = np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))

    def nll(w):
        q = np.clip(1 / (1 + np.exp(-(w[0] + w[1] * lp))), 1e-9, 1 - 1e-9)
        return -(y * np.log(q) + (1 - y) * np.log(1 - q)).mean()

    return minimize(nll, [0.0, 1.0], method="Nelder-Mead").x


def calibration(f):
    rows, curves = [], []
    edges = np.linspace(0, 1, 11)
    for name, mask in cohorts(f).items():
        g = f[mask]
        for k in SCHEMAS:
            y, p, se = g.y.to_numpy(), g[f"p{k}"].to_numpy(), g.se.to_numpy()
            b, a = np.polyfit(p, y, 1)
            la, lb = fractional_logit(y, p)
            bins = np.clip(np.digitize(p, edges) - 1, 0, 9)
            ece = noise = 0.0
            for i in range(10):
                s = bins == i
                if not s.any():
                    continue
                gap = y[s].mean() - p[s].mean()
                ece += s.mean() * abs(gap)
                noise += s.mean() * np.sqrt(np.mean(se[s] ** 2) / s.sum())
                if name in (
                    "all",
                    "representative (fixed + expansion)",
                    "stress (fixed + expansion)",
                ):
                    idx = draws(g.geo.to_numpy()[s], 500, i)
                    lo, hi = boot_ci(lambda j: y[s][j].mean(), idx)
                    curves.append(
                        dict(
                            set=name,
                            schema=k,
                            bin=f"{edges[i]:.1f}-{edges[i + 1]:.1f}",
                            rows=int(s.sum()),
                            groups=g.geo[s].nunique(),
                            mean_prediction=p[s].mean(),
                            mean_simulated=y[s].mean(),
                            lo=lo,
                            hi=hi,
                            gap=gap,
                            mc_se_of_bin_mean=np.sqrt(np.mean(se[s] ** 2) / s.sum()),
                        )
                    )
            rows.append(
                dict(
                    set=name,
                    schema=k,
                    rows=len(g),
                    intercept=a,
                    slope=b,
                    logit_intercept=la,
                    logit_slope=lb,
                    ece=ece,
                    ece_mc_noise_floor=noise,
                    mean_prediction=p.mean(),
                    mean_simulated=y.mean(),
                )
            )
    oof = preds("oof")
    for k in SCHEMAS:
        y, p = oof.y.to_numpy(), oof[f"p{k}"].to_numpy()
        b, a = np.polyfit(p, y, 1)
        la, lb = fractional_logit(y, p)
        rows.append(
            dict(
                set="training out-of-fold",
                schema=k,
                rows=len(oof),
                intercept=a,
                slope=b,
                logit_intercept=la,
                logit_slope=lb,
                mean_prediction=p.mean(),
                mean_simulated=y.mean(),
            )
        )
    pd.DataFrame(rows).to_csv(OUT / "calibration.csv", index=False)
    pd.DataFrame(curves).to_csv(OUT / "calibration_bins.csv", index=False)


def subgroup_table(f):
    rows = []
    for name, mask in subgroups(f).items():
        g = f[mask]
        groups = g.geo.nunique()
        row = dict(subgroup=name, rows=len(g), groups=groups, weak=len(g) < 100 or groups < 20)
        if len(g) >= 10:
            bs = draws(g.geo, 1000, 2)
            for k in SCHEMAS:
                e = g[f"p{k}"].to_numpy() - g.y.to_numpy()
                row[f"mae{k}"] = np.abs(e).mean()
                row[f"mae{k}_lo"], row[f"mae{k}_hi"] = boot_ci(lambda i: np.abs(e[i]).mean(), bs)
                row[f"bias{k}"] = e.mean()
                row[f"p95_{k}"] = np.quantile(np.abs(e), 0.95)
                high = g.y.to_numpy() >= 0.5
                row[f"false_low050_{k}"] = (
                    (g[f"p{k}"].to_numpy()[high] < 0.5).mean() if high.any() else np.nan
                )
            row["mean_simulated"] = g.y.mean()
            row["high_rows"] = int((g.y >= 0.5).sum())
        rows.append(row)
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "subgroups.csv", index=False)
    # Strata the dataset does not contain at all, from the configuration and the 50k invariants.
    absent = pd.DataFrame(
        [
            ("packed snow", "compaction disabled in the 50k configuration; 0 rows (10C.4A)"),
            ("requested speed > 60 km/h", "dsp-1 cap; motorways labelled at 40-60 km/h only"),
            ("surface temperature < -11 C", "historical weather does not reach it (10C.3B)"),
            ("snow depth > 34 cm", "not reached; > 40 cm is unresolved by the snow model"),
            ("concrete and paving stones", "untrained materials; not in any training row"),
            ("salt chemistry, traffic polishing", "not modelled by the simulator"),
            ("cautious or assertive drivers", "labels use the typical DSP-1 driver only"),
        ],
        columns=["subgroup", "reason"],
    )
    absent.to_csv(OUT / "subgroups_absent.csv", index=False)


def ood(f):
    """Applicability, distance, unseen combinations, seed spread and conformal-style intervals."""
    from sklearn.neighbors import NearestNeighbors

    xt, yt, mt = data("train")
    _, cols = schemas()
    num = [c for c in cols["125"] if c not in CATEGORIES]
    med = xt[num].astype(float).median()
    iqr = (xt[num].astype(float).quantile(0.75) - xt[num].astype(float).quantile(0.25)).replace(
        0, 1
    )
    z = lambda x: ((x[num].astype(float).fillna(med) - med) / iqr).clip(-50, 50).to_numpy()  # noqa: E731
    ref = xt.sample(20000, random_state=0)
    nn = NearestNeighbors(n_neighbors=10).fit(z(ref))
    f = f.assign(knn=nn.kneighbors(z(f))[0].mean(axis=1))
    e125 = np.abs(f.p125 - f.y)
    f = f.assign(ae=e125)
    rows = []
    # Applicability: training-range check against large errors.
    for k in SCHEMAS:
        cov = f[f"cov{k}"].astype(bool)
        e = np.abs(f[f"p{k}"] - f.y)
        for name, sel in (("covered", cov), ("not covered", ~cov)):
            rows.append(
                dict(
                    check=f"{k}: domain {name}",
                    rows=int(sel.sum()),
                    mae=e[sel].mean(),
                    large_errors=int((e[sel] > 0.2).sum()),
                )
            )
        rows.append(
            dict(
                check=f"{k}: share of |e| > 0.2 flagged by domain",
                rows=int((e > 0.2).sum()),
                mae=float((~cov[e > 0.2]).mean()) if (e > 0.2).any() else np.nan,
            )
        )
    # Unseen categorical and stratum combinations.
    mtr = pd.concat(
        [mt, xt[["vehicle_type", "tire_type", "traction_device", "drivetrain"]]], axis=1
    )
    mtr = mtr.loc[:, ~mtr.columns.duplicated()]
    for combo in (
        ["vehicle_type", "tire_type", "traction_device", "drivetrain"],
        ["road_stratum", "env_stratum"],
        ["material", "env_stratum"],
        ["road_stratum", "speed_kmh"],
    ):
        seen = set(map(tuple, mtr[combo].astype(str).to_numpy()))
        unseen = ~pd.Series(list(map(tuple, f[combo].astype(str).to_numpy())), index=f.index).isin(
            seen
        )
        rows.append(
            dict(
                check="unseen combination: " + " x ".join(combo),
                rows=int(unseen.sum()),
                mae=e125[unseen].mean() if unseen.any() else np.nan,
            )
        )
    # Missing and inferred inputs.
    miss = f[num].isna().any(axis=1)
    inferred = f.inferred_material_share.fillna(0).gt(0)
    for name, sel in (
        ("any missing input", miss),
        ("no missing input", ~miss),
        ("inferred material share > 0", inferred),
        ("no inferred material", ~inferred),
        ("plow age unknown", ~f.plow_age_available.astype(bool)),
    ):
        rows.append(
            dict(check=name, rows=int(sel.sum()), mae=e125[sel].mean() if sel.any() else np.nan)
        )
    for name, s in (("kNN distance", f.knn), ("seed SD", f.sd125)):
        q = pd.qcut(s, 10, labels=False, duplicates="drop")
        for d, g in f.groupby(q):
            rows.append(
                dict(
                    check=f"{name} decile {int(d) + 1}",
                    rows=len(g),
                    mae=g.ae.mean(),
                    score=float(s[g.index].mean()),
                )
            )
        from scipy.stats import spearmanr

        rows.append(
            dict(check=f"{name}: Spearman with |error|", rows=len(f), mae=spearmanr(s, f.ae)[0])
        )
    pd.DataFrame(rows).to_csv(OUT / "ood.csv", index=False)
    intervals(f, nn, z)


def intervals(f, nn, z):
    """Normalised split-conformal intervals. The error model is fitted on half of the training
    groups' out-of-fold residuals, the score quantile on the other half; validation is held out."""
    from xgboost import XGBRegressor

    xt, yt, mt = data("train")
    oof = preds("oof").loc[xt.index]
    _, cols = schemas()
    num = [c for c in cols["125"] if c not in CATEGORIES]
    groups = mt.geo.unique()
    rng = np.random.default_rng(4)
    half = set(rng.choice(groups, len(groups) // 2, replace=False))
    a = mt.geo.isin(half).to_numpy()
    feats = lambda x, p: np.c_[x[num].astype(float).to_numpy(), p]  # noqa: E731
    res = np.abs(oof.p125 - oof.y).to_numpy()
    em = XGBRegressor(
        n_estimators=400, max_depth=6, learning_rate=0.05, subsample=0.8, n_jobs=6, random_state=0
    )
    em.fit(feats(xt[a], oof.p125[a]), res[a])
    sigma_b = np.maximum(em.predict(feats(xt[~a], oof.p125[~a])), 0.005)
    xv, _, _ = data("validation")
    sigma_v = np.maximum(em.predict(feats(xv.loc[f.index], f.p125)), 0.005)
    f = f.assign(sigma=sigma_v)
    rows = []
    for alpha in (0.2, 0.1, 0.05):
        n = (~a).sum()
        level = min(1, np.ceil((n + 1) * (1 - alpha)) / n)
        q_norm = np.quantile(res[~a] / sigma_b, level)
        q_abs = np.quantile(res[~a], level)
        for kind, w in (("normalised", q_norm * sigma_v), ("absolute", np.full(len(f), q_abs))):
            lo, hi = np.clip(f.p125 - w, 0, 1), np.clip(f.p125 + w, 0, 1)
            inside = (f.y >= lo) & (f.y <= hi)
            extra = {
                "uphill stop (>= 6%)": f.max_uphill_grade_at_stop_pct.ge(6).to_numpy(),
                "partial ice (0-100%)": (
                    f.estimated_icy_ratio.gt(0) & f.estimated_icy_ratio.lt(0.999)
                ).to_numpy(),
                "snow depth >= 8 cm": f.estimated_snow_depth_cm.ge(8).to_numpy(),
                "simulator >= 0.5": f.y.ge(0.5).to_numpy(),
            }
            for name, mask in {**cohorts(f), **extra}.items():
                rows.append(
                    dict(
                        alpha=alpha,
                        kind=kind,
                        set=name,
                        rows=int(mask.sum()),
                        coverage=inside[mask].mean(),
                        mean_width=(hi - lo)[mask].mean(),
                    )
                )
    pd.DataFrame(rows).to_csv(OUT / "intervals.csv", index=False)
    # Risk-coverage: withhold the most uncertain rows by each score.
    scores = {
        "oracle (|error|)": f.ae,
        "error model": f.sigma,
        "seed SD": f.sd125,
        "kNN distance": f.knn,
        "training-range domain, then kNN": (~f.cov125.astype(bool)).astype(float) + 1e-6 * f.knn,
        "random": pd.Series(np.random.default_rng(5).random(len(f)), index=f.index),
    }
    rows = []
    for name, s in scores.items():
        order = np.argsort(s.to_numpy(), kind="stable")
        e = f.ae.to_numpy()[order]
        y = f.y.to_numpy()[order]
        p = f.p125.to_numpy()[order]
        for c in np.round(np.arange(0.3, 1.0001, 0.05), 2):
            k = int(round(c * len(f)))
            high = y[:k] >= 0.5
            rows.append(
                dict(
                    score=name,
                    coverage=c,
                    rows=k,
                    mae=e[:k].mean(),
                    p95=np.quantile(e[:k], 0.95),
                    large_errors=int((e[:k] > 0.2).sum()),
                    false_low050=(p[:k][high] < 0.5).mean() if high.any() else np.nan,
                )
            )
    pd.DataFrame(rows).to_csv(OUT / "risk_coverage.csv", index=False)


def consistency():
    from scipy.stats import spearmanr

    c = preds("controlled")
    c = c[c.sim_eligible.astype(bool)]
    base = c[c.factor.eq("base")]
    # Each one-factor sweep with the base point added at its own level; a straight road sorts last.
    sweeps = [
        base.assign(factor=k, level=md.CONTROLLED_BASE[k])
        for k in md.CONTROLLED_LEVELS
        if k != "config"
    ]
    c = pd.concat([c[c.factor.ne("base")], *sweeps], ignore_index=True)
    c["order"] = pd.to_numeric(c.level, errors="coerce")
    c.loc[c.factor.eq("radius") & c.order.isna(), "order"] = 1e6
    rows = []
    for factor, g in c.groupby(c.factor.astype(str)):
        if len(g) < 3:
            continue
        ordered = g.order.notna().all() and factor != "config"
        g = g.sort_values("order") if ordered else g
        ds = np.diff(g.sim.to_numpy())
        row = dict(factor=factor, levels=len(g), ordered=ordered, sim_range=float(np.ptp(g.sim)))
        for k in SCHEMAS:
            dp = np.diff(g[f"p{k}"].to_numpy())
            big = (np.abs(ds) >= 0.05) & ordered
            row[f"spearman_{k}"] = spearmanr(g.sim, g[f"p{k}"])[0] if np.ptp(g.sim) > 0 else np.nan
            row[f"sign_agree_{k}"] = (
                float((np.sign(ds[big]) == np.sign(dp[big])).mean()) if big.any() else np.nan
            )
            row[f"max_abs_error_{k}"] = float(np.abs(g[f"p{k}"] - g.sim).max())
            row[f"jumps_without_sim_{k}"] = int(
                ((np.abs(dp) > 0.15) & (np.abs(ds) < 0.05) & ordered).sum()
            )
        rows.append(row)
    pd.DataFrame(rows).to_csv(OUT / "controlled_consistency.csv", index=False)
    c.sort_values(["factor", "order"]).to_csv(OUT / "controlled_points.csv", index=False)
    path = OUT / "perturbations.csv"
    if not path.exists():
        return
    t = pd.read_csv(path)
    t = t[t.eligible]
    base = t[t.change.eq("base")].set_index("scenario_id")
    se = preds("validation").se
    rows = []
    for name, g in t[t.change.ne("base")].groupby("change"):
        g = g.set_index("scenario_id").join(
            base[["sim", "p125", "p117"]], rsuffix="_base", how="inner"
        )
        ds = g.sim - g.sim_base
        noise = 2 * np.sqrt(2) * se.reindex(g.index).fillna(0.01)
        real = ds.abs() > np.maximum(noise, 0.02)
        row = dict(change=name, rows=len(g), sim_mean_change=ds.mean(), sim_moved=int(real.sum()))
        for k in SCHEMAS:
            dp = g[f"p{k}"] - g[f"p{k}_base"]
            row[f"model_mean_change_{k}"] = dp.mean()
            row[f"sign_agree_{k}"] = (
                float((np.sign(ds[real]) == np.sign(dp[real])).mean()) if real.any() else np.nan
            )
            row[f"reversals_{k}"] = int(
                (real & (np.sign(ds) != np.sign(dp)) & (dp.abs() > 0.02)).sum()
            )
            row[f"slope_{k}"] = float(np.polyfit(ds, dp, 1)[0]) if ds.std() > 0 else np.nan
            row[f"spearman_{k}"] = spearmanr(ds, dp)[0] if ds.std() > 0 else np.nan
            row[f"mean_abs_response_error_{k}"] = float((dp - ds).abs().mean())
        rows.append(row)
    pd.DataFrame(rows).to_csv(OUT / "perturbation_consistency.csv", index=False)


def routes():
    from scipy.stats import kendalltau

    d = preds("development")
    ok = d[d.sim_eligible.astype(bool)].copy()
    rows = []
    for route in ("all", *mv.ROUTES):
        g = ok if route == "all" else ok[ok.route.eq(route)]
        for k in SCHEMAS:
            rows.append(
                dict(level="window", route=route, schema=k, coverage=float(g[f"cov{k}"].mean()))
                | metrics(g.sim, g[f"p{k}"])
            )
    last = ok.groupby("route").window.transform("max").eq(ok.window)
    for name, g in (("last window (last mile)", ok[last]), ("other windows", ok[~last])):
        for k in SCHEMAS:
            rows.append(dict(level="window", route=name, schema=k) | metrics(g.sim, g[f"p{k}"]))
    for name, g in (
        ("covered", ok[ok.cov125.astype(bool)]),
        ("not covered", ok[~ok.cov125.astype(bool)]),
    ):
        if len(g):
            rows.append(
                dict(level="window", route=f"125 domain {name}", schema="125")
                | metrics(g.sim, g.p125)
            )
    # Route level: aggregate the same eligible windows for the simulator and the model.
    agg = ok.groupby(["route", "scenario", "config"]).agg(
        windows=("sim", "size"),
        sim_max=("sim", "max"),
        sim_mean=("sim", "mean"),
        p125_max=("p125", "max"),
        p125_mean=("p125", "mean"),
        p117_max=("p117", "max"),
        p117_mean=("p117", "mean"),
    )
    agg.to_csv(OUT / "route_aggregates.csv")
    for k in SCHEMAS:
        for stat in ("max", "mean"):
            rows.append(
                dict(level=f"route {stat}", route="all", schema=k)
                | metrics(agg[f"sim_{stat}"], agg[f"p{k}_{stat}"])
            )
    total = d.groupby("route").agg(
        windows=("sim", "size"), eligible=("sim_eligible", "mean"), covered=("cov125", "mean")
    )
    total.to_csv(OUT / "route_coverage.csv")
    # Vehicle ranking within each route and scenario.
    rank = []
    for (route, scenario), g in agg.groupby(level=["route", "scenario"]):
        if len(g) < 3:
            continue
        for k in SCHEMAS:
            for stat in ("max", "mean"):
                s, p = g[f"sim_{stat}"].to_numpy(), g[f"p{k}_{stat}"].to_numpy()
                tau = kendalltau(s, p)[0] if np.ptp(s) > 0 else np.nan
                top = s.max() - s[np.argmax(p)] <= mv.NOISE
                rank.append(
                    dict(
                        route=route,
                        scenario=scenario,
                        schema=k,
                        stat=stat,
                        configs=len(g),
                        kendall=tau,
                        top_config_within_noise=top,
                        safest_within_noise=s[np.argmin(p)] - s.min() <= mv.NOISE,
                    )
                )
    pd.DataFrame(rank).to_csv(OUT / "route_ranking.csv", index=False)
    path = OUT / "boundary_windows.csv"
    if path.exists():
        b = pd.read_csv(path)
        b = b[b.sim_eligible.astype(bool)]
        bagg = b.groupby(["route", "scenario", "config"]).agg(
            sim_max=("sim", "max"),
            sim_mean=("sim", "mean"),
            p125_max=("p125", "max"),
            p125_mean=("p125", "mean"),
        )
        j = agg.join(bagg, rsuffix="_shifted", how="inner")
        for stat in ("max", "mean"):
            rows.append(
                dict(
                    level=f"boundary shift, route {stat}",
                    route="all",
                    schema="125",
                    n=len(j),
                    sim_change_mean_abs=(j[f"sim_{stat}_shifted"] - j[f"sim_{stat}"]).abs().mean(),
                    model_change_mean_abs=(j[f"p125_{stat}_shifted"] - j[f"p125_{stat}"])
                    .abs()
                    .mean(),
                    change_agreement_mae=(
                        (j[f"p125_{stat}_shifted"] - j[f"p125_{stat}"])
                        - (j[f"sim_{stat}_shifted"] - j[f"sim_{stat}"])
                    )
                    .abs()
                    .mean(),
                )
            )
        for k in SCHEMAS:
            rows.append(
                dict(level="window (shifted tiling)", route="all", schema=k)
                | metrics(b.sim, b[f"p{k}"])
            )
        j.to_csv(OUT / "boundary_routes.csv")
    pd.DataFrame(rows).to_csv(OUT / "routes.csv", index=False)


# ---------------------------------------------------------------- figures

SLOTS = ("#257de0", "#f47230", "#00b894")
INK, GRID, MUTED = "#1f2328", "#d8dde3", "#9aa4ae"


def _style(ax, axis="both"):
    ax.grid(axis=axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=INK, labelsize=9)


def _title(ax, text):
    ax.set_title(text, loc="left", color=INK, fontsize=10)


def plots():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIG.mkdir(parents=True, exist_ok=True)
    f = frame()
    cal = pd.read_csv(OUT / "calibration_bins.csv")
    # Reliability diagram with counts.
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    for ax, name in zip(
        axes, ("all", "representative (fixed + expansion)", "stress (fixed + expansion)")
    ):
        ax.plot([0, 1], [0, 1], color=MUTED, linestyle="--", linewidth=1)
        for i, k in enumerate(SCHEMAS):
            g = cal[cal.set.eq(name) & cal.schema.astype(str).eq(k)]
            ax.errorbar(
                g.mean_prediction,
                g.mean_simulated,
                yerr=[g.mean_simulated - g.lo, g.hi - g.mean_simulated],
                color=SLOTS[i],
                marker="o",
                markersize=5,
                linewidth=1.5,
                capsize=2,
                label=f"{k} inputs",
            )
        g = cal[cal.set.eq(name) & cal.schema.astype(str).eq("125")]
        for _, r in g.iterrows():
            ax.annotate(
                f"{r.rows}",
                (r.mean_prediction, r.mean_simulated),
                textcoords="offset points",
                xytext=(4, -11),
                fontsize=7,
                color=MUTED,
            )
        _style(ax)
        _title(ax, name.split(" (")[0].capitalize() + " validation rows")
        ax.set_xlabel("Mean predicted rate in bin", color=INK, fontsize=9)
    axes[0].set_ylabel("Mean simulated rate (95% grouped CI)", color=INK, fontsize=9)
    axes[0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(FIG / "reliability.png", dpi=180)
    plt.close(fig)
    # Prediction against simulator, and residuals by cohort.
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.4))
    hb = a.hexbin(f.p125, f.y, gridsize=40, bins="log", cmap="Blues", mincnt=1, linewidths=0)
    a.plot([0, 1], [0, 1], color=INK, linewidth=0.8, linestyle="--")
    a.set_xlabel("Predicted rate (125 inputs, mean of 5 seeds)", color=INK, fontsize=9)
    a.set_ylabel("Simulated rate (DSP-1, 2,000 trials)", color=INK, fontsize=9)
    _title(a, "Validation rows (4,624)")
    fig.colorbar(hb, ax=a, label="rows (log)")
    _style(a)
    res = f.p125 - f.y
    groups = [
        ("Fixed repr.", "representative"),
        ("Fixed stress", "stress"),
        ("Exp. repr.", "x1_representative"),
        ("Exp. stress", "x1_stress"),
    ]
    bins = np.linspace(-0.6, 0.6, 61)
    for i, (lab, c) in enumerate(groups[:2] + groups[2:]):
        r = res[f.cohort.eq(c)]
        b.hist(
            r,
            bins=bins,
            histtype="step",
            linewidth=1.5,
            color=(SLOTS + (INK,))[i],
            label=f"{lab} (n={len(r)})",
        )
    b.set_yscale("log")
    b.set_xlabel("Prediction - simulator", color=INK, fontsize=9)
    b.set_ylabel("Rows (log)", color=INK, fontsize=9)
    _title(b, "Residuals by validation cohort")
    b.legend(frameon=False, fontsize=8)
    _style(b)
    fig.tight_layout()
    fig.savefig(FIG / "prediction_vs_simulator.png", dpi=180)
    plt.close(fig)
    # Risk-coverage.
    rc = pd.read_csv(OUT / "risk_coverage.csv")
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4))
    colors = {
        "oracle (|error|)": MUTED,
        "error model": SLOTS[0],
        "seed SD": SLOTS[1],
        "kNN distance": SLOTS[2],
        "training-range domain, then kNN": INK,
        "random": "#c0c6cc",
    }
    for name, g in rc.groupby("score", sort=False):
        style = "--" if name.startswith(("oracle", "random")) else "-"
        a.plot(g.coverage, g.mae, color=colors[name], linestyle=style, linewidth=1.8, label=name)
        b.plot(g.coverage, g.large_errors, color=colors[name], linestyle=style, linewidth=1.8)
    a.set_ylabel("MAE of retained rows", color=INK, fontsize=9)
    b.set_ylabel("Retained rows with |error| > 0.2", color=INK, fontsize=9)
    for ax in (a, b):
        ax.set_xlabel("Share of validation rows retained", color=INK, fontsize=9)
        _style(ax)
    _title(a, "Accuracy as uncertain rows are withheld")
    _title(b, "Large errors left after withholding")
    fig.legend(
        *a.get_legend_handles_labels(), frameon=False, fontsize=8, ncol=6, loc="lower center"
    )
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(FIG / "risk_coverage.png", dpi=180)
    plt.close(fig)
    # Subgroup MAE with intervals.
    sg = pd.read_csv(OUT / "subgroups.csv")
    sg = sg[~sg.subgroup.str.contains(" = ") & sg.mae125.notna()].sort_values("mae125")
    fig, ax = plt.subplots(figsize=(8, 0.32 * len(sg) + 1.2))
    yy = np.arange(len(sg))
    for i, k in enumerate(SCHEMAS):
        off = (i - 0.5) * 0.3
        ax.errorbar(
            sg[f"mae{k}"],
            yy + off,
            xerr=[sg[f"mae{k}"] - sg[f"mae{k}_lo"], sg[f"mae{k}_hi"] - sg[f"mae{k}"]],
            fmt="o",
            color=SLOTS[i],
            markersize=4,
            linewidth=1.2,
            capsize=2,
            label=f"{k} inputs",
        )
    ax.axvline(np.abs(f.p125 - f.y).mean(), color=MUTED, linestyle="--", linewidth=1)
    ax.set_yticks(
        yy,
        [f"{s} (n={n}{', weak' if w else ''})" for s, n, w in zip(sg.subgroup, sg.rows, sg.weak)],
        fontsize=8,
    )
    ax.set_xlabel(
        "MAE against the simulator (95% grouped CI); dashed: all rows", color=INK, fontsize=9
    )
    _style(ax, "x")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(FIG / "subgroups.png", dpi=180)
    plt.close(fig)
    # Controlled grid: simulator against model.
    c = pd.read_csv(OUT / "controlled_points.csv")
    factors = [k for k, g in c.groupby("factor") if len(g) >= 3]
    fig, axes = plt.subplots(
        2, (len(factors) + 1) // 2, figsize=(3.2 * ((len(factors) + 1) // 2), 6), squeeze=False
    )
    for ax, k in zip(axes.ravel(), factors):
        g = c[c.factor.eq(k)].reset_index(drop=True)
        xs = np.arange(len(g))
        lw = 1.5 if g.order.notna().all() and k != "config" else 0  # unordered levels: markers only
        ax.plot(xs, g.sim, color=INK, marker="s", markersize=4, linewidth=lw, label="simulator")
        for i, s in enumerate(SCHEMAS):
            ax.plot(
                xs,
                g[f"p{s}"],
                color=SLOTS[i],
                marker="o",
                markersize=3,
                linewidth=lw * 0.8,
                label=f"{s} inputs",
            )
        labels = [
            "straight"
            if pd.isna(v) or v in ("nan", "None")
            else f"{float(v):g}"
            if _num(v)
            else str(v).replace("None/", "straight/")
            for v in g.level
        ]
        ax.set_xticks(
            xs, labels, fontsize=6 if len(g) > 8 else 7, rotation=90 if len(g) > 8 else 45
        )
        ax.set_ylim(-0.05, 1.05)
        _style(ax)
        _title(ax, k)
    for ax in axes.ravel()[len(factors) :]:
        ax.axis("off")
    axes[0, 0].legend(frameon=False, fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "controlled.png", dpi=180)
    plt.close(fig)
    # Perturbation responses.
    path = OUT / "perturbations.csv"
    if path.exists():
        t = pd.read_csv(path)
        t = t[t.eligible]
        base = t[t.change.eq("base")].set_index("scenario_id")
        g = (
            t[t.change.ne("base")]
            .set_index("scenario_id")
            .join(base[["sim", "p125"]], rsuffix="_base", how="inner")
        )
        names = sorted(g.change.unique())
        fig, axes = plt.subplots(
            2, (len(names) + 1) // 2, figsize=(2.9 * ((len(names) + 1) // 2), 5.6), squeeze=False
        )
        for ax, n in zip(axes.ravel(), names):
            h = g[g.change.eq(n)]
            ax.axhline(0, color=GRID, linewidth=0.8)
            ax.axvline(0, color=GRID, linewidth=0.8)
            ax.plot([-1, 1], [-1, 1], color=MUTED, linestyle="--", linewidth=0.8)
            ax.scatter(
                h.sim - h.sim_base,
                h.p125 - h.p125_base,
                s=9,
                color=SLOTS[0],
                alpha=0.7,
                linewidths=0,
            )
            lim = (
                max(0.1, np.abs(h.sim - h.sim_base).max(), np.abs(h.p125 - h.p125_base).max())
                * 1.05
            )
            ax.set_xlim(-lim, lim)
            ax.set_ylim(-lim, lim)
            _style(ax)
            _title(ax, n)
        for ax in axes.ravel()[len(names) :]:
            ax.axis("off")
        fig.supxlabel("Simulator change", color=INK, fontsize=9)
        fig.supylabel("Model change (125 inputs)", color=INK, fontsize=9)
        fig.tight_layout()
        fig.savefig(FIG / "perturbations.png", dpi=180)
        plt.close(fig)
    # Development routes: window agreement and route maxima.
    d = preds("development")
    d = d[d.sim_eligible.astype(bool)]
    agg = pd.read_csv(OUT / "route_aggregates.csv")
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 4.2))
    for i, route in enumerate(mv.ROUTES):
        g = d[d.route.eq(route)]
        color = (SLOTS + (INK, MUTED))[i]
        a.scatter(g.p125, g.sim, s=8, color=color, alpha=0.6, linewidths=0, label=route)
        h = agg[agg.route.eq(route)]
        b.scatter(h.p125_max, h.sim_max, s=14, color=color, alpha=0.8, linewidths=0)
    for ax, t in ((a, "Windows"), (b, "Route maximum per scenario and vehicle")):
        ax.plot([0, 1], [0, 1], color=MUTED, linestyle="--", linewidth=1)
        ax.set_xlabel("Predicted (125 inputs)", color=INK, fontsize=9)
        ax.set_ylabel("Simulated", color=INK, fontsize=9)
        _style(ax)
        _title(ax, f"Development routes: {t.lower()}")
    a.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "routes.png", dpi=180)
    plt.close(fig)
    print("figures in", FIG)


COMMANDS = dict(
    predict=predict,
    integrity=integrity,
    parity=parity,
    perturb=perturb,
    boundary=boundary,
    analyse=analyse,
    plots=plots,
)

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=list(COMMANDS))
    p.add_argument("--cache", help="pickled (plan rows by id, roads) to skip the 30 s rebuild")
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    fn = COMMANDS[a.stage]
    fn(a.cache) if a.stage in ("predict", "parity", "perturb") else fn()
    print(f"{a.stage} done in {time.perf_counter() - start:.0f} s")
