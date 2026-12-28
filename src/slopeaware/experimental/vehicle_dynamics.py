"""Versioned experimental vehicle dynamics (Phase 10C.6B.1). Not used by production or the app.

"v2" is the frozen label physics: the driven tyres supply mu * eta, where eta is a fixed share per
drivetrain (FWD 0.6, RWD 0.6, AWD 0.8, 4WD 0.8), and a hill start is a steady climb at v = 0.

"dyn-exp1" replaces eta with the driven-axle normal load from a rigid-body moment balance:

    front load / N = phi - chi * (tan(theta) + a / (g cos(theta)))      N = m g cos(theta)

where phi is the static front-axle share and chi = h / L (CG height over wheelbase). The grade and
the acceleration move load from the front axle to the rear. Ground-level forces (rolling, snow,
traction) have no moment about the contact points; aerodynamic forces are neglected (low speed).
The driven tyres supply mu times the load on the axles that receive torque:

    FWD: front load                RWD: rear load
    AWD (on-demand coupling, at most a fraction r of the torque to the rear):
         min(1, front load / (1 - r))
    4WD (centre locked): all wheels, 1

A hill start requires the vehicle to reach a starting acceleration from rest, with its load
transfer, instead of a fixed penalty. Friction coefficients, snow resistance, braking and cornering
are unchanged. Only the labels change: features keep the v2 model.
"""

import json
from dataclasses import dataclass, replace
from math import nan
from pathlib import Path

import numpy as np

from slopeaware.dataset import generation
from slopeaware.risk.monte_carlo import applying
from slopeaware.vehicle.dynamics import operating_balance
from slopeaware.vehicle.forces import G
from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION

from .label_candidates import applied as applied_rules
from .label_rules import rule

# Layout of the engine and driveline. FWD and AWD presets are transverse front-engine designs whose
# AWD is a front-biased on-demand coupling; RWD and 4WD presets are longitudinal designs.
LAYOUT = {"fwd": "front", "awd": "front", "rwd": "rear", "four_wd": "rear"}


@dataclass(frozen=True)
class Geometry:
    """Static front-axle share phi, CG height over wheelbase chi, and the +/- range of phi."""

    front_share: float
    h_over_l: float
    spread: float


# (vehicle type, layout) -> geometry: medians of the NHTSA inertial database (Heydinger et al. 1999,
# SAE 1999-01-1336) by class, crossovers and transverse SUVs from manufacturer axle-weight data.
# Sources: docs/vehicle_dynamics_10c6b1.md.
GEOMETRY = {
    ("sedan", "front"): Geometry(0.62, 0.20, 0.03),
    ("sedan", "rear"): Geometry(0.545, 0.21, 0.03),
    ("hatchback", "front"): Geometry(0.62, 0.20, 0.03),
    ("hatchback", "rear"): Geometry(0.545, 0.21, 0.03),
    ("crossover", "front"): Geometry(0.59, 0.25, 0.02),
    ("crossover", "rear"): Geometry(0.52, 0.25, 0.03),
    ("suv", "front"): Geometry(0.56, 0.26, 0.02),
    ("suv", "rear"): Geometry(0.51, 0.265, 0.04),
    ("pickup", "front"): Geometry(0.58, 0.215, 0.03),
    ("pickup", "rear"): Geometry(0.58, 0.215, 0.03),
    ("van", "front"): Geometry(0.59, 0.226, 0.03),
    ("van", "rear"): Geometry(0.55, 0.25, 0.03),
}


@dataclass(frozen=True)
class Model:
    name: str
    start_accel_mps2: float
    awd_rear_max: tuple[float, float]  # range of the on-demand coupling's rear torque fraction

    def __post_init__(self):
        lo, hi = self.awd_rear_max
        if not (0 <= lo <= hi <= 1) or not 0 <= self.start_accel_mps2 < G:
            raise ValueError("Invalid experimental dynamics parameters")


# start_accel_mps2: the smallest net acceleration recorded in a successful instrumented hill start
# on snow (Michigan State Police 2015, 0.27-0.68 m/s2). awd_rear_max: the most torque the
# on-demand coupling can send rearward, 0.5 (Toyota DTC) to 1.0 (Haldex, Subaru Active Torque).
MODELS = {
    "v2": None,
    "dyn-exp1": Model("dyn-exp1", start_accel_mps2=0.3, awd_rear_max=(0.5, 1.0)),
}
CONFIG_KEYS = {"base", "label_rules", "vehicle_dynamics", "description", "status"}


def model(name):
    if name not in MODELS:
        raise ValueError(f"Unknown vehicle dynamics {name!r}")
    return MODELS[name]


def geometry(vehicle_type, drivetrain):
    return GEOMETRY[(vehicle_type, LAYOUT[drivetrain])]


def axle_loads(front_share, h_over_l, tan_grade, accel_n=0.0):
    """Front and rear normal loads per unit N at grade tan(theta) and acceleration a/(g cos)."""
    front = np.clip(front_share - h_over_l * (tan_grade + accel_n), 0.0, 1.0)
    return front, 1.0 - front


def driven_share(drivetrain, front, rear, rear_max=0.5):
    """Normal load per unit N whose friction the driveline can use."""
    if drivetrain == "fwd":
        return front
    if drivetrain == "rwd":
        return rear
    if drivetrain == "four_wd":
        return np.ones_like(front)
    if drivetrain == "awd":
        return np.minimum(1.0, front / np.maximum(1.0 - rear_max, 1e-12))
    raise ValueError(f"Unknown drivetrain {drivetrain!r}")


def margin(mu, drivetrain, geo, tan_grade, crr, accel_n=0.0, rear_max=0.5, front_share=None):
    """Traction margin per unit N: supply minus grade, rolling (+ snow) and inertial demand."""
    phi = geo.front_share if front_share is None else front_share
    front, rear = axle_loads(phi, geo.h_over_l, tan_grade, accel_n)
    return mu * driven_share(drivetrain, front, rear, rear_max) - (tan_grade + crr + accel_n)


def max_grade_pct(mu, drivetrain, geo, crr, accel_n=0.0, rear_max=0.5, front_share=None):
    """Steepest grade (%) where the margin is non-negative; closed form per branch.

    accel_n is a / (g cos theta), held fixed. NaN when even the level road fails.
    """
    phi = geo.front_share if front_share is None else front_share
    chi = geo.h_over_l
    if drivetrain == "fwd":
        t = (mu * phi - crr - accel_n * (1 + mu * chi)) / (1 + mu * chi)
    elif drivetrain == "rwd":
        t = (mu * (1 - phi) - crr - accel_n * (1 - mu * chi)) / (1 - mu * chi)
    elif drivetrain == "four_wd":
        t = mu - crr - accel_n
    else:
        t = mu - crr - accel_n
        if rear_max < 1 and phi - chi * (t + accel_n) < 1 - rear_max:  # front limits the coupling
            k = mu / (1 - rear_max)
            t = (k * phi - crr - accel_n * (1 + k * chi)) / (1 + k * chi)
    return 100 * t if t >= 0 else nan


def restart_grade_pct(mu, drivetrain, geo, crr, accel_mps2, **kw):
    """Steepest grade from which the vehicle reaches accel_mps2 from rest (bisection, exact a)."""

    def ok(t):
        return margin(mu, drivetrain, geo, t, crr, accel_mps2 / (G / np.hypot(1, t)), **kw) >= 0

    if not ok(0.0):
        return nan
    lo, hi = 0.0, 2.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return 100 * lo


def _balance(m, vehicle, base_eta):
    """The label balance (in place of operating_balance) under model m for one vehicle.

    The per-sample eta draw of v2 (base +/- half-width) is reused as a uniform u in [-1, 1] that
    moves phi (2WD) or the AWD coupling's rear fraction across its range, so v2 and dyn-exp1 runs
    of one scenario share every random draw.
    """
    geo = geometry(vehicle.vehicle_type, vehicle.drivetrain)
    half = min(0.1, base_eta, 1 - base_eta)
    lo, hi = m.awd_rear_max

    def operating(grade, roll, added, eta, drive, brake, lateral, normal, side, requested=0.0):
        start = np.ndim(side) == 0  # stop events: monte_carlo passes a scalar lateral demand
        if start:
            requested = m.start_accel_mps2
        u = np.clip((np.asarray(eta, float) - base_eta) / half, -1, 1) if half else 0.0
        accel_n = requested / normal
        front, rear = axle_loads(geo.front_share + u * geo.spread, geo.h_over_l, grade, accel_n)
        share = driven_share(vehicle.drivetrain, front, rear, lo + (u + 1) / 2 * (hi - lo))
        out = list(
            operating_balance(
                grade, roll, added, share, drive, brake, lateral, normal, side, requested
            )
        )
        if start:
            out[2] = out[1] - out[4]  # margin against the starting demand, not the static one
        return tuple(out)

    return operating


def extend(physics, name, vehicle, base_eta=None):
    """`physics` with the label balance of `vehicle` under model `name`; "v2" changes nothing."""
    m = model(name)
    if m is None:
        return physics
    base = SYNTHETIC_UTILIZATION[vehicle.drivetrain] if base_eta is None else base_eta
    return replace(physics, balance=_balance(m, vehicle, base))


def applied(name, vehicle, base_eta=None):
    """`extend` for label-path calls that pass no physics, inside a with-block."""
    return applying(extend, name, vehicle, base_eta)


def load_config(path, root=None):
    """Base dataset config plus label-rules and vehicle-dynamics versions, nothing else."""
    path = Path(path)
    root = Path(root) if root else path.resolve().parents[2]
    spec = json.loads(path.read_text())
    extra = set(spec) - CONFIG_KEYS
    if extra or "base" not in spec or "vehicle_dynamics" not in spec:
        raise ValueError(f"Experimental config needs base and vehicle_dynamics, got {sorted(spec)}")
    model(spec["vehicle_dynamics"])
    rule(spec.get("label_rules", "v2"))
    cfg = json.loads((root / spec["base"]).read_text())
    if {"label_rules", "vehicle_dynamics"} & set(cfg):
        raise ValueError("Base config already names experimental versions")
    return cfg | {
        "label_rules": spec.get("label_rules", "v2"),
        "vehicle_dynamics": spec["vehicle_dynamics"],
    }


class _Vehicle:
    def __init__(self, row):
        self.vehicle_type, self.drivetrain = row["vehicle_type"], row["drivetrain"]


def run_one(cfg, row, road):
    """`generation.run_one` under the config's label rules and vehicle dynamics."""
    rules = cfg.get("label_rules", "v2")
    dyn = cfg.get("vehicle_dynamics", "v2")
    with applied_rules(rule(rules)), applied(dyn, _Vehicle(row)):
        out = generation.run_one(cfg, row, road)
    out["metadata"] |= {"label_rules": rules, "vehicle_dynamics": dyn}
    return out
