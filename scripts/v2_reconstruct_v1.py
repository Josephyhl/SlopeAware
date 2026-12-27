"""Local features for eligible large_v1 train and validation rows, rebuilt from the plan.

The V1 features are rebuilt at the same time and compared with the stored ones; experiment D
uses the local features only if every compared value matches. Labels are not read here, and
test rows are skipped.
"""

import json
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd

from slopeaware.dataset.features import SCHEMA
from slopeaware.dataset.generation import prepare_features
from slopeaware.dataset.pipeline import pool
from slopeaware.dataset.reconstruction import compare
from slopeaware.dataset.sampling import make_plan
from slopeaware.surface.local import local_features

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/datasets/large_v1"
OUT = ROOT / "data/experiments/v2_pilot"


def rebuild(task):
    cfg, rows, road = task
    out = []
    for row in rows:
        features, _, surface, states, _, _ = prepare_features(cfg, row, road)
        local = local_features(surface, road[1], road[0], states)
        out.append(dict(scenario_id=row["scenario_id"]) | features | local)
    return out


def main(workers=6, out=OUT):
    start = time.perf_counter()
    cfg = json.loads((SOURCE / "config.json").read_text())
    plan, roads = make_plan(cfg)
    meta = pd.read_csv(SOURCE / "metadata.csv", usecols=["scenario_id", "split", "quality"])
    keep = set(
        meta.scenario_id[meta.split.isin(["train", "validation"]) & meta.quality.eq("eligible")]
    )
    groups = defaultdict(list)
    for r in plan:
        if r["scenario_id"] in keep:
            groups[r["road_id"]].append(r)
    tasks = [(cfg, rows, roads[k]) for k, rows in groups.items()]
    with pool(workers) as executor:
        frame = pd.DataFrame(
            [r for chunk in executor.map(rebuild, tasks, chunksize=8) for r in chunk]
        )
    frame = frame.set_index("scenario_id")
    stored = pd.read_csv(SOURCE / "features.csv", index_col="scenario_id").loc[frame.index]
    check = compare(stored, frame[list(SCHEMA)])
    out.mkdir(parents=True, exist_ok=True)
    frame.drop(columns=list(SCHEMA)).reset_index().to_csv(out / "large_v1_local.csv", index=False)
    report = dict(
        rows=len(frame),
        mismatched_values=int(check.mismatches.sum()),
        max_abs_difference=float(check.max_abs_difference.max()),
        matched=bool(check.mismatches.sum() == 0),
        seconds=time.perf_counter() - start,
        workers=workers,
    )
    (out / "large_v1_reconstruction.json").write_text(json.dumps(report, indent=1))
    print(report)


if __name__ == "__main__":
    main()
