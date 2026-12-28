"""Versioned material mappings for friction lookups (Phase 10C.6D). Not used by production.

"v2" changes nothing. "map-exp1" fills only combinations the registry lacks. Direct rows (measured
or v1 synthetic) are never replaced. Every added row says what it was mapped from and on which
assumption: parameter_source "mapped_<kind>[+<kind>]" and a note.

Kinds:
- cover: snow, slush and ice over an unpaved or concrete road take the asphalt row of the same
  tyre, device, condition and direction (IVSS RFE2 2010 winter test-track reference values are
  given by surface condition, not by substrate). Assumes a continuous cover.
- tyre_transfer: dry unpaved braking from full-stop tests whose tyre category is not identified
  (Proctor & Parker 2019, Ibrahim 2013, Noon 1994 via Cenek) applies to every tyre category.
  Traction equals braking; lateral is braking x [0.8, 1.0].
- equivalent: OSM surface=ground ("the ground itself") is treated as dirt (natural soil).
- paved: concrete takes the asphalt row (textbook peak ranges overlap: dry 0.8-0.9 both; wet
  concrete 0.8 against asphalt 0.5-0.7, Wong 2008 [secondary], so the mapping is conservative).

Not mapped (stay unsupported, with a reason): wet unpaved (no measurements), dry unpaved with
chains or socks, loose sand, paving stones.
"""

from contextlib import contextmanager
from dataclasses import replace
from unittest import mock

from slopeaware.dataset import generation
from slopeaware.friction.evidence import DRY, LATERAL_RATIO
from slopeaware.friction.parameters import Band, Parameter
from slopeaware.roads.surface import SurfaceMaterial

COVER = ("fresh_snow", "packed_snow", "ice", "slush")
UNPAVED = ("gravel", "compacted", "fine_gravel", "dirt", "ground")
EQUIVALENT = {"ground": "dirt"}
TIRES = ("summer", "all_season", "all_weather", "winter", "studded_winter")
UNSUPPORTED = {
    ("unpaved", "wet"): "no wet unpaved friction measurements",
    ("unpaved", "dry+device"): "no chain or sock measurements on dry unpaved roads",
    ("sand", "*"): "loose sand: no vehicle friction or resistance evidence",
    ("paving_stones", "*"): "paving stones: no evidence; wet behaviour differs from asphalt",
}
MODELS = {"v2": None, "map-exp1": "map-exp1"}


def _key(p):
    return p.tire_type, p.condition, p.material.value, p.device, p.direction


def _mapped(p, material, kinds, basis):
    return replace(
        p,
        material=SurfaceMaterial(material),
        parameter_source="mapped_" + "+".join(kinds),
        source_reference=f"{p.source_reference}; mapped from {p.material.value}: {basis}",
        notes=f"ASSUMPTION ({'+'.join(kinds)}): {basis}. {p.notes}",
        calibration_status="synthetic",
    )


def _dry_rows(material):
    src = EQUIVALENT.get(material, material)
    b, source, _, vmax = DRY[src]
    lateral = tuple(round(x * r, 3) for x, r in zip(b, LATERAL_RATIO, strict=True))
    kinds = (["equivalent"] if src != material else []) + ["tyre_transfer"]
    basis = (
        f"dry {src} full-stop braking {b[1]} ({b[0]}-{b[2]}), tyre category not identified by "
        "the source; traction = braking, lateral = braking x 0.8-1.0"
    )
    if src != material:
        basis = f"OSM {material} taken as {src}; " + basis
    for tire in TIRES:
        for direction, band in (("braking", b), ("traction", b), ("lateral", lateral)):
            yield Parameter(
                tire,
                "dry",
                SurfaceMaterial(material),
                "none",
                direction,
                Band(band[1], band[0], band[2]),
                "mapped_" + "+".join(kinds),
                f"{source}; mapped: {basis}",
                f"ASSUMPTION ({'+'.join(kinds)}): {basis}.",
                speed_range_mps=(0.0, vmax / 3.6),
            )


def table(base):
    """`base` plus mapped rows for combinations it lacks."""
    have = {_key(p) for p in base}
    added = {}

    def add(p):
        k = _key(p)
        if k not in have and k not in added:
            added[k] = p

    asphalt = [p for p in base if p.material.value == "asphalt"]
    for material in UNPAVED:
        for p in asphalt:
            if p.condition in COVER:
                basis = (
                    f"continuous {p.condition} cover over {material}; contact taken as the "
                    "asphalt row (IVSS RFE2 2010 values by surface condition, not substrate)"
                )
                add(_mapped(p, material, ["cover"], basis))
        for p in _dry_rows(material):
            add(p)
    for p in asphalt:
        basis = "concrete pavement taken as asphalt (overlapping textbook peak ranges)"
        add(_mapped(p, "concrete", ["paved"], basis))
    return tuple(base) + tuple(added.values())


_CACHE = {}


def registry_for(base, name):
    if MODELS[name] is None:
        return base
    key = id(base)
    if key not in _CACHE:
        _CACHE[key] = (base, table(base))
    return _CACHE[key][1]


def check(name):
    if name not in MODELS:
        raise ValueError(f"Unknown material map {name!r}")


@contextmanager
def applied(name, record=None):
    """Patch the dataset registry lookup with the mapped rows; "v2" changes nothing.

    With `record` (a dict), the friction profile's mapped share and kinds are stored in it.
    """
    check(name)
    if MODELS[name] is None:
        yield
        return
    current, profile = generation.registry, generation.friction_profile

    def capture(*args, **kw):
        sections = profile(*args, **kw)
        if record is not None:
            record["mapped_distance_ratio"], kinds = mapped_share(sections)
            record["mapped_kinds"] = "+".join(kinds)
        return sections

    with (
        mock.patch.object(generation, "registry", lambda v="v1": registry_for(current(v), name)),
        mock.patch.object(generation, "friction_profile", capture),
    ):
        yield


def mapped_share(sections):
    """Distance share of sections whose lookup used a mapped row, and the kinds used."""
    total, mapped, kinds = 0.0, 0.0, set()
    for s in sections:
        length = s.end_distance_m - s.start_distance_m
        total += length
        parts = [p for p in (s.estimate.parameter_source or "").split(", ") if "mapped_" in p]
        if parts:
            mapped += length
            kinds |= {k for p in parts for k in p.removeprefix("mapped_").split("+")}
    return round(mapped / total, 4) if total else 0.0, sorted(kinds)
