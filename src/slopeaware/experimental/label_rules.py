"""Versioned label rules (Phase 10C.6A.1). Experimental: not used by production or the app.

"v2" is the frozen rule of the existing datasets. "v3-exp1" changes only which friction row a
section uses: wet ice (ice with liquid water) uses the ice row with no wet-pavement contact, and
slush uses its own row where one exists. Coefficients, compaction (off) and the plan are
unchanged, so v2 and v3-exp1 runs of one scenario share every random draw.
"""

import json
from pathlib import Path

from slopeaware.dataset import generation

from .label_candidates import Candidate, applied

RULES = {
    "v2": Candidate(),
    "v3-exp1": Candidate(wet_ice_factor=1.0, slush_row=True),
}
# An experimental config may set only these keys; everything else comes from its base config.
CONFIG_KEYS = {"base", "label_rules", "description", "status"}


def rule(name: str) -> Candidate:
    if name not in RULES:
        raise ValueError(f"Unknown label rules {name!r}")
    c = RULES[name]
    if c.compaction is not None or c.snow_over_packed is not None:
        raise ValueError("Label rules must keep compaction off and the snow contacts unchanged")
    return c


def load_config(path, root=None):
    """Base dataset config plus a label-rules version. Nothing else may be overridden."""
    path = Path(path)
    root = Path(root) if root else path.resolve().parents[2]
    spec = json.loads(path.read_text())
    extra = set(spec) - CONFIG_KEYS
    if extra or "base" not in spec or "label_rules" not in spec:
        raise ValueError(f"Experimental config needs base and label_rules only, got {sorted(spec)}")
    rule(spec["label_rules"])
    cfg = json.loads((root / spec["base"]).read_text())
    if "label_rules" in cfg:
        raise ValueError("Base config already names label rules")
    return cfg | {"label_rules": spec["label_rules"]}


def run_one(cfg, row, road):
    """`generation.run_one` under the config's label rules ("v2" when none is named)."""
    name = cfg.get("label_rules", "v2")
    with applied(rule(name)):
        out = generation.run_one(cfg, row, road)
    out["metadata"]["label_rules"] = name
    return out
