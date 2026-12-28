"""Traffic signals as potential stops in the label path (Phase 10C.6D). Not used by production.

"v2" ignores signals, as every dataset so far did. "sig-exp1" makes each OSM traffic signal inside
the route a stop with probability 0.5 per configuration (an assumption: a red or amber phase on
arrival; no signal timing data), drawn from the simulation seed. Only the label simulation sees
the extra stops; features, local features and kinematics keep the original surface. Features keep
stop signs as stops and describe signals separately (feature
version 7D), because live inference cannot know the signal phase.
"""

import json
from contextlib import contextmanager
from dataclasses import replace
from unittest import mock

import numpy as np

from slopeaware.dataset import generation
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


@contextmanager
def applied(stops=(), feature_version=None, signals=None):
    """Add `stops` to the simulated surface only; with feature version 7D, export 7D features."""
    original_prepare, original_extract = generation.prepare_features, generation.extract
    patches = []
    if feature_version == "7D":

        def extract(row, road, surface, weather, end, states):
            return extract_7d(row, road, surface, weather, end, states, signals)

        patches.append(mock.patch.object(generation, "extract", extract))
    if stops:
        kept = {}

        def prepare(cfg, row, road):
            features, end, surface, states, trace, weather_hash = original_prepare(cfg, row, road)
            merged = tuple(sorted(set(surface.stop_locations_m or ()) | set(stops)))
            kept["stops"] = surface.stop_locations_m
            surface = replace(surface, stop_locations_m=merged)
            return features, end, surface, states, trace, weather_hash

        def unsignalled(fn):
            def call(surface, *args, **kw):
                return fn(replace(surface, stop_locations_m=kept["stops"]), *args, **kw)

            return call

        patches += [
            mock.patch.object(generation, "prepare_features", prepare),
            mock.patch.object(generation, "local_features", unsignalled(generation.local_features)),
            mock.patch.object(
                generation, "kinematic_features", unsignalled(generation.kinematic_features)
            ),
        ]
    for p in patches:
        p.start()
    try:
        yield
    finally:
        for p in reversed(patches):
            p.stop()
    assert generation.extract is original_extract
