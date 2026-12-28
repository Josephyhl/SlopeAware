"""Refined local features for eligible large_v1 and V2-pilot train and validation rows.

Both plans are rebuilt and their V1 features compared with the stored ones, as in 10C.2; the
earlier files in data/experiments/v2_pilot are left unchanged.
"""

import json
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd
import v2_reconstruct_v1 as recon

from slopeaware.dataset.configuration import digest
from slopeaware.dataset.features import SCHEMA
from slopeaware.dataset.pipeline import pool
from slopeaware.dataset.reconstruction import compare
from slopeaware.dataset.v2_plan import make_plan_v2
from slopeaware.dataset.v2_windows import load_real

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/experiments/v2_refined"
PILOT = ROOT / "data/datasets/v2_pilot"


def pilot(workers=6):
    start = time.perf_counter()
    cfg = json.loads((PILOT / "config.json").read_text())
    windows = load_real(ROOT / "data/raw/v2_real", cfg["real_configurations"], cfg["seed"])
    plan, roads = make_plan_v2(cfg, windows)
    if digest(plan) != json.loads((PILOT / "manifest.json").read_text())["plan_hash"]:
        raise ValueError("The V2 pilot plan no longer reproduces")
    meta = pd.read_csv(PILOT / "metadata.csv", usecols=["scenario_id", "split", "quality"])
    keep = set(meta.scenario_id[meta.quality.eq("eligible")])
    groups = defaultdict(list)
    for r in plan:
        if r["scenario_id"] in keep:
            groups[r["road_id"]].append(r)
    tasks = [(cfg, rows, roads[k]) for k, rows in groups.items()]
    with pool(workers) as executor:
        rows = [r for chunk in executor.map(recon.rebuild, tasks, chunksize=8) for r in chunk]
    frame = pd.DataFrame(rows).set_index("scenario_id")
    stored = pd.read_csv(PILOT / "features.csv", index_col="scenario_id").loc[frame.index]
    check = compare(stored, frame[list(SCHEMA)])
    frame.drop(columns=list(SCHEMA)).reset_index().to_csv(OUT / "v2_pilot_local.csv", index=False)
    report = dict(
        rows=len(frame),
        mismatched_values=int(check.mismatches.sum()),
        max_abs_difference=float(check.max_abs_difference.max()),
        matched=bool(check.mismatches.sum() == 0),
        seconds=time.perf_counter() - start,
    )
    (OUT / "v2_pilot_reconstruction.json").write_text(json.dumps(report, indent=1))
    print(report)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    recon.main(out=OUT)
    pilot()
