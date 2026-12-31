"""OSM road attributes along a route, plus VTrans centerlines and plow trucks in Vermont."""

import json
import traceback

from ..roads import plow_trucks, vtrans
from ..roads.route_attributes import coverage, frontend_fixture, match_quality, route_attributes
from .corridor import chunk_bboxes
from .overlap import requests

# VTrans data covers Vermont only. Its bounding box also takes in strips of NH, NY and MA,
# where VTrans has no centerlines to match, so those samples stay unmatched.
VERMONT_BBOX = (-73.44, 42.72, -71.46, 45.02)


def in_vermont_bbox(points):
    w, s, e, n = VERMONT_BBOX
    lat, lon = points.lat, points.lon
    return bool(((lon >= w) & (lon <= e) & (lat >= s) & (lat <= n)).any())


def fetch_vtrans(ctx, points):
    """VTrans centerlines near the route; none for a route outside Vermont's bounding box."""
    if not in_vermont_bbox(points):
        return []

    def fetch(box):
        ctx.check()
        return vtrans.fetch(ctx.client, box)

    seen, features = set(), []
    for found in requests(fetch, chunk_bboxes(points)):
        for f in found:
            key = f.get("attributes", {}).get("OBJECTID") or json.dumps(f, sort_keys=True)
            if key not in seen:
                seen.add(key)
                features.append(f)
    return features


def fetch_trucks(ctx, points, eta, now):
    """Passes of plow trucks along the route; None where the live map does not say."""
    if abs(eta - now) > plow_trucks.STANDS_IN or not in_vermont_bbox(points):
        return None
    try:
        trucks = ctx.client.get_json(plow_trucks.URL, max_age_s=plow_trucks.MAX_AGE_S)
        return plow_trucks.passes(trucks, points, eta)
    except (RuntimeError, ValueError, LookupError, TypeError):  # the file is not an official feed
        traceback.print_exc()
        return None


def roads(ctx, points, osm_body, osm_time, features, trucks, eta):
    lat, lon, d = points.lat, points.lon, points.distance_m
    vtrans_time = None
    if in_vermont_bbox(points):
        vtrans_time = ctx.client.fetched_at(vtrans.ROADS_URL, vtrans.query(chunk_bboxes(points)[0]))
    ctx.check()
    rows, controls, om, vm = route_attributes(lat, lon, d, osm_body, features, osm_time)
    # The bounding box reaches into New York and New Hampshire; only matched VTrans roads count.
    vermont = any(row["vtrans_confidence"] != "none" for row in rows)
    if vermont:
        rows = plow_trucks.mark(rows, trucks or [], eta)
    total = float(d[-1])
    provenance = {
        "osm": {
            "source": "OpenStreetMap via Overpass API, © OpenStreetMap contributors, ODbL",
            "data_timestamp": osm_body.get("osm3s", {}).get("timestamp_osm_base"),
            "retrieved_utc": osm_time,
        },
        "vtrans": {
            "source": "VTrans Road Centerline (TransRoad_RDS), ALL ROADS layer",
            "url": vtrans.ROADS_URL.removesuffix("/query"),
            "retrieved_utc": vtrans_time,
            "applied": vermont,
            "coverage": "Vermont only",
        },
        "plow_trucks": {
            "source": "VTrans Plow Finder",
            "url": plow_trucks.SITE,
            "retrieved_utc": ctx.client.fetched_at(plow_trucks.URL),
        }
        if vermont and trucks is not None
        else None,
        "winter_policy": vtrans.SNOW_ICE_PLAN if vermont else None,
        "snow_priority": {
            "source": vtrans.SNOW_ICE_PLAN_PDF,
            "routes": vtrans.CORRIDOR_PRIORITY,
            "note": "Read by hand for VT 108 only; other routes have no priority here.",
        }
        if vermont
        else None,
        "unavailable": {
            "plowing_and_treatment_events": "No plowing or treatment records are used.",
            **(
                {}
                if vermont
                else {"maintenance": "No state maintenance dataset is connected outside Vermont."}
            ),
        },
    }
    cover = coverage(rows, total)
    quality = {"osm": match_quality(d, om), "vtrans": match_quality(d, vm)}
    summary = {
        "intervals": len(rows),
        "osm_high_share": quality["osm"]["high"],
        "osm_unmatched_share": quality["osm"]["none"],
        "vtrans_applied": vermont,
        "material_known_share": round(1 - cover["material"].get("unknown", 0.0), 4),
    }
    return rows, frontend_fixture(rows, controls, provenance, cover, quality), summary
