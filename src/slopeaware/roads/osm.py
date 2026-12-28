"""OpenStreetMap road attributes from Overpass, normalized without filling gaps.

Every normalized value is a ``(value, source)`` pair. ``osm`` means a tag on the matched way,
``inferred`` an explicit OSM default (named in ``basis``), ``unknown`` no evidence.
"""

import re

from .matching import LineFeature
from .surface import SurfaceMaterial

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
DRIVABLE = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
    "service", "track", "living_street", "road", "motorway_link", "trunk_link", "primary_link",
    "secondary_link", "tertiary_link",
}  # fmt: skip
PUBLIC_CLASSES = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
    "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link",
}  # fmt: skip
CONTROL_NODES = "stop|give_way|traffic_signals|crossing|mini_roundabout|turning_circle"

MATERIALS = {
    "asphalt": SurfaceMaterial.ASPHALT,
    "chipseal": SurfaceMaterial.ASPHALT,
    "concrete": SurfaceMaterial.CONCRETE,
    "concrete:plates": SurfaceMaterial.CONCRETE,
    "concrete:lanes": SurfaceMaterial.CONCRETE,
    "paving_stones": SurfaceMaterial.PAVING_STONES,
    "sett": SurfaceMaterial.PAVING_STONES,
    "unhewn_cobblestone": SurfaceMaterial.PAVING_STONES,
    "cobblestone": SurfaceMaterial.PAVING_STONES,
    "bricks": SurfaceMaterial.PAVING_STONES,
    "gravel": SurfaceMaterial.GRAVEL,
    "pebblestone": SurfaceMaterial.GRAVEL,
    "fine_gravel": SurfaceMaterial.FINE_GRAVEL,
    "compacted": SurfaceMaterial.COMPACTED,
    "dirt": SurfaceMaterial.DIRT,
    "earth": SurfaceMaterial.DIRT,
    "mud": SurfaceMaterial.DIRT,
    "ground": SurfaceMaterial.GROUND,
    "grass": SurfaceMaterial.GROUND,
    "sand": SurfaceMaterial.SAND,
}
PAVED_ONLY = {"paved", "metal", "wood", "grass_paver"}
UNPAVED_ONLY = {"unpaved", "rock", "stone", "ice", "snow", "salt", "woodchips"}
# Kept apart for the reader. The simulator has one dirt class and no rock.
FINER = {"earth": "earth", "rock": "rock", "stone": "rock"}
# grade1 is usually paved; the others are unpaved tracks of falling firmness, whatever they are
# made of (OSM wiki, Key:tracktype).
UNPAVED_TRACKS = {"grade2", "grade3", "grade4", "grade5"}
SEASONAL = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|winter|summer|snow|ice)", re.I
)


def overpass_query(bbox):
    west, south, east, north = bbox
    box = f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}"
    return (
        f"[out:json][timeout:90];(way[highway]({box});"
        f'node[highway~"^({CONTROL_NODES})$"]({box});node[barrier]({box}););out body geom;'
    )


def fetch(client, bbox):
    """One batched Overpass request for the route's bounding box, cached by the client."""
    body = client.get_json(OVERPASS_URL, {"data": overpass_query(bbox)})
    if "elements" not in body:
        raise RuntimeError(f"Overpass returned no elements: {str(body)[:200]}")
    return body


def drivable_ways(body):
    """Ways a car can use. Footways, paths, ski trails and highway areas are left out."""
    return [
        LineFeature(
            f"way/{w['id']}",
            tuple(p["lon"] for p in w["geometry"]),
            tuple(p["lat"] for p in w["geometry"]),
            w.get("tags", {}),
            tuple(w.get("nodes", ())),
        )
        for w in body["elements"]
        if w["type"] == "way"
        and w.get("tags", {}).get("highway") in DRIVABLE
        and w["tags"].get("area") != "yes"
        and len(w.get("geometry", ())) >= 2
    ]


def control_nodes(body):
    return {
        e["id"]: e
        for e in body["elements"]
        if e["type"] == "node"
        and ("highway" in e.get("tags", {}) or "barrier" in e.get("tags", {}))
    }


def _surface(tags):
    return tags.get("surface", "").split(";")[0].strip().lower()


def material(tags):
    """(material, pavement class, source). A bare ``paved`` stays an unknown material."""
    raw = _surface(tags)
    if raw in MATERIALS:
        m = MATERIALS[raw]
        paved = m in (
            SurfaceMaterial.ASPHALT,
            SurfaceMaterial.CONCRETE,
            SurfaceMaterial.PAVING_STONES,
        )
        return m, "paved" if paved else "unpaved", "osm"
    if raw in PAVED_ONLY:
        return SurfaceMaterial.UNKNOWN, "paved", "osm"
    if raw in UNPAVED_ONLY:
        return SurfaceMaterial.UNKNOWN, "unpaved", "osm"
    return SurfaceMaterial.UNKNOWN, "unknown", "unknown"


def length_m(text):
    """Parse OSM widths and lengths: ``7``, ``7.5 m``, ``24'``, ``40'6"``, ``12 ft``."""
    if text is None:
        return None
    text = text.strip().lower()
    feet = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:'|ft)\s*(?:(\d+(?:\.\d+)?)\s*\")?", text)
    if feet:
        return round(0.3048 * float(feet[1]) + 0.0254 * float(feet[2] or 0), 3)
    metres = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:m)?", text)
    return float(metres[1]) if metres else None


def speed_mph(text):
    if text is None:
        return None
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(mph|km/h|kmh)?\s*", text)
    if not match:
        return None
    value = float(match[1])
    return value if match[2] == "mph" else round(value / 1.609344, 1)


def conditional(text):
    """``no @ (Nov 1-Apr 30); yes @ (weight<5)`` -> [(value, condition, seasonal)]."""
    out = []
    for part in re.split(r";\s*(?![^()]*\))", text or ""):
        if "@" not in part:
            continue
        value, condition = (s.strip() for s in part.split("@", 1))
        condition = condition.strip("() ")
        out.append((value, condition, bool(SEASONAL.search(condition))))
    return out


def lanes(text):
    return int(text) if text and text.strip().isdigit() and int(text) > 0 else None


def width_basis(tags):
    """OSM width=* is kerb-to-kerb carriageway, but the 2007 MassGIS import wrote the
    right-of-way width (OSM wiki MassGis_to_OSM_Attribute_Map: RightOfWayWidth -> width)."""
    if length_m(tags.get("width")) is None:
        return None
    imported = str(tags.get("source", "")).startswith("massgis_import") or "massgis:way_id" in tags
    return "right_of_way" if imported else "carriageway"


def attributes(tags):
    highway = tags.get("highway")
    mat, pavement, mat_source = material(tags)
    access_tag = next((k for k in ("motor_vehicle", "vehicle", "access") if k in tags), None)
    if access_tag:
        access = (tags[access_tag], "osm", access_tag)
    elif highway in PUBLIC_CLASSES:
        access = ("yes", "inferred", f"OSM default for highway={highway}")
    else:
        access = (None, "unknown", "")
    if "oneway" in tags:
        oneway = (tags["oneway"], "osm", "")
    elif tags.get("junction") == "roundabout" or highway == "motorway":
        oneway = ("yes", "inferred", "OSM default for roundabouts and motorways")
    else:
        oneway = ("no", "inferred", "OSM default: two-way unless tagged")
    restrictions = [
        {"key": k, "value": v, "condition": c, "seasonal": s}
        for k in sorted(tags)
        if k.endswith(":conditional")
        for v, c, s in conditional(tags[k])
    ]
    winter = {
        k: tags[k]
        for k in ("winter_service", "snowplowing", "winter_road", "seasonal", "ice_road")
        if k in tags
    }
    return {
        "highway": highway,
        "name": tags.get("name"),
        "ref": tags.get("ref"),
        "surface_tag": tags.get("surface"),
        "finer_material": FINER.get(_surface(tags)),
        "material": mat.value,
        "pavement": pavement,
        "material_source": mat_source,
        "smoothness": tags.get("smoothness"),
        "tracktype": tags.get("tracktype"),
        "width_m": length_m(tags.get("width")),
        "width_basis": width_basis(tags),
        "lanes": lanes(tags.get("lanes")),
        "maxspeed_mph": speed_mph(tags.get("maxspeed")),
        "access": access[0],
        "access_source": access[1],
        "access_basis": access[2],
        "hgv": tags.get("hgv"),
        "maxlength_m": length_m(tags.get("maxlength")),
        "maxweight": tags.get("maxweight"),
        "oneway": oneway[0],
        "oneway_source": oneway[1],
        "bridge": tags.get("bridge", "no") != "no",
        "tunnel": tags.get("tunnel", "no") != "no",
        "conditional_restrictions": restrictions,
        "seasonal_restriction": any(r["seasonal"] for r in restrictions)
        or tags.get("seasonal") not in (None, "no"),
        "winter_tags": winter,
    }
