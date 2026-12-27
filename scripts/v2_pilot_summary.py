"""Realized composition of the Dataset V2 pilot against large_v1 train and validation."""

import json
import pickle
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "data/datasets/large_v1"
V2 = ROOT / "data/datasets/v2_pilot"
REAL = ROOT / "data/raw/v2_real/cells"
OUT = ROOT / "data/processed/v2_pilot"


def conditions(f, local):
    icy = f.estimated_icy_ratio
    return {
        "any ice": icy > 0,
        "partial ice (0-50%)": (icy > 0) & (icy <= 0.5),
        "ice within 1 C of freezing": (icy > 0) & (f.estimated_surface_temperature_c >= -1),
        "icy climb 4-12%": local.max_uphill_grade_on_ice_pct.between(4, 12),
        "partial snow": (f.estimated_snow_covered_ratio > 0) & (f.estimated_snow_covered_ratio < 1),
        "no stops": f.stop_sign_count.eq(0),
        "radius under 15 m": f.min_turn_radius_m < 15,
    }


def shares(f, local):
    """Shares among eligible rows; f and local are indexed by scenario_id."""
    return {k: float(v.mean()) for k, v in conditions(f, local.loc[f.index]).items()}


def windows():
    ws = [w for p in sorted(REAL.glob("*.pkl")) for w in pickle.loads(p.read_bytes())["windows"]]
    length = np.array([w["distance_m"][-1] for w in ws])
    material = Counter()
    for w in ws:
        for p in w["pieces"]:
            material[p["material"]] += (p["end_m"] - p["start_m"]) / 1000
    return {
        "windows": len(ws),
        "km": round(length.sum() / 1000, 1),
        "length_p5_p50_p95_m": np.percentile(length, [5, 50, 95]).round().tolist(),
        "cells": dict(Counter(s for s, _ in {(w["split"], w["cell"]) for w in ws})),
        "split": dict(Counter(w["split"] for w in ws)),
        "stratum": dict(Counter(w["stratum"] for w in ws)),
        "junction_turn": float(np.mean([bool(w["junction_turn"]) for w in ws])),
        "stops": float(np.mean([len(w["stops"]) > 0 for w in ws])),
        "bridges": float(np.mean([len(w["bridges"]) > 0 for w in ws])),
        "material_km": {k: round(v, 1) for k, v in material.most_common()},
    }


def main():
    meta = pd.read_csv(V2 / "metadata.csv", low_memory=False)
    f = pd.read_csv(V2 / "features.csv", low_memory=False).set_index("scenario_id")
    local = pd.read_csv(V2 / "local.csv").set_index("scenario_id")
    ok = meta[meta.quality.eq("eligible")]
    local1 = pd.read_csv(ROOT / "data/experiments/v2_pilot/large_v1_local.csv")
    local1 = local1.set_index("scenario_id")
    f1 = pd.read_csv(V1 / "features.csv", low_memory=False).set_index("scenario_id")
    reasons = meta.unsupported_reason.dropna().str.split(r" \| |, ").explode()
    reasons = reasons.str.replace(r"^(traction|braking|lateral) ", "", regex=True)
    summary = {
        "windows": windows(),
        "configurations": len(meta),
        "by_source_quality": pd.crosstab(meta.source, meta.quality).to_dict(),
        "by_split_source": pd.crosstab(meta.split, meta.source).to_dict(),
        "unresolved_by_material": pd.crosstab(meta.material, meta.quality).to_dict(),
        "unresolved_reasons": reasons.value_counts().head(10).to_dict(),
        "road_stratum": meta.road_stratum.value_counts().to_dict(),
        "env_stratum": meta.env_stratum.value_counts().to_dict(),
        "eligible_shares": {
            "v2 synthetic": shares(f.loc[ok.scenario_id[ok.source.eq("synthetic")]], local),
            "v2 real": shares(f.loc[ok.scenario_id[ok.source.eq("real")]], local),
            "large_v1 train+validation": shares(f1.loc[local1.index], local1),
        },
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "dataset_summary.json").write_text(json.dumps(summary, indent=2, default=float))
    print(json.dumps(summary, indent=1, default=float))


if __name__ == "__main__":
    main()
