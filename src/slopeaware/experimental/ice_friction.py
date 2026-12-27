"""Versioned experimental ice friction (Phase 10C.6B.2). Not used by production or the app.

"v2" is the frozen registry. "ice-exp1" changes only rows whose condition is ice:

1. Cold-ice level. A tyre category with at least three whole-vehicle ABS stops on ice at a
   stated temperature of -1.5 to -6 C gets their median as its braking central and a band that
   spans them (at least +/-30 %). Traction and lateral keep their v2 ratio to braking and take the
   same relative band. Categories with fewer points keep their v2 level.
2. Temperature. Every ice row uses one curve on surface temperature: 1 up to -3 C, linear to the
   paired near-0 C ratio at 0 C (non-studded 0.60, studded 0.88), flat beyond. Each row keeps
   its v2 temperature domain, so coverage is unchanged.
3. Rows are whole-vehicle mean ABS decelerations: no separate ABS efficiency. No extra wet-ice
   factor: the near-0 C pairs are melting ice. Devices keep their v2 ratio to the base tyre.

Evidence and its limits: docs/ice_friction_10c6b2.md.
"""

import json
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median
from unittest import mock

from slopeaware.dataset import generation
from slopeaware.friction.parameters import Band

from .label_candidates import applied as applied_rules
from .label_rules import rule
from .vehicle_dynamics import MODELS as DYNAMICS
from .vehicle_dynamics import _Vehicle
from .vehicle_dynamics import applied as applied_dynamics


@dataclass(frozen=True)
class Point:
    """Whole-vehicle mean ABS deceleration (g) on ice at a stated temperature (C)."""

    tire: str
    decel_g: float
    temperature_c: float
    source: str


# Cold window -6 to -1.5 C. Labels: full text read, secondary reproduction, or search snippet.
COLD = (
    Point("summer", 0.099, -2.7, "TUV 2001 AutoSock report, VW Passat, indoor ice [full]"),
    Point("summer", 0.087, -2.7, "TUV 2001, Mercedes C200, indoor ice [full]"),
    Point("summer", 0.18, -5.2, "Eddie SAE 940724 via Bhoopalam 2015 Table 2.4 [secondary]"),
    Point("all_season", 0.15, -3.6, "Eddie SAE 940724 via Bhoopalam 2015 [secondary]"),
    Point("winter", 0.111, -2.7, "TUV 2001, Passat, CE winter Blizzak LM18 [full]"),
    Point("winter", 0.095, -2.7, "TUV 2001, Mercedes, CE winter Blizzak LM18 [full]"),
    Point("winter", 0.098, -2.0, "Vi Bilagare 2010, CE winter WinterContact TS830 [full]"),
    Point("winter", 0.123, -2.0, "Vi Bilagare 2010, Nordic VikingContact 5 [full]"),
    Point("winter", 0.179, -5.0, "Moottori Nordic friction-tyre test [snippet]"),
    Point("winter", 0.20, -5.4, "Eddie SAE 940724 snow tyre via Bhoopalam 2015 [secondary]"),
    Point("studded_winter", 0.150, -2.0, "Vi Bilagare 2010, Hakkapeliitta 7 [full]"),
    Point("studded_winter", 0.214, -5.5, "Vi Bilagare 2024 studded test, best [snippet]"),
    Point("studded_winter", 0.201, -5.5, "Vi Bilagare 2024, Hakkapeliitta 10 [snippet]"),
)
# Same tyre, near/above 0 C over -2 to -5.4 C, whole vehicle.
WARM_PAIRS = {
    "non_studded": (
        (0.60, "Vi Bilagare 2010 Nordic, +1 vs -2 C [full]"),
        (0.58, "Vi Bilagare 2010 CE winter, +1 vs -2 C [full]"),
        (0.65, "Eddie 1994 snow tyre ABS, ice -1.9 vs -5.4 C [secondary]"),
    ),
    "studded": ((0.88, "Vi Bilagare 2010 studded, +1 vs -2 C [full]"),),
}
MINIMUM_POINTS = 3
ONSET_C = -3.0
WIDE = (-90.0, 60.0)  # stands in for "no domain" so a curve can be attached


@dataclass(frozen=True)
class IceModel:
    name: str
    braking: dict  # tire -> (lower, central, upper) cold-ice braking
    warm: dict  # "non_studded" / "studded" -> factor at 0 C and above
    onset_c: float = ONSET_C


def derived_braking(points=COLD, minimum=MINIMUM_POINTS):
    out = {}
    for tire in sorted({p.tire for p in points}):
        v = [p.decel_g for p in points if p.tire == tire]
        if len(v) >= minimum:
            c = round(median(v), 3)
            out[tire] = (min(min(v), round(0.7 * c, 3)), c, max(max(v), round(1.3 * c, 3)))
    return out


def _exp1():
    warm = {k: round(median(r for r, _ in v), 2) for k, v in WARM_PAIRS.items()}
    return IceModel("ice-exp1", derived_braking(), warm)


MODELS = {"v2": None, "ice-exp1": _exp1()}
CONFIG_KEYS = {"base", "label_rules", "vehicle_dynamics", "ice_friction", "description", "status"}


def model(name):
    if name not in MODELS:
        raise ValueError(f"Unknown ice friction {name!r}")
    return MODELS[name]


def factor(t, warm, onset=ONSET_C):
    """Temperature factor relative to cold ice."""
    if t <= onset:
        return 1.0
    return warm if t >= 0 else 1.0 + (warm - 1.0) * (t - onset) / -onset


def curve(warm, domain, onset=ONSET_C):
    """Knots spanning `domain` exactly; the same values as `factor` inside it."""
    lo, hi = domain
    ts = sorted({lo, hi} | {t for t in (onset, 0.0) if lo < t < hi})
    return tuple((t, factor(t, warm, onset)) for t in ts)


def table(base, m):
    """Registry `base` with its ice rows replaced under model m (None: `base` itself)."""
    if m is None:
        return base
    ref = {
        (p.tire_type, p.material.value, p.device): p.band.central
        for p in base
        if p.condition == "ice" and p.direction == "braking"
    }
    rows = []
    for p in base:
        if p.condition != "ice":
            rows.append(p)
            continue
        key = (p.tire_type, p.material.value, p.device)
        band = p.band
        level = m.braking.get(p.tire_type)
        if level and p.device == "none" and key[1] == "asphalt":
            lo, c, hi = level
            d = c if p.direction == "braking" else p.band.central * c / ref[key]
            band = Band(d, min(d, d * lo / c), max(d, d * hi / c))
        warm = m.warm["studded" if p.tire_type == "studded_winter" else "non_studded"]
        domain = p.temperature_range_c or WIDE
        rows.append(
            replace(
                p,
                band=band,
                temperature_curve=curve(warm, domain, m.onset_c),
                temperature_range_c=domain,
                source_reference=p.source_reference + "; ice-exp1",
                notes=p.notes + " ice-exp1: vehicle-test cold level and temperature curve.",
            )
        )
    return tuple(rows)


_CACHE = {}


def registry_for(base, name):
    key = (id(base), name)
    if key not in _CACHE:
        _CACHE[key] = (base, table(base, model(name)))
    return _CACHE[key][1]


@contextmanager
def applied(name):
    """Patch the dataset path's registry lookup with the ice model; "v2" changes nothing."""
    if model(name) is None:
        yield
        return
    original = generation.registry
    with mock.patch.object(generation, "registry", lambda v="v1": registry_for(original(v), name)):
        yield


def load_config(path, root=None):
    """Base dataset config plus label-rules, vehicle-dynamics and ice versions, nothing else."""
    path = Path(path)
    root = Path(root) if root else path.resolve().parents[2]
    spec = json.loads(path.read_text())
    if set(spec) - CONFIG_KEYS or "base" not in spec or "ice_friction" not in spec:
        raise ValueError(f"Experimental config needs base and ice_friction, got {sorted(spec)}")
    model(spec["ice_friction"])
    rule(spec.get("label_rules", "v2"))
    if spec.get("vehicle_dynamics", "v2") not in DYNAMICS:
        raise ValueError("Unknown vehicle dynamics")
    cfg = json.loads((root / spec["base"]).read_text())
    if {"label_rules", "vehicle_dynamics", "ice_friction"} & set(cfg):
        raise ValueError("Base config already names experimental versions")
    return cfg | {
        "label_rules": spec.get("label_rules", "v2"),
        "vehicle_dynamics": spec.get("vehicle_dynamics", "v2"),
        "ice_friction": spec["ice_friction"],
    }


def run_one(cfg, row, road):
    """`generation.run_one` under the config's label rules, vehicle dynamics and ice model."""
    names = {k: cfg.get(k, "v2") for k in ("label_rules", "vehicle_dynamics", "ice_friction")}
    with (
        applied_rules(rule(names["label_rules"])),
        applied_dynamics(names["vehicle_dynamics"], _Vehicle(row)),
        applied(names["ice_friction"]),
    ):
        out = generation.run_one(cfg, row, road)
    out["metadata"] |= names
    return out
