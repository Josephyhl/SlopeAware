"""Official Vermont road centerline attributes (VTrans TransRoad_RDS, "ALL ROADS" layer).

VTrans publishes jurisdiction class, surface type, speed limit, one-way and a closure status
that includes "Closed-Winter". Snow and ice corridor priorities exist only as a raster map in the
Snow and Ice Control Plan PDF; CORRIDOR_PRIORITY holds the routes read from it by hand. Plow
positions are published only live, so plowing and treatment events are not available.
"""

import json

from .matching import LineFeature
from .surface import SurfaceMaterial

ROADS_URL = (
    "https://maps.vtrans.vermont.gov/arcgis/rest/services/Master/General/FeatureServer/39/query"
)
FIELDS = (
    "OBJECTID,SEGMENTID,PRIMARYNAME,RTNAME,AOTCLASS,SURFACETYPE,SPEEDLIMIT,ONEWAY,ROADCLOSED,"
    "FUNCL,StartNodeID,EndNodeID,last_edited_date"
)
SURFACE = {1: "paved", 2: "gravel", 3: "soil", 5: "unimproved", 6: "impassable", 9: None}
# The surface types that name a material; a "soil" road is an earth road.
MATERIAL = {"gravel": SurfaceMaterial.GRAVEL, "soil": SurfaceMaterial.DIRT}
CLOSED = {
    "Closed": "closed",
    "Closed_W": "closed_winter",
    "Closed_AVO": "authorized_vehicles_only",
    "Closed_LTO": "local_traffic_only",
    "Open_R": "open_with_restrictions",
}
SNOW_ICE_PLAN = "https://vtrans.vermont.gov/operations/winter-maintenance"
SNOW_ICE_PLAN_PDF = (
    "https://vtrans.vermont.gov/sites/aot/files/SnowandIceControlPlan_10302025_Final.pdf"
)

# Read from the 1:1,000,000 Corridor Priority Map (PDF page 10, plan version 9/25/2025,
# sha256 bd2e39b2...). Only state routes on the Stowe study route were read. The line colour is
# unambiguous along the whole corridor, but the map cannot locate transitions to within ~1 km, so
# the extent comes from VTrans jurisdiction, not the map.
CORRIDOR_PRIORITY = {
    "VT-108": {
        "priority": 3,
        "label": "Priority 3, medium traffic (green)",
        "level_of_service": (
            "Plowing and material application during storms, reduced coverage 8 p.m. to 4 a.m.; "
            "full-width bare pavement as soon as practical the next working day after the storm."
        ),
        "basis": "Green line on VT 108 from Stowe village to the Smugglers' Notch winter closure",
        "confidence": "medium",
    },
}


def jurisdiction(aotclass):
    """(class label, maintenance responsibility) from the official AOTCLASS code."""
    if aotclass is None:
        return "unknown", "unknown"
    if 30 <= aotclass < 60:
        return ("interstate" if aotclass >= 50 else "us" if aotclass >= 40 else "state"), "state"
    if aotclass in (1, 2, 3, 4) or 11 <= aotclass <= 29:
        level = aotclass if aotclass <= 4 else aotclass // 10
        return f"town_class_{level}", "municipal"
    if aotclass in (8, 9, 89, 97):
        return "private", "private"
    return "other", "unknown"


def query(bbox, offset=0, page=1000):
    west, south, east, north = bbox
    envelope = {"xmin": west, "ymin": south, "xmax": east, "ymax": north}
    return {
        "geometry": json.dumps({**envelope, "spatialReference": {"wkid": 4326}}),
        "geometryType": "esriGeometryEnvelope",
        "spatialRel": "esriSpatialRelIntersects",
        "inSR": 4326,
        "outSR": 4326,
        "outFields": FIELDS,
        "returnGeometry": "true",
        "resultOffset": offset,
        "resultRecordCount": page,
        "f": "json",
    }


def fetch(client, bbox, page=1000):
    """Polylines intersecting bbox in WGS84, paged by the server's transfer limit."""
    features, offset = [], 0
    while True:
        body = client.get_json(ROADS_URL, query(bbox, offset, page))
        if "error" in body or "features" not in body:
            raise RuntimeError(f"VTrans query failed: {str(body)[:200]}")
        features += body["features"]
        if not body.get("exceededTransferLimit"):
            return features
        offset += page


def centerlines(features):
    out = []
    for f in features:
        a = f["attributes"]
        for k, path in enumerate(f.get("geometry", {}).get("paths", [])):
            if len(path) < 2:
                continue
            ends = tuple(n for n in (a.get("StartNodeID"), a.get("EndNodeID")) if n is not None)
            out.append(
                LineFeature(
                    f"vtrans/{a['OBJECTID']}" + (f".{k}" if k else ""),
                    tuple(p[0] for p in path),
                    tuple(p[1] for p in path),
                    a,
                    ends,
                )
            )
    return out


def attributes(a):
    label, responsibility = jurisdiction(a.get("AOTCLASS"))
    oneway = {"N": "no", "Y": "yes", "X": "-1"}.get(a.get("ONEWAY"))
    return {
        "segment_id": a.get("SEGMENTID"),
        "name": a.get("PRIMARYNAME"),
        "route": a.get("RTNAME") if a.get("RTNAME") not in (None, "-") else None,
        "aotclass": a.get("AOTCLASS"),
        "jurisdiction": label,
        "responsibility": responsibility,
        "surface": SURFACE.get(a.get("SURFACETYPE")),
        "speed_limit_mph": a.get("SPEEDLIMIT"),
        "oneway": oneway,
        "closure": CLOSED.get(a.get("ROADCLOSED")),
        "winter_closure": a.get("ROADCLOSED") == "Closed_W",
        "last_edited_ms": a.get("last_edited_date"),
    }
