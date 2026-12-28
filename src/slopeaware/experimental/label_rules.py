"""Versioned label rules (Phase 10C.6A.1). Experimental: not used by production or the app.

"v2" is the frozen rule of the existing datasets. "v3-exp1" changes only which friction row a
section uses: wet ice (ice with liquid water) uses the ice row with no wet-pavement contact, and
slush uses its own row where one exists. Coefficients, compaction (off) and the plan are
unchanged, so v2 and v3-exp1 runs of one scenario share every random draw.
"""

from .label_candidates import Candidate

RULES = {
    "v2": Candidate(),
    "v3-exp1": Candidate(wet_ice_factor=1.0, slush_row=True),
}


def rule(name: str) -> Candidate:
    if name not in RULES:
        raise ValueError(f"Unknown label rules {name!r}")
    c = RULES[name]
    if c.compaction is not None or c.snow_over_packed is not None:
        raise ValueError("Label rules must keep compaction off and the snow contacts unchanged")
    return c


def load_config(path, root=None):
    """Base dataset config plus a label-rules version. Nothing else may be overridden."""
    from .integrated import load_versions

    return load_versions(path, root, "label_rules")


def run_one(cfg, row, road):
    """`generation.run_one` under the config's label rules ("v2" when none is named)."""
    from .integrated import run_versions

    return run_versions(cfg, row, road, "label_rules")
