"""Integrated experimental vehicle physics (Phase 10C.6C). Not used by production or the app.

"phys-exp1" fixes one version of each experimental module:

    label_rules       v3-exp1    wet ice on the ice row, slush on its own row
    vehicle_dynamics  dyn-exp1   driven-axle load transfer, hill-start acceleration
    ice_friction      ice-exp1   cold-ice level and temperature curve
    snow_resistance   snow-exp1  density-aware drag, sinkage, clearance, lower-bound trials
    snow_traction     v2         original coefficients; trac-sens-* only as a sensitivity

"v2" names the frozen versions of all five. Pavement reconstruction (Phase 10C.5A) stays
separate: it is not a label-path module and no config key reaches it.

`applied` enters the patches in one fixed order. Order matters: dyn-exp1 replaces
`monte_carlo.operating_balance` and calls the frozen balance directly, so snow-exp1's
lower-bound wrapper must be entered after it to wrap it.
"""

import json
from contextlib import ExitStack, contextmanager
from pathlib import Path

from slopeaware.dataset import generation
from slopeaware.risk import monte_carlo

from . import ice_friction, label_rules, snow_resistance, snow_traction, vehicle_dynamics
from .label_candidates import applied as applied_rules
from .vehicle_dynamics import _Vehicle

NAMES = snow_traction.NAMES
V2 = dict.fromkeys(NAMES, "v2")
PHYSICS = {
    "v2": V2,
    "phys-exp1": {
        "label_rules": "v3-exp1",
        "vehicle_dynamics": "dyn-exp1",
        "ice_friction": "ice-exp1",
        "snow_resistance": "snow-exp1",
        "snow_traction": "v2",
    },
}
SENSITIVITY = ("v2", "trac-sens-low", "trac-sens-high", "trac-sens-socks")
CONFIG_KEYS = {"base", "physics", "snow_traction", "description", "status"}


def versions(physics, traction="v2"):
    """The five module versions of `physics`, with an optional traction sensitivity."""
    if physics not in PHYSICS:
        raise ValueError(f"Unknown physics {physics!r}")
    if traction not in SENSITIVITY:
        raise ValueError(f"Snow traction must be v2 or a trac-sens variant, got {traction!r}")
    return PHYSICS[physics] | {"snow_traction": traction}


def check(names):
    """Validate a five-module combination; returns it."""
    if set(names) != set(NAMES):
        raise ValueError(f"Expected versions for {NAMES}, got {sorted(names)}")
    label_rules.rule(names["label_rules"])
    vehicle_dynamics.model(names["vehicle_dynamics"])
    ice_friction.model(names["ice_friction"])
    snow_resistance.model(names["snow_resistance"])
    snow_traction.model(names["snow_traction"])
    return dict(names)


@contextmanager
def applied(names, vehicle):
    """Enter every module patch for one simulation of `vehicle`, in the required order."""
    names = check(names)
    with ExitStack() as stack:
        stack.enter_context(applied_rules(label_rules.rule(names["label_rules"])))
        stack.enter_context(vehicle_dynamics.applied(names["vehicle_dynamics"], vehicle))
        stack.enter_context(ice_friction.applied(names["ice_friction"]))
        stack.enter_context(snow_resistance.applied(names["snow_resistance"], vehicle))
        stack.enter_context(snow_traction.applied(names["snow_traction"]))
        yield


def patched():
    """The label-path callables currently in force (for composition checks)."""
    return dict(
        operating_balance=monte_carlo.operating_balance,
        snow_draws=monte_carlo._snow_draws,
        interval_states=monte_carlo.interval_states,
        targets=monte_carlo.targets,
        registry=generation.registry,
    )


def load_config(path, root=None):
    """Base dataset config plus one physics version and an optional traction sensitivity."""
    path = Path(path)
    root = Path(root) if root else path.resolve().parents[2]
    spec = json.loads(path.read_text())
    if set(spec) - CONFIG_KEYS or "base" not in spec or "physics" not in spec:
        raise ValueError(f"Integrated config needs base and physics, got {sorted(spec)}")
    names = versions(spec["physics"], spec.get("snow_traction", "v2"))
    cfg = json.loads((root / spec["base"]).read_text())
    if (set(NAMES) | {"physics"}) & set(cfg):
        raise ValueError("Base config already names experimental versions")
    if names["snow_resistance"] != "v2" and cfg.get("resistance") != "synthetic_depth":
        raise ValueError("snow-exp1 replaces synthetic_depth drag only")
    return cfg | names | {"physics": spec["physics"]}


def run_one(cfg, row, road):
    """`generation.run_one` under the config's module versions; tags them in the metadata."""
    names = check({k: cfg.get(k, "v2") for k in NAMES})
    with applied(names, _Vehicle(row)):
        out = generation.run_one(cfg, row, road)
    out["metadata"] |= names | {"physics": cfg.get("physics", "custom")}
    return out
