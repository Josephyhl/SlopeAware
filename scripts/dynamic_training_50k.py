"""Phase 10C.3B: models on the 50,000-configuration dynamic-speed dataset.

Same frozen specification, inputs and hyperparameters as 10C.3A (dynamic_training.py).
  models  20k baseline against 50k XGBoost, XGBoost + dynamic interactions and LightGBM,
          five seeds; fixed and expansion validation cohorts, development routes,
          controlled ice, long-route coverage, and rows-versus-geography decomposition
  curves  learning curves on the 50k training set
"""

import argparse
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dynamic_training as dt  # noqa: E402
import model_diagnostics as md  # noqa: E402

from slopeaware.ml import v2 as ex  # noqa: E402

DATA = ROOT / "data/datasets/v2_dynamic_50k"
EXP = ROOT / "data/experiments/v2_dynamic_50k"
MODELS = ROOT / "data/models/v2_dynamic_50k"
SEEDS = range(5)
CURVE_SETS = (
    "fixed all",
    "fixed representative, real",
    "fixed stress, real",
    "expansion, all",
    "expansion, real",
    "highway classes (motorway, ramp, main)",
)
HIGHWAY = ("motorway", "ramp", "main")
FIXED = ("representative", "stress")


def load(split):
    x, y, m = ex.load_v2(DATA, split)
    k = pd.read_csv(DATA / "kinematics.csv", index_col="scenario_id").reindex(x.index)
    m = m.assign(
        tier=np.where(m.index.str.contains("-x1-"), "x1", "base"),
        speed_class=m.apply(speed_class, axis=1),
    )
    return x.join(k), y, m


def speed_class(r):
    from slopeaware.dataset.v2 import CLASS_GROUPS

    if r.source == "synthetic":
        cfg = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
        return cfg["tiers"][0]["speed_class"].get(r.road_stratum, "rural")
    pieces = json.loads(r.pieces)
    length = {}
    for a, b, _, h, *_ in pieces:
        length[h] = length.get(h, 0) + b - a
    h = max(length, key=length.get)
    if h.endswith("_link"):
        return "ramp"
    if h == "service":
        return "parking" if r.road_stratum == "parking" else "private"
    return CLASS_GROUPS.get(h, "rural")


def sets(x, y, m):
    s = dt.subsets(x, m)
    fixed = m.cohort.isin(FIXED).to_numpy()
    new = m.cohort.str.startswith("x1_").to_numpy()
    real = m.source.eq("real").to_numpy()
    out = {f"fixed {k}": v & fixed for k, v in s.items()}
    out |= {
        "expansion, all": new,
        "expansion, real": new & real,
        "expansion, synthetic": new & ~real,
        "expansion, representative": m.cohort.eq("x1_representative").to_numpy(),
        "expansion, stress": m.cohort.eq("x1_stress").to_numpy(),
        "highway classes (motorway, ramp, main)": new & m.speed_class.isin(HIGHWAY).to_numpy(),
        "speed >= 50 km/h": (x.speed_kmh.astype(float) >= 50).to_numpy(),
        "New York regions": (m.region.astype(str).str.startswith("n") & real).to_numpy(),
        "bridges (real)": new & real & m.road_stratum.eq("bridge").to_numpy(),
        "unpaved (real)": new & real & m.road_stratum.eq("unpaved").to_numpy(),
        "hairpin stratum": new & m.road_stratum.eq("hairpin").to_numpy(),
        "parking": new & m.speed_class.eq("parking").to_numpy(),
    }
    for k, v in s.items():
        if k not in ("all",) and not k.startswith(("representative", "stress")):
            out[f"all {k}"] = v
    out["all"] = np.ones(len(x), bool)
    return {k: v for k, v in out.items() if v.sum() >= 20}


def variants(xt, yt, mt):
    """Training sets: the 20k rows, all 50k rows, and the 50k geography cut to the 20k row count
    (fewer configurations per road or window, every road and window kept)."""
    base = mt.tier.eq("base").to_numpy()
    rng = np.random.default_rng(0)
    n = int(base.sum())
    # keep at least one configuration of every group, then fill at random
    groups = mt.road_id.to_numpy()
    first = ~pd.Series(groups).duplicated().to_numpy()
    rest = np.flatnonzero(~first)
    keep = first.copy()
    keep[rng.choice(rest, n - first.sum(), replace=False)] = True
    return {"20k": base, "50k": np.ones(len(xt), bool), "50k geography, 20k rows": keep}


def run(params, used):
    xt, yt, mt = load("train")
    xv, yv, mv_ = load("validation")
    cols = dt.specs(used)
    masks = sets(xv, yv, mv_)
    yv_ = yv.to_numpy()
    m = md.routes(None)
    dev, ctrl = dt.development_inputs(m)
    ok = dev.sim_eligible.astype(bool).to_numpy()
    routes = long_routes()
    train_sets = variants(xt, yt, mt)
    specs = [
        ("20k xgb_dyn", "xgb_dyn", "20k"),
        ("20k xgb", "xgb", "20k"),
        ("50k xgb", "xgb", "50k"),
        ("50k xgb_dyn", "xgb_dyn", "50k"),
        ("50k lgbm", "lgbm", "50k"),
        ("50k-geo 20k-rows xgb_dyn", "xgb_dyn", "50k geography, 20k rows"),
    ]
    rows, dev_rows, cov_rows, ctrl_out, preds = [], [], [], {}, {}
    MODELS.mkdir(parents=True, exist_ok=True)
    for label, model, data in specs:
        keep = train_sets[data]
        c = cols[model]
        dom = ex.domain(xt[keep], c)
        for s in SEEDS:
            start = time.perf_counter()
            fitted, _ = dt.fit(model, c, xt[keep], yt[keep], params, s)
            p = dt.predict(fitted, c, xv)
            for name, mask in masks.items():
                rows.append(dict(model=label, seed=s, set=name) | ex.metrics(yv_[mask], p[mask]))
            pd_ = dt.predict(fitted, c, dev)
            for route in ("all", *sorted(dev.route.unique())):
                sel = ok & (dev.route.eq(route).to_numpy() if route != "all" else True)
                dev_rows.append(
                    dict(model=label, seed=s, route=route) | ex.metrics(dev.sim[sel], pd_[sel])
                )
            if s == 0:
                preds[label] = p
                ctrl_out[label] = dt.predict(fitted, c, ctrl)
                cov = ex.covered(xv, dom).to_numpy()
                for k in sorted(mv_.speed_class.unique()):
                    sel = mv_.speed_class.eq(k).to_numpy()
                    cov_rows.append(
                        dict(model=label, basis="validation rows", category=k, rows=int(sel.sum()),
                             covered=float(cov[sel].mean()))
                    )  # fmt: skip
                if routes is not None:
                    cov_rows += route_coverage(label, routes, dom, c)
                joblib.dump(dict(model=fitted, columns=c, domain=dom), MODELS / f"{label}.joblib")
            print(label, s, f"{time.perf_counter() - start:.0f}s", flush=True)
    res = pd.DataFrame(rows)
    res.to_csv(EXP / "metrics_seeds.csv", index=False)
    pd.DataFrame(dev_rows).to_csv(EXP / "development_seeds.csv", index=False)
    pd.DataFrame(cov_rows).to_csv(EXP / "coverage.csv", index=False)
    ctrl[["factor", "level", "sim"]].assign(**ctrl_out).to_csv(EXP / "controlled.csv", index=False)
    pd.DataFrame(preds, index=xv.index).assign(y=yv_).to_csv(EXP / "validation_predictions.csv")
    boot = []
    pairs = [
        ("50k xgb_dyn", "20k xgb_dyn"),
        ("50k-geo 20k-rows xgb_dyn", "20k xgb_dyn"),
        ("50k xgb_dyn", "50k-geo 20k-rows xgb_dyn"),
        ("50k xgb_dyn", "50k xgb"),
        ("50k lgbm", "50k xgb_dyn"),
    ]
    for name, mask in masks.items():
        b = ex.bootstrap(yv_[mask], {k: p[mask] for k, p in preds.items()}, mv_.group[mask], pairs)
        boot.append(b.assign(set=name))
    pd.concat(boot).to_csv(EXP / "bootstrap.csv", index=False)
    geo = mv_[mv_.source.eq("real")].assign(
        y=yv_[mv_.source.eq("real").to_numpy()],
        **{k: np.abs(p - yv_)[mv_.source.eq("real").to_numpy()] for k, p in preds.items()},
    )
    geo["cell"] = geo.region.astype(str).str.rsplit("_", n=1).str[0]
    geo.groupby(["tier", "cell"])[list(preds)].mean().assign(
        rows=geo.groupby(["tier", "cell"]).size()
    ).to_csv(EXP / "geography.csv")


def long_routes():
    path = ROOT / "data/experiments/long_routes/segments"
    if not path.exists():
        return None
    import road_domain_audit as audit

    return audit.long_route_windows()


def route_coverage(label, routes, dom, cols):
    """Share of development-route distance inside the model's input domain, by category."""
    import road_domain_audit as audit

    x = routes[[f"x:{c}" for c in dom.index if f"x:{c}" in routes]]
    x.columns = [c[2:] for c in x.columns]
    missing = [c for c in dom.index if c not in x]
    inside = ex.covered(x, dom.loc[[c for c in dom.index if c in x]]).to_numpy()
    material = routes.unknown_material_share.le(0.2) & routes.untrained_material_share.le(0.05)
    speed = routes.posted_kmh.le(60)
    usable = inside & material.to_numpy() & speed.to_numpy()
    w = routes.length_m.to_numpy()
    cat = routes.highway.map(audit.category)
    out = []
    for k in ["all", *sorted(cat.unique())]:
        sel = np.ones(len(w), bool) if k == "all" else cat.eq(k).to_numpy()
        out.append(
            dict(
                model=label,
                basis="development-route distance",
                category=k,
                km=float(w[sel].sum() / 1000),
                inputs_in_range=float((w * inside)[sel].sum() / w[sel].sum()),
                material_supported=float((w * material)[sel].sum() / w[sel].sum()),
                speed_within_60=float((w * speed)[sel].sum() / w[sel].sum()),
                covered=float((w * usable)[sel].sum() / w[sel].sum()),
                missing_inputs=len(missing),
            )
        )
    return out


def curves(params, used, model="xgb_dyn", repeats=3):
    xt, yt, mt = load("train")
    xv, yv, mv_ = load("validation")
    c = dt.specs(used)[model]
    masks = sets(xv, yv, mv_)
    groups = mt.road_id.to_numpy()
    uniq = np.unique(groups)
    rows = []
    for r in range(repeats):
        order = np.random.default_rng(r).permutation(uniq)
        for f in (0.25, 0.5, 0.75, 1.0):
            keep = np.isin(groups, order[: int(round(f * len(uniq)))])
            fitted, _ = dt.fit(model, c, xt[keep], yt[keep], params, r)
            p = dt.predict(fitted, c, xv)
            for s in CURVE_SETS:
                mask = masks[s]
                b = ex.bootstrap(
                    yv.to_numpy()[mask], {"m": p[mask]}, mv_.group[mask], [], repeats=500
                )
                rows.append(
                    dict(repeat=r, fraction=f, rows=int(keep.sum()), set=s, lo=b.lo[0], hi=b.hi[0])
                    | ex.metrics(yv.to_numpy()[mask], p[mask])
                )
            print(r, f, flush=True)
    pd.DataFrame(rows).to_csv(EXP / "learning_curves.csv", index=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["models", "curves"])
    a = p.parse_args()
    EXP.mkdir(parents=True, exist_ok=True)
    START = time.perf_counter()
    params, _, used = ex.release_spec()
    run(params, used) if a.stage == "models" else curves(params, used)
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20
    print(f"{a.stage}: {time.perf_counter() - START:.0f}s, peak {peak:.0f} MiB", flush=True)
