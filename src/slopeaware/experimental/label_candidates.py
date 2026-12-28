"""Experimental label candidates (Phase 10C.6A). Not used by production, datasets or the app.

Each field of `Candidate` replaces one surface-to-friction definition of the frozen labels.
`applied` patches the candidate into the unchanged label path for the duration of a
with-block, so identical scenarios and seeds can be rerun. `Candidate()` is the frozen logic.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from unittest import mock

from slopeaware.dataset import generation
from slopeaware.friction import mixed_surface
from slopeaware.friction.model import FrictionEstimate, _lookup
from slopeaware.friction.parameters import DIRECTIONS, Band
from slopeaware.surface.classification import classify
from slopeaware.surface.state import SurfaceParameters

FROZEN_CANDIDATES = mixed_surface.candidates


@dataclass(frozen=True)
class Candidate:
    """wet_ice_factor: ice with any liquid water uses the ice row times this factor and no
    wet-pavement contact (None keeps the equal ice / wet draw).
    slush_row: slush uses its dedicated row where one exists (else the frozen contacts).
    snow_over_packed: fresh over packed snow (no water, no ice) uses one contact,
    "packed" or "fresh" (None keeps the equal draw).
    compaction: hourly compaction fraction of the surface simulation (None keeps 0)."""

    wet_ice_factor: float | None = None
    slush_row: bool = False
    snow_over_packed: str | None = None
    compaction: float | None = None

    def __post_init__(self):
        if self.wet_ice_factor is not None and not 0 < self.wet_ice_factor <= 1:
            raise ValueError("Wet-ice factor must be in (0, 1]")
        if self.snow_over_packed not in (None, "packed", "fresh"):
            raise ValueError("Invalid snow-over-packed contact")
        if self.compaction is not None and not 0 <= self.compaction < 1:
            raise ValueError("Invalid compaction fraction")


def _scaled(estimate: FrictionEstimate, factor: float) -> FrictionEstimate:
    bands = {}
    for d in DIRECTIONS:
        b = getattr(estimate, d)
        bands[d] = (
            b
            if b.central is None
            else Band(b.central * factor, b.lower_bound * factor, b.upper_bound * factor)
        )
    return FrictionEstimate(
        **bands,
        parameter_source=estimate.parameter_source,
        calibration_status=estimate.calibration_status,
        uncertainty_reason=estimate.uncertainty_reason + f", wet-ice factor {factor}",
        source_reference=estimate.source_reference,
    )


def _supported(estimate):
    return all(getattr(estimate, d).central is not None for d in DIRECTIONS)


def candidate_contacts(c: Candidate, section, speed_mps, weighting="equal", weights=None, **kw):
    """Contact candidates under candidate `c`; the frozen function wherever c does not apply."""
    registry = kw.get("registry", mixed_surface.REGISTRY)
    frozen = FROZEN_CANDIDATES(section, speed_mps, weighting, weights, registry)
    if not frozen:
        return frozen
    f = classify(section.state)

    def lookup(name):
        return _lookup(
            section.tire,
            section.surface_material,
            section.state,
            "synthetic",
            registry,
            speed_mps,
            [name],
            [],
        )

    if c.slush_row and f["condition"] == "slush" and _supported(section.estimate):
        return ()
    if c.wet_ice_factor is not None and f["has_ice"] and f["has_liquid_water"]:
        ice = _scaled(lookup("ice"), c.wet_ice_factor)
        others = [x.condition for x in frozen if x.condition not in ("ice", "wet")]
        contacts = [("ice", ice)] + [(k, lookup(k)) for k in others]
        return tuple(mixed_surface.Contact(k, e, 1 / len(contacts)) for k, e in contacts)
    if (
        c.snow_over_packed
        and f["has_fresh_snow"]
        and f["has_packed_snow"]
        and not f["has_ice"]
        and not f["has_liquid_water"]
    ):
        name = c.snow_over_packed + "_snow"
        return (mixed_surface.Contact(name, lookup(name), 1.0),)
    return frozen


@contextmanager
def applied(c: Candidate):
    """Patch candidate `c` into the label path (mixture contacts, surface parameters)."""
    with mock.patch.object(
        mixed_surface,
        "candidates",
        lambda s, v, w="equal", ws=None, registry=mixed_surface.REGISTRY: candidate_contacts(
            c, s, v, w, ws, registry=registry
        ),
    ):
        if c.compaction is None:
            yield
            return
        params = partial(_compacting, c.compaction)
        with mock.patch.object(generation, "SurfaceParameters", params):
            yield


def _compacting(fraction, **kw):
    return SurfaceParameters(**(kw | {"hourly_compaction_fraction": fraction}))
