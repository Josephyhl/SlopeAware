"""Phase 10C.6A.1: versioned experimental label rules."""

import json
import pickle
from pathlib import Path

import pandas as pd
import pytest

from slopeaware.dataset import generation
from slopeaware.experimental import label_rules
from slopeaware.experimental.label_candidates import FROZEN_CANDIDATES, Candidate
from slopeaware.friction import mixed_surface
from slopeaware.friction.evidence import registry
from slopeaware.friction.parameters import REGISTRY
from slopeaware.risk.monte_carlo import current

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/experimental/label_v3_exp1.json"
BASE = ROOT / "configs/dataset_v2_dynamic_50k.json"
PLAN = ROOT / "data/experiments/label_sensitivity_10c6a/plan.pkl"
DATA = ROOT / "data/datasets/v2_dynamic_50k"
ROW = dict(vehicle_type="sedan", drivetrain="fwd", simulation_seed=1)


def test_rule_versions():
    assert label_rules.rule("v2") == Candidate()
    v3 = label_rules.rule("v3-exp1")
    assert v3 == Candidate(wet_ice_factor=1.0, slush_row=True)
    assert v3.compaction is None and v3.snow_over_packed is None
    with pytest.raises(ValueError):
        label_rules.rule("v3")


def test_rules_must_keep_compaction_off(monkeypatch):
    monkeypatch.setitem(label_rules.RULES, "bad", Candidate(compaction=0.02))
    with pytest.raises(ValueError):
        label_rules.rule("bad")


def test_config_is_base_plus_rules_only():
    cfg = label_rules.load_config(CONFIG)
    base = json.loads(BASE.read_text())
    assert cfg == base | {"label_rules": "v3-exp1"}
    # Same plan seeds and physics: name, seed, registry, resistance, contact policy.
    for k in ("name", "seed", "friction_registry", "resistance", "contact", "samples"):
        assert cfg[k] == base[k]


@pytest.mark.parametrize(
    "spec",
    [
        {"base": "configs/dataset_v2_dynamic_50k.json"},
        {"label_rules": "v3-exp1"},
        {"base": "configs/dataset_v2_dynamic_50k.json", "label_rules": "nope"},
        {
            "base": "configs/dataset_v2_dynamic_50k.json",
            "label_rules": "v3-exp1",
            "friction_registry": "v1",
        },
        {
            "base": "configs/dataset_v2_dynamic_50k.json",
            "label_rules": "v3-exp1",
            "output_dir": "data/datasets/v2_dynamic_50k",
        },
    ],
)
def test_config_rejects_other_overrides(tmp_path, spec):
    p = tmp_path / "c.json"
    p.write_text(json.dumps(spec))
    with pytest.raises(ValueError):
        label_rules.load_config(p, root=ROOT)


def test_run_one_patches_only_inside_and_tags(monkeypatch):
    seen = {}

    def fake(cfg, row, road, physics=None, features=None):
        seen["patched"] = (physics or current()).contacts is not FROZEN_CANDIDATES
        return dict(metadata={})

    monkeypatch.setattr(generation, "run_one", fake)
    out = label_rules.run_one({"label_rules": "v3-exp1"}, ROW, None)
    assert seen["patched"] and out["metadata"]["label_rules"] == "v3-exp1"
    assert mixed_surface.candidates is FROZEN_CANDIDATES
    assert label_rules.run_one({}, ROW, None)["metadata"]["label_rules"] == "v2"


def test_coefficients_unchanged_under_v3(monkeypatch):
    before = (REGISTRY, registry("unpaved-v2-evidence"))

    def fake(cfg, row, road, physics=None, features=None):
        physics = physics or current()
        assert (REGISTRY, registry("unpaved-v2-evidence")) == before
        assert physics.registry is registry and physics.compaction == 0  # compaction stays off
        return dict(metadata={})

    monkeypatch.setattr(generation, "run_one", fake)
    label_rules.run_one({"label_rules": "v3-exp1"}, ROW, None)


@pytest.mark.skipif(not PLAN.exists(), reason="plan cache from label_sensitivity_10c6a.py")
def test_v2_rules_reproduce_stored_labels():
    by_id, roads = pickle.loads(PLAN.read_bytes())
    stored = pd.read_csv(DATA / "labels_train.csv", index_col=0, nrows=400)
    meta = pd.read_csv(DATA / "metadata.csv", usecols=["scenario_id", "surface_condition"])
    meta = meta.set_index("scenario_id").loc[stored.index]
    ids = list(meta.index[meta.surface_condition.str.contains("mixed|slush", na=False)][:3])
    cfg = json.loads(BASE.read_text())
    for i in ids:
        row = by_id[i]
        out = label_rules.run_one(cfg | {"label_rules": "v2"}, row, roads[row["road_id"]])
        for k in generation.TARGETS:
            a, b = out["targets"][k], stored.loc[i, k]
            assert (pd.isna(a) and pd.isna(b)) or a == b, (i, k)
