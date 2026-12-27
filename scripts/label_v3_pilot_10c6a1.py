"""Phase 10C.6A.1 pilot: v3-exp1 label rules against the frozen v2 labels.

    run      small stratified sample of v2_dynamic_50k (routes not in the 10C.6A sample),
             each route run three times with the same seed: production `run_one`,
             experimental rules "v2", and experimental config `label_v3_exp1.json`
    report   reproducibility checks, label changes, figure

Read-only on the dataset (metadata, local features, train/validation labels). Labels are
synthetic constraint-exceedance rates, not accident probabilities.
"""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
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
from slopeaware.experimental import label_rules  # noqa: E402

CONFIG = ROOT / "configs/experimental/label_v3_exp1.json"
OUT = ROOT / "data/experiments/label_v3_10c6a1"
FIG = ROOT / "docs/figures/label_v3_10c6a1"
SAMPLE = {"wet_ice": 120, "slush": 60, "snow": 60, "other": 60}
SEED = 20361
PRIMARY = "route_exceedance_rate"
_STATE = {}


def _load():
    import pickle

    _STATE["plan"] = pickle.loads(ls.PLAN.read_bytes())
    base = json.loads(ls.CONFIG.read_text())
    _STATE["cfg"] = dict(
        production=base, v2=base | {"label_rules": "v2"}, v3=label_rules.load_config(CONFIG)
    )


def canonical(out):
    """Exact, NaN-safe serialisation of one run, without the rules tag and the wall-clock
    runtime (the only field that differs between two identical runs)."""
    meta = {k: v for k, v in out["metadata"].items() if k != "label_rules"}
    diag = {k: v for k, v in out["diagnostics"].items() if k != "runtime_s"}
    return json.dumps(out | {"metadata": meta, "diagnostics": diag}, sort_keys=True, default=repr)


def _task(ids):
    (by_id, roads), cfgs = _STATE["plan"], _STATE["cfg"]
    rows = []
    for i in ids:
        row = by_id[i]
        road = roads[row["road_id"]]
        prod = run_one(cfgs["production"], row, road)
        v2 = label_rules.run_one(cfgs["v2"], row, road)
        v3 = label_rules.run_one(cfgs["v3"], row, road)
        rec = dict(
            scenario_id=i,
            v2_identical_to_production=canonical(prod) == canonical(v2),
            v3_features_identical=json.dumps(prod["features"], sort_keys=True, default=repr)
            == json.dumps(v3["features"], sort_keys=True, default=repr),
            v3_conditions_identical=prod["metadata"]["surface_condition"]
            == v3["metadata"]["surface_condition"],
            v2_tag=v2["metadata"]["label_rules"],
            v3_tag=v3["metadata"]["label_rules"],
        )
        for tag, out in (("v2", prod), ("v3", v3)):
            rec[f"{tag}_quality"] = out["metadata"]["quality"]
            rec |= {f"{tag}_{k}": out["targets"][k] for k in TARGETS}
        rows.append(rec)
    return rows


def run(args):
    OUT.mkdir(parents=True, exist_ok=True)
    if not ls.PLAN.exists():
        raise SystemExit("Run label_sensitivity_10c6a.py sample first (builds the plan cache).")
    m = ls.strata()
    used = set(pd.read_csv(ls.OUT / "sample.csv", index_col=0).index)
    rng = np.random.default_rng(SEED)
    picked = []
    for name, n in SAMPLE.items():
        # Routes outside the 10C.6A sample where enough remain (all slush routes were used).
        ids = sorted(set(m.index[m.stratum == name]))
        fresh = sorted(set(ids) - used)
        ids = np.array(fresh if len(fresh) >= n else ids)
        take = ids if n >= len(ids) else rng.choice(ids, n, replace=False)
        picked.append(m.loc[sorted(take)].assign(weight=(m.stratum == name).sum() / len(take)))
    s = pd.concat(picked)
    s["in_10c6a_sample"] = s.index.isin(list(used))
    s.to_csv(OUT / "sample.csv")
    ids = list(s.index)
    chunks = [ids[k : k + 10] for k in range(0, len(ids), 10)]
    rows = []
    with ProcessPoolExecutor(args.workers, initializer=_load) as pool:
        for part in pool.map(_task, chunks):
            rows += part
    pd.DataFrame(rows).to_csv(OUT / "runs.csv", index=False)
    print("routes", len(rows))


def report(_):
    s = pd.read_csv(OUT / "sample.csv", index_col=0)
    r = pd.read_csv(OUT / "runs.csv", index_col=0).join(s[["stratum", "tire_type", "weight"]])
    stored = pd.concat(
        pd.read_csv(ls.DATA / f"labels_{k}.csv", index_col=0) for k in ("train", "validation")
    ).loc[r.index]
    diffs = {}
    for k in TARGETS:
        a, b = r[f"v2_{k}"].to_numpy(float), stored[k].to_numpy(float)
        both_nan = np.isnan(a) & np.isnan(b)
        diffs[k] = float(np.nanmax(np.where(both_nan, 0, np.abs(a - b)), initial=0))
        diffs[k] = diffs[k] if not (np.isnan(a) ^ np.isnan(b)).any() else float("inf")
    e = r[(r.v2_quality == "eligible") & (r.v3_quality == "eligible")]
    d = e[f"v3_{PRIMARY}"] - e[f"v2_{PRIMARY}"]
    cat2, cat3 = ls.category(e[f"v2_{PRIMARY}"]), ls.category(e[f"v3_{PRIMARY}"])
    by = (
        e.assign(delta=d, changed=d.abs() > 1e-12, into_high=(cat3 == "high") & (cat2 != "high"))
        .groupby("stratum")
        .agg(
            routes=("delta", "size"),
            mean_signed=("delta", "mean"),
            median_abs=("delta", lambda x: x.abs().median()),
            max_abs=("delta", lambda x: x.abs().max()),
            share_changed=("changed", "mean"),
            share_into_high=("into_high", "mean"),
            share_down=("delta", lambda x: (x < -1e-12).mean()),
        )
    )
    constraints = {
        k: float((e[f"v3_{k}"] - e[f"v2_{k}"]).mean()) for k in RATES.values() if k != PRIMARY
    }
    summary = dict(
        routes=len(r),
        v2_identical_to_production=int(r.v2_identical_to_production.sum()),
        max_abs_diff_v2_vs_stored_labels=diffs,
        v3_features_identical=int(r.v3_features_identical.sum()),
        v3_conditions_identical=int(r.v3_conditions_identical.sum()),
        tags=sorted(set(r.v2_tag) | set(r.v3_tag)),
        routes_also_in_10c6a_sample=int(s.in_10c6a_sample.sum()),
        quality_changed=int((r.v2_quality != r.v3_quality).sum()),
        eligible_both=len(e),
        mean_signed_change_by_constraint=constraints,
    )
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2))
    by.to_csv(OUT / "by_stratum.csv")
    print(json.dumps(summary, indent=2))
    print(by.round(3).to_string())

    FIG.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    for k, (name, label) in enumerate(
        (("wet_ice", "wet ice"), ("slush", "slush"), ("snow", "snow"), ("other", "other"))
    ):
        g = e[e.stratum == name]
        ax.scatter(
            g[f"v2_{PRIMARY}"],
            g[f"v3_{PRIMARY}"],
            s=12,
            alpha=0.6,
            lw=0,
            color=ls.SLOTS[k],
            label=f"{label} ({len(g)})",
        )
    ax.plot([0, 1], [0, 1], color=ls.INK, lw=0.8)
    for b in ls.BANDS:
        ax.axvline(b, color=ls.GRID, lw=0.8)
        ax.axhline(b, color=ls.GRID, lw=0.8)
    ax.set_xlabel("v2 route rate (frozen)", fontsize=8)
    ax.set_ylabel("v3-exp1 route rate", fontsize=8)
    ax.set_title("Pilot, same scenarios and seeds", fontsize=9, color=ls.INK)
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    ls._style(ax, "both")
    fig.tight_layout()
    fig.savefig(FIG / "pilot_v2_v3.png", dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    q = sub.add_parser("run")
    q.add_argument("--workers", type=int, default=7)
    q.set_defaults(fn=run)
    sub.add_parser("report").set_defaults(fn=report)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
