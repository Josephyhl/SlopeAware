"""Experimental snow traction sensitivity (Phase 10C.6B.4). Not used by production or the app.

Phase 10C.6B.4 found no evidence for a corrected snow traction level, so these variants are
sensitivity bounds, not calibrated models. "v2" is the frozen registry. Each variant changes only
traction-direction rows; braking and lateral rows are untouched.

"trac-sens-low"   fresh-snow traction x (high-slip / peak net traction of an all-season tyre on a
                  thin loose layer over packed snow, CRREL 93-9): a driver spinning the wheels.
"trac-sens-high"  fresh-snow traction x (median CRREL gross traction of an all-season tyre in
                  undisturbed snow, CRREL 90-9 and 90-13 / the registry all-season central).
"trac-sens-socks" sock rows at the measured vehicle-level sock / all-season traction ratio
                  times their base tyre (a snippet-grade source; see the evidence document).

A scale applies to every fresh-snow traction row (materials, tyres, devices), with its band.
Evidence and its limits: docs/snow_traction_10c6b4.md.
"""

from dataclasses import dataclass, replace
from statistics import median

from slopeaware.friction.parameters import Band
from slopeaware.risk.monte_carlo import applying

from . import derived

# Gross traction / W of an all-season tyre in undisturbed dry snow on a firm base, upper-15 %
# readings at 8 km/h: CRREL 90-9 Table 1 (Goodyear Tiempo, both pressures, rho < 500 kg/m3) and
# CRREL 90-13 Table 4 (Michelin XCH4, 10-20 cm of 150 kg/m3).
CRREL_LOOSE_GROSS = (
    0.36, 0.35, 0.38, 0.37, 0.33, 0.35, 0.32, 0.33, 0.35, 0.34,
    0.37, 0.41, 0.37, 0.36, 0.45, 0.32, 0.34,
)  # fmt: skip
# CRREL 93-9 Table 3, CIV snow road (2.5 cm of 250 kg/m3 over packed snow): net maximum and the
# SAE high-slip mean (slip velocity 3.2-24 km/h).
SHOOP_PEAK, SHOOP_HIGH_SLIP = 0.31, 0.18
# Consumer Reports 2016, 5-20 mph runs on packed snow, socks on all-season tyres (snippet).
SOCK_RATIO = 1.26
REFERENCE = ("all_season", "asphalt", "none")


@dataclass(frozen=True)
class TractionSens:
    name: str
    fresh_scale: str | float = 1.0  # "crrel" derives the scale from the registry reference
    sock_ratio: float | None = None


MODELS = {
    "v2": None,
    "trac-sens-low": TractionSens("trac-sens-low", SHOOP_HIGH_SLIP / SHOOP_PEAK),
    "trac-sens-high": TractionSens("trac-sens-high", "crrel"),
    "trac-sens-socks": TractionSens("trac-sens-socks", sock_ratio=SOCK_RATIO),
}
NAMES = ("label_rules", "vehicle_dynamics", "ice_friction", "snow_resistance", "snow_traction")


def model(name):
    if name not in MODELS:
        raise ValueError(f"Unknown snow traction {name!r}")
    return MODELS[name]


def _central(base, condition, key):
    for p in base:
        if (
            p.condition == condition
            and p.direction == "traction"
            and (p.tire_type, p.material.value, p.device) == key
        ):
            return p.band.central
    raise ValueError(f"No {condition} traction row for {key}")


def scale(base, m):
    """The fresh-snow traction scale of model m against registry `base`."""
    if m.fresh_scale == "crrel":
        return median(CRREL_LOOSE_GROSS) / _central(base, "fresh_snow", REFERENCE)
    return float(m.fresh_scale)


def _scaled(band, k):
    return Band(band.central * k, band.lower_bound * k, band.upper_bound * k)


def table(base, m):
    """Registry `base` with its snow traction rows changed under model m (None: `base`)."""
    if m is None:
        return base
    k = scale(base, m)
    rows = []
    for p in base:
        if p.direction != "traction" or p.condition not in ("fresh_snow", "packed_snow"):
            rows.append(p)
            continue
        band = p.band
        if p.condition == "fresh_snow":
            band = _scaled(band, k)
        if m.sock_ratio and p.device == "snow_socks":
            ref = _central(base, p.condition, (p.tire_type, p.material.value, "none"))
            target = ref * m.sock_ratio * (k if p.condition == "fresh_snow" else 1.0)
            band = _scaled(band, target / band.central)
        if band == p.band:
            rows.append(p)
            continue
        rows.append(
            replace(
                p,
                band=band,
                source_reference=p.source_reference + f"; {m.name}",
                notes=p.notes + f" {m.name}: sensitivity bound, not a calibration.",
            )
        )
    return tuple(rows)


def registry_for(base, name):
    return derived(base, ("traction", name), lambda b: table(b, model(name)))


def extend(physics, name):
    """`physics` whose registry lookup carries the traction model; "v2" changes nothing.
    Composes with ice-exp1."""
    if model(name) is None:
        return physics
    inner = physics.registry
    return replace(physics, registry=lambda v="v1": registry_for(inner(v), name))


def applied(name):
    """`extend` for label-path calls that pass no physics, inside a with-block."""
    return applying(extend, name)


def load_config(path, root=None):
    """Base dataset config plus the five experimental versions, nothing else."""
    from .integrated import load_versions

    return load_versions(path, root, "snow_traction")


def run_one(cfg, row, road):
    """`generation.run_one` under the config's rules, dynamics, ice, snow drag and traction."""
    from .integrated import run_versions

    return run_versions(cfg, row, road, "snow_traction")
