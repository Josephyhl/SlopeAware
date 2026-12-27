"""Geocoder adapters.

Nominatim and the US Census geocoder are searched only on an explicit submit: Nominatim's public
server forbids autocomplete and allows one request per second, and the Census geocoder matches
whole street addresses only. Suggestions while typing come from Photon, an OpenStreetMap geocoder
built for search-as-you-type. Responses are cached by GeoClient.
"""

from ..maps.client import GeoServiceError
from .schemas import Candidate, in_us

CENSUS_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"


def nominatim(client, query, limit=5):
    places = client.geocode(query, limit=limit, countrycodes="us")
    out = []
    for p in places:
        if not in_us(p.lat, p.lon):
            continue
        name, _, rest = p.label.partition(", ")
        out.append(
            Candidate(
                lat=p.lat, lon=p.lon, label=name, detail=rest, source="nominatim", kind=p.kind
            )
        )
    return out


def census(client, query, limit=5):
    body = client.get_json(
        CENSUS_URL, {"address": query, "benchmark": "Public_AR_Current", "format": "json"}
    )
    try:
        matches = body["result"]["addressMatches"]
    except (KeyError, TypeError) as error:
        raise GeoServiceError("Census geocoder returned an unexpected response") from error
    out = []
    for m in matches[:limit]:
        c = m["coordinates"]
        label = m.get("matchedAddress", query)
        out.append(
            Candidate(
                lat=c["y"], lon=c["x"], label=label, detail="", source="census", kind="address"
            )
        )
    return out


def _photon_candidate(feature):
    """A house address reads as its street address, with any business there as detail."""
    p = feature.get("properties", {})
    lon, lat = feature["geometry"]["coordinates"][:2]
    street = " ".join(x for x in (p.get("housenumber"), p.get("street")) if x)
    name = p.get("name") or ""
    label = street if p.get("housenumber") and street else name or street or p.get("city") or ""
    town = p.get("city") or p.get("county") or ""
    extra = name if label == street else street
    parts = [extra, town, p.get("state") or "", p.get("postcode") or ""]
    detail = ", ".join(x for x in parts if x and x != label)
    kind = p.get("type") or p.get("osm_value") or ""
    return Candidate(lat=lat, lon=lon, label=label, detail=detail, source="photon", kind=kind)


def photon(client, base_url, query, limit=6, near=None):
    """Up to `limit` US suggestions for a partial query, nearest to `near` (lat, lon) first."""
    params = {"q": query, "limit": limit * 2, "lang": "en"}
    if near:
        params["lat"], params["lon"] = round(near[0], 3), round(near[1], 3)
    body = client.get_json(f"{base_url.rstrip('/')}/api/", params)
    if not isinstance(body, dict) or "features" not in body:
        raise GeoServiceError("Photon returned an unexpected response")
    out, seen = [], set()
    for f in body["features"]:
        if f.get("properties", {}).get("countrycode") != "US":
            continue
        c = _photon_candidate(f)
        key = (c.label, c.detail)
        if not c.label or not in_us(c.lat, c.lon) or key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out[:limit]


PHOTON_NOTE = "Suggestions by Photon (komoot), © OpenStreetMap contributors, ODbL."

ADAPTERS = {"nominatim": nominatim, "census": census}
NOTES = {
    "nominatim": "Search by OpenStreetMap Nominatim, © OpenStreetMap contributors, ODbL.",
    "census": "Search by the US Census Bureau geocoder (street addresses only).",
}
