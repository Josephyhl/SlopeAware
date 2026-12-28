"""Integrated experimental vehicle physics (Phase 10C.6C). Not used by production or the app.

"phys-exp1" fixes one version of each experimental module:

    label_rules       v3-exp1    wet ice on the ice row, slush on its own row
    vehicle_dynamics  dyn-exp1   driven-axle load transfer, hill-start acceleration
    ice_friction      ice-exp1   cold-ice level and temperature curve
    snow_resistance   snow-exp1  density-aware drag, sinkage, clearance, lower-bound trials
    snow_traction     v2         original coefficients; trac-sens-* only as a sensitivity

"phys-exp2" (Phase 10C.6D) takes ice-exp1.1 (all-season and all-weather ice levels from paired
ratios to winter), snow-exp2 (fresh-snow density scenarios at constant SWE) and material map
map-exp1 (labelled mapped rows for combinations the friction registry lacks) and signals
sig-exp1 (each traffic signal a stop with probability 0.5, label path only). phys-exp1 is
unchanged; its material_map and signals are "v2". A config with feature_version "7D" exports
the 7D features (dataset.features.extract_7d).

"v2" names the frozen versions of every module. Pavement reconstruction (Phase 10C.5A) stays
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

from . import (
    ice_friction,
    label_rules,
    material_map,
    signals,
    snow_resistance,
    snow_traction,
    vehicle_dynamics,
)
from .label_candidates import applied as applied_rules
from .vehicle_dynamics import _Vehicle

NAMES = (*snow_traction.NAMES, "material_map", "signals")
V2 = dict.fromkeys(NAMES, "v2")
PHYSICS = {
    "v2": V2,
    "phys-exp1": V2
    | {
        "label_rules": "v3-exp1",
        "vehicle_dynamics": "dyn-exp1",
        "ice_friction": "ice-exp1",
        "snow_resistance": "snow-exp1",
    },
    "phys-exp2": V2
    | {
        "label_rules": "v3-exp1",
        "vehicle_dynamics": "dyn-exp1",
        "ice_friction": "ice-exp1.1",
        "snow_resistance": "snow-exp2",
        "material_map": "map-exp1",
        "signals": "sig-exp1",
    },
}
SENSITIVITY = ("v2", "trac-sens-low", "trac-sens-high", "trac-sens-socks")
CONFIG_KEYS = {"base", "physics", "snow_traction", "description", "status"}


def versions(physics, traction="v2"):
    """The module versions of `physics`, with an optional traction sensitivity."""
    if physics not in PHYSICS:
        raise ValueError(f"Unknown physics {physics!r}")
    if traction not in SENSITIVITY:
        raise ValueError(f"Snow traction must be v2 or a trac-sens variant, got {traction!r}")
    return PHYSICS[physics] | {"snow_traction": traction}


def check(names):
    """Validate a combination of module versions (material_map defaults to v2); returns it."""
    names = {"material_map": "v2", "signals": "v2"} | dict(names)
    if set(names) != set(NAMES):
        raise ValueError(f"Expected versions for {NAMES}, got {sorted(names)}")
    label_rules.rule(names["label_rules"])
    vehicle_dynamics.model(names["vehicle_dynamics"])
    ice_friction.model(names["ice_friction"])
    snow_resistance.model(names["snow_resistance"])
    snow_traction.model(names["snow_traction"])
    material_map.check(names["material_map"])
    signals.check(names["signals"])
    return dict(names)


@contextmanager
def applied(names, vehicle, density=None, record=None):
    """Enter every module patch for one simulation of `vehicle`, in the required order.

    The material map comes last so that its cover rows copy the ice and traction models' asphalt
    rows. `density` is the snow-exp2 fresh-snow density draw (kg/m3); `record` collects the
    material map's mapped share.
    """
    names = check(names)
    with ExitStack() as stack:
        stack.enter_context(applied_rules(label_rules.rule(names["label_rules"])))
        stack.enter_context(vehicle_dynamics.applied(names["vehicle_dynamics"], vehicle))
        stack.enter_context(ice_friction.applied(names["ice_friction"]))
        stack.enter_context(
            snow_resistance.applied(names["snow_resistance"], vehicle, density=density)
        )
        stack.enter_context(snow_traction.applied(names["snow_traction"]))
        stack.enter_context(material_map.applied(names["material_map"], record))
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
    return compose(json.loads(path.read_text()), root)


def compose(spec, root):
    """`load_config` for a parsed spec; `root` resolves its base config."""
    root = Path(root)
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
    draw = snow_resistance.density_draw(
        snow_resistance.model(names["snow_resistance"]), row["simulation_seed"]
    )
    stops = signals.active(names["signals"], row)
    version = cfg.get("feature_version")
    record = {}
    with (
        applied(names, _Vehicle(row), density=draw and draw[1], record=record),
        signals.applied(stops, version, signals.positions(row) if version == "7D" else None),
    ):
        out = generation.run_one(cfg, row, road)
    out["metadata"] |= (
        names
        | {"physics": cfg.get("physics", "custom")}
        | snow_resistance.density_metadata(draw)
        | ({"active_signal_stops": len(stops)} if names["signals"] != "v2" else {})
        | record
    )
    return out
