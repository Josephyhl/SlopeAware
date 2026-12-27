"""Requests along a route corridor instead of its bounding box.

A 50 km route's bounding box can hold a whole city's road network; the corridor holds only
the ways near the route.
"""

import numpy as np
from shapely.geometry import LineString

from ..maps.route import RoutePoints
from ..roads import osm

MAX_VERTICES = 250


def simplify(points: RoutePoints, max_vertices=MAX_VERTICES):
    """Route vertices (lat, lon) and the tolerance in metres that keeps at most max_vertices."""
    x, y = points.local_xy()
    line = LineString(np.c_[x, y])
    tolerance = 2.0
    while True:
        kept = np.asarray(line.simplify(tolerance).coords)
        if len(kept) <= max_vertices:
            break
        tolerance *= 1.5
    keep = [int(np.argmin((x - a) ** 2 + (y - b) ** 2)) for a, b in kept]
    return points.lat[keep], points.lon[keep], tolerance


def overpass_corridor_query(lat, lon, radius_m):
    poly = ",".join(f"{a:.6f},{b:.6f}" for a, b in zip(lat, lon))
    return (
        f"[out:json][timeout:120];way[highway](around:{radius_m:.0f},{poly})->.w;"
        f'(.w;node(w.w)[highway~"^({osm.CONTROL_NODES})$"];node(w.w)[barrier];);out body geom;'
    )


def fetch_osm(client, points: RoutePoints):
    """Drivable ways, their control nodes and barriers within the corridor."""
    lat, lon, tolerance = simplify(points)
    query = overpass_corridor_query(lat, lon, 30 + tolerance)
    body = client.get_json(osm.OVERPASS_URL, {"data": query}, max_age_s=30 * 86400)
    if "elements" not in body:
        raise RuntimeError(f"Overpass returned no elements: {str(body)[:200]}")
    retrieved = client.fetched_at(osm.OVERPASS_URL, {"data": query})
    return body, retrieved


def chunk_bboxes(points: RoutePoints, step_m=5000.0, pad=0.002):
    """Small bounding boxes covering consecutive stretches of the route."""
    d = points.distance_m
    out = []
    for start in np.arange(0.0, d[-1], step_m):
        m = (d >= start) & (d <= start + step_m)
        if m.sum() < 2:
            continue
        lat, lon = points.lat[m], points.lon[m]
        out.append((lon.min() - pad, lat.min() - pad, lon.max() + pad, lat.max() + pad))
    return out


def structures(body):
    """Bridge and tunnel ways from a corridor response, in Overpass element form."""
    return [
        e
        for e in body.get("elements", [])
        if e.get("type") == "way"
        and any(e.get("tags", {}).get(k, "no") != "no" for k in ("bridge", "tunnel"))
    ]
