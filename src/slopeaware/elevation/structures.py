"""Bridges and tunnels along a route, where a bare-earth DEM is not the road surface."""

import numpy as np

from ..maps.client import GEOD

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
NON_VEHICLE = {"footway", "cycleway", "path", "steps", "pedestrian", "bridleway", "corridor"}


def overpass_structures(client, bbox):
    west, south, east, north = bbox
    box = f"{south},{west},{north},{east}"
    query = (
        f"[out:json][timeout:60];(way[highway][bridge]({box});way[highway][tunnel]({box}););"
        "out tags geom;"
    )
    return client.get_json(OVERPASS_URL, {"data": query}).get("elements", [])


def _densify(lat, lon, step_m):
    out_lat, out_lon = [lat[0]], [lon[0]]
    for a, b, c, e in zip(lat[:-1], lon[:-1], lat[1:], lon[1:]):
        n = max(1, int(np.ceil(GEOD.inv(b, a, e, c)[2] / step_m)))
        pts = GEOD.npts(b, a, e, c, n - 1) if n > 1 else []
        out_lon += [p[0] for p in pts] + [e]
        out_lat += [p[1] for p in pts] + [c]
    return np.array(out_lat), np.array(out_lon)


def structure_spans(lat, lon, distance_m, ways, max_offset_m=6.0, min_length_m=5.0, gap_m=20.0):
    """Along-route extents of each bridge or tunnel way that the route runs along.

    Ways that only cross the route (an overpass or underpass) collapse to a near-zero extent
    and are dropped. A way can meet the route in several places, as in the loop of an
    interchange: hits farther apart than gap_m are separate extents.
    """
    lat, lon, distance_m = (np.asarray(v, float) for v in (lat, lon, distance_m))
    spans = []
    for way in ways:
        tags = way.get("tags", {})
        if tags.get("highway") in NON_VEHICLE or "geometry" not in way:
            continue
        kind = "tunnel" if tags.get("tunnel", "no") != "no" else "bridge"
        wlat, wlon = _densify(
            [p["lat"] for p in way["geometry"]], [p["lon"] for p in way["geometry"]], 2.0
        )
        pad = 2 * max_offset_m / 111_000
        near = np.flatnonzero(
            (lat >= wlat.min() - pad)
            & (lat <= wlat.max() + pad)
            & (lon >= wlon.min() - 2 * pad)
            & (lon <= wlon.max() + 2 * pad)
        )
        if len(near) == 0:
            continue
        hits = []
        for y, x in zip(wlat, wlon):
            gap = GEOD.inv(np.full(len(near), x), np.full(len(near), y), lon[near], lat[near])[2]
            i = gap.argmin()
            if gap[i] <= max_offset_m:
                hits.append(distance_m[near[i]])
        hits = np.unique(hits)
        for run in np.split(hits, np.flatnonzero(np.diff(hits) > gap_m) + 1):
            if not len(run) or run[-1] - run[0] < min_length_m:
                continue
            spans.append(
                {
                    "start_m": float(run[0]),
                    "end_m": float(run[-1]),
                    "kind": kind,
                    "source": "osm",
                    "osm_way": way.get("id"),
                    "name": tags.get("name", ""),
                }
            )
    return merge_spans(spans)


def merge_spans(spans, gap_m=0.0):
    merged = []
    for s in sorted(spans, key=lambda s: s["start_m"]):
        if merged and s["start_m"] <= merged[-1]["end_m"] + gap_m:
            last = merged[-1]
            last["end_m"] = max(last["end_m"], s["end_m"])
            if s["source"] not in last["source"].split("+"):
                last["source"] += "+" + s["source"]
        else:
            merged.append(dict(s))
    return merged
