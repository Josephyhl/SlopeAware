"""Literature-anchored unpaved rows. Versioned apart from the frozen V1 fixture registry."""

from dataclasses import dataclass, replace

from .parameters import DIRECTIONS, REGISTRY, Band, Parameter


@dataclass(frozen=True)
class Source:
    key: str
    citation: str
    url: str
    year: int
    pages: str
    method: str
    vehicle_tire: str
    speeds: str
    limitations: str


SOURCES = {
    s.key: s
    for s in (
        Source(
            "proctor_parker_2019",
            "Proctor-Parker C, Stopforth R. Experimental skid analysis of a vehicle on a gravel "
            "road. Southern African Transport Conference (SATC), 2019.",
            "https://www.satc.org.za/archive19/assets/3b_09.pdf",
            2019,
            "pp. 3-7, Table 1",
            "Full stops from brake application, tape-measured distance, VBox speed; drag sled "
            "0.52 on the test section. Drag factor f = v^2/(254 d) from Table 1.",
            "VW Polo Vivo 2019; Continental ContiPremiumContact 175/70R14 (7.7 mm) and Goodyear "
            "Assurance 185/70R14 (2.9 mm); ABS on and off.",
            "40, 60, 80 km/h",
            "Dry, well-compacted sandy gravel, one site, one run per cell. Mean deceleration "
            "includes brake build-up and understates peak friction. No traction or lateral data.",
        ),
        Source(
            "ibrahim_2013",
            "Ibrahim AA, Abdullah ML. The effects of vehicle speed and type of road surface on "
            "the longitudinal slip of tires and the brake stopping distance. Eng. & Tech. Journal "
            "31(A)10, 2013.",
            "https://pdfs.semanticscholar.org/c2e6/988f36ad1169e3dc5e23b3afd7392a45e440.pdf",
            2013,
            "pp. 1863-1865",
            "Emergency stops from a marked line, tape-measured; repeated, means reported.",
            "Hyundai Elantra 2011, 1350 kg as tested, stock tyres (category not stated); ABS "
            "on and off.",
            "Stops at 20-100 km/h; distances printed only for 100 km/h (54.1 m, ABS 60.2 m).",
            "Dry level earth road in good condition, one site. Mean deceleration only.",
        ),
        Source(
            "noon_1994_via_cenek",
            "Noon RK (1994), Table 1 as reproduced in Cenek PD, Jamieson NJ, McLarin MW. "
            "Frictional characteristics of roadside grass types. Safer Roads Conference.",
            "https://saferroadsconference.com/wp-content/uploads/2016/05/"
            "Peter-Cenek-Frictional-Characteristics-Roadside-Grass-Types.pdf",
            1994,
            "p. 2, Table 1",
            "Slide-to-stop (locked wheel) average coefficient; handbook value.",
            "Passenger car tyres, unspecified.",
            "Unspecified",
            "Secondary: original handbook not read. Single value for 'gravel and dirt road'. "
            "Used only as a lower bound for loose gravel.",
        ),
        Source(
            "ivss_rfe2_2010",
            "Andersson M, Bruzelius F, Casselgren J, et al. Road Friction Estimation, part II. "
            "IVSS project report 2004:17750, Volvo Technology / VTI, 10 Nov 2010.",
            "https://fudinfo.trafikverket.se/fudinfoexternwebb/Publikationer/"
            "Publikationer_001101_001200/Publikation_001109/IVSS_RFEII_Slutrapport.pdf",
            2010,
            "pp. 18-20, Table 1 and Figure 9",
            "Reference peak mu (longitudinal and lateral) for estimator test cases on homogeneous "
            "winter test-track surfaces; tyres characterised with the VTI BV12 tester.",
            "Volvo S80 and SAAB 9-3; unstudded winter, summer and studded tyres.",
            "Not stated",
            "Test-track snow and ice, not unpaved roads. Temperature and dispersion not "
            "reported. Gravel was measured with BV12 but no value is published.",
        ),
        Source(
            "vti_911a_2001",
            "Wallman C-G, Åström H. Friction measurement methods and the correlation between "
            "road friction and traffic safety. VTI meddelande 911A, 2001.",
            "https://www.diva-portal.org/smash/get/diva2:673366/FULLTEXT01.pdf",
            2001,
            "p. 37",
            "Skiddometer friction numbers at 17% fixed slip (BV11, SFT); survey summary.",
            "Standard measurement tyre, not a vehicle tyre category.",
            "Not stated",
            "Road-condition ranges, not tyre-category coefficients. Used only as a plausibility "
            "check; no registry row is built from it.",
        ),
    )
}

UNPAVED = ("gravel", "compacted", "fine_gravel", "dirt")
COVERED = ("gravel", "compacted", "fine_gravel", "dirt")
DRY_TIRES = ("summer", "all_season")
KMH = 1 / 3.6
LATERAL_RATIO = (0.8, 0.9, 1.0)

# (lower, central, upper) braking coefficients from full-stop mean deceleration on dry surfaces,
# the tyre categories the source identifies, and the highest initial speed tested.
DRY = {
    "compacted": ((0.43, 0.52, 0.64), "proctor_parker_2019", ("summer",), 80),
    "dirt": ((0.65, 0.69, 0.73), "ibrahim_2013", (), 100),
    "gravel": ((0.35, 0.52, 0.64), "proctor_parker_2019+noon_1994_via_cenek", (), 80),
    "fine_gravel": ((0.35, 0.52, 0.64), "proctor_parker_2019+noon_1994_via_cenek", (), 80),
}
TESTED = {"compacted", "dirt"}
# (longitudinal, lateral) reference peak mu from IVSS Table 1, winter test tracks.
COVER = {
    ("packed_snow", "winter"): (0.35, 0.40),
    ("packed_snow", "studded_winter"): (0.40, 0.45),
    ("packed_snow", "summer"): (0.18, 0.25),
    ("ice", "winter"): (0.12, 0.16),
}
STEPS = {
    "direction": "traction taken equal to braking; dry lateral = braking x [0.8, 1.0]",
    "tyre": "tyre category not identified by the source",
    "material": "compacted sandy gravel transferred to loose gravel, lower bound 0.35 (Noon)",
    "substrate": "test-track snow or ice assumed independent of the unpaved substrate",
    "band": "V1 +/-30% band convention; no dispersion reported",
}
TIERS = ("derived", "extrapolated")


def evidence_tier(p: Parameter):
    return (
        p.parameter_source.removeprefix("literature_")
        if p.parameter_source.startswith("literature_")
        else "synthetic_fixture"
    )


def _row(material, condition, tire, direction, band, source, steps, speed=None):
    note = (
        "Derived from measured full stops (mean deceleration, initial speeds up to the domain "
        "limit); same material, condition, direction and tyre category."
        if not steps
        else "Extrapolated: " + "; ".join(STEPS[k] for k in steps) + "."
    )
    return Parameter(
        tire,
        condition,
        material,
        "none",
        direction,
        Band(band[1], band[0], band[2]),
        f"literature_{TIERS[bool(steps)]}",
        source,
        note,
        speed_range_mps=None if speed is None else (0.0, speed * KMH),
    )


def unpaved_rows(tiers=TIERS):
    rows = []
    for material, (b, source, identified, vmax) in DRY.items():
        lateral = tuple(round(x * r, 3) for x, r in zip(b, LATERAL_RATIO))
        for tire in DRY_TIRES:
            base = [] if material in TESTED else ["material"]
            if tire not in identified:
                base.append("tyre")
            for direction, band in (("braking", b), ("traction", b), ("lateral", lateral)):
                steps = base + (["direction"] if direction != "braking" else [])
                rows.append(_row(material, "dry", tire, direction, band, source, steps, vmax))
    for (condition, tire), (lon, lat) in COVER.items():
        for material in COVERED:
            for direction in DIRECTIONS:
                mu = lat if direction == "lateral" else lon
                band = (round(mu * 0.7, 3), mu, round(mu * 1.3, 3))
                steps = ["substrate", "band"] + (["direction"] if direction == "traction" else [])
                rows.append(
                    _row(material, condition, tire, direction, band, "ivss_rfe2_2010", steps)
                )
    return [p for p in rows if evidence_tier(p) in tiers]


def _key(p):
    return p.tire_type, p.condition, p.material.value, p.device, p.direction


def build(rows=None, base=REGISTRY):
    rows = tuple(unpaved_rows() if rows is None else rows)
    replaced = {_key(p) for p in rows}
    return tuple(p for p in base if _key(p) not in replaced) + rows


def pinned(bound):
    """Sensitivity variant: every literature row collapsed to one end of its band."""
    for p in unpaved_rows():
        mu = getattr(p.band, bound)
        yield replace(p, band=Band(mu, mu, mu))


# v1 stays the production default. "unpaved-v2" is the experimental extrapolation policy;
# "unpaved-v2-evidence" adds only rows with no extrapolation step.
REGISTRIES = {
    "v1": REGISTRY,
    "unpaved-v2-evidence": build(unpaved_rows(("derived",))),
    "unpaved-v2": build(),
    "unpaved-v2-lower": build(pinned("lower_bound")),
    "unpaved-v2-upper": build(pinned("upper_bound")),
}


def registry(version="v1"):
    if version not in REGISTRIES:
        raise ValueError(f"Unknown friction registry {version!r}")
    return REGISTRIES[version]
