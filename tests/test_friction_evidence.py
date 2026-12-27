import pytest

from slopeaware.friction.evidence import (
    COVER,
    COVERED,
    DRY,
    DRY_TIRES,
    SOURCES,
    TESTED,
    evidence_tier,
    registry,
    unpaved_rows,
)
from slopeaware.friction.model import estimate_friction
from slopeaware.friction.parameters import DIRECTIONS, REGISTRY
from slopeaware.friction.tires import TireConfiguration
from slopeaware.simulation.friction import example_states

V2 = registry("unpaved-v2")
SLOW = 20 / 3.6


def est(tire, material, condition, version="unpaved-v2", device="none", speed=SLOW, **kw):
    return estimate_friction(
        TireConfiguration(tire, device),
        material,
        example_states()[condition],
        mode="synthetic",
        registry=registry(version),
        speed_mps=speed,
        **kw,
    )


def test_v1_frozen_and_paved_rows_untouched():
    assert registry("v1") is REGISTRY and len(REGISTRY) == 147
    assert {p.material.value for p in V2} - {p.material.value for p in REGISTRY} == {
        "compacted",
        "fine_gravel",
    }
    paved = [p for p in REGISTRY if p.material.value == "asphalt"]
    assert all(p in V2 for p in paved)
    with pytest.raises(ValueError):
        registry("v3")


@pytest.mark.parametrize("material", list(DRY))
@pytest.mark.parametrize("tire", DRY_TIRES)
def test_dry_unpaved_supported(material, tire):
    (lo, mid, hi), source, identified, _ = DRY[material]
    r = est(tire, material, "dry")
    assert (r.braking.lower_bound, r.mu_braking, r.braking.upper_bound) == (lo, mid, hi)
    assert r.traction == r.braking and r.mu_lateral < r.mu_braking
    assert r.source_reference == source and "synthetic" not in r.parameter_source
    tiers = {
        p.direction: evidence_tier(p)
        for p in V2
        if p.material.value == material and p.condition == "dry" and p.tire_type == tire
    }
    clean = material in TESTED and tire in identified
    assert tiers == {
        "braking": "derived" if clean else "extrapolated",
        "traction": "extrapolated",
        "lateral": "extrapolated",
    }


@pytest.mark.parametrize("condition,tire", list(COVER))
@pytest.mark.parametrize("material", COVERED)
def test_covered_unpaved_supported(condition, tire, material):
    lon, lat = COVER[condition, tire]
    r = est(tire, material, condition)
    assert r.mu_traction == r.mu_braking == lon and r.mu_lateral == lat
    assert r.source_reference == "ivss_rfe2_2010"


@pytest.mark.parametrize(
    "tire,material,condition,device",
    [
        ("winter", "gravel", "dry", "none"),
        ("studded_winter", "compacted", "dry", "none"),
        ("all_weather", "dirt", "dry", "none"),
        ("winter", "gravel", "wet", "none"),
        ("all_season", "sand", "dry", "none"),
        ("all_season", "ground", "dry", "none"),
        ("winter", "compacted", "fresh_snow", "none"),
        ("studded_winter", "gravel", "ice", "none"),
        ("all_weather", "dirt", "packed_snow", "none"),
        ("summer", "compacted", "slush", "none"),
        ("all_season", "compacted", "dry", "snow_chains"),
    ],
)
def test_missing_evidence_stays_unresolved(tire, material, condition, device):
    r = est(tire, material, condition, device=device)
    assert all(getattr(r, d).central is None for d in DIRECTIONS)
    assert "unsupported" in r.uncertainty_reason


def test_no_extrapolation_beyond_tested_speed_or_into_evidence_mode():
    fast = est("all_season", "compacted", "dry", speed=90 / 3.6)
    assert fast.mu_braking is None and "out-of-domain" in fast.uncertainty_reason
    assert est("all_season", "dirt", "dry", speed=100 / 3.6).mu_braking == 0.69
    strict = estimate_friction(
        TireConfiguration("all_season"), "compacted", example_states()["dry"], registry=V2
    )
    assert strict.mu_traction is None


def test_v1_synthetic_rows_kept_where_no_evidence():
    for condition in ("wet", "ice"):
        assert est("all_season", "gravel", condition) == est(
            "all_season", "gravel", condition, version="v1"
        )
    assert (
        est("all_season", "gravel", "dry").mu_braking
        != est("all_season", "gravel", "dry", version="v1").mu_braking
    )


def test_provenance_and_bounds():
    rows = list(unpaved_rows())
    assert len(rows) == len(DRY) * len(DRY_TIRES) * 3 + len(COVER) * len(COVERED) * 3
    for p in rows:
        assert set(p.source_reference.split("+")) <= SOURCES.keys()
        assert p.band.lower_bound <= p.band.central <= p.band.upper_bound
    for bound in ("lower", "upper"):
        pinned = registry(f"unpaved-v2-{bound}")
        r = estimate_friction(
            TireConfiguration("winter"),
            "gravel",
            example_states()["ice"],
            mode="synthetic",
            registry=pinned,
        )
        expected = est("winter", "gravel", "ice").lateral
        assert r.mu_lateral == getattr(expected, f"{bound}_bound")


def test_evidence_only_policy_adds_no_extrapolated_row():
    strict = registry("unpaved-v2-evidence")
    added = [p for p in strict if p not in REGISTRY]
    assert all(evidence_tier(p) == "derived" for p in added)
    assert [(p.material.value, p.tire_type, p.direction) for p in added] == [
        ("compacted", "summer", "braking")
    ]
    r = est("summer", "compacted", "dry", version="unpaved-v2-evidence")
    assert r.mu_braking == 0.52 and r.mu_traction is None and r.mu_lateral is None
    for p in strict:
        if p in REGISTRY:
            continue
        assert "Extrapolated" not in p.notes


def test_production_default_is_frozen_v1():
    import inspect

    from slopeaware.dataset import generation

    assert registry() is REGISTRY
    assert 'cfg.get("friction_registry", "v1")' in inspect.getsource(generation.run_one)
    assert all(evidence_tier(p) == "synthetic_fixture" for p in REGISTRY)
