from fastapi import APIRouter, Query, Request

from .. import geocode
from ..errors import ApiError
from ..limits import limit
from ..schemas import GeocodeResponse

router = APIRouter()


@router.get("/api/geocode", response_model=GeocodeResponse)
def search(request: Request, q: str = Query(min_length=3, max_length=200)):
    limit(request, "geocode")
    settings, client = request.app.state.settings, request.app.state.client
    adapter = geocode.ADAPTERS.get(settings.geocoder)
    if adapter is None:
        raise ApiError(500, "config", f"Unknown geocoder {settings.geocoder!r}")
    candidates = adapter(client, q.strip())
    return GeocodeResponse(
        query_length=len(q),
        provider=settings.geocoder,
        candidates=candidates,
        note=geocode.NOTES[settings.geocoder],
    )


@router.get("/api/suggest", response_model=GeocodeResponse)
def suggest(
    request: Request,
    q: str = Query(min_length=3, max_length=200),
    lat: float | None = Query(None, ge=-90, le=90),
    lon: float | None = Query(None, ge=-180, le=180),
):
    """Suggestions while typing; the frontend waits for a pause before asking."""
    limit(request, "suggest")
    settings, client = request.app.state.settings, request.app.state.client
    near = (lat, lon) if lat is not None and lon is not None else None
    return GeocodeResponse(
        query_length=len(q),
        provider="photon",
        candidates=geocode.photon(client, settings.photon_url, q.strip(), near=near),
        note=geocode.PHOTON_NOTE,
    )
