from fastapi import APIRouter, Request

from ...ml import frozen
from ..jobs import now_iso

router = APIRouter()


def model_info():
    try:
        return frozen.release()[2] | {"available": True}
    except (frozen.ModelUnavailable, ValueError) as e:
        return {"available": False, "reason": str(e)}


@router.get("/api/health")
def health(request: Request):
    settings = request.app.state.settings
    return {
        "status": "ok",
        "time_utc": now_iso(),
        "offline": settings.offline,
        "geocoder": settings.geocoder,
        "max_route_km": settings.max_route_km,
        "providers": sorted(settings.allowed_hosts),
        "model": model_info(),
    }
