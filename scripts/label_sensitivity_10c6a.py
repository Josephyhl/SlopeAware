"""Phase 10C.6A label sensitivity: frozen label logic against candidate corrections.

    sample    stratified sample of the v2_dynamic_50k plan (metadata and local features only)
    run       paired reruns of the label path, frozen and each candidate, same rows and seeds
    analyse   label changes, category transitions, tyres, weighted 50k exposure
    plots     figures
    evidence  published measurements against the friction registry

Nothing is written to the dataset folders and no model is trained. Candidates are patched in
by `slopeaware.experimental.label_candidates`; `Candidate()` reproduces the stored labels.
Labels are synthetic constraint-exceedance rates, not accident probabilities.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from slopeaware.dataset.generation import RATES, run_one  # noqa: E402
from slopeaware.experimental.label_candidates import Candidate, applied  # noqa: E402

DATA = ROOT / "data/datasets/v2_dynamic_50k"
CONFIG = ROOT / "configs/dataset_v2_dynamic_50k.json"
OUT = ROOT / "data/experiments/label_sensitivity_10c6a"
FIG = ROOT / "docs/figures/label_sensitivity_10c6a"
PLAN = OUT / "plan.pkl"  # read-only rebuild of the 50k plan (verify_physics_10c4a.plan_rows)

# Wet ice: the ice row (factor 1.0) is the evidence-supported candidate; 0.5 is a stress bound.
VARIANTS = {
    "frozen": Candidate(),
    "wet ice: ice row": Candidate(wet_ice_factor=1.0),
    "wet ice: ice row x0.5": Candidate(wet_ice_factor=0.5),
    "slush: slush row": Candidate(slush_row=True),
    "compaction 2%/h": Candidate(compaction=0.02),
    "compaction + packed contact": Candidate(compaction=0.02, snow_over_packed="packed"),
    "joint (ice row)": Candidate(
        wet_ice_factor=1.0, slush_row=True, compaction=0.02, snow_over_packed="packed"
    ),
    "joint (ice row x0.5)": Candidate(
        wet_ice_factor=0.5, slush_row=True, compaction=0.02, snow_over_packed="packed"
    ),
}
SAMPLE = {"wet_ice": 1500, "slush": None, "snow": 1500, "other": 300}  # None: all rows
BANDS = (0.25, 0.45)  # app severity: low < 25 %, moderate 25-45 %, high > 45 %
CATEGORY = ("low", "moderate", "high")
PRIMARY = "route_exceedance_rate"
SEED = 2036


def strata():
    """Route strata from metadata and local features. Labels are not read."""
    m = pd.read_csv(
        DATA / "metadata.csv",
        usecols=["scenario_id", "split", "surface_condition", "quality", "tire_type"],
        index_col=0,
    )
    m = m.join(
        pd.read_csv(DATA / "local.csv", usecols=["scenario_id", "icy_max_water_mm"], index_col=0)
    )
    sc = m.surface_condition.fillna("")
    s = pd.Series("other", index=m.index)
    s[sc.str.contains("fresh_snow|mixed")] = "snow"
    s[sc.str.contains("slush")] = "slush"
    s[m.icy_max_water_mm >= 0.01] = "wet_ice"
    return m.assign(stratum=s)


def sample(_):
    OUT.mkdir(parents=True, exist_ok=True)
    m = strata()
    rng = np.random.default_rng(SEED)
    picked = []
    for name, n in SAMPLE.items():
        ids = m.index[m.stratum == name].to_numpy()
        take = ids if n is None or n >= len(ids) else rng.choice(ids, n, replace=False)
        picked.append(m.loc[sorted(take)].assign(weight=(m.stratum == name).sum() / len(take)))
    s = pd.concat(picked)
    s.to_csv(OUT / "sample.csv")
    counts = m.groupby("stratum").size().rename("rows_50k").to_frame()
    counts["sampled"] = s.groupby("stratum").size()
    counts.to_csv(OUT / "strata.csv")
    print(counts)
    if not PLAN.exists():
        import verify_physics_10c4a as vp

        vp.plan_rows(str(PLAN))


_PLAN = {}


def _load():
    import pickle

    _PLAN["plan"] = pickle.loads(PLAN.read_bytes())
    _PLAN["cfg"] = json.loads(CONFIG.read_text())


def _task(ids):
    (by_id, roads), cfg = _PLAN["plan"], _PLAN["cfg"]
    out = []
    for i in ids:
        row = by_id[i]
        road = roads[row["road_id"]]
        for name, c in VARIANTS.items():
            start = time.perf_counter()
            try:
                with applied(c):
                    r = run_one(cfg, row, road)
                t, meta, d = r["targets"], r["metadata"], r["diagnostics"]
                rec = {k: t.get(k) for k in RATES.values()}
                rec |= dict(
                    expected_min_traction_margin=t.get("expected_min_traction_margin"),
                    quality=meta["quality"],
                    unsupported=meta.get("unsupported"),
                    conditions=meta.get("surface_condition"),
                    evaluable=d.get("route_evaluable_sample_count"),
                )
            except Exception as exc:  # recorded, never hidden
                rec = dict(quality="failed", error=f"{type(exc).__name__}: {exc}")
            out.append(dict(scenario_id=i, variant=name, seconds=time.perf_counter() - start) | rec)
    return out


def run(args):
    s = pd.read_csv(OUT / "sample.csv", index_col=0)
    ids = list(s.index)
    chunks = [ids[k : k + 20] for k in range(0, len(ids), 20)]
    rows = []
    with ProcessPoolExecutor(args.workers, initializer=_load) as pool:
        for n, part in enumerate(pool.map(_task, chunks), 1):
            rows += part
            if n % 20 == 0:
                print(f"{n}/{len(chunks)} chunks", flush=True)
    pd.DataFrame(rows).to_pickle(OUT / "runs.pkl")
    print("runs", len(rows))


def category(x):
    return pd.cut(x, [-np.inf, *BANDS, np.inf], right=False, labels=CATEGORY)


def wmean(x, w):
    ok = np.isfinite(x)
    return float(np.sum(x[ok] * w[ok]) / np.sum(w[ok])) if ok.any() else np.nan


def wquantile(x, w, q):
    ok = np.isfinite(x)
    x, w = x[ok], w[ok]
    if not len(x):
        return np.nan
    o = np.argsort(x)
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][np.searchsorted(c, q)])


def paired():
    s = pd.read_csv(OUT / "sample.csv", index_col=0)
    r = pd.read_pickle(OUT / "runs.pkl")
    base = r[r.variant == "frozen"].set_index("scenario_id")
    rows = []
    for name in VARIANTS:
        v = r[r.variant == name].set_index("scenario_id")
        j = s.join(base[[PRIMARY, "quality"]].add_prefix("frozen_")).join(
            v[[PRIMARY, "quality", "expected_min_traction_margin"]].add_prefix("cand_")
        )
        rows.append(j.assign(variant=name))
    p = pd.concat(rows)
    p["both_eligible"] = p.frozen_quality.eq("eligible") & p.cand_quality.eq("eligible")
    p["delta"] = p[f"cand_{PRIMARY}"] - p[f"frozen_{PRIMARY}"]
    p["frozen_cat"] = category(p[f"frozen_{PRIMARY}"])
    p["cand_cat"] = category(p[f"cand_{PRIMARY}"])
    return p


def summary(p, by=()):
    rows = []
    e = p[p.both_eligible]
    for key, g in e.groupby(["variant", *by], sort=False):
        key = key if isinstance(key, tuple) else (key,)
        d, w = g.delta.to_numpy(float), g.weight.to_numpy(float)
        a = np.abs(d)
        f, c = g.frozen_cat.astype(str), g.cand_cat.astype(str)
        up = c.map(CATEGORY.index) > f.map(CATEGORY.index)
        down = c.map(CATEGORY.index) < f.map(CATEGORY.index)
        hi_under = (c == "high") & (f != "high")
        rows.append(
            dict(zip(("variant", *by), key))
            | dict(
                rows=len(g),
                mean_abs_change=wmean(a, w),
                median_abs_change=wquantile(a, w, 0.5),
                p95_abs_change=wquantile(a, w, 0.95),
                mean_signed_change=wmean(d, w),
                share_changed=wmean((a > 1e-12).astype(float), w),
                share_category_up=wmean(up.to_numpy(float), w),
                share_category_down=wmean(down.to_numpy(float), w),
                high_risk_underestimated=wmean(hi_under.to_numpy(float), w),
                est_routes_changed=float(np.sum(w * (a > 1e-12))),
                est_routes_into_high=float(np.sum(w * hi_under)),
                est_routes_out_of_high=float(np.sum(w * ((f == "high") & (c != "high")))),
            )
        )
    return pd.DataFrame(rows)


def bootstrap(p, reps=400):
    """Stratified bootstrap of the sampled routes: 95 % intervals of the headline metrics."""
    rng = np.random.default_rng(SEED)
    ids = {k: g.index.unique().to_numpy() for k, g in p.groupby("stratum")}
    keys = [
        "mean_signed_change",
        "share_changed",
        "high_risk_underestimated",
        "est_routes_changed",
        "est_routes_into_high",
    ]
    draws = []
    for _ in range(reps):
        pick = np.concatenate([rng.choice(v, len(v)) for v in ids.values()])
        draws.append(summary(p.loc[pick])[["variant", *keys]])
    d = pd.concat(draws)
    lo = d.groupby("variant", sort=False)[keys].quantile(0.025).add_suffix("_lo")
    hi = d.groupby("variant", sort=False)[keys].quantile(0.975).add_suffix("_hi")
    return lo.join(hi)[[f"{k}_{b}" for k in keys for b in ("lo", "hi")]].reset_index()


def by_constraint(p, r):
    """Weighted mean signed change of each constraint rate, eligible routes only."""
    e = p[p.both_eligible].reset_index().rename(columns={"index": "scenario_id"})
    v = r.set_index(["scenario_id", "variant"])
    base = r[r.variant == "frozen"].set_index("scenario_id")
    rows = []
    for name, g in e.groupby("variant", sort=False):
        cand = v.loc[list(zip(g.scenario_id, g.variant))].reset_index(drop=True)
        ref = base.loc[g.scenario_id].reset_index(drop=True)
        w = g.weight.to_numpy(float)
        rows.append(
            dict(variant=name)
            | {
                k: wmean((cand[k] - ref[k]).to_numpy(float), w)
                for k in RATES.values()
                if k != PRIMARY
            }
        )
    return pd.DataFrame(rows)


def quality_shift(p):
    """Rows whose eligibility changes (for example a new unsupported contact)."""
    q = p.groupby("variant", sort=False).apply(
        lambda g: pd.Series(
            dict(
                lost=float(
                    np.average(
                        (g.frozen_quality.eq("eligible") & ~g.cand_quality.eq("eligible")),
                        weights=g.weight,
                    )
                ),
                gained=float(
                    np.average(
                        (~g.frozen_quality.eq("eligible") & g.cand_quality.eq("eligible")),
                        weights=g.weight,
                    )
                ),
                failed=int(g.cand_quality.eq("failed").sum()),
            )
        ),
        include_groups=False,
    )
    return q.reset_index()


def analyse(_):
    p = paired()
    r = pd.read_pickle(OUT / "runs.pkl")
    # The frozen rerun must reproduce the stored training and validation labels exactly.
    stored = pd.concat(
        [
            pd.read_csv(DATA / f"labels_{k}.csv", index_col=0, usecols=["scenario_id", PRIMARY])
            for k in ("train", "validation")
        ]
    )
    f = r[r.variant == "frozen"].set_index("scenario_id")[PRIMARY]
    both = f.dropna().index.intersection(stored.dropna().index)
    repro = pd.DataFrame(
        [
            dict(
                rows=len(both),
                max_abs_diff=float((f[both] - stored.loc[both, PRIMARY]).abs().max()),
            )
        ]
    )
    out = {
        "reproduction": repro,
        "overall": summary(p),
        "by_stratum": summary(p, ("stratum",)),
        "by_tire": summary(p, ("tire_type",)),
        "by_stratum_tire": summary(p, ("stratum", "tire_type")),
        "by_constraint": by_constraint(p, r),
        "overall_ci": bootstrap(p),
        "quality_shift": quality_shift(p),
        "transitions": p[p.both_eligible]
        .groupby(["variant", "frozen_cat", "cand_cat"], observed=True, sort=False)
        .weight.sum()
        .div(p[p.both_eligible].groupby("variant", sort=False).weight.sum(), level="variant")
        .rename("weighted_share")
        .reset_index(),
        "runtime": r.groupby("variant", sort=False).seconds.agg(["mean", "sum"]).reset_index(),
    }
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    for k, v in out.items():
        v.to_csv(OUT / f"{k}.csv", index=False)
        print(k)
        print(v.round(4).to_string(index=False))
    p.to_pickle(OUT / "paired.pkl")


INK, GRID, MUTED = "#1f2328", "#d0d7de", "#8c959f"
SLOTS = ["#2a7fde", "#ef6c2e", "#1aa37a", "#8a63d2", "#d1408f", "#8c6d1f", "#4c566a"]


def _style(ax, grid="x"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    ax.grid(axis=grid, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    o = pd.read_csv(OUT / "overall.csv").set_index("variant").drop("frozen")
    names = list(o.index)
    y = np.arange(len(names))[::-1]
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.6), sharey=True)
    axes[0].barh(y, o.mean_signed_change, color=SLOTS[0], height=0.55)
    axes[0].set_title("Mean signed change in route rate", fontsize=9, color=INK)
    axes[1].barh(y, o.share_changed, color=SLOTS[1], height=0.55)
    axes[1].set_title("Share of routes whose label changes", fontsize=9, color=INK)
    axes[2].barh(
        y + 0.15,
        o.high_risk_underestimated,
        color=SLOTS[3],
        height=0.3,
        label="frozen below high, candidate high",
    )
    axes[2].barh(
        y - 0.15, o.share_category_down, color=MUTED, height=0.3, label="candidate category lower"
    )
    axes[2].set_title("Category transitions (low / moderate / high)", fontsize=9, color=INK)
    fig.legend(frameon=False, fontsize=8, loc="lower center", ncol=2)
    axes[0].set_yticks(y, names, fontsize=8)
    for ax in axes:
        _style(ax)
    fig.suptitle(
        "Eligible routes, 50k-weighted estimates from the stratified sample", fontsize=9, color=INK
    )
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(FIG / "label_changes.png", dpi=160)
    plt.close(fig)

    t = pd.read_csv(OUT / "by_tire.csv")
    t = t[t.variant != "frozen"]
    tires = ["summer", "all_season", "all_weather", "winter", "studded_winter"]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    width = 0.8 / len(names)
    for k, name in enumerate(names):
        g = t[t.variant == name].set_index("tire_type").reindex(tires)
        ax.bar(
            np.arange(len(tires)) + (k - len(names) / 2 + 0.5) * width,
            g.mean_signed_change,
            width,
            color=SLOTS[k % len(SLOTS)],
            label=name,
        )
    ax.set_xticks(np.arange(len(tires)), [x.replace("_", " ") for x in tires], fontsize=8)
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_ylabel("Mean signed change in route rate", fontsize=8)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    _style(ax, "y")
    fig.tight_layout()
    fig.savefig(FIG / "change_by_tire.png", dpi=160)
    plt.close(fig)

    p = pd.read_pickle(OUT / "paired.pkl")
    e = p[p.both_eligible]
    show = [
        "wet ice: ice row",
        "slush: slush row",
        "compaction + packed contact",
        "joint (ice row)",
    ]
    fig, axes = plt.subplots(1, len(show), figsize=(13, 3.4), sharey=True)
    for ax, name in zip(axes, show):
        g = e[e.variant == name]
        ax.scatter(
            g[f"frozen_{PRIMARY}"], g[f"cand_{PRIMARY}"], s=5, alpha=0.35, color=SLOTS[0], lw=0
        )
        ax.plot([0, 1], [0, 1], color=INK, lw=0.8)
        for b in BANDS:
            ax.axvline(b, color=GRID, lw=0.8)
            ax.axhline(b, color=GRID, lw=0.8)
        ax.set_title(name, fontsize=8.5, color=INK)
        ax.set_xlabel("Frozen route rate", fontsize=8)
        _style(ax, "both")
    axes[0].set_ylabel("Candidate route rate", fontsize=8)
    fig.suptitle(
        "Paired labels on sampled eligible routes (lines: app severity bands 25 % and 45 %)",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(FIG / "paired_scatter.png", dpi=160)
    plt.close(fig)


# Curated from published tests (docs/label_sensitivity_10c6a.md, section 1). Ranges are run
# ranges or reported ranges. "rig": peak tyre mu from a test truck, drum or carriage.
# "vehicle": mean ABS deceleration (g) of a car, a lower bound on peak mu.
# "winter" here is the measured tyre class (CE: Central-European studless, Nordic studless).
EVIDENCE = [
    # key, condition, tire, measured class, direction, lo, hi, kind, verification
    ("SV-15", "dry", "winter", "CE", "lateral", 1.09, 1.16, "rig", "read"),
    ("SV-15", "dry", "summer", "summer", "lateral", 1.04, 1.16, "rig", "read"),
    ("TM-4", "dry", "winter", "Nordic", "braking", 0.636, 0.791, "vehicle", "read"),
    ("TM-4", "dry", "studded_winter", "studded", "braking", 0.636, 0.791, "vehicle", "read"),
    ("SV-13", "wet", "winter", "CE", "braking", 0.977, 1.05, "rig", "read"),
    ("SV-14", "wet", "winter", "CE", "lateral", 0.988, 1.05, "rig", "read"),
    ("SV-14", "wet", "summer", "summer", "lateral", 1.02, 1.06, "rig", "read"),
    ("TM-3", "wet", "winter", "Nordic", "braking", 0.573, 0.693, "vehicle", "read"),
    ("TM-3", "wet", "studded_winter", "studded", "braking", 0.573, 0.693, "vehicle", "read"),
    ("SV-1", "packed_snow", "winter", "CE", "braking", 0.382, 0.423, "rig", "read"),
    ("SV-2", "packed_snow", "summer", "summer", "braking", 0.245, 0.29, "rig", "read"),
    ("SV-3", "packed_snow", "studded_winter", "studded", "braking", 0.458, 0.507, "rig", "read"),
    ("SV-7", "packed_snow", "winter", "CE", "lateral", 0.31, 0.432, "rig", "read"),
    ("SV-8", "packed_snow", "summer", "summer", "lateral", 0.291, 0.302, "rig", "read"),
    ("SV-9", "packed_snow", "studded_winter", "studded", "lateral", 0.414, 0.476, "rig", "read"),
    ("TM-2", "packed_snow", "winter", "Nordic", "braking", 0.470, 0.486, "vehicle", "read"),
    (
        "TM-2",
        "packed_snow",
        "studded_winter",
        "studded",
        "braking",
        0.470,
        0.486,
        "vehicle",
        "read",
    ),
    ("SV-4", "ice", "winter", "CE", "braking", 0.0723, 0.114, "rig", "read"),
    ("SV-5", "ice", "summer", "summer", "braking", 0.0587, 0.0864, "rig", "read"),
    ("SV-6", "ice", "studded_winter", "studded", "braking", 0.158, 0.163, "rig", "read"),
    ("SV-10", "ice", "winter", "CE", "lateral", 0.056, 0.126, "rig", "read"),
    ("SV-11", "ice", "summer", "summer", "lateral", 0.084, 0.103, "rig", "read"),
    ("SV-12", "ice", "studded_winter", "studded", "lateral", 0.098, 0.136, "rig", "read"),
    ("TM-1", "ice", "winter", "Nordic", "braking", 0.153, 0.244, "vehicle", "read"),
    ("TM-1", "ice", "studded_winter", "studded", "braking", 0.168, 0.244, "vehicle", "read"),
    ("JS-2", "ice", "all_season", "SRTT", "traction", 0.16, 0.21, "rig", "read"),
    ("TR-1", "ice", "all_season", "all-season", "braking", 0.08, 0.08, "vehicle", "snippet"),
    ("TR-1", "ice", "winter", "studless", "braking", 0.12, 0.12, "vehicle", "snippet"),
    ("BG-1", "slush", "winter", "CE", "traction", 0.30, 0.30, "rig", "read"),
    *(
        ("KW-1", "slush", t, "not stated", "braking", 0.35, 0.40, "vehicle", "abstract")
        for t in ("all_season", "all_weather", "winter", "studded_winter", "summer")
    ),
]


def evidence(_):
    from slopeaware.friction.parameters import REGISTRY

    reg = {
        (p.condition, p.tire_type, p.direction): p.band
        for p in REGISTRY
        if p.material.value == "asphalt" and p.device == "none"
    }
    cols = "key condition tire measured direction lo hi kind verification".split()
    e = pd.DataFrame(EVIDENCE, columns=cols)
    b = [reg[(r.condition, r.tire, r.direction)] for r in e.itertuples()]
    e["registry"] = [x.central for x in b]
    e["registry_lo"] = [x.lower_bound for x in b]
    e["registry_hi"] = [x.upper_bound for x in b]
    e["central_vs_evidence"] = np.select(
        [e.registry < e.lo, e.registry > e.hi], ["below", "above"], "inside"
    )
    # Vehicle mean decelerations bound peak mu from below: "above" is the only conflict.
    e.loc[(e.kind == "vehicle") & (e.central_vs_evidence == "below"), "central_vs_evidence"] = (
        "below (vehicle mean, lower bound on peak)"
    )
    e["band_overlaps"] = (e.registry_lo <= e.hi) & (e.registry_hi >= e.lo)
    OUT.mkdir(parents=True, exist_ok=True)
    e.to_csv(OUT / "evidence.csv", index=False)
    print(e.drop(columns=["registry_lo", "registry_hi"]).to_string(index=False))

    FIG.mkdir(parents=True, exist_ok=True)
    order = ["dry", "wet", "packed_snow", "ice", "slush"]
    e["label"] = (
        e.condition.str.replace("_", " ")
        + " | "
        + e.tire.str.replace("_", " ")
        + " | "
        + e.direction
        + "  ("
        + e.key
        + ")"
    )
    e = e.sort_values(
        ["condition", "tire", "direction"],
        key=lambda c: c.map(order.index) if c.name == "condition" else c,
    )
    y = np.arange(len(e))[::-1]
    fig, ax = plt.subplots(figsize=(9, 0.26 * len(e) + 1.2))
    ax.hlines(y, e.registry_lo, e.registry_hi, color=GRID, lw=5, label="registry band (+/-30 %)")
    ax.scatter(e.registry, y, color=INK, s=14, zorder=3, label="registry central")
    for kind, color in (("rig", SLOTS[0]), ("vehicle", SLOTS[1])):
        g = e.kind == kind
        ax.hlines(y[g], e.lo[g], e.hi[g], color=color, lw=2.2, zorder=4)
        ax.scatter(
            (e.lo[g] + e.hi[g]) / 2,
            y[g],
            color=color,
            s=10,
            zorder=4,
            label="measured: tyre peak (rig)" if kind == "rig" else "measured: car mean ABS decel.",
        )
    ax.set_yticks(y, e.label, fontsize=7)
    ax.set_xlabel("Friction coefficient (or deceleration in g)", fontsize=8)
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "evidence_vs_registry.png", dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    for name, fn in (
        ("sample", sample),
        ("run", run),
        ("analyse", analyse),
        ("plots", plots),
        ("evidence", evidence),
    ):
        q = sub.add_parser(name)
        q.set_defaults(fn=fn)
        if name == "run":
            q.add_argument("--workers", type=int, default=7)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
