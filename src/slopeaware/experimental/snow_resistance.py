"""Versioned experimental deep-snow resistance (Phase 10C.6B.3). Not used by production or the app.

"v2" is the frozen label path. "snow-exp1" changes the snow drag of each Monte Carlo trial and the
way trials that the evidence cannot resolve are counted:

1. Loose (fresh-store) snow: whole-vehicle drag k * (h / 10 cm) * (rho / 100 kg/m3), with
   k = 0.018 +/- 35 % (CRREL 95-7 towed light-truck data; van Es compaction model). In this
   linear range the drag depends only on snow water equivalent.
2. Deep snow: tyre sinkage z = h (1 - rho / rho_f), with rho_f 450-550 kg/m3. The NRMM wheeled
   multipliers apply to that drag: x1.5 when z >= 2/3 r (rho >= 150 kg/m3); x2.5 (rho >= 150) or
   x1.5 (rho < 150) when z >= r.
3. Underbody: when z exceeds ground clearance, add 14-25 % of the snow drag (CRREL measured
   1.14; CAMMS uses 1.25). Snow deeper than the clearance is not a failure in itself.
4. Packed (traffic-compacted) store: a constant 0.001-0.010 that does not scale with depth
   (CRREL sets R = 0 at >= 550 kg/m3; heavy-truck coast-down on packed snow).
5. Evidence domain: loose depth <= 37 cm, density <= 300 kg/m3, and sinkage beyond clearance
   <= 14 cm. Outside it, the drag at the domain edge is a lower bound. A trial that already fails
   at that bound is a physical failure; otherwise it is unsupported (unknown), never silently
   within.
6. Trial rule: a trial with a confirmed exceedance counts as known even when another interval
   is unknown. v2 dropped such trials, which biased rates towards non-exceedance.

The draws reuse the v2 uniforms, so v2 and snow-exp1 runs of one scenario are paired.
Evidence and limits: docs/deep_snow_10c6b3.md.

"snow-exp2" (Phase 10C.6D) is snow-exp1 plus a fresh-snow density scenario per configuration,
drawn from its simulation seed: light 60-100, typical 100-150 or dense 150-300 kg/m3 (prior
0.35 / 0.40 / 0.25, an assumption; ranges from Judson & Doesken 2000, Helfricht 2018 and JSSI,
docs/dataset_readiness_10c6d.md). The surface model's snow water equivalent is kept and the loose
depth becomes SWE / density, so density enters the drag, sinkage, multipliers and the evidence
domain. The packed store (traffic-compacted, 430-490 kg/m3) keeps its density-independent drag.
No settling or metamorphism is modelled. Density is not an ML feature: live inference does not
observe it, so labels are marginal over this prior.
"""

import json
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

import numpy as np

from slopeaware.dataset import generation
from slopeaware.dataset.sampling import seed
from slopeaware.risk.constraints import CATEGORIES, State
from slopeaware.risk.monte_carlo import applying
from slopeaware.vehicle.sensitivity import scaled_state
from slopeaware.vehicle.snow_resistance import SnowModel

from .ice_friction import MODELS as ICE
from .ice_friction import applied as applied_ice
from .label_candidates import applied as applied_rules
from .label_rules import rule
from .vehicle_dynamics import MODELS as DYNAMICS
from .vehicle_dynamics import _Vehicle
from .vehicle_dynamics import applied as applied_dynamics

# Undeflected radius (m) of a typical tyre size per class (calc from the size designation).
RADIUS_M = {
    "sedan": 0.316,  # 205/55R16
    "hatchback": 0.311,  # 185/65R15
    "crossover": 0.362,  # 225/65R17
    "suv": 0.375,  # 245/65R17
    "pickup": 0.401,  # 265/70R17
    "van": 0.343,  # 215/65R16
}
BASE = SnowModel("synthetic_depth", k_underbody=0.1)  # the 50k label snow model


DENSITY_CLASSES = (
    ("light", 0.35, (60.0, 100.0)),
    ("typical", 0.40, (100.0, 150.0)),
    ("dense", 0.25, (150.0, 300.0)),
)
PACKED_DENSITY = (430.0, 490.0)  # documented only: the packed drag does not use it


def density_draw(m, simulation_seed):
    """(class, kg/m3) of one configuration's fresh snow; None when m has no density classes."""
    if not m or not m.density_classes:
        return None
    rng = np.random.default_rng(seed(int(simulation_seed), 0, 97))
    names, weights, ranges = zip(*m.density_classes, strict=True)
    i = rng.choice(len(names), p=np.asarray(weights) / sum(weights))
    low, high = ranges[i]
    return names[i], round(float(rng.uniform(low, high)), 1)


def density_metadata(draw):
    if draw is None:
        return {}
    return {"snow_density_class": draw[0], "snow_density_kg_m3": draw[1]}


@dataclass(frozen=True)
class SnowExp:
    name: str
    resistance: str = "exp1"  # "v2" keeps the frozen drag
    bound: bool = True
    trial_rule: str = "known_exceedance"
    k_loose: float = 0.018
    k_spread: float = 0.35
    density_ref: float = 100.0
    final_density: tuple = (450.0, 550.0)
    packed: tuple = (0.001, 0.010)
    underbody: tuple = (0.14, 0.25)
    max_depth_cm: float = 37.0
    max_density: float = 300.0
    max_excess_cm: float = 14.0
    density_classes: tuple = ()  # (name, weight, (low, high)) per fresh-snow class

    def __post_init__(self):
        if self.resistance not in ("v2", "exp1") or self.trial_rule not in (
            "v2",
            "known_exceedance",
        ):
            raise ValueError("Unknown snow-exp component")
        if self.bound and self.resistance != "exp1":
            raise ValueError("Lower bounds need the exp1 drag")


MODELS = {
    "v2": None,
    "snow-exp1": SnowExp("snow-exp1"),
    "snow-exp1-drag": SnowExp("snow-exp1-drag", bound=False, trial_rule="v2"),
    "snow-exp1-unbounded": SnowExp("snow-exp1-unbounded", bound=False),
    "snow-exp1-trials": SnowExp("snow-exp1-trials", resistance="v2", bound=False),
    "snow-exp2": SnowExp("snow-exp2", density_classes=DENSITY_CLASSES),
}
CONFIG_KEYS = {
    "base",
    "label_rules",
    "vehicle_dynamics",
    "ice_friction",
    "snow_resistance",
    "description",
    "status",
}


def model(name):
    if name not in MODELS:
        raise ValueError(f"Unknown snow resistance model {name!r}")
    return MODELS[name]


class Drag(NamedTuple):
    value: float  # NaN when unsupported
    lower: float  # equals value inside the domain
    supported: bool
    sinkage_cm: float
    remaining_mm: float
    multiplier: float
    underbody: float
    packed: float


def _lerp(pair, u):
    return pair[0] + (pair[1] - pair[0]) * (u + 1) / 2


def multiplier(sinkage_cm, radius_cm, density):
    """NRMM wheeled deep-snow multiplier (CRREL 95-1), without its +1.5 clearance step."""
    if density < 150:
        return 1.5 if sinkage_cm >= radius_cm else 1.0
    if sinkage_cm >= radius_cm:
        return 2.5
    return 1.5 if sinkage_cm >= 2 * radius_cm / 3 else 1.0


def drag(m, loose_cm, packed_cm, density, clearance_mm, radius_m, u=(0.0, 0.0, 0.0, 0.0)):
    """Snow drag per unit normal force. u = (kf, kp, p, ku) uniforms in [-1, 1]."""
    kf, kp, p, ku = u
    rho_f = _lerp(m.final_density, p)
    k = m.k_loose * (1 + m.k_spread * kf) * density / m.density_ref
    share = _lerp(m.underbody, ku)
    packed = _lerp(m.packed, kp) if packed_cm > 0 else 0.0
    gap = np.nan if clearance_mm is None else clearance_mm / 10
    r = 100 * radius_m

    def loose(h):
        z = h * max(1 - density / rho_f, 0.0)
        mult = multiplier(z, r, density)
        base = k * h / 10 * mult
        under = base * share if z > gap else 0.0
        return base + under, z, mult, under

    total, z, mult, under = loose(loose_cm)
    remaining = 10 * (gap - z)
    if density > m.max_density and loose_cm > 0:
        return Drag(np.nan, packed, False, z, remaining, mult, under, packed)
    edge = m.max_depth_cm
    if np.isfinite(gap) and density < rho_f:
        edge = min(edge, (gap + m.max_excess_cm) / (1 - density / rho_f))
    if loose_cm <= edge:
        return Drag(total + packed, total + packed, True, z, remaining, mult, under, packed)
    low = loose(edge)[0]
    return Drag(np.nan, low + packed, False, z, remaining, mult, under, packed)


def uniforms(drawn, base=BASE):
    """Recover the v2 uniforms (kf, kp, p, ku) from a perturbed SnowModel."""

    def ratio(a, b, spread):
        return 0.0 if not b else (a / b - 1) / spread

    u = (
        ratio(drawn.k_fresh, base.k_fresh, 0.25),
        ratio(drawn.k_packed, base.k_packed, 0.25),
        ratio(drawn.p_fresh, base.p_fresh, 0.2),
        ratio(drawn.k_underbody, base.k_underbody, 0.3),
    )
    if any(abs(x) > 1 + 1e-9 for x in u):
        raise ValueError("Snow draw is not a v2 perturbation of the base model")
    return tuple(float(np.clip(x, -1, 1)) for x in u)


def snow_draws(m, vehicle_type, base=BASE, density=None):
    """The label snow draws (in place of monte_carlo._snow_draws): (coeff, start, remaining) per
    trial and interval.

    With m.bound, unsupported entries are masked and hold the lower bound; otherwise they are NaN.
    `density` (kg/m3) replaces the surface model's fresh density at constant SWE.
    """
    radius = RADIUS_M[vehicle_type]

    def draws_fn(draws, intervals, gap):
        values = np.empty((len(draws), len(intervals), 3))
        mask = np.zeros(values.shape, bool)
        for j, (drawn, _, depth) in enumerate(draws):
            if drawn.mode != "synthetic_depth":
                raise ValueError("snow-exp1 replaces synthetic_depth drag only")
            u = uniforms(drawn, base)
            for i, interval in enumerate(intervals):
                state = scaled_state(interval.state, depth) if depth != 1 else interval.state
                rho = state.parameters.fresh_density_kg_m3
                loose = state.fresh_snow_depth_cm or 0.0
                if density is not None:
                    loose, rho = loose * rho / density, density
                d = drag(
                    m,
                    loose,
                    state.packed_snow_depth_cm or 0.0,
                    rho,
                    gap,
                    radius,
                    u,
                )
                coeff = d.lower if m.bound else d.value
                values[j, i] = coeff, coeff, d.remaining_mm
                mask[j, i, :2] = m.bound and not d.supported
        return np.ma.MaskedArray(values, mask) if mask.any() else values

    return draws_fn


def bounded(inner, holder):
    """Wrap operating_balance: keep only outcomes the lower-bound drag already decides."""

    def operating(grade, roll, added, eta, drive, brake, lateral, normal, side, requested=0.0):
        if not np.ma.isMaskedArray(added):
            return inner(grade, roll, added, eta, drive, brake, lateral, normal, side, requested)
        data, mask = np.ma.getdata(added), np.ma.getmaskarray(added)
        if np.ndim(roll) == 0 and roll == 0 and not data.any():
            mask = np.zeros_like(mask)  # parked: v2 zeroes the drag itself
        out = list(inner(grade, roll, data, eta, drive, brake, lateral, normal, side, requested))
        if np.ndim(side):
            holder["mask"] = mask
        if not mask.any():
            return tuple(out)
        margin, decel, fx, ux, u = out[2], out[3], out[4], out[7], out[9]
        rising = fx >= 0
        out[2] = np.where(mask & ~(margin < 0), np.nan, margin)
        out[3] = np.where(mask & ~(decel > 0), np.nan, decel)
        out[4] = np.where(mask & ~(fx > 0), np.nan, fx)
        out[7] = np.where(mask & ~(rising & (ux > 1)), np.nan, ux)
        out[9] = np.where(mask & ~(rising & (u > 1)), np.nan, u)
        return tuple(out)

    return operating


def bounded_states(inner, holder):
    """A braking need above the lower-bound deceleration is unknown, not exceeded."""

    def states(*args, **kw):
        out = inner(*args, **kw)
        mask = holder.pop("mask", None)
        required = args[10] if len(args) > 10 else kw.get("required_deceleration")
        decel = args[2]
        if mask is not None and required is not None and mask.any():
            doubt = mask & np.isfinite(decel) & (np.asarray(required) > decel)
            out["braking"] = np.where(
                doubt & (out["braking"] == State.EXCEEDED), State.UNKNOWN, out["braking"]
            ).astype(np.int8)
        return out

    return states


def known_exceedance(inner):
    """Trials with a confirmed exceedance count as known for that target."""

    def targets(trials):
        t = trials.copy()
        for key in (*CATEGORIES, "route"):
            hit = t[key + "_exceeded"] & t[key + "_applicable"]
            t[key + "_unknown"] = t[key + "_unknown"] & ~hit
        return inner(t)

    return targets


class _PerThread(threading.local):
    """The balance-to-states mask of the simulation running in this thread."""

    def __init__(self):
        self.values = {}

    def __setitem__(self, key, value):
        self.values[key] = value

    def pop(self, key, default=None):
        return self.values.pop(key, default)


def extend(physics, name, vehicle, base=BASE, density=None):
    """`physics` with snow model `name` for `vehicle`; "v2" changes nothing.

    The lower-bound balance wraps `physics.balance`, so dyn-exp1 must be applied first.
    """
    m = model(name)
    if m is None:
        return physics
    if bool(m.density_classes) != (density is not None):
        raise ValueError(f"{name} needs a density draw exactly when it has density classes")
    holder = _PerThread()
    changes = {}
    if m.resistance == "exp1":
        changes["snow_draws"] = snow_draws(m, vehicle.vehicle_type, base, density)
    if m.bound:
        changes["balance"] = bounded(physics.balance, holder)
        changes["interval_states"] = bounded_states(physics.interval_states, holder)
    if m.trial_rule == "known_exceedance":
        changes["targets"] = known_exceedance(physics.targets)
    return replace(physics, **changes)


def applied(name, vehicle, base=BASE, density=None):
    """`extend` for label-path calls that pass no physics, inside a with-block."""
    return applying(extend, name, vehicle, base, density)


def load_config(path, root=None):
    """Base dataset config plus label-rules, dynamics, ice and snow versions, nothing else."""
    path = Path(path)
    root = Path(root) if root else path.resolve().parents[2]
    spec = json.loads(path.read_text())
    if set(spec) - CONFIG_KEYS or "base" not in spec or "snow_resistance" not in spec:
        raise ValueError(f"Experimental config needs base and snow_resistance, got {sorted(spec)}")
    model(spec["snow_resistance"])
    rule(spec.get("label_rules", "v2"))
    if spec.get("vehicle_dynamics", "v2") not in DYNAMICS:
        raise ValueError("Unknown vehicle dynamics")
    if spec.get("ice_friction", "v2") not in ICE:
        raise ValueError("Unknown ice friction model")
    cfg = json.loads((root / spec["base"]).read_text())
    names = {"label_rules", "vehicle_dynamics", "ice_friction", "snow_resistance"}
    if names & set(cfg):
        raise ValueError("Base config already names experimental versions")
    if cfg.get("resistance") != "synthetic_depth":
        raise ValueError("snow-exp1 replaces synthetic_depth drag only")
    return cfg | {k: spec.get(k, "v2") for k in names}


def run_one(cfg, row, road):
    """`generation.run_one` under the config's label rules, dynamics, ice and snow models."""
    keys = ("label_rules", "vehicle_dynamics", "ice_friction", "snow_resistance")
    names = {k: cfg.get(k, "v2") for k in keys}
    vehicle = _Vehicle(row)
    draw = density_draw(model(names["snow_resistance"]), row["simulation_seed"])
    with (
        applied_rules(rule(names["label_rules"])),
        applied_dynamics(names["vehicle_dynamics"], vehicle),
        applied_ice(names["ice_friction"]),
        applied(names["snow_resistance"], vehicle, density=draw and draw[1]),
    ):
        out = generation.run_one(cfg, row, road)
    out["metadata"] |= names | density_metadata(draw)
    return out
