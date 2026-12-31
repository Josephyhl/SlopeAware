"""Road attributes along a route from matched OSM ways and VTrans centerlines.

Intervals split wherever either source changes. Unknown stays None with source ``unknown``.
Winter maintenance keeps policy, priority, plowing and treatment events, surface condition and
seasonal closure apart; none of them is derived from road class.
"""

from typing import get_args

import numpy as np

from . import access, osm, vtrans
from .attributes import RoadAttributes, RoadInterval, RoadType, SurfaceProfile
from .maintenance import MaintenanceObservation, MaintenancePolicy
from .matching import distance_along, intervals, match_route_chunked
from .surface import SurfaceMaterial

CONFIDENCE = ("none", "low", "medium", "high")
ROAD_TYPES = set(get_args(RoadType))


def _typical(values):
    """Most common confidence in a run; ties go to the lower level."""
    if not len(values):
        return "none"
    counts = {c: int((values == c).sum()) for c in CONFIDENCE}
    return max(CONFIDENCE, key=lambda c: (counts[c], -CONFIDENCE.index(c)))


def _match_rows(distance_m, match, features):
    """Per feature run: id, tags, confidence and ambiguity over its samples."""
    rows = []
    for start, end, j in intervals(distance_m, list(match.feature)):
        inside = (distance_m >= start) & (distance_m <= end)
        rows.append(
            {
                "start_m": start,
                "end_m": end,
                "feature": features[j] if j >= 0 else None,
                "confidence": _typical(match.confidence[inside]),
                "ambiguous": bool(match.ambiguous[inside].any()),
                "max_offset_m": float(np.nanmax(match.offset_m[inside], initial=np.nan))
                if j >= 0
                else None,
                "forward": bool(match.forward[inside].mean() > 0.5) if j >= 0 else None,
            }
        )
    return rows


def _at(rows, d):
    return next(r for r in rows if r["start_m"] <= d <= r["end_m"])


def split(row, lo, hi, change):
    """The row in up to three parts, with `change` made to the one between lo and hi. The parts keep
    where the whole row starts."""
    lo, hi = max(row["start_m"], lo), min(row["end_m"], hi)
    if hi <= lo:
        return [row]
    parts = ((row["start_m"], lo, {}), (lo, hi, change), (hi, row["end_m"], {}))
    row = {"row_start_m": row["start_m"]} | row
    return [row | {"start_m": s, "end_m": e} | extra for s, e, extra in parts if e > s]


def winter_record(o, v):
    """Maintenance evidence for one interval from OSM attributes o and VTrans attributes v."""
    responsibility = v["responsibility"] if v else "unknown"
    if "winter_service" in o["winter_tags"] or "snowplowing" in o["winter_tags"]:
        tag = o["winter_tags"].get("winter_service", o["winter_tags"].get("snowplowing"))
        policy = (tag == "yes", "osm", f"winter_service/snowplowing={tag}")
    elif v and v["responsibility"] == "state":
        policy = (True, "vtrans", "State highway under the VTrans Snow and Ice Control Plan")
    else:
        policy = (None, "unknown", "")
    corridor = (
        vtrans.CORRIDOR_PRIORITY.get(v["route"]) if v and v["responsibility"] == "state" else None
    )
    if v and v["winter_closure"]:
        closure = (True, "vtrans", "ROADCLOSED=Closed-Winter")
    elif o["seasonal_restriction"]:
        closure = (True, "osm", "seasonal conditional restriction")
    elif v and v["closure"] is None and v.get("aotclass") is not None:
        closure = (None, "unknown", "no VTrans closure status recorded")
    else:
        closure = (None, "unknown", "")
    return {
        "responsibility": responsibility,
        "responsibility_source": "vtrans" if v else "unknown",
        "winter_maintenance_policy": policy[0],
        "policy_source": policy[1],
        "policy_basis": policy[2],
        "snow_priority": corridor["priority"] if corridor else None,
        "snow_priority_label": corridor["label"] if corridor else None,
        "snow_priority_source": "vtrans_plan_map" if corridor else "unknown",
        "snow_priority_confidence": corridor["confidence"] if corridor else None,
        "snow_priority_basis": corridor["basis"] if corridor else "",
        "plowing_events": None,
        "treatment_events": None,
        "events_source": "unknown",
        "seasonal_closure": closure[0],
        "seasonal_closure_source": closure[1],
        "seasonal_closure_basis": closure[2],
    }


def surface_evidence(o, v, osm_confidence, vtrans_confidence):
    """What the road is made of, from OSM attributes o and VTrans attributes v.

    `material` is the simulator's class. `surface_type` is what the source says, with its own
    names for earth, rock and roads that are only known to be paved or unpaved. A type is
    `confirmed` when a source states it, `inferred` when only the track grade or an uncertain
    road match speaks for it. OSM comes first; VTrans adds what OSM leaves open.
    """
    material, pavement = o["material"], o["pavement"]
    source = pavement_source = o["material_source"]
    sure = osm_confidence in ("high", "medium")
    finer = o["finer_material"]
    if material == "unknown" and pavement != "paved" and not finer and v and v["surface"]:
        stated = vtrans.MATERIAL.get(v["surface"])
        if stated:
            material, source = stated.value, "vtrans"
        if pavement == "unknown":
            pavement = "paved" if v["surface"] == "paved" else "unpaved"
            pavement_source = "vtrans"
        if stated or pavement_source == "vtrans":
            sure = vtrans_confidence in ("high", "medium")
    if pavement == "unknown" and o["tracktype"] in osm.UNPAVED_TRACKS:
        pavement, pavement_source, sure = "unpaved", "inferred", False
    kind = finer or (material if material != "unknown" else pavement)
    return {
        "material": material,
        "material_source": source,
        "pavement": pavement,
        "pavement_source": pavement_source,
        "surface_type": kind,
        "surface_status": "unknown" if kind == "unknown" else "confirmed" if sure else "inferred",
        "vtrans_surface": v["surface"] if v else None,
    }


def route_attributes(lat, lon, distance_m, osm_body, vtrans_features, retrieved):
    """Interval rows, traffic controls and the raw match runs for one route."""
    distance_m = np.asarray(distance_m, float)
    ways = osm.drivable_ways(osm_body)
    lines = vtrans.centerlines(vtrans_features)
    om = match_route_chunked(lat, lon, ways)
    # VTrans centerlines are digitised independently, so allow a slightly wider offset.
    vm = match_route_chunked(lat, lon, lines, max_offset_m=15.0, sigma_m=5.0)
    orows = _match_rows(distance_m, om, ways)
    vrows = _match_rows(distance_m, vm, lines)

    cuts = sorted({r["start_m"] for r in orows + vrows} | {float(distance_m[-1])})
    rows = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        mid = (a + b) / 2
        o, v = _at(orows, mid), _at(vrows, mid)
        way, line = o["feature"], v["feature"]
        oa = osm.attributes(way.tags) if way else osm.attributes({})
        va = vtrans.attributes(line.tags) if line else None
        speed, speed_source = oa["maxspeed_mph"], "osm" if oa["maxspeed_mph"] else "unknown"
        if speed is None and va and va["speed_limit_mph"]:
            speed, speed_source = va["speed_limit_mph"], "vtrans"
        rows.append(
            {
                "start_m": a,
                "end_m": b,
                "osm_way": way.id if way else None,
                "osm_tags": dict(way.tags) if way else {},
                "osm_confidence": o["confidence"],
                "osm_ambiguous": o["ambiguous"],
                "osm_offset_m": o["max_offset_m"],
                "osm_forward": o["forward"],
                "vtrans_id": line.id if line else None,
                "vtrans_attributes": va,
                "vtrans_confidence": v["confidence"],
                "vtrans_offset_m": v["max_offset_m"],
                **{k: oa[k] for k in oa if k not in ("maxspeed_mph",)},
                **surface_evidence(oa, va, o["confidence"], v["confidence"]),
                "speed_limit_mph": speed,
                "speed_limit_source": speed_source,
                "vtrans_speed_limit_mph": va["speed_limit_mph"] if va else None,
                "jurisdiction": va["jurisdiction"] if va else "unknown",
                "winter": winter_record(oa, va),
                "retrieved": retrieved,
            }
        )
    return rows, traffic_controls(lat, lon, distance_m, osm_body, ways, om), om, vm


def traffic_controls(lat, lon, distance_m, body, ways, match):
    """Control nodes that are vertices of the matched ways, located along the route.

    A stop sign on a side road's node near a junction is not on the route's ways and is left
    out. ``applies`` compares a node's direction tag with the direction of travel.
    """
    nodes = osm.control_nodes(body)
    used = {j for j in np.unique(match.feature) if j >= 0}
    out, seen = [], set()
    for j in used:
        way = ways[j]
        forward = bool(match.forward[match.feature == j].mean() > 0.5)
        for node_id in sorted(set(way.nodes) & set(nodes) - seen):
            seen.add(node_id)
            n = nodes[node_id]
            at = distance_along(lat, lon, distance_m, [n["lat"]], [n["lon"]], 8.0)[0]
            if not np.isfinite(at):
                continue
            tags = n["tags"]
            direction = tags.get("direction")
            applies = None
            if direction in ("forward", "backward"):
                applies = (direction == "forward") == forward
            elif direction == "both" or tags.get("stop") == "all":
                applies = True
            out.append(
                {
                    "osm_node": f"node/{node_id}",
                    "kind": tags.get("highway") or f"barrier:{tags['barrier']}",
                    "at_m": float(at),
                    "osm_way": way.id,
                    "direction": direction,
                    "applies_to_travel_direction": applies,
                    "tags": tags,
                }
            )
    return sorted(out, key=lambda c: c["at_m"])


def carriageway(row):
    """Width in the training definition (kerb to kerb); right-of-way values are not one."""
    return row["width_m"] if row.get("width_basis") != "right_of_way" else None


def surface_profile(rows, length_m):
    """The rows as the simulator's SurfaceProfile, with unknowns left unknown."""
    parts = []
    for r in rows:
        w = r["winter"]
        road_type = r["highway"] if r["highway"] in ROAD_TYPES else "unknown"
        private = access.ownership(r)
        oneway = {"yes": True, "-1": True, "no": False}.get(r["oneway"])
        parts.append(
            RoadInterval(
                r["start_m"],
                r["end_m"],
                SurfaceMaterial(r["material"]),
                RoadAttributes(
                    road_type, carriageway(r), r["lanes"], private, oneway, w["seasonal_closure"]
                ),
                MaintenancePolicy(w["winter_maintenance_policy"], w["responsibility"]),
                MaintenanceObservation(),
            )
        )
    return SurfaceProfile(length_m, tuple(parts))


def coverage(rows, total_m):
    """Distance-weighted share of the route where each attribute is known, by source."""

    def share(get):
        out = {}
        for r in rows:
            source = get(r)
            out[source] = out.get(source, 0.0) + (r["end_m"] - r["start_m"]) / total_m
        return {k: round(v, 4) for k, v in sorted(out.items())}

    def known(key, source=None):
        return share(
            lambda r: (
                (source(r) if source else "osm") if r[key] not in (None, "unknown") else "unknown"
            )
        )

    def tagged(key):
        return share(lambda r: "osm" if key in r["osm_tags"] else "unknown")

    return {
        "highway_class": known("highway"),
        "name": known("name"),
        "material": share(
            lambda r: r["material_source"] if r["material"] != "unknown" else "unknown"
        ),
        "pavement": share(
            lambda r: r["pavement_source"] if r["pavement"] != "unknown" else "unknown"
        ),
        "smoothness": tagged("smoothness"),
        "tracktype": tagged("tracktype"),
        "width": tagged("width"),
        "lanes": tagged("lanes"),
        "speed_limit": share(lambda r: r["speed_limit_source"]),
        "access": share(lambda r: r["access_source"]),
        "oneway": share(lambda r: r["oneway_source"]),
        "bridge_tunnel_tags": share(lambda r: "osm" if r["osm_way"] else "unknown"),
        "jurisdiction": share(lambda r: "vtrans" if r["jurisdiction"] != "unknown" else "unknown"),
        "winter_maintenance_policy": share(lambda r: r["winter"]["policy_source"]),
        "snow_priority": share(lambda r: r["winter"]["snow_priority_source"]),
        "plowing_and_treatment_events": share(lambda r: r["winter"]["events_source"]),
        "seasonal_closure": share(lambda r: r["winter"]["seasonal_closure_source"]),
    }


def match_quality(distance_m, match):
    """Distance-weighted share of each per-sample confidence level, and ambiguous distance."""
    d = np.asarray(distance_m, float)
    weight = np.diff(np.r_[d[0], (d[1:] + d[:-1]) / 2, d[-1]])
    total = weight.sum()
    shares = {c: round(float(weight[match.confidence == c].sum() / total), 4) for c in CONFIDENCE}
    off = np.asarray(match.offset_m, float)
    return {
        **shares,
        "ambiguous_m": float(weight[match.ambiguous].sum()),
        "unmatched_sections": [(a, b) for a, b, v in intervals(d, list(match.feature < 0)) if v],
        "median_offset_m": float(np.nanmedian(off)) if np.isfinite(off).any() else None,
        "p95_offset_m": float(np.nanpercentile(off, 95)) if np.isfinite(off).any() else None,
    }


def frontend_fixture(rows, controls, provenance, cover, quality):
    keep = (
        "start_m", "end_m", "osm_way", "osm_confidence", "vtrans_confidence", "highway", "name",
        "ref", "surface_tag", "material", "material_source", "pavement", "pavement_source",
        "surface_type", "surface_status", "vtrans_surface", "tracktype",
        "smoothness", "width_m", "width_basis", "lanes", "speed_limit_mph", "speed_limit_source",
        "vtrans_speed_limit_mph", "access", "access_source", "hgv", "maxlength_m", "oneway",
        "oneway_source", "bridge", "tunnel", "conditional_restrictions", "jurisdiction",
    )  # fmt: skip
    """Intervals, controls and provenance in the frontend's camelCase layout."""
    return {
        "intervals": [
            {k: r[k] for k in keep}
            | {"service": r["osm_tags"].get("service"), "winter": r["winter"]}
            for r in rows
        ],
        "controls": [
            {
                k: c[k]
                for k in ("osm_node", "kind", "at_m", "direction", "applies_to_travel_direction")
            }
            for c in controls
        ],
        "provenance": provenance,
        "coverage": cover,
        "matchQuality": {
            k: {c: q[c] for c in ("high", "medium", "low", "none")} for k, q in quality.items()
        },
    }
