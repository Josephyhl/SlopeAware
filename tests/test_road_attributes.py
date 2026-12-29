import json

import numpy as np
import pytest

from slopeaware.roads import osm, vtrans
from slopeaware.roads.matching import intervals, match_route
from slopeaware.roads.route_attributes import (
    coverage,
    route_attributes,
    surface_evidence,
    surface_profile,
    traffic_controls,
    winter_record,
)

LAT0, LON0 = 44.5, -72.7
M_LAT = 1 / 111_132.0
M_LON = 1 / (111_320.0 * np.cos(np.radians(LAT0)))


def ll(x, y):
    """Local metres east/north to (lat, lon)."""
    return LAT0 + np.asarray(y) * M_LAT, LON0 + np.asarray(x) * M_LON


def route(xs, ys, step=5.0):
    """Densify a polyline in metres to samples every step metres."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    seg = np.hypot(np.diff(xs), np.diff(ys))
    d = np.r_[0, np.cumsum(seg)]
    s = np.arange(0, d[-1] + 1e-9, step)
    x, y = np.interp(s, d, xs), np.interp(s, d, ys)
    lat, lon = ll(x, y)
    return lat, lon, s


def way(id_, xs, ys, nodes, **tags):
    lat, lon = ll(xs, ys)
    return {
        "type": "way",
        "id": id_,
        "nodes": list(nodes),
        "geometry": [{"lat": a, "lon": b} for a, b in zip(lat, lon)],
        "tags": tags,
    }


def node(id_, x, y, **tags):
    lat, lon = ll(x, y)
    return {"type": "node", "id": id_, "lat": float(lat), "lon": float(lon), "tags": tags}


def features(*ways):
    return osm.drivable_ways({"elements": list(ways)})


def matched_ids(match, feats):
    return [feats[j].id if j >= 0 else None for j in match.feature]


# Matching


def test_parallel_road_is_not_matched():
    main = way(1, [0, 500], [0, 0], [1, 2], highway="secondary")
    parallel = way(2, [0, 500], [9, 9], [3, 4], highway="residential")
    feats = features(main, parallel)
    lat, lon, _ = route([0, 500], [1, 1])
    m = match_route(lat, lon, feats)
    assert set(matched_ids(m, feats)) == {"way/1"}
    assert (m.confidence == "high").mean() > 0.95


def test_route_between_two_parallel_roads_is_ambiguous():
    a = way(1, [0, 300], [-5, -5], [1, 2], highway="secondary")
    b = way(2, [0, 300], [5, 5], [3, 4], highway="secondary")
    feats = features(a, b)
    lat, lon, _ = route([0, 300], [0, 0])
    m = match_route(lat, lon, feats)
    assert m.ambiguous.all()
    assert not (m.confidence == "high").any()


def test_turn_at_intersection_switches_only_to_the_connected_road():
    a = way(1, [0, 200], [0, 0], [1, 2], highway="secondary")
    c = way(2, [200, 200], [0, 200], [2, 3], highway="tertiary")
    # A road continuing straight through the junction, and one crossing it.
    straight = way(3, [200, 400], [0, 0], [2, 4], highway="secondary")
    cross = way(4, [200, 200], [0, -200], [2, 5], highway="residential")
    feats = features(a, c, straight, cross)
    lat, lon, d = route([0, 200, 200], [0, 0, 200])
    m = match_route(lat, lon, feats)
    runs = [(a_, b_, feats[v].id) for a_, b_, v in intervals(d, list(m.feature)) if v >= 0]
    assert [r[2] for r in runs] == ["way/1", "way/2"]
    assert runs[0][1] == pytest.approx(200, abs=10)
    assert "way/3" not in matched_ids(m, feats) and "way/4" not in matched_ids(m, feats)
    # The corner itself is on both roads, not on none.
    assert (m.feature >= 0).all() and not m.ambiguous.any()


def test_unconnected_neighbour_does_not_steal_a_short_stretch():
    main = way(1, [0, 400], [0, 0], [1, 2], highway="secondary")
    # A short driveway 6 m off the road, not connected to it.
    side = way(2, [180, 220], [6, 6], [3, 4], highway="service")
    feats = features(main, side)
    lat, lon, _ = route([0, 180, 200, 220, 400], [0, 0, 3.5, 0, 0])
    m = match_route(lat, lon, feats)
    assert set(matched_ids(m, feats)) == {"way/1"}


def test_footways_paths_and_ski_trails_are_never_candidates():
    road = way(1, [0, 200], [0, 0], [1, 2], highway="service")
    foot = way(2, [0, 200], [1, 1], [3, 4], highway="footway")
    piste = way(3, [0, 200], [-1, -1], [5, 6], highway="path", **{"piste:type": "downhill"})
    area = way(4, [0, 200], [0.5, 0.5], [7, 8], highway="service", area="yes")
    assert [f.id for f in features(road, foot, piste, area)] == ["way/1"]


def test_unmatched_where_no_road_exists():
    road = way(1, [0, 100], [0, 0], [1, 2], highway="residential")
    feats = features(road)
    lat, lon, d = route([0, 100, 100], [0, 0, 100])
    m = match_route(lat, lon, feats)
    assert (m.feature[d > 140] == -1).all()
    assert (m.confidence[d > 140] == "none").all()


def test_reversed_route_matches_the_same_ways_backwards():
    a = way(1, [0, 200], [0, 0], [1, 2], highway="secondary", oneway="no")
    c = way(2, [200, 200], [0, 200], [2, 3], highway="tertiary")
    feats = features(a, c)
    lat, lon, _ = route([0, 200, 200], [0, 0, 200])
    fwd = match_route(lat, lon, feats)
    back = match_route(lat[::-1], lon[::-1], feats)
    assert matched_ids(back, feats) == matched_ids(fwd, feats)[::-1]
    assert fwd.forward[fwd.feature == 0].all()
    assert not back.forward[back.feature == 0].any()


# Normalisation


@pytest.mark.parametrize(
    "surface, material, pavement",
    [
        ("asphalt", "asphalt", "paved"),
        ("concrete:plates", "concrete", "paved"),
        ("paved", "unknown", "paved"),
        ("gravel", "gravel", "unpaved"),
        ("compacted", "compacted", "unpaved"),
        ("fine_gravel", "fine_gravel", "unpaved"),
        ("dirt", "dirt", "unpaved"),
        ("sand", "sand", "unpaved"),
        ("unpaved", "unknown", "unpaved"),
        ("weird_value", "unknown", "unknown"),
        (None, "unknown", "unknown"),
    ],
)
def test_material_is_never_guessed(surface, material, pavement):
    tags = {"highway": "residential"} | ({"surface": surface} if surface else {})
    m, p, source = osm.material(tags)
    assert (m.value, p) == (material, pavement)
    assert source == ("unknown" if pavement == "unknown" else "osm")


@pytest.mark.parametrize(
    "tags, vtrans_type, material, source, surface_type, status",
    [
        ({"surface": "gravel"}, 1, "gravel", "osm", "gravel", "confirmed"),
        ({"surface": "earth"}, None, "dirt", "osm", "earth", "confirmed"),
        ({"surface": "rock"}, 2, "unknown", "osm", "rock", "confirmed"),
        ({"surface": "unpaved"}, None, "unknown", "osm", "unpaved", "confirmed"),
        ({"surface": "unpaved"}, 2, "gravel", "vtrans", "gravel", "confirmed"),
        ({"surface": "unpaved"}, 5, "unknown", "osm", "unpaved", "confirmed"),
        ({}, 3, "dirt", "vtrans", "dirt", "confirmed"),
        ({}, 1, "unknown", "unknown", "paved", "confirmed"),
        ({"surface": "paved"}, 2, "unknown", "osm", "paved", "confirmed"),
        ({"tracktype": "grade3"}, None, "unknown", "unknown", "unpaved", "inferred"),
        ({"tracktype": "grade1"}, None, "unknown", "unknown", "unknown", "unknown"),
        ({}, None, "unknown", "unknown", "unknown", "unknown"),
    ],
)  # fmt: skip
def test_surface_evidence_keeps_type_and_certainty(
    tags, vtrans_type, material, source, surface_type, status
):
    o = osm.attributes({"highway": "track"} | tags)
    v = vtrans.attributes({"SURFACETYPE": vtrans_type}) if vtrans_type else None
    got = surface_evidence(o, v, "high", "high")
    assert (got["material"], got["material_source"]) == (material, source)
    assert (got["surface_type"], got["surface_status"]) == (surface_type, status)
    unsure = surface_evidence(o, v, "low", "low")["surface_status"]
    assert unsure == ("unknown" if status == "unknown" else "inferred")


def test_missing_tags_stay_unknown_or_explicitly_inferred():
    public = osm.attributes({"highway": "secondary"})
    assert public["access"] == "yes" and public["access_source"] == "inferred"
    assert "OSM default" in public["access_basis"]
    assert public["oneway_source"] == "inferred"
    service = osm.attributes({"highway": "service"})
    assert service["access"] is None and service["access_source"] == "unknown"
    for key in ("width_m", "lanes", "maxspeed_mph", "smoothness", "tracktype", "name"):
        assert public[key] is None
    tagged = osm.attributes({"highway": "service", "access": "private", "oneway": "yes"})
    assert (tagged["access"], tagged["access_source"]) == ("private", "osm")
    assert (tagged["oneway"], tagged["oneway_source"]) == ("yes", "osm")


@pytest.mark.parametrize(
    "text, metres",
    [
        ("7", 7.0),
        ("7.5 m", 7.5),
        ("40'", 12.192),
        ("24 ft", 7.315),
        ("12'6\"", 3.81),
        ("wide", None),
    ],
)
def test_lengths(text, metres):
    assert osm.length_m(text) == (pytest.approx(metres, abs=1e-3) if metres else None)


def test_speeds():
    assert osm.speed_mph("40 mph") == 40
    assert osm.speed_mph("50") == pytest.approx(31.1)
    assert osm.speed_mph("signals") is None


def test_conditional_restrictions():
    parsed = osm.conditional("no @ (Nov 1-Apr 30); delivery @ (Mo-Fr 06:00-11:00)")
    assert parsed == [("no", "Nov 1-Apr 30", True), ("delivery", "Mo-Fr 06:00-11:00", False)]
    a = osm.attributes(
        {"highway": "secondary", "motor_vehicle:conditional": "no @ (Nov 15-May 15)"}
    )
    assert a["seasonal_restriction"]
    assert a["conditional_restrictions"][0]["key"] == "motor_vehicle:conditional"
    weight = osm.attributes({"highway": "secondary", "hgv:conditional": "no @ (weight>7.5)"})
    assert not weight["seasonal_restriction"]
    w = winter_record(a, None)
    assert (w["seasonal_closure"], w["seasonal_closure_source"]) == (True, "osm")


def test_vtrans_jurisdiction_and_winter_policy_are_kept_apart():
    assert vtrans.jurisdiction(30) == ("state", "state")
    assert vtrans.jurisdiction(1) == ("town_class_1", "municipal")
    assert vtrans.jurisdiction(4) == ("town_class_4", "municipal")
    assert vtrans.jurisdiction(8) == ("private", "private")
    assert vtrans.jurisdiction(None) == ("unknown", "unknown")
    o = osm.attributes({"highway": "secondary"})
    state = winter_record(o, vtrans.attributes({"AOTCLASS": 30, "SURFACETYPE": 1}))
    assert state["winter_maintenance_policy"] is True and state["policy_source"] == "vtrans"
    # Policy says nothing about what happened on the road.
    for key in ("plowing_events", "treatment_events", "snow_priority"):
        assert state[key] is None
    town = winter_record(o, vtrans.attributes({"AOTCLASS": 1, "SURFACETYPE": 1}))
    assert town["winter_maintenance_policy"] is None and town["responsibility"] == "municipal"
    closed = winter_record(o, vtrans.attributes({"AOTCLASS": 30, "ROADCLOSED": "Closed_W"}))
    assert (closed["seasonal_closure"], closed["seasonal_closure_source"]) == (True, "vtrans")
    vt108 = winter_record(o, vtrans.attributes({"AOTCLASS": 30, "RTNAME": "VT-108"}))
    assert (vt108["snow_priority"], vt108["snow_priority_source"]) == (3, "vtrans_plan_map")
    assert vt108["snow_priority_confidence"] == "medium" and vt108["plowing_events"] is None
    # The corridor map covers state highways; a town-maintained section of the route keeps none.
    village = winter_record(o, vtrans.attributes({"AOTCLASS": 1, "RTNAME": "VT-108"}))
    assert village["snow_priority"] is None and village["snow_priority_source"] == "unknown"
    tagged = winter_record(osm.attributes({"highway": "service", "winter_service": "no"}), None)
    assert (tagged["winter_maintenance_policy"], tagged["policy_source"]) == (False, "osm")


# Whole route


def corridor():
    """Asphalt, then gravel, then untagged surface, with a VTrans centerline 2 m off."""
    ways = [
        way(1, [0, 300], [0, 0], [1, 2], highway="secondary", surface="asphalt", maxspeed="40 mph"),
        way(2, [300, 600], [0, 0], [2, 3], highway="secondary", surface="gravel"),
        way(3, [600, 900], [0, 0], [3, 4], highway="service"),
        way(4, [0, 900], [12, 12], [5, 6], highway="residential", surface="asphalt"),
    ]
    nodes = [
        node(2, 300, 0, highway="stop", direction="forward"),
        node(3, 600, 0, highway="crossing"),
        node(9, 450, 12, highway="stop"),
    ]
    lat, lon = ll([0, 600], [2, 2])
    lines = [
        {
            "attributes": {"OBJECTID": 10, "AOTCLASS": 30, "SURFACETYPE": 1, "SPEEDLIMIT": 50,
                           "StartNodeID": 1, "EndNodeID": 2},
            "geometry": {"paths": [[[lon[0], lat[0]], [lon[1], lat[1]]]]},
        }
    ]  # fmt: skip
    return {"elements": ways + nodes}, lines


def test_route_attributes_end_to_end():
    body, lines = corridor()
    lat, lon, d = route([0, 900], [0, 0])
    rows, controls, om, vm = route_attributes(lat, lon, d, body, lines, "2026-12-25T00:00:00Z")
    by_mid = lambda m: next(r for r in rows if r["start_m"] <= m < r["end_m"])  # noqa: E731
    assert by_mid(150)["material"] == "asphalt" and by_mid(150)["material_source"] == "osm"
    assert by_mid(450)["material"] == "gravel" and by_mid(450)["pavement"] == "unpaved"
    third = by_mid(750)
    assert third["material"] == "unknown" and third["pavement"] == "unknown"
    assert third["jurisdiction"] == "unknown" and third["winter"]["policy_source"] == "unknown"
    assert by_mid(150)["speed_limit_mph"] == 40 and by_mid(150)["vtrans_speed_limit_mph"] == 50
    assert by_mid(450)["speed_limit_source"] == "vtrans"
    assert by_mid(150)["winter"]["responsibility"] == "state"
    assert any(295 <= r["start_m"] <= 305 for r in rows)
    assert {r["osm_way"] for r in rows} == {"way/1", "way/2", "way/3"}
    assert all(r["osm_tags"] for r in rows) and rows[0]["retrieved"].startswith("2026")

    assert [(c["kind"], c["at_m"]) for c in controls] == [("stop", 300), ("crossing", 600)]
    assert controls[0]["applies_to_travel_direction"] is True

    cov = coverage(rows, d[-1])
    for shares in cov.values():
        assert sum(shares.values()) == pytest.approx(1, abs=1e-3)
    assert cov["material"]["unknown"] == pytest.approx(300 / 900, abs=0.01)
    assert cov["plowing_and_treatment_events"] == {"unknown": 1.0}
    profile = surface_profile(rows, float(d[-1]))
    assert profile.intervals[0].surface_material == "asphalt"
    json.dumps(rows, default=float)


def test_reversed_route_keeps_attributes_and_flips_stop_direction():
    body, lines = corridor()
    lat, lon, d = route([0, 900], [0, 0])
    fwd, cf, *_ = route_attributes(lat, lon, d, body, lines, None)
    back, cb, *_ = route_attributes(lat[::-1], lon[::-1], d, body, lines, None)
    assert [r["material"] for r in back] == [r["material"] for r in fwd][::-1]
    assert back[-1]["end_m"] == fwd[-1]["end_m"] == pytest.approx(900)
    stop = next(c for c in cb if c["kind"] == "stop")
    assert stop["at_m"] == pytest.approx(600) and stop["applies_to_travel_direction"] is False


def test_side_road_stop_signs_are_not_on_the_route():
    body, _ = corridor()
    lat, lon, d = route([0, 900], [0, 0])
    ways = osm.drivable_ways(body)
    m = match_route(lat, lon, ways)
    kinds = [c["osm_node"] for c in traffic_controls(lat, lon, d, body, ways, m)]
    assert "node/9" not in kinds
