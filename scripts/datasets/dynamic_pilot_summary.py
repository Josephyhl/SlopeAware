"""Phase 10C.2.3 readiness checks on the dynamic-speed V2 pilot.

Reads the pilot tables (its own labels only), reruns a sample to check reproducibility, and
reruns the same sample at constant speed to measure label compatibility with V1/V2 labels.

    python scripts/datasets/dynamic_pilot_summary.py [--paired 300]
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.dataset.generation import worker
from slopeaware.dataset.kinematics import GEOMETRY, KINEMATIC
from slopeaware.dataset.v2_plan import make_plan_v2
from slopeaware.dataset.v2_screening import screen
from slopeaware.dataset.v2_windows import load_real
from slopeaware.vehicle.speed_profile import DRIVERS

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/dataset_v2_dynamic_pilot.json"
OUT = ROOT / "data/experiments/dynamic_pilot"
TARGET = "route_exceedance_rate"


def load(folder):
    meta = pd.read_csv(folder / "metadata.csv", index_col="scenario_id", low_memory=False)
    kin = pd.read_csv(folder / "kinematics.csv", index_col="scenario_id")
    diag = pd.read_csv(folder / "diagnostics.csv", index_col="scenario_id", low_memory=False)
    labels = pd.concat(
        pd.read_csv(p, index_col="scenario_id") for p in sorted(folder.glob("labels_*.csv"))
    )
    return meta, kin, diag, labels


def checks(meta, kin, diag, labels):
    lateral = DRIVERS["typical"].lateral_g
    ok = meta.quality.ne("failed")
    k, m = kin[ok], meta[ok]
    eligible = m.quality.eq("eligible")
    y = labels.loc[eligible[eligible].index, TARGET]
    strata = m.assign(eligible=eligible).groupby(["source", "road_stratum"]).eligible
    g20 = k.max_uphill_grade_20m_pct
    return dict(
        rows=len(meta),
        failed=int((~ok).sum()),
        quality=meta.quality.value_counts().to_dict(),
        eligible_by_stratum={"/".join(k): v for k, v in strata.mean().round(3).items()},
        rows_by_stratum={"/".join(k): int(v) for k, v in strata.size().items()},
        physical=dict(
            max_lateral_g=float(k.dyn_max_lateral_g.max()),
            lateral_within_driver=bool((k.dyn_max_lateral_g <= lateral + 1e-9).all()),
            speed_within_cruise=bool((k.dyn_mean_speed_kmh <= m.speed_kmh + 1e-6).all()),
            missing_kinematics=int(k[list(KINEMATIC)].isna().any(axis=1).sum()),
        ),
        parity=dict(
            max_abs_min_speed_kmh=float(
                (diag.loc[k.index, "min_local_speed_mps"] * 3.6 - k.dyn_min_speed_kmh).abs().max()
            ),
            max_abs_slowed_ratio=float(
                (diag.loc[k.index, "slowed_distance_ratio"] - k.dyn_slowed_ratio).abs().max()
            ),
        ),
        coverage=dict(
            grade_20m_ge_20=int((g20 >= 20).sum()),
            grade_20m_ge_25=int((g20 >= 25).sum()),
            grade_20m_max=float(g20.max()),
            grade_30m_vs_20m_mean_drop=float((g20 - k.max_uphill_grade_30m_pct).mean()),
            genuine_radius_5_10=int(k.genuine_min_turn_radius_m.between(5, 10).sum()),
            genuine_radius_10_15=int(k.genuine_min_turn_radius_m.between(10, 15).sum()),
            artifact_turn_rows=int((k.artifact_turn_count > 0).sum()),
            steep_tight=int(((g20 >= 15) & (k.genuine_min_turn_radius_m <= 10)).sum()),
            steep_tight_eligible=int(
                ((g20 >= 15) & (k.genuine_min_turn_radius_m <= 10) & eligible).sum()
            ),
        ),
        labels=dict(
            eligible=int(eligible.sum()),
            mean=float(y.mean()),
            zero_share=float((y == 0).mean()),
            saturated_share=float((y >= 0.99).mean()),
            bins=pd.cut(y, [-0.01, 0, 0.05, 0.25, 0.75, 1])
            .value_counts(sort=False)
            .rename(str)
            .astype(int)
            .to_dict(),
        ),
    )


def paired(cfg, folder, labels, n, seed=0):
    windows = load_real(
        [ROOT / f for f in cfg["real_folders"]],
        cfg["real_configurations"],
        cfg["seed"],
        cfg.get("subregions", False),
    )
    plan, roads = make_plan_v2(cfg, windows)
    plan = screen(cfg, plan, roads, folder, 6)
    rng = np.random.default_rng(seed)
    rows = [plan[i] for i in rng.choice(len(plan), n, replace=False)]
    constant = {k: v for k, v in cfg.items() if k != "speed_profile"}
    tasks = [(c, [r], roads[r["road_id"]]) for c in (cfg, constant) for r in rows]
    with ProcessPoolExecutor(6) as pool:
        out = [res for batch in pool.map(worker, tasks, chunksize=4) for res in batch]
    dyn, const = out[:n], out[n:]
    frame = pd.DataFrame(
        [
            dict(
                scenario_id=r["scenario_id"],
                stratum=r["road_stratum"],
                stored=labels[TARGET].get(r["scenario_id"], np.nan),
                dynamic=d["targets"].get(TARGET, np.nan),
                constant=c["targets"].get(TARGET, np.nan),
                dynamic_quality=d["metadata"].get("quality"),
                constant_quality=c["metadata"].get("quality"),
            )
            for r, d, c in zip(rows, dyn, const, strict=True)
        ]
    )
    both = frame.dropna(subset=["dynamic", "constant"])
    stored = frame.dropna(subset=["stored", "dynamic"])
    diff = both.dynamic - both.constant
    return frame, dict(
        sample=n,
        reproducible=bool(np.array_equal(stored.stored.to_numpy(), stored.dynamic.to_numpy())),
        reproduced_rows=len(stored),
        pairs=len(both),
        mean_change=float(diff.mean()),
        mean_abs_change=float(diff.abs().mean()),
        changed_over_0_05=float((diff.abs() > 0.05).mean()),
        lower=int((diff < -0.01).sum()),
        higher=int((diff > 0.01).sum()),
        correlation=float(both[["dynamic", "constant"]].corr().iloc[0, 1]),
        quality_changed=int((frame.dynamic_quality != frame.constant_quality).sum()),
        by_stratum=both.assign(diff=diff)
        .groupby("stratum")["diff"]
        .agg(["mean", lambda d: (d.abs() > 0.05).mean()])
        .round(3)
        .rename(columns={"<lambda_0>": "changed"})
        .to_dict("index"),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--paired", type=int, default=300)
    args = ap.parse_args()
    cfg = json.loads(CONFIG.read_text())
    folder = ROOT / cfg["output_dir"]
    meta, kin, diag, labels = load(folder)
    out = checks(meta, kin, diag, labels)
    manifest = json.loads((folder / "manifest.json").read_text())
    out["performance"] = manifest["runs"][-1] | dict(
        storage_mib=round(
            sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 2**20, 1
        )
    )
    out["columns"] = dict(geometry=list(GEOMETRY), kinematic=list(KINEMATIC))
    if args.paired:
        frame, out["compatibility"] = paired(cfg, folder, labels, args.paired)
        OUT.mkdir(parents=True, exist_ok=True)
        frame.to_csv(OUT / "paired.csv", index=False)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
