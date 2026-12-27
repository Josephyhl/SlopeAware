"""Phase 10C.2 controlled training experiments and evaluation.

A  frozen research model v1.0 (reference)
B  V2 pilot train split, V1 features
C  V2 pilot train split, V1 + local features
D0 large_v1 + V2 train, V1 features
D  large_v1 + V2 train, V1 + local features (only if the V1 reconstruction matched)

All use the v1.0 hyperparameters. Evaluation: V2 validation regions and roads, the large_v1
validation split, the Phase 10A development windows, the controlled grid and route aggregation.
"""

import json
import sys
import time
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import model_diagnostics as md  # noqa: E402
import model_validation as mv  # noqa: E402

from slopeaware.ml import frozen  # noqa: E402
from slopeaware.ml import v2 as ex  # noqa: E402
from slopeaware.pipeline import model as mi  # noqa: E402
from slopeaware.surface.local import LOCAL, SCALES_M, local_features  # noqa: E402

V2 = ROOT / "data/datasets/v2_pilot"
EXP = ROOT / "data/experiments/v2_pilot"
OUT = ROOT / "data/processed/v2_pilot"
FIG = ROOT / "docs/figures/v2_pilot"
PAIRS = [("B", "A"), ("C", "B"), ("C", "A"), ("D", "A"), ("D", "D0"), ("D0", "A"), ("D", "C")]
AXIS = {"coverage": "share of the road iced", "grade": "grade (%)", "speed": "speed (km/h)"}
COLORS = {"A": "#64748b", "B": "#f59e0b", "C": "#2563eb", "D0": "#a855f7", "D": "#16a34a"}


def save(name, frame):
    OUT.mkdir(parents=True, exist_ok=True)
    frame.to_csv(OUT / f"{name}.csv", index=False)


def figure(name):
    FIG.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(FIG / f"{name}.png", dpi=130)
    plt.close("all")


def redundancy(x, used, threshold=0.98):
    """Drop local features nearly collinear (|Spearman| > threshold) with a kept feature."""
    num = [c for c in used if c in x and x[c].dtype.kind in "fiub"] + list(LOCAL)
    corr = x[num].astype(float).rank().corr().abs()
    kept, rows = [], []
    for c in LOCAL:
        others = [k for k in (*[u for u in used if u in corr], *kept) if k != c]
        row = corr.loc[c, others].fillna(0)
        top = row.idxmax() if len(row) else None
        r = row[top] if top else 0
        if x[c].nunique() <= 1:
            rows.append(dict(feature=c, kept=False, reason="constant", partner=None, rho=np.nan))
        elif r > threshold:
            rows.append(dict(feature=c, kept=False, reason="redundant", partner=top, rho=r))
        else:
            kept.append(c)
            rows.append(dict(feature=c, kept=True, reason="", partner=top, rho=r))
    return kept, pd.DataFrame(rows)


class Models:
    def __init__(self, base_cols):
        self.predictor = frozen.release()[0]
        self.base_cols = base_cols
        self.fitted, self.columns, self.domains = {}, {}, {}

    def add(self, name, model, columns, train_x):
        self.fitted[name], self.columns[name] = model, columns
        self.domains[name] = ex.domain(train_x, columns)

    def predict(self, name, x):
        if name == "A":
            return self.predictor.predict_batch(
                x[self.base_cols].reset_index(drop=True)
            ).prediction_clipped.to_numpy()
        return ex.predict(self.fitted[name], self.columns[name], x)

    def names(self):
        return ["A", *self.fitted]


def evaluate(models, sets):
    """Metrics per set and model on each model's coverage and on the common covered rows."""
    rows, boots, preds = [], [], {}
    for set_name, (x, y, m) in sets.items():
        if len(x) == 0:
            continue
        p = {k: models.predict(k, x) for k in models.names()}
        cov = {k: ex.covered(x, models.domains[k]).to_numpy() for k in models.names()}
        common = np.logical_and.reduce(list(cov.values()))
        subsets = {
            "all": np.ones(len(y), bool),
            "partial ice": (x.estimated_icy_ratio > 0).to_numpy()
            & (x.estimated_icy_ratio < 1).to_numpy(),
            "localized snow": (x.estimated_snow_covered_ratio > 0).to_numpy()
            & (x.estimated_snow_covered_ratio < 1).to_numpy(),
            "icy near freezing": (x.estimated_icy_ratio > 0).to_numpy()
            & (x.estimated_surface_temperature_c.abs() <= 1).to_numpy(),
            "high target": (y >= 0.5).to_numpy(),
        }
        for k in models.names():
            for basis, mask in (("own coverage", cov[k]), ("common", common)):
                for sub, smask in subsets.items():
                    sel = mask & smask
                    if sel.sum() < 5:
                        continue
                    rows.append(
                        dict(
                            set=set_name,
                            model=k,
                            basis=basis,
                            subset=sub,
                            coverage=cov[k].mean(),
                            **ex.metrics(y[sel], p[k][sel]),
                        )
                    )
        b = ex.bootstrap(
            y[common],
            {k: v[common] for k, v in p.items()},
            m.group[common],
            [q for q in PAIRS if q[0] in p and q[1] in p],
        )
        boots.append(b.assign(set=set_name, rows=int(common.sum())))
        preds[set_name] = pd.DataFrame(p, index=x.index).assign(y=y.to_numpy(), common=common)
    return pd.DataFrame(rows), pd.concat(boots), preds


def window_inputs(m):
    """Inputs (V1 + local) for every Phase 10A window and scenario at the default smoothing."""
    frames = []
    for name in mv.ROUTES:
        _, phs = md.physicals(m[name])
        items = list(phs.items())
        x = mi.inputs(items, m[name]["departure"])
        local = pd.DataFrame(
            [local_features(ph.surface, ph.profile, ph.geometry, ph.states) for _, ph in items],
            index=x.index,
        )
        x = x.join(local)
        x.index = pd.MultiIndex.from_tuples(
            [(name, s, w) for s, w in x.index], names=["route", "scenario", "window"]
        )
        frames.append(x)
    return pd.concat(frames)


def development(models, m):
    val = pd.read_csv(ROOT / "data/processed/model_validation.csv")
    win = val[val.level.eq("window") & val.sim_eligible.astype(bool)].copy()
    x = window_inputs(m).drop(columns="_unknown_state_share")
    rows = []
    for c, cfg in enumerate(mv.CONFIGS):
        xc = x.assign(**dict(zip(mv.KEYS, cfg))).reset_index()
        xc = xc.join(ex.derived(xc))
        for k in models.names():
            xc[k] = models.predict(k, xc)
            xc[f"cov_{k}"] = ex.covered(xc, models.domains[k]).to_numpy()
        rows.append(xc.assign(config=c))
    xs = pd.concat(rows)
    keep = ["route", "scenario", "window", "config", *models.names()]
    keep += [f"cov_{k}" for k in models.names()] + ["estimated_icy_ratio"]
    joined = win.merge(
        xs[keep], on=["route", "scenario", "window", "config"], suffixes=("_10b", "")
    )
    joined = joined.assign(group=joined.route + ":" + joined.window.astype(str))
    if not np.allclose(joined["A"], joined["model"], atol=1e-6):
        raise ValueError("Frozen predictions differ from Phase 10B")
    return joined, xs


def development_tables(models, joined):
    rows, order = [], []
    in_domain = joined.status.ne("outside").to_numpy()
    for k in models.names():
        for basis, mask in (
            ("10B in-domain (700)", in_domain),
            ("own coverage", joined[f"cov_{k}"]),
        ):
            mask = np.asarray(mask, bool)
            for sub, smask in (
                ("all", np.ones(len(joined), bool)),
                ("partial ice", joined.estimated_icy_ratio.between(1e-9, 1 - 1e-9).to_numpy()),
                ("full ice", joined.estimated_icy_ratio.ge(1 - 1e-9).to_numpy()),
            ):
                sel = mask & smask
                if sel.sum() >= 5:
                    rows.append(
                        dict(
                            model=k,
                            basis=basis,
                            subset=sub,
                            coverage=float(np.mean(joined[f"cov_{k}"])),
                            **ex.metrics(joined.sim[sel], joined[k][sel]),
                        )
                    )
        agree, pairs = ex.ordering(joined[in_domain], k, ["route", "window", "scenario"])
        order.append(dict(model=k, agreement=agree, pairs=pairs))
    boot = ex.bootstrap(
        joined.sim[in_domain],
        {k: joined[k][in_domain] for k in models.names()},
        joined.group[in_domain],
        [q for q in PAIRS if q[0] in models.names()],
    )
    return pd.DataFrame(rows), pd.DataFrame(order), boot


def aggregation(models, xs):
    agg = pd.read_csv(md.OUT / "aggregation_routes.csv")
    rows = []
    for r in agg.itertuples():
        w = xs[(xs.route == r.route) & (xs.scenario == r.scenario) & (xs.config == r.config)]
        for k in models.names():
            lo, hi = w[k].max(), min(1.0, w[k].sum())
            rows.append(
                dict(
                    route=r.route,
                    scenario=r.scenario,
                    config=r.config,
                    model=k,
                    full=r.full,
                    lower=lo,
                    upper=hi,
                    covered=lo - 0.05 <= r.full <= hi + 0.05,
                )
            )
    t = pd.DataFrame(rows)
    t["error"] = t.lower - t.full
    summary = t.groupby("model").agg(
        runs=("full", "size"),
        max_mae=("error", lambda e: e.abs().mean()),
        max_bias=("error", "mean"),
        coverage=("covered", "mean"),
        width=("upper", "mean"),
    )
    summary["width"] -= t.groupby("model").lower.mean()
    return t, summary.reset_index()


def controlled(models, m):
    grid = pd.read_csv(md.OUT / "errors_controlled.csv")
    points = md.controlled_points(m)
    if len(points) != len(grid):
        raise ValueError("Controlled grid changed")
    xs = []
    for _, _, ph, cfg in points:
        x = mi.inputs([(0, ph)], ph.end).drop(columns="_unknown_state_share")
        x = x.join(pd.DataFrame([local_features(ph.surface, ph.profile, ph.geometry, ph.states)]))
        xs.append(x.assign(**dict(zip(mv.KEYS, cfg))))
    x = pd.concat(xs, ignore_index=True)
    x = x.join(ex.derived(x))
    out = grid[["factor", "level", "sim", "icy_share", "temp_icy"]].copy()
    for k in models.names():
        out[k] = models.predict(k, x)
    return out


def plots(models, results, boot, dev_boot, ctrl, joined):
    names = models.names()
    sets = [
        s
        for s in ("v2 validation, real", "v2 validation, synthetic", "large_v1 validation")
        if s in set(boot.set)
    ]
    fig, axes = plt.subplots(1, len(sets) + 1, figsize=(3.2 * (len(sets) + 1), 3.4), sharey=False)
    for ax, s in zip(axes, [*sets, "development windows"], strict=True):
        b = dev_boot if s == "development windows" else boot[boot.set == s]
        b = b[b.model.isin(names)].set_index("model").loc[names]
        ax.bar(names, b.estimate, color=[COLORS[n] for n in names])
        ax.errorbar(
            names,
            b.estimate,
            yerr=[b.estimate - b.lo, b.hi - b.estimate],
            fmt="none",
            ecolor="black",
            capsize=3,
            lw=1,
        )
        ax.set_title(s, fontsize=9)
        ax.set_ylabel("MAE vs simulator (95% grouped bootstrap)", fontsize=7)
    figure("mae_by_set")

    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4))
    for ax, factor in zip(axes, ["coverage", "grade", "speed"], strict=True):
        base = ctrl[ctrl.factor == "base"].assign(
            level={"coverage": "1.0", "grade": "5.0", "speed": "30.0"}[factor]
        )
        g = pd.concat([base, ctrl[ctrl.factor == factor]])
        g = g.assign(xv=pd.to_numeric(g.level, errors="coerce")).sort_values("xv")
        ax.plot(g.xv, g.sim, "o-", color="black", label="simulator")
        for k in names:
            ax.plot(g.xv, g[k], ".--", color=COLORS[k], label=k)
        ax.set_title(f"controlled: {factor}", fontsize=9)
        ax.set_xlabel(AXIS[factor], fontsize=8)
        ax.set_ylim(-0.03, 1.03)
    axes[0].set_ylabel("exceedance rate", fontsize=8)
    axes[0].legend(fontsize=7)
    figure("controlled")

    fig, axes = plt.subplots(1, len(names), figsize=(2.8 * len(names), 2.9), sharey=True)
    dom = joined[joined.status.ne("outside")]
    for ax, k in zip(axes, names, strict=True):
        ax.scatter(dom.sim, dom[k], s=6, alpha=0.5, color=COLORS[k])
        ax.plot([0, 1], [0, 1], color="black", lw=0.7)
        ax.set_title(f"{k}: development windows", fontsize=8)
        ax.set_xlabel("simulator", fontsize=7)
    axes[0].set_ylabel("model", fontsize=7)
    figure("development_scatter")


def refit(cols, x, y, params, evals, seed):
    """Refit with a permuted column order and seed; returns metrics per evaluation set."""
    order = [str(c) for c in np.random.default_rng(seed).permutation(cols)]
    model, seconds = ex.fit(order, x, y, params, 1000 + seed)
    return [
        dict(
            set=name,
            features=len(cols),
            fit_s=seconds,
            **ex.metrics(ye, ex.predict(model, order, xe)),
        )
        for name, (xe, ye) in evals.items()
    ]


def seed_repeats(specs, params, evals, seeds=range(5)):
    rows = []
    for name, cols, x, y in specs:
        for s in seeds:
            rows += [dict(model=name, seed=s, **r) for r in refit(cols, x, y, params, evals, s)]
    return pd.DataFrame(rows)


def scale_ablation(used, local, x, y, params, evals, seeds=range(3)):
    """Combined data with the single-scale local features plus every feature of one window scale."""
    single = [c for c in local if not any(c.endswith(f"_{L}m") for L in SCALES_M)]
    variants = {
        "none": [],
        **{f"{L} m": [c for c in LOCAL if c.endswith(f"_{L}m")] for L in SCALES_M},
        "all": [c for c in LOCAL if any(c.endswith(f"_{L}m") for L in SCALES_M)],
    }
    rows = []
    for name, extra in variants.items():
        for s in seeds:
            rows += [
                dict(scales=name, seed=s, **r)
                for r in refit([*used, *single, *extra], x, y, params, evals, s)
            ]
    return pd.DataFrame(rows)


def importance(model, cols):
    booster = model.named_steps["model"].get_booster()
    names = model.named_steps["preprocess"].get_feature_names_out()
    gain = booster.get_score(importance_type="total_gain")
    t = pd.DataFrame({"name": names, "gain": [gain.get(f"f{i}", 0.0) for i in range(len(names))]})
    t["feature"] = t.name.str.split("__").str[1].str.replace("missingindicator_", "")
    t["feature"] = [next((c for c in cols if f.startswith(c)), f) for f in t.feature]
    t = t.groupby("feature", as_index=False).gain.sum()
    t["share"] = t.gain / t.gain.sum()
    t["local"] = t.feature.isin(LOCAL)
    return t.sort_values("gain", ascending=False)


def main():
    params, seed, used = ex.release_spec()
    recon = json.loads((EXP / "large_v1_reconstruction.json").read_text())
    x1t, y1t, m1t = ex.load_v1("train", EXP / "large_v1_local.csv")
    x1v, y1v, m1v = ex.load_v1("validation", EXP / "large_v1_local.csv")
    x2t, y2t, m2t = ex.load_v2(V2, "train")
    x2v, y2v, m2v = ex.load_v2(V2, "validation")
    base_cols = [c for c in x1t.columns if c not in (*LOCAL, *ex.INTERACTIONS)]
    local, red = redundancy(x2t, used)
    save("local_redundancy", red)
    models = Models(base_cols)
    models.domains["A"] = ex.domain(x1t, used)
    perf = []
    specs = [("B", used, x2t, y2t), ("C", [*used, *local], x2t, y2t)]
    xc, yc = pd.concat([x1t, x2t]), pd.concat([y1t, y2t])
    specs.append(("D0", used, xc, yc))
    if recon["matched"]:
        specs.append(("D", [*used, *local], xc, yc))
    (EXP / "models").mkdir(parents=True, exist_ok=True)
    for name, cols, x, y in specs:
        model, seconds = ex.fit(cols, x, y, params, seed)
        models.add(name, model, cols, x)
        path = EXP / "models" / f"{name}.joblib"
        joblib.dump(dict(model=model, columns=cols, params=params, seed=seed), path)
        start = time.perf_counter()
        ex.predict(model, cols, x1v)
        perf.append(
            dict(
                model=name,
                rows=len(x),
                features=len(cols),
                fit_s=seconds,
                predict_ms_per_1000=1e6 * (time.perf_counter() - start) / len(x1v),
                bytes=path.stat().st_size,
            )
        )
        print(perf[-1], flush=True)
    start = time.perf_counter()
    models.predict("A", x1v)
    size = (ROOT / "artifacts/releases/v1.0/model.joblib").stat().st_size
    ms = 1e6 * (time.perf_counter() - start) / len(x1v)
    perf.insert(
        0,
        dict(
            model="A",
            rows=len(x1t),
            features=len(used),
            fit_s=np.nan,
            predict_ms_per_1000=ms,
            bytes=size,
        ),
    )
    save("performance", pd.DataFrame(perf))

    real, syn = m2v.source.eq("real"), m2v.source.eq("synthetic")
    sets = {
        "v2 validation, real": (x2v[real], y2v[real], m2v[real]),
        "v2 validation, synthetic": (x2v[syn], y2v[syn], m2v[syn]),
        "large_v1 validation": (x1v, y1v, m1v),
    }
    results, boot, preds = evaluate(models, sets)
    save("metrics", results)
    save("bootstrap", boot)
    for k, p in preds.items():
        p.reset_index().to_csv(
            OUT / f"predictions_{k.replace(', ', '_').replace(' ', '_')}.csv", index=False
        )

    m = md.routes(None)
    joined, xs = development(models, m)
    dev, order, dev_boot = development_tables(models, joined)
    save("development_metrics", dev)
    save("development_ordering", order)
    save("development_bootstrap", dev_boot)
    save("development_windows", joined.drop(columns=["reasons"]))
    agg_rows, agg = aggregation(models, xs)
    save("aggregation", agg)
    save("aggregation_runs", agg_rows)
    ctrl = controlled(models, m)
    save("controlled", ctrl)
    if "D" in models.fitted:
        save("importance_D", importance(models.fitted["D"], models.columns["D"]))
    dom = joined.status.ne("outside")
    dev_x = xs.merge(
        joined.loc[dom, ["route", "scenario", "window", "config", "sim"]],
        on=["route", "scenario", "window", "config"],
    )
    evals = {
        "v2 validation, real": (x2v[real], y2v[real]),
        "development windows": (dev_x, dev_x.sim),
    }
    evals["large_v1 validation"] = (x1v, y1v)
    save("seed_repeats", seed_repeats(specs, params, evals))
    save("scale_ablation", scale_ablation(used, local, xc, yc, params, evals))
    plots(models, results, boot, dev_boot, ctrl, joined)
    print(dev[dev.subset.eq("all")].round(4).to_string())
    print(agg.round(4).to_string())
    print(ctrl[ctrl.factor.isin(["base", "coverage"])].round(3).to_string())


if __name__ == "__main__":
    main()
