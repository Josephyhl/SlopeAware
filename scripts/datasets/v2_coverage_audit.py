"""How far the V2 refined pilot covers the two development routes, by road stratum.

Reads features and metadata of eligible V2 refined rows (no labels). The curve-feasible speed
is sqrt(a * g * r) with a lateral acceleration a that drivers accept on tight low-speed turns.

    python scripts/datasets/v2_coverage_audit.py
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/datasets/v2_refined"
OUT = ROOT / "data/experiments/v2_coverage"
G = 9.81
LATERAL_G = (0.3, 0.5)
# Extremes of the development routes at 10 m smoothing, from
# scripts/routes/route_domain_investigation.py.
ROUTES = {
    "stowe_driveway": {"max_uphill_grade_pct": 24.81, "min_turn_radius_m": 6.733},
    "boston_urban": {"min_turn_radius_m": 10.4},
}


def feasible_kmh(radius_m, lateral_g):
    return np.sqrt(lateral_g * G * radius_m) * 3.6


def main():
    meta = pd.read_csv(
        DATA / "metadata.csv",
        usecols=["scenario_id", "split", "source", "road_stratum", "quality", "speed_kmh"],
    )
    feats = pd.read_csv(
        DATA / "features.csv",
        usecols=[
            "scenario_id",
            "max_uphill_grade_pct",
            "min_turn_radius_m",
            "avg_road_width_m",
            "private_ratio",
            "unpaved_ratio",
        ],
    )
    x = meta.merge(feats).query("split == 'train' and quality == 'eligible'")
    r = x.min_turn_radius_m
    for a in LATERAL_G:
        x[f"over_{a}g"] = x.speed_kmh > feasible_kmh(r, a)

    def summary(g):
        return pd.Series(
            {
                "rows": len(g),
                "grade_p99": g.max_uphill_grade_pct.quantile(0.99),
                "grade_max": g.max_uphill_grade_pct.max(),
                "grade_ge_20": int((g.max_uphill_grade_pct >= 20).sum()),
                "grade_ge_25": int((g.max_uphill_grade_pct >= 25).sum()),
                "radius_p01": r[g.index].quantile(0.01),
                "radius_lt_15": int((g.min_turn_radius_m < 15).sum()),
                "radius_5_10": int(g.min_turn_radius_m.between(5, 10).sum()),
                "radius_lt_5": int((g.min_turn_radius_m < 5).sum()),
                "width_missing": g.avg_road_width_m.isna().mean(),
                "width_max": g.avg_road_width_m.max(),
                "speed_over_0.3g": g["over_0.3g"].mean(),
                "speed_over_0.5g": g["over_0.5g"].mean(),
            }
        )

    by = x.groupby(["source", "road_stratum"]).apply(summary, include_groups=False)
    by.loc[("all", "all"), :] = summary(x)
    tight = x[x.min_turn_radius_m < 15]
    near = {
        name: {
            f: int((x[f] >= v).sum() if f.startswith("max_uphill") else (x[f].between(5, v)).sum())
            for f, v in ext.items()
        }
        | {
            "both_with_feasible_speed": int(
                (
                    (x.max_uphill_grade_pct >= ext.get("max_uphill_grade_pct", 0))
                    & x.min_turn_radius_m.between(5, ext["min_turn_radius_m"] * 1.5)
                    & ~x["over_0.3g"]
                ).sum()
            )
        }
        for name, ext in ROUTES.items()
    }
    out = {
        "eligible_train_rows": len(x),
        "tight_rows_speed_over_0.3g": float(tight["over_0.3g"].mean()),
        "tight_rows_speed_over_0.5g": float(tight["over_0.5g"].mean()),
        "feasible_kmh": {
            f"{rad}m": [round(feasible_kmh(rad, a), 1) for a in LATERAL_G]
            for rad in (5, 6.7, 10, 15)
        },
        "development_routes": near,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    by.round(3).to_csv(OUT / "by_stratum.csv")
    (OUT / "summary.json").write_text(json.dumps(out, indent=1))
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(by.round(3))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
