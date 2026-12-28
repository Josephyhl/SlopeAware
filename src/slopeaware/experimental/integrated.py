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

`extend` composes the label physics in one fixed order. Order matters: dyn-exp1 replaces the
balance and calls the frozen balance directly, so snow-exp1's lower-bound wrapper must come
after it to wrap it.
"""

import json
from pathlib import Path

from slopeaware.dataset import generation
from slopeaware.risk.monte_carlo import applying, current

from . import (
    ice_friction,
    label_candidates,
    label_rules,
    material_map,
    signals,
    snow_resistance,
    snow_traction,
    vehicle_dynamics,
)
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


def extend(physics, names, vehicle, density=None, record=None):
    """`physics` under module versions `names` for one simulation of `vehicle`, in the required
    order.

    The material map comes last so that its cover rows copy the ice and traction models' asphalt
    rows. `density` is the snow-exp2 fresh-snow density draw (kg/m3); `record` collects the
    material map's mapped share.
    """
    names = check(names)
    physics = label_candidates.extend(physics, label_rules.rule(names["label_rules"]))
    physics = vehicle_dynamics.extend(physics, names["vehicle_dynamics"], vehicle)
    physics = ice_friction.extend(physics, names["ice_friction"])
    physics = snow_resistance.extend(physics, names["snow_resistance"], vehicle, density=density)
    physics = snow_traction.extend(physics, names["snow_traction"])
    return material_map.extend(physics, names["material_map"], record)


def applied(names, vehicle, density=None, record=None):
    """`extend` for label-path calls that pass no physics, inside a with-block."""
    return applying(extend, names, vehicle, density, record)


def patched():
    """The label-path callables in force for calls without physics (for composition checks)."""
    p = current()
    return dict(
        operating_balance=p.balance,
        snow_draws=p.snow_draws,
        interval_states=p.interval_states,
        targets=p.targets,
        registry=p.registry,
        candidates=p.contacts,
    )


def load_config(path, root=None):
    """Base dataset config plus one physics version and an optional traction sensitivity."""
    path = Path(path)
    root = Path(root) if root else path.resolve().parents[2]
    return compose(json.loads(path.read_text()), root)


def compose(spec, root):
    """`load_config` for a parsed spec; `root` resolves its base config."""
    if set(spec) - CONFIG_KEYS or "base" not in spec or "physics" not in spec:
        raise ValueError(f"Integrated config needs base and physics, got {sorted(spec)}")
    names = versions(spec["physics"], spec.get("snow_traction", "v2"))
    cfg = _base(root, spec["base"], names["snow_resistance"] != "v2")
    return cfg | names | {"physics": spec["physics"]}


def load_versions(path, root, own):
    """A single-module experimental config: its base dataset config plus the versions of `own` and
    the modules before it in NAMES (label_rules ... snow_traction), each "v2" when not named."""
    path = Path(path)
    spec = json.loads(path.read_text())
    keys = NAMES[: NAMES.index(own) + 1]
    if set(spec) - {"base", "description", "status", *keys} or {"base", own} - set(spec):
        raise ValueError(f"Experimental config needs base and {own} only, got {sorted(spec)}")
    names = {k: spec.get(k, "v2") for k in keys}
    check(V2 | names)
    drag = own == "snow_resistance" or names.get("snow_resistance", "v2") != "v2"
    return _base(root or path.resolve().parents[2], spec["base"], drag) | names


def _base(root, base, snow_drag):
    cfg = json.loads((Path(root) / base).read_text())
    if (set(NAMES) | {"physics"}) & set(cfg):
        raise ValueError("Base config already names experimental versions")
    if snow_drag and cfg.get("resistance") != "synthetic_depth":
        raise ValueError("snow-exp1 replaces synthetic_depth drag only")
    return cfg


def _setup(cfg, row, keys=NAMES, density=None):
    """Versions, density draw, signal stops, mapped-share record and physics of one row; modules
    outside `keys` stay v2.

    `density` (class, kg/m3) replaces the snow-exp2 prior draw (live windows).
    """
    names = check(V2 | {k: cfg.get(k, "v2") for k in keys})
    m = snow_resistance.model(names["snow_resistance"])
    if density is None:
        draw = snow_resistance.density_draw(m, row["simulation_seed"])
    else:
        draw = density if m and m.density_classes else None
    stops = signals.active(names["signals"], row)
    record = {}
    physics = extend(current(), names, _Vehicle(row), draw and draw[1], record)
    return names, draw, stops, record, signals.extend(physics, stops)


def _tags(cfg, names, draw, stops, record):
    return (
        names
        | {"physics": cfg.get("physics", "custom")}
        | snow_resistance.density_metadata(draw)
        | ({"active_signal_stops": len(stops)} if names["signals"] != "v2" else {})
        | record
    )


def run_one(cfg, row, road):
    """`generation.run_one` under the config's module versions; tags them in the metadata."""
    names, draw, stops, record, physics = _setup(cfg, row)
    version = cfg.get("feature_version")
    features = signals.extractor(version, signals.positions(row) if version == "7D" else None)
    out = generation.run_one(cfg, row, road, physics, features)
    out["metadata"] |= _tags(cfg, names, draw, stops, record)
    return out


def run_versions(cfg, row, road, own):
    """`generation.run_one` under the config's versions of `own` and the modules before it in
    NAMES; tags them and the snow density draw in the metadata."""
    keys = NAMES[: NAMES.index(own) + 1]
    names, draw, _, _, physics = _setup(cfg, row, keys)
    out = generation.run_one(cfg, row, road, physics)
    out["metadata"] |= {k: names[k] for k in keys} | snow_resistance.density_metadata(draw)
    return out


def label(cfg, row, road, prepared, density=None):
    """`generation.label` of a prepared live window under the config's module versions:
    (tagged output, simulation result)."""
    names, draw, stops, record, physics = _setup(cfg, row, density=density)
    out, result = generation.label(cfg, row, road, prepared, physics)
    out["metadata"] |= _tags(cfg, names, draw, stops, record)
    return out, result
