"""Phase 10C.3B figures: road-category coverage, model errors, long-route coverage, curves."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "data/experiments/v2_dynamic_50k"
ROUTES = ROOT / "data/experiments/long_routes"
FIG = ROOT / "docs/figures/v2_dynamic_50k"
SLOTS = ("#257de0", "#f47230", "#00b894")
INK, GRID = "#1f2328", "#d8dde3"


def _style(ax, axis="x"):
    ax.grid(axis=axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=INK, labelsize=9)


def _bars(ax, labels, series, xlabel, errors=None):
    y = np.arange(len(labels))
    h = 0.8 / len(series)
    for k, (name, vals) in enumerate(series.items()):
        err = None if errors is None else errors[name]
        ax.barh(y + (k - (len(series) - 1) / 2) * h, vals, h * 0.9, color=SLOTS[k], label=name,
                xerr=err, error_kw=dict(ecolor=INK, elinewidth=0.8, capsize=2))  # fmt: skip
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.set_xlabel(xlabel, color=INK)
    _style(ax)
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=9)


def coverage():
    c = pd.read_csv(EXP / "audit_categories.csv")
    c = c[c.category.ne("other")]
    fig, ax = plt.subplots(figsize=(8, 5))
    series = {"20k training windows": c.v2_train_km, "10C.3B new training windows": c.new_train_km}
    _bars(ax, c.category, series, "km of real road")
    ax.set_title("Real training road by category", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "road_categories.png", dpi=130)


def errors():
    b = pd.read_csv(EXP / "bootstrap.csv")
    b = b[~b.model.str.contains(" - ")]
    sets = ["fixed all", "fixed representative, real", "fixed stress, real", "expansion, all",
            "highway classes (motorway, ramp, main)", "New York regions",
            "all deep snow (>= 8 cm)", "all partial ice", "all steep (>= 15% over 20 m)",
            "all tight junction (radius <= 15 m)"]  # fmt: skip
    models = ["20k xgb_dyn", "50k-geo 20k-rows xgb_dyn", "50k xgb_dyn"]
    t = b[b.set.isin(sets)].set_index(["set", "model"])
    series, errs = {}, {}
    for m in models:
        r = t.xs(m, level="model").loc[sets]
        series[m] = r.estimate
        errs[m] = np.vstack([r.estimate - r.lo, r.hi - r.estimate])
    fig, ax = plt.subplots(figsize=(8, 6.5))
    _bars(ax, sets, series, "MAE (validation, grouped bootstrap 95% interval)", errs)
    ax.set_title("More rows vs more geography", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "model_errors.png", dpi=130)


def routes():
    v = pd.read_csv(EXP / "coverage.csv")
    v = v[v.basis.ne("validation rows") & v.category.eq("all")].set_index("model")
    r = pd.read_csv(ROUTES / "summary_reasons.csv")
    # one untrained-material message holds "; ", so it is split in two there
    r = r[~r.reason.str.startswith("training roads")].head(6)
    r["reason"] = r.reason.replace({"concrete": "untrained material (concrete)"})
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 3.8))
    rows = {
        "inputs in range, 20k": v.loc["20k xgb_dyn", "inputs_in_range"],
        "inputs in range, 50k": v.loc["50k xgb_dyn", "inputs_in_range"],
        "material supported": v.loc["50k xgb_dyn", "material_supported"],
        "posted speed <= 60 km/h": v.loc["50k xgb_dyn", "speed_within_60"],
        "all three, 50k": v.loc["50k xgb_dyn", "covered"],
    }
    _bars(a, list(rows), {"": [100 * x for x in rows.values()]}, "% of 1,194 km analysed")
    a.set_title("Experimental 50k model, development routes", loc="left", color=INK)
    _bars(b, r.reason, {"": r.pct_of_distance}, "% of distance blocked (frozen model)")
    b.set_title("Frozen-model blocking reasons", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "route_coverage.png", dpi=130)


def curves():
    path = EXP / "learning_curves.csv"
    if not path.exists():
        return
    c = pd.read_csv(path)
    sets = ["fixed all", "expansion, all", "highway classes (motorway, ramp, main)"]
    fig, ax = plt.subplots(figsize=(7, 4))
    for k, s in enumerate(sets):
        g = c[c.set.eq(s)].groupby("fraction")[["rows", "mae", "lo", "hi"]].mean()
        ax.plot(g.rows, g.mae, color=SLOTS[k], linewidth=2, marker="o", markersize=5)
        ax.fill_between(g.rows, g.lo, g.hi, color=SLOTS[k], alpha=0.12, linewidth=0)
        ax.annotate(s, (g.rows.iloc[-1], g.mae.iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8, color=INK)  # fmt: skip
    ax.set_xlabel("training rows (whole roads and windows sampled)", color=INK)
    ax.set_ylabel("validation MAE", color=INK)
    ax.set_xlim(right=c.rows.max() * 1.6)
    _style(ax, "y")
    ax.set_title("Learning curves, 50k XGBoost + dynamic interactions", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "learning_curves.png", dpi=130)


if __name__ == "__main__":
    FIG.mkdir(parents=True, exist_ok=True)
    coverage()
    errors()
    routes()
    curves()
