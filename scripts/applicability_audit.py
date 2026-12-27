"""Which applicability-checked inputs matter physically and predictively (Phase 10C.2.3).

1. Frozen v1.0 on the large_v1 validation split: permutation importance of every checked input
   and a controlled road-width sweep. 2. Refits with the release settings, with and without
   road width (train split, validation scored; nothing is saved). 3. Simulator invariance: the
   same refined-pilot configurations relabelled with road width 3 m and 30 m. Test labels are
   never opened.

    python scripts/applicability_audit.py      # about 10 min on an M1 Pro
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.dataset.features import SPATIAL
from slopeaware.dataset.pipeline import execute, pool
from slopeaware.ml import frozen
from slopeaware.ml.dataset import validate_inputs
from slopeaware.ml.v2 import fit, model_inputs, predict, release_spec

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "data/experiments/applicability_audit"
V1 = ROOT / "data/datasets/large_v1"
WIDTHS = (3.0, 4.0, 6.0, 8.0, 12.0, 20.0, 30.0, np.nan)


def split(name):
    meta = pd.read_csv(V1 / "metadata.csv", index_col="scenario_id")
    ids = meta.index[meta.split.eq(name) & meta.quality.eq("eligible")]
    x = model_inputs(pd.read_csv(V1 / "features.csv", index_col="scenario_id").loc[ids])
    y = pd.read_csv(V1 / f"labels_{name}.csv", index_col="scenario_id").loc[ids]
    return x, y.route_exceedance_rate


def frozen_audit(x, y, repeats=5):
    predictor, used, _ = frozen.release()
    cols = list(validate_inputs(x, SPATIAL).columns)

    def score(frame):
        # The fitted pipeline directly: shuffled columns break cross-feature validation on purpose.
        return np.clip(predictor.pipeline.predict(frame[cols]), 0, 1)

    def mae(frame):
        return float(np.abs(score(frame) - y).mean())

    base = mae(x)
    rng = np.random.default_rng(0)
    rows = []
    for col in [c for c in used if c in x]:
        deltas = []
        for _ in range(repeats):
            shuffled = x.copy()
            shuffled[col] = rng.permutation(shuffled[col].to_numpy())
            deltas.append(mae(shuffled) - base)
        rows.append(dict(feature=col, mae_increase=np.mean(deltas), sd=np.std(deltas)))
    importance = pd.DataFrame(rows).sort_values("mae_increase", ascending=False)
    ref = score(x)
    sweep = []
    for w in WIDTHS:
        p = score(x.assign(avg_road_width_m=w))
        sweep.append(
            dict(
                width_m=None if np.isnan(w) else w,
                mean_abs_change=float(np.abs(p - ref).mean()),
                max_abs_change=float(np.abs(p - ref).max()),
                mae=float(np.abs(p - y).mean()),
            )
        )
    return base, importance, sweep


def refit_ablation(seeds=(0, 1, 2)):
    params, _, used = release_spec()
    xt, yt = split("train")
    xv, yv = split("validation")
    out = []
    for drop in (False, True):
        cols = [c for c in used if not (drop and c == "avg_road_width_m")]
        for s in seeds:
            model, _ = fit(cols, xt, yt, params, s)
            p = predict(model, cols, xv)
            out.append(dict(width=not drop, seed=s, mae=float(np.abs(p - yv).mean())))
    return out


def simulator_invariance(n=40):
    from unpaved_friction_experiments import plan

    cfg, rows, roads = plan()
    picked = [r for r in rows if r["source"] == "synthetic"][:n] + [
        r for r in rows if r["source"] == "real"
    ][:n]

    def widen(r, w):
        if r["source"] == "synthetic":
            return r | {"width_m": w}
        return r | {"pieces": json.dumps([p[:4] + [w] + p[5:] for p in json.loads(r["pieces"])])}

    keys = ("route_exceedance_rate", *[f"{k}_exceedance_rate" for k in ("traction", "braking")])
    out = {}
    with pool(6) as ex:
        for w in (3.0, 30.0):
            res = execute(cfg, [widen(r, w) for r in picked], roads, ex)
            out[w] = {r["scenario_id"]: [r["targets"].get(k) for k in keys] for r in res}
    same = [
        np.allclose(np.array(out[3.0][i], float), np.array(out[30.0][i], float), equal_nan=True)
        for i in out[3.0]
    ]
    return dict(configurations=len(same), identical=int(sum(same)))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    x, y = split("validation")
    base, importance, sweep = frozen_audit(x, y)
    importance.to_csv(OUT / "permutation_importance.csv", index=False)
    result = dict(
        validation_rows=len(x),
        frozen_validation_mae=base,
        width_rank=int(importance.feature.tolist().index("avg_road_width_m") + 1),
        width_importance=importance.set_index("feature").loc["avg_road_width_m"].to_dict(),
        width_sweep=sweep,
        refit=refit_ablation(),
        simulator=simulator_invariance(),
    )
    (OUT / "summary.json").write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k != "width_sweep"}, indent=1))


if __name__ == "__main__":
    main()
