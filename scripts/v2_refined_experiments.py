"""Phase 10C.2.1: original vs refined V2 pilot on identical cohorts, and feature ablations.

A   frozen research model v1.0
O   large_v1 + original pilot, V1 + compact local features
R   large_v1 + refined pilot, the same features (data effect: R vs O)
RF  large_v1 + refined pilot, compact + icy-curve grades + icy runs + speed interactions

All use the v1.0 hyperparameters. Local features of large_v1 and the original pilot are the
refreshed ones in data/experiments/v2_refined.
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import model_diagnostics as md  # noqa: E402
import v2_experiments as base  # noqa: E402
import v2_pilot_summary as summary  # noqa: E402

from slopeaware.ml import v2 as ex  # noqa: E402
from slopeaware.surface.local import COMPACT, CURVES, RUNS  # noqa: E402

PILOT = ROOT / "data/datasets/v2_pilot"
REFINED = ROOT / "data/datasets/v2_refined"
EXP = ROOT / "data/experiments/v2_refined"
OUT = ROOT / "data/processed/v2_refined"
FIG = ROOT / "docs/figures/v2_refined"
SEEDS = range(5)

base.OUT, base.FIG = OUT, FIG
base.PAIRS = [("O", "A"), ("R", "A"), ("R", "O"), ("RF", "R"), ("RF", "A")]
base.COLORS |= {"O": "#a855f7", "R": "#16a34a", "RF": "#0ea5e9"}


def real_sets(name, x, y, m, cohorts=None):
    out = {}
    for source in ("real", "synthetic"):
        for cohort in cohorts or [None]:
            mask = m.source.eq(source)
            if cohort:
                mask &= m.cohort.eq(cohort)
            label = f"{name}{', ' + cohort if cohort else ''}, {source}"
            out[label] = (x[mask], y[mask], m[mask])
    return out


def parent_bootstrap(models, sets):
    """Grouped by the 0.5 x 0.4 degree parent cell, coarser than the sub-region groups."""
    rows = []
    for name, (x, y, m) in sets.items():
        if "real" not in name or not len(x):
            continue
        cov = [ex.covered(x, models.domains[k]).to_numpy() for k in models.names()]
        common = np.logical_and.reduce(cov)
        p = {k: models.predict(k, x)[common] for k in models.names()}
        groups = m.region.astype(str).str[:6][common]
        b = ex.bootstrap(y[common], p, groups, base.PAIRS)
        rows.append(b.assign(set=name, rows=int(common.sum()), grouping="parent cell"))
    return pd.concat(rows)


def ablation(used, x, y, params, evals):
    variants = {
        "V1 only": [],
        "compact": list(COMPACT),
        "+ icy-curve grades": [*COMPACT, *CURVES],
        "+ icy runs": [*COMPACT, *RUNS],
        "+ speed interactions": [*COMPACT, *ex.INTERACTIONS],
        "all refined": [*COMPACT, *CURVES, *RUNS, *ex.INTERACTIONS],
        "10C.2 set": KEPT_10C2,
    }
    rows = []
    for name, extra in variants.items():
        for s in SEEDS:
            rows += [
                dict(variant=name, seed=s, **r)
                for r in base.refit([*used, *extra], x, y, params, evals, s)
            ]
    return pd.DataFrame(rows)


def screening():
    log = pd.read_csv(REFINED / "screening.csv")
    meta = pd.read_csv(REFINED / "metadata.csv", low_memory=False)
    first = log[log.attempt.eq(0)]
    final = log.groupby("scenario_id").tail(1)
    rates = pd.DataFrame(
        {
            "rows": first.groupby("stratum").size(),
            "first_draw_yield": first.groupby("stratum").accepted.mean(),
            "accepted": final.groupby("stratum").accepted.mean(),
            "mean_attempts": log.groupby("stratum").size() / first.groupby("stratum").size(),
        }
    ).reset_index()
    reasons = log[~log.accepted].groupby(["stratum", "reason"]).size().rename("attempts")
    # Sampling bias: accepted draws against the first, unconditioned draw of the same rows.
    bias = []
    acc = final[final.accepted]
    for col in ("surface_temperature_c", "icy_ratio", "snow_ratio"):
        for st in sorted(set(log.stratum)):
            a, f = acc[acc.stratum.eq(st)][col], first[first.stratum.eq(st)][col]
            bias.append(dict(stratum=st, variable=col, first_draw=f.mean(), accepted=a.mean()))
    fam = pd.crosstab(first.stratum, first.weather_family, normalize="index").stack()
    fam_acc = pd.crosstab(acc.stratum, acc.weather_family, normalize="index").stack()
    families = pd.DataFrame({"first_draw": fam, "accepted": fam_acc}).fillna(0).reset_index()
    status = meta[meta.screen_status.ne("not screened")]
    road = pd.crosstab(status.road_stratum, status.screen_status, normalize="index").reset_index()
    return rates, reasons.reset_index(), pd.DataFrame(bias), families, road


def composition():
    out = {}
    for name, folder, local in (
        ("original pilot", PILOT, EXP / "v2_pilot_local.csv"),
        ("refined pilot", REFINED, REFINED / "local.csv"),
    ):
        meta = pd.read_csv(folder / "metadata.csv", low_memory=False)
        f = pd.read_csv(folder / "features.csv", low_memory=False).set_index("scenario_id")
        loc = pd.read_csv(local).set_index("scenario_id")
        ok = meta[meta.quality.eq("eligible")]
        cohorts = ok.get("cohort", pd.Series("all", index=ok.index)).fillna("all")
        for (source, cohort), g in ok.groupby([ok.source, cohorts]):
            ids = g.scenario_id[g.scenario_id.isin(loc.index)]
            out[f"{name}, {source}, {cohort}"] = dict(
                rows=len(ids), **summary.shares(f.loc[ids], loc)
            )
        out[f"{name}, quality"] = meta.quality.value_counts(normalize=True).to_dict()
    return pd.DataFrame(out).T.reset_index(names="set")


def plots(results, boot, ctrl, abl):
    sets = [s for s in dict.fromkeys(boot.set) if "synthetic" not in s]
    names = ["A", "O", "R", "RF"]
    fig, axes = plt.subplots(1, len(sets), figsize=(2.9 * len(sets), 3.3))
    for ax, s in zip(axes, sets, strict=True):
        b = boot[boot.set.eq(s) & boot.model.isin(names)].set_index("model").loc[names]
        ax.bar(names, b.estimate, color=[base.COLORS[n] for n in names])
        ax.errorbar(
            names,
            b.estimate,
            yerr=[b.estimate - b.lo, b.hi - b.estimate],
            fmt="none",
            ecolor="black",
            capsize=3,
            lw=1,
        )
        ax.set_title(s, fontsize=8)
    axes[0].set_ylabel("MAE, common support (95% grouped bootstrap)", fontsize=7)
    base.figure("mae_by_cohort")

    g = ctrl[ctrl.factor.isin(["base", "coverage"])].copy()
    g["xv"] = pd.to_numeric(g.level, errors="coerce").fillna(1.0)
    g = g.sort_values("xv")
    plt.figure(figsize=(4.6, 3.3))
    plt.plot(g.xv, g.sim, "o-", color="black", label="simulator")
    for k in names:
        plt.plot(g.xv, g[k], ".--", color=base.COLORS[k], label=k)
    plt.xlabel("share of the road iced", fontsize=8)
    plt.ylabel("exceedance rate", fontsize=8)
    plt.legend(fontsize=7)
    base.figure("controlled_coverage")

    sets = ["development windows", "refined representative, real", "refined stress, real"]
    t = abl[abl.set.isin(sets)].groupby(["set", "variant"]).mae.agg(["mean", "std"])
    order = list(dict.fromkeys(abl.variant))
    fig, axes = plt.subplots(1, len(sets), figsize=(11, 3.3))
    for ax, s in zip(axes, sets, strict=True):
        r = t.loc[s].loc[order]
        ax.barh(order[::-1], r["mean"][::-1], xerr=r["std"][::-1], color="#94a3b8")
        ax.set_title(s, fontsize=8)
        ax.set_xlim(r["mean"].min() * 0.9, r["mean"].max() * 1.05)
        ax.tick_params(labelsize=7)
    axes[0].set_xlabel("MAE, mean ± sd over 5 seeds", fontsize=7)
    base.figure("ablation")


def main():
    params, seed, used = ex.release_spec()
    x1t, y1t, _ = ex.load_v1("train", EXP / "large_v1_local.csv")
    x1v, y1v, m1v = ex.load_v1("validation", EXP / "large_v1_local.csv")
    xot, yot, _ = ex.load_v2(PILOT, "train", EXP / "v2_pilot_local.csv")
    xov, yov, mov = ex.load_v2(PILOT, "validation", EXP / "v2_pilot_local.csv")
    xrt, yrt, _ = ex.load_v2(REFINED, "train")
    xrv, yrv, mrv = ex.load_v2(REFINED, "validation")
    compact = [*used, *COMPACT]
    full = [*compact, *CURVES, *RUNS, *ex.INTERACTIONS]
    xo, yo = pd.concat([x1t, xot]), pd.concat([y1t, yot])
    xr, yr = pd.concat([x1t, xrt]), pd.concat([y1t, yrt])
    models = base.Models([c for c in x1t.columns if c not in (*ex.LOCAL, *ex.INTERACTIONS)])
    models.domains["A"] = ex.domain(x1t, used)
    specs = [("O", compact, xo, yo), ("R", compact, xr, yr), ("RF", full, xr, yr)]
    perf = []
    for name, cols, x, y in specs:
        model, seconds = ex.fit(cols, x, y, params, seed)
        models.add(name, model, cols, x)
        perf.append(dict(model=name, rows=len(x), features=len(cols), fit_s=seconds))
    base.save("training", pd.DataFrame(perf))

    sets = {"large_v1 validation": (x1v, y1v, m1v)}
    sets |= real_sets("original pilot", xov, yov, mov)
    sets |= real_sets("refined", xrv, yrv, mrv, ["representative", "stress"])
    results, boot, preds = base.evaluate(models, sets)
    base.save("metrics", results)
    parent = parent_bootstrap(models, sets)
    base.save("bootstrap", pd.concat([boot.assign(grouping="region"), parent]))

    m = md.routes(None)
    joined, xs = base.development(models, m)
    dev, order, dev_boot = base.development_tables(models, joined)
    base.save("development_metrics", dev)
    base.save("development_ordering", order)
    base.save("development_bootstrap", dev_boot)
    agg_rows, agg = base.aggregation(models, xs)
    base.save("aggregation", agg)
    ctrl = base.controlled(models, m)
    base.save("controlled", ctrl)

    dom = joined.status.ne("outside")
    dev_x = xs.merge(
        joined.loc[dom, ["route", "scenario", "window", "config", "sim"]],
        on=["route", "scenario", "window", "config"],
    )
    evals = {"development windows": (dev_x, dev_x.sim), "large_v1 validation": (x1v, y1v)}
    for name in ("refined representative, real", "refined stress, real"):
        cohort = name.split()[1].rstrip(",")
        mask = mrv.source.eq("real") & mrv.cohort.eq(cohort)
        evals[name] = (xrv[mask], yrv[mask])
    mask = mov.source.eq("real")
    evals["original pilot, real"] = (xov[mask], yov[mask])
    base.save("seed_repeats", base.seed_repeats(specs[:2], params, evals, SEEDS))
    abl = ablation(used, xr, yr, params, evals)
    base.save("ablation", abl)

    rates, reasons, bias, families, road = screening()
    for name, t in (
        ("screening_rates", rates),
        ("screening_reasons", reasons),
        ("screening_bias", bias),
        ("screening_weather_bias", families),
        ("screening_road_strata", road),
        ("composition", composition()),
    ):
        base.save(name, t)
    plots(results, boot, ctrl, abl)
    print(rates.round(3).to_string())
    print(dev[dev.subset.eq("all")].round(4).to_string())
    print(abl.groupby(["set", "variant"]).mae.agg(["mean", "std"]).round(4).to_string())


KEPT_10C2 = [
    r.feature
    for r in pd.read_csv(ROOT / "data/processed/v2_pilot/local_redundancy.csv").itertuples()
    if r.kept
]

if __name__ == "__main__":
    main()
