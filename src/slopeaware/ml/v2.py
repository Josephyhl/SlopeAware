"""Phase 10C.2 controlled experiments: same architecture and hyperparameters as research model v1.0,
trained on different data and feature sets. Experimental models are saved apart from the release.
"""

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBRegressor

from slopeaware.dataset.features import SPATIAL, pilot_inputs
from slopeaware.dataset.kinematics import GEOMETRY, KINEMATIC
from slopeaware.dataset.schema import CATEGORIES
from slopeaware.surface.local import LOCAL

ROOT = Path(__file__).resolve().parents[3]
RELEASE = ROOT / "artifacts/releases/v1.0"
V1 = ROOT / "data/datasets/large_v1"
TARGET = "route_exceedance_rate"


def release_spec():
    cfg = json.loads((RELEASE / "model_config.json").read_text())
    used = json.loads((RELEASE / "feature_schema.json").read_text())["used"]
    return cfg["parameters"], cfg["seed"], used


def model_inputs(features):
    """The release's input matrix (V1 columns and spatial surface columns) from a features table."""
    return pilot_inputs(features.drop(columns=list(SPATIAL))).join(features[list(SPATIAL)])


INTERACTIONS = ("icy_curve_lateral_g", "snow_curve_lateral_g", "icy_curve_demand_g")


def derived(x):
    """Kinematic demand from speed, curvature and grade on icy or snowy sections (no friction)."""
    v2g = (x.speed_kmh.astype(float) / 3.6) ** 2 / 9.81
    lateral = v2g * x.max_curvature_on_ice_per_m
    grade = np.maximum(x.icy_curve_uphill_grade_pct, x.icy_curve_downhill_grade_pct) / 100
    return pd.DataFrame(
        {
            "icy_curve_lateral_g": lateral,
            "snow_curve_lateral_g": v2g * x.max_curvature_on_snow_per_m,
            "icy_curve_demand_g": np.hypot(lateral, grade),
        },
        index=x.index,
    )


# Phase 10C.2.3: width has no simulator role and no predictive weight (route_domain_width.md),
# and the speed-squared interactions assume one constant speed.
DYNAMIC_DROPPED = ("avg_road_width_m", *INTERACTIONS)


def dynamic_inputs(x, kinematics):
    """Experimental inputs for dynamic-speed labels: V2 inputs plus the kinematics table."""
    cols = [*GEOMETRY, *KINEMATIC]
    return x.drop(columns=list(DYNAMIC_DROPPED), errors="ignore").join(kinematics[cols])


def _with_local(x, local):
    x = x.join(local.reindex(columns=list(LOCAL)))
    return x.join(derived(x))


def load_v1(split, local_path):
    """Eligible large_v1 rows of the train or validation split; test labels are never opened."""
    if split not in ("train", "validation"):
        raise ValueError("Only train and validation labels are used")
    meta = pd.read_csv(V1 / "metadata.csv", index_col="scenario_id")
    ids = meta.index[meta.split.eq(split) & meta.quality.eq("eligible")]
    x = model_inputs(pd.read_csv(V1 / "features.csv", index_col="scenario_id").loc[ids])
    y = pd.read_csv(V1 / f"labels_{split}.csv", index_col="scenario_id").loc[ids, TARGET]
    local = pd.read_csv(local_path, index_col="scenario_id").reindex(ids)
    m = meta.loc[ids].assign(source="large_v1", group=meta.loc[ids].road_id)
    return _with_local(x, local), y, m


def load_v2(folder, split, local_path=None):
    folder = Path(folder)
    meta = pd.read_csv(folder / "metadata.csv", index_col="scenario_id", low_memory=False)
    ids = meta.index[meta.split.eq(split) & meta.quality.eq("eligible")]
    x = model_inputs(pd.read_csv(folder / "features.csv", index_col="scenario_id").loc[ids])
    local = pd.read_csv(local_path or folder / "local.csv", index_col="scenario_id").reindex(ids)
    y = pd.read_csv(folder / f"labels_{split}.csv", index_col="scenario_id").loc[ids, TARGET]
    m = meta.loc[ids]
    group = np.where(m.source.eq("real"), m.region.astype(str), m.road_id)
    return _with_local(x, local), y, m.assign(group=group)


def pipeline(columns, params, seed, workers=6):
    numeric = [c for c in columns if c not in CATEGORIES]
    cat = Pipeline(
        [
            ("missing", SimpleImputer(strategy="constant", fill_value="__missing__")),
            ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    prep = ColumnTransformer(
        [
            ("numeric", SimpleImputer(strategy="median", add_indicator=True), numeric),
            ("category", cat, [c for c in columns if c in CATEGORIES]),
        ]
    )
    model = XGBRegressor(
        **params,
        objective="reg:logistic",
        tree_method="hist",
        device="cpu",
        random_state=seed,
        n_jobs=workers,
    )
    return Pipeline([("preprocess", prep), ("model", model)])


def fit(columns, x, y, params, seed):
    p = pipeline(columns, params, seed)
    start = time.perf_counter()
    p.fit(x[columns], y)
    return p, time.perf_counter() - start


def predict(model, columns, x):
    return np.clip(model.predict(x[columns]), 0, 1)


def domain(x, columns):
    num = x[[c for c in columns if c not in CATEGORIES]].astype(float)
    return pd.DataFrame({"min": num.min(), "max": num.max(), "missing": num.isna().any()})


def covered(x, dom, tol=1e-9):
    """Every numeric input within its training range; missing values are imputed, so allowed."""
    num = x[dom.index].astype(float)
    inside = num.ge(dom["min"] - tol) & num.le(dom["max"] + tol)
    return (inside | num.isna()).all(axis=1)


def metrics(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    e = p - y
    high = y >= 0.5
    ss = ((y - y.mean()) ** 2).sum()
    return dict(
        n=len(y),
        mae=np.abs(e).mean(),
        rmse=np.sqrt((e**2).mean()),
        r2=1 - (e**2).sum() / ss if ss > 0 else np.nan,
        bias=e.mean(),
        p95_ae=np.quantile(np.abs(e), 0.95),
        p99_ae=np.quantile(np.abs(e), 0.99),
        high_underestimation=np.maximum(-e[high], 0).mean() if high.any() else np.nan,
        large_errors=int((np.abs(e) >= 0.25).sum()),
    )


def bootstrap(y, preds, groups, pairs, repeats=1000, seed=0):
    """Grouped bootstrap of MAE and of MAE differences between models."""
    y = np.asarray(y, float)
    codes, uniques = pd.factorize(np.asarray(groups))
    rng = np.random.default_rng(seed)
    err = {k: np.abs(np.asarray(v, float) - y) for k, v in preds.items()}
    sums = {k: np.bincount(codes, e, len(uniques)) for k, e in err.items()}
    counts = np.bincount(codes, minlength=len(uniques))
    draws = rng.integers(0, len(uniques), (repeats, len(uniques)))
    n = counts[draws].sum(axis=1)
    boot = {k: s[draws].sum(axis=1) / n for k, s in sums.items()}
    rows = []
    for k in preds:
        rows.append(
            dict(
                model=k,
                estimate=err[k].mean(),
                lo=np.quantile(boot[k], 0.025),
                hi=np.quantile(boot[k], 0.975),
            )
        )
    for a, b in pairs:
        diff = boot[a] - boot[b]
        rows.append(
            dict(
                model=f"{a} - {b}",
                estimate=err[a].mean() - err[b].mean(),
                lo=np.quantile(diff, 0.025),
                hi=np.quantile(diff, 0.975),
            )
        )
    return pd.DataFrame(rows).assign(groups=len(uniques))


def ordering(frame, value, keys, noise=0.05):
    """Share of configuration pairs, within keys, ordered like the simulator when it differs."""
    agree = total = 0
    for _, g in frame.groupby(keys):
        s, v = g.sim.to_numpy(), g[value].to_numpy()
        i, j = np.triu_indices(len(g), 1)
        m = np.abs(s[i] - s[j]) > noise
        agree += (np.sign(s[i] - s[j]) == np.sign(v[i] - v[j]))[m].sum()
        total += m.sum()
    return agree / total if total else np.nan, int(total)
