import hashlib
import json

import numpy as np
from fastapi import APIRouter, Request

from ...maps.client import GeoServiceError, LatLon, RouteNotFoundError
from ...maps.route import Route
from ...pipeline.segmented import SINGLE_M
from ..errors import ApiError
from ..limits import limit
from ..schemas import RouteOut, RouteRequest, RoutesResponse

router = APIRouter()


def time_zone(client, origin):
    try:
        body = client.get_json(
            f"https://api.weather.gov/points/{origin.lat:.4f},{origin.lon:.4f}",
            max_age_s=30 * 86400,
        )
        return body["properties"].get("timeZone")
    except (GeoServiceError, KeyError):
        return None


@router.post("/api/routes", response_model=RoutesResponse)
def routes(request: Request, body: RouteRequest):
    limit(request, "routes")
    settings, client = request.app.state.settings, request.app.state.client
    a = LatLon(body.origin.lat, body.origin.lon)
    b = LatLon(body.destination.lat, body.destination.lon)
    if a.distance_to(b) < 20:
        raise ApiError(422, "same_place", "Origin and destination are the same place")
    try:
        raw = client.route(a, b, alternatives=body.alternatives)
    except RouteNotFoundError as e:
        raise ApiError(404, "no_route", str(e)) from e
    retrieved = client.fetched_at(*client.route_request(a, b, body.alternatives))
    tz = time_zone(client, a)
    out = []
    for route in Route.all_from_osrm(raw, a, b):
        coords = np.round(np.c_[route.points.lon, route.points.lat], 6).tolist()
        rid = hashlib.sha256(json.dumps(coords).encode()).hexdigest()[:16]
        km = route.geodesic_length_m / 1000
        too_long = km > settings.max_route_km
        sectioned = km > SINGLE_M / 1000
        item = RouteOut(
            id=rid,
            coordinates=coords,
            distance_m=route.osrm_distance_m,
            duration_s=route.osrm_duration_s,
            geodesic_m=route.geodesic_length_m,
            origin=body.origin,
            destination=body.destination,
            snapped_origin=(route.snapped_origin.lon, route.snapped_origin.lat),
            snapped_destination=(route.snapped_destination.lon, route.snapped_destination.lat),
            snap_m=route.snap_m,
            analyzable=not too_long,
            sectioned=sectioned,
            limit_reason=(
                f"This route is {km:.0f} km. Routes are analysed up to "
                f"{settings.max_route_km:.0f} km, in sections; split the trip into legs."
            )
            if too_long
            else None,
            time_zone=tz,
            source={
                "router": f"OSRM ({settings.osrm_url})",
                "geocoder": settings.geocoder,
                "license": "Route and map data © OpenStreetMap contributors, ODbL",
                "retrieved_utc": retrieved,
            },
        )
        (request.app.state.routes_dir / f"{rid}.json").write_text(item.model_dump_json())
        out.append(item)
    return RoutesResponse(routes=out, max_route_km=settings.max_route_km)
