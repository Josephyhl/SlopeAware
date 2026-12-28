"""Numerical regression baselines of the label physics (Phase 11D).

Every physics version runs on fixed synthetic plan rows, live route windows and the 10C.6B
validation scenarios with fixed seeds. On the platform that wrote the baseline the full outputs
(trial tables included) must match bit for bit; elsewhere every trial's discrete outcome must
match exactly and the route targets to 1e-9.

Regenerate only when a change of physics is intended:
    SLOPEAWARE_WRITE_BASELINE=1 pytest tests/test_physics_regression_11d.py
"""

import hashlib
import importlib.util
import json
import math
import os
import platform
import warnings
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest

from slopeaware.dataset import generation
from slopeaware.dataset.v2 import make_plan_expandable
from slopeaware.experimental import (
    ice_friction,
    integrated,
    label_candidates,
    label_rules,
    snow_resistance,
    snow_traction,
    vehicle_dynamics,
)
from slopeaware.experimental import route_simulation as rs
from tests.test_model_integration import VEHICLE, straight  # noqa: F401
from tests.test_pipeline import dem  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tests/fixtures/physics_baseline_11d.json"
WRITE = os.environ.get("SLOPEAWARE_WRITE_BASELINE") == "1"
PLATFORM = f"{platform.system()}-{platform.machine()}"
SAMPLES = 300
TIMING = ("runtime_s", "elapsed_s", "worker_peak_mib")


def _plan():
    cfg = json.loads((ROOT / "configs/dataset_v2_dynamic_smoke.json").read_text())
    for split in ("validation", "train"):
        cfg[split]["real_configurations"] = 0
    plan, roads = make_plan_expandable(cfg, [])
    strata = ("snow", "deep_snow", "icy_climb", "partial_ice", "partial_snow")
    rows = [next(r for r in plan if r["env_stratum"] == s) for s in strata]
    rows += [
        next(r for r in plan if r["material"] == "dirt"),
        next(r for r in plan if r["traction_device"] != "none"),
    ]
    for i in (2, 4):  # two uphill/junction rows with traffic signals for sig-exp1 and 7D
        rows[i] = rows[i] | {
            "signal_positions": json.dumps([0.3 * rows[i]["length_m"], 0.7 * rows[i]["length_m"]])
        }
    base = cfg | {"samples": SAMPLES, "minimum_evaluable": int(0.9 * SAMPLES)}
    return base, rows, roads


BASE, ROWS, ROADS = _plan()


def _compacted(cfg, row, road):
    c = label_candidates.Candidate(wet_ice_factor=0.5, snow_over_packed="packed", compaction=0.02)
    with label_candidates.applied(c):
        return generation.run_one(cfg, row, road)


def _integrated(physics, **extra):
    return integrated.run_one, integrated.PHYSICS[physics] | {"physics": physics} | extra


CASES = {
    "generation": (generation.run_one, {}),
    "label_candidates/compaction": (_compacted, {}),
    "label_rules/v3-exp1": (label_rules.run_one, {"label_rules": "v3-exp1"}),
    "vehicle_dynamics/dyn-exp1": (vehicle_dynamics.run_one, {"vehicle_dynamics": "dyn-exp1"}),
    **{
        f"ice_friction/{m}": (ice_friction.run_one, {"ice_friction": m})
        for m in ("ice-exp1", "ice-exp1.1")
    },
    **{
        f"snow_resistance/{m}": (snow_resistance.run_one, {"snow_resistance": m})
        for m in snow_resistance.MODELS
        if m != "v2"
    },
    **{
        f"snow_traction/{m}": (snow_traction.run_one, {"snow_traction": m})
        for m in snow_traction.MODELS
        if m != "v2"
    },
    "integrated/v2": _integrated("v2"),
    "integrated/phys-exp1": _integrated("phys-exp1"),
    "integrated/phys-exp1+trac-sens-socks": _integrated(
        "phys-exp1", snow_traction="trac-sens-socks"
    ),
    "integrated/phys-exp2": _integrated("phys-exp2"),
    "integrated/phys-exp2/7D": _integrated("phys-exp2", feature_version="7D"),
    "integrated/map-exp1": _integrated("v2", material_map="map-exp1"),
    "integrated/sig-exp1/7D": _integrated("v2", signals="sig-exp1", feature_version="7D"),
}


def _plain(x):
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items() if k not in TIMING}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, np.ndarray):
        return _plain(x.tolist())
    if isinstance(x, (np.integer, np.bool_)):
        return x.item()
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(x) else repr(float(x))
    return x


def _frame(df):
    h = hashlib.sha256()
    for c in df.columns:
        h.update(str(c).encode())
        v = df[c].to_numpy()
        h.update(json.dumps(v.tolist()).encode() if v.dtype == object else v.tobytes())
    return h.hexdigest()


def _outcomes(df):
    """Hash of the discrete trial outcomes (flags and counts), exact on every platform."""
    return _frame(df[[c for c in df.columns if df[c].dtype.kind in "biu"]])


def _digest(obj):
    return hashlib.sha256(json.dumps(_plain(obj), sort_keys=True).encode()).hexdigest()


def _label(fn, overrides, row):
    trials, outcomes = [], []
    original = generation.simulate

    def capture(*a, **kw):
        result = original(*a, **kw)
        trials.append(_frame(result.trials))
        outcomes.append(_outcomes(result.trials))
        return result

    with mock.patch.object(generation, "simulate", capture):
        out = fn(BASE | overrides, row, ROADS[row["road_id"]])
    return dict(
        targets=_plain(out["targets"]),
        quality=out["metadata"]["quality"],
        digest=_digest(out),
        trials=trials,
        outcomes=outcomes,
    )


def _windows(inputs):
    total = float(inputs["source"]["points"].distance_m[-1])
    parts = [dict(lo=0.0, k=1.0, core=(0.0, total), eta=pd.Timestamp("2026-12-26T12:00Z"),
                  inputs=inputs)]  # fmt: skip
    suv = VEHICLE | dict(vehicle_type="suv", drivetrain="awd", tire_type="winter")
    out = {}
    for name, surface in (
        ("ice", {"mode": "manual", "condition": "ice"}),
        (
            "fresh_snow",
            {"mode": "manual", "condition": "fresh_snow", "depth_cm": 20, "density_kg_m3": 220},
        ),  # fmt: skip
        ("reconstructed", {"mode": "reconstructed", "scenario": "none", "density": "light"}),
    ):
        req = dict(vehicles=[VEHICLE, suv], surface=surface, trials=500)
        for where, payload in rs.tasks(parts, total, req):
            key = f"windows/{name}/{where['window']}/{where.get('vehicle', '-')}"
            if payload is None:
                out[key] = dict(reason=where["reason"])
                continue
            res = rs.run_window(payload)
            out[key] = dict(
                rates=_plain(res["rates"]),
                quality=res["quality"],
                outcomes=hashlib.sha256(
                    b"".join(res["bits"][k].tobytes() for k in sorted(res["bits"]))
                ).hexdigest(),
                digest=_digest(
                    res | {"bits": {k: v.tobytes().hex() for k, v in res["bits"].items()}}
                ),
            )
    return out


def _validation():
    spec = importlib.util.spec_from_file_location(
        "vv11d", ROOT / "scripts/vehicle_validation_10c6b.py"
    )
    vv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vv)
    out = {}
    for physics in ("phys-exp1", "phys-exp2"):
        names = integrated.PHYSICS[physics]
        for kind, tire, cond, depth, grade, stops in (
            ("sedan", "all_season", "packed_snow", None, 12, (150.0,)),
            ("suv", "winter", "fresh_snow", 20, 8, ()),
            ("sedan", "all_season", "wet_ice", None, 6, (100.0,)),
        ):
            v = vv.vehicle(kind, "awd" if kind == "suv" else "fwd", tire)
            density = 150.0 if physics == "phys-exp2" else None
            with integrated.applied(names, v, density=density):
                route = vv.label(v, vv.state(cond, depth), grade, stops=stops, samples=200)
            out[f"validation/{physics}/{kind}/{cond}"] = dict(
                rates={k: _plain(route.get(k)) for k in vv.RATES}, digest=_digest(route)
            )
    return out


def _cases(straight):  # noqa: F811
    out = {}
    for name, (fn, overrides) in CASES.items():
        for row in ROWS:
            out[f"{name}/{row['scenario_id']}"] = _label(fn, overrides, row)
    return out | _windows(straight) | _validation()


def _close(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    return a == b


def test_physics_matches_the_baseline(straight):  # noqa: F811
    got = _cases(straight)
    if WRITE:
        BASELINE.write_text(
            json.dumps(dict(platform=PLATFORM, cases=got), indent=1, sort_keys=True)
        )
        pytest.skip("baseline written")
    stored = json.loads(BASELINE.read_text())
    want = stored["cases"]
    assert sorted(got) == sorted(want)
    exact = stored["platform"] == PLATFORM
    worst = 0.0
    for key, w in want.items():
        g = got[key]
        if exact:
            assert g == w, key
            continue
        for field in ("targets", "rates"):
            for k, v in w.get(field, {}).items():
                assert _close(g[field][k], v), (key, k, g[field][k], v)
                if isinstance(v, float) and isinstance(g[field][k], float) and v:
                    worst = max(worst, abs(g[field][k] - v) / abs(v))
        assert g.get("quality") == w.get("quality"), key
        assert g.get("outcomes") == w.get("outcomes"), key  # no trial changes its outcome
    if not exact:  # evidence for the CI log: how close another platform comes to bit identity
        same = sum(got[k] == w for k, w in want.items())
        warnings.warn(
            f"{same} of {len(want)} cases bit-identical to the {stored['platform']} baseline on "
            f"{PLATFORM}; largest relative target difference {worst:.3g}",
            stacklevel=1,
        )
