"""The 50k dynamic-speed dataset's plan, strata and severity bands, read-only.

The label phases (10C.4A to 10C.6C) rerun rows of this plan under other physics versions.
"""

import json
import pickle
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from ..dataset import v2

ROOT = Path(__file__).resolve().parents[3]
# Read-only rebuild of the plan, written once by `label_sensitivity_10c6a.py sample`.
PLAN = ROOT / "data/experiments/label_sensitivity_10c6a/plan.pkl"
DATA = ROOT / "data/datasets/v2_dynamic_50k"
CONFIG = ROOT / "configs/dataset_v2_dynamic_50k.json"
BANDS = (0.25, 0.45)  # app severity: low < 25 %, moderate 25-45 %, high > 45 %
CATEGORY = ("low", "moderate", "high")
PRIMARY = "route_exceedance_rate"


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


def category(x):
    return pd.cut(x, [-np.inf, *BANDS, np.inf], right=False, labels=CATEGORY)


def plan_rows(cache=None):
    """The 50k plan and roads, rebuilt read-only (about 30 s). Screening decisions are read
    from copies of the cached files, so nothing in the dataset folders can be written."""
    if cache and Path(cache).exists():
        return pickle.loads(Path(cache).read_bytes())
    cfg = json.loads(CONFIG.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sources = [("base", DATA)] + [
            (f"r{i}", ROOT / f) for i, f in enumerate(cfg.get("reuse", ()))
        ]
        for name, src in sources:
            (tmp / name).mkdir()
            for f in ("screening_rows.json", "screening.csv"):
                if (src / f).exists():
                    shutil.copy(src / f, tmp / name / f)
        cfg["reuse"] = [str(tmp / name) for name, _ in sources[1:]]
        windows = v2.load_windows(
            [ROOT / f for f in cfg["real_folders"]], cfg.get("subregions", False)
        )
        tiers = [
            [
                w | dict(id=f"{t['name']}-{w['id']}")
                for w in v2.load_windows([ROOT / f for f in t["real_folders"]], True)
            ]
            for t in cfg.get("tiers", ())
        ]
        plan, roads = v2.make_plan_expandable(cfg, windows, tiers)
        plan = v2._screen_rows(cfg, plan, roads, tmp / "base", 1)
    out = ({r["scenario_id"]: r for r in plan}, roads)
    if cache:
        Path(cache).write_bytes(pickle.dumps(out))
    return out


def canonical(out, tags):
    """Exact, NaN-safe serialisation of one run, without the version `tags` and the wall-clock
    runtime (the only fields that differ between two identical runs)."""
    meta = {k: v for k, v in out["metadata"].items() if k not in tags}
    diag = {k: v for k, v in out["diagnostics"].items() if k != "runtime_s"}
    return json.dumps(out | {"metadata": meta, "diagnostics": diag}, sort_keys=True, default=repr)
