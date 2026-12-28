"""Traffic signals as potential stops in the label path (Phase 10C.6D). Not used by production.

"v2" ignores signals, as every dataset so far did. "sig-exp1" makes each OSM traffic signal inside
the route a stop with probability 0.5 per configuration (an assumption: a red or amber phase on
arrival; no signal timing data), drawn from the simulation seed. Only the label simulation sees
the extra stops; features, local features and kinematics keep the original surface. Features keep
stop signs as stops and describe signals separately (feature
version 7D), because live inference cannot know the signal phase.
"""

import json
from dataclasses import replace
from functools import partial

import numpy as np

from slopeaware.dataset.features import extract_7d, interior
from slopeaware.dataset.sampling import seed

MODELS = {"v2": None, "sig-exp1": 0.5}


def check(name):
    if name not in MODELS:
        raise ValueError(f"Unknown signal model {name!r}")


def positions(row):
    """Signal positions of a plan row; () for roads without signals, None when not inventoried."""
    raw = row.get("signal_positions")
    if raw is None:
        return None
    values = json.loads(raw) if isinstance(raw, str) else raw
    return interior(values, row["length_m"])


def active(name, row):
    """The signals that stop the vehicle in this configuration."""
    check(name)
    p, found = MODELS[name], positions(row)
    if p is None or not found:
        return ()
    rng = np.random.default_rng(seed(int(row["simulation_seed"]), 0, 98))
    return tuple(x for x, u in zip(found, rng.random(len(found)), strict=True) if u < p)


def extend(physics, stops=()):
    """`physics` with `stops` added to the simulated surface only (label path)."""
    return replace(physics, label_stops=tuple(stops)) if stops else physics


def extractor(feature_version, signals=None):
    """The feature extractor of `feature_version`: 7D with `signals`, else None (7C)."""
    if feature_version != "7D":
        return None
    return partial(extract_7d, signals=signals)
