"""Compare real-route features with the v1.0 training split without running the model."""

import numpy as np
import pandas as pd

USER_INPUTS = (
    "vehicle_type",
    "drivetrain",
    "tire_type",
    "traction_device",
    "transmission",
    "speed_kmh",
)


def compatibility(values: dict, train: pd.DataFrame, used, scenario_dependent=()) -> pd.DataFrame:
    """One row per model input: available, missing, user input or out of distribution.

    Out of distribution means outside the training minimum and maximum; `tail` means
    inside them but beyond the 1st or 99th percentile.
    """
    rows = []
    for name in train.columns:
        v = values.get(name, np.nan)
        col = pd.to_numeric(train[name], errors="coerce")
        known = col.dropna()
        row = {
            "feature": name,
            "in_model": name in used,
            "value": v,
            "train_min": known.min() if len(known) else np.nan,
            "train_p01": known.quantile(0.01) if len(known) else np.nan,
            "train_p99": known.quantile(0.99) if len(known) else np.nan,
            "train_max": known.max() if len(known) else np.nan,
            "train_missing_share": 1 - len(known) / len(col) if len(col) else np.nan,
            "scenario_dependent": name in scenario_dependent,
        }
        if name in USER_INPUTS:
            status = "user_input"
        elif v is None or (isinstance(v, float) and np.isnan(v)):
            status = "missing"
        elif not len(known):
            status = "unsupported"
        elif v < row["train_min"] or v > row["train_max"]:
            status = "out_of_distribution"
        elif v < row["train_p01"] or v > row["train_p99"]:
            status = "tail"
        else:
            status = "available"
        rows.append(row | {"status": status})
    return pd.DataFrame(rows)
