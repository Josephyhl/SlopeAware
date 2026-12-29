import json

from fastapi import APIRouter, Query, Request

from ...pipeline import section_estimates
from ...vehicle.speed_profile import DRIVERS
from ..errors import ApiError
from ..limits import limit
from ..schemas import AnalysisRequest, AnalysisResult, EstimateRequest, JobStatus
from .health import model_info

router = APIRouter()


@router.post("/api/analysis", response_model=JobStatus, status_code=202)
def start(request: Request, body: AnalysisRequest):
    limit(request, "analysis")
    path = request.app.state.routes_dir / f"{body.route_id}.json"
    if not path.exists():
        raise ApiError(404, "unknown_route", "Request the route from /api/routes first")
    route = json.loads(path.read_text())
    if not route["analyzable"]:
        raise ApiError(422, "route_too_long", route["limit_reason"])
    request_dict = json.loads(body.model_dump_json())
    job, _ = request.app.state.runtime["jobs"].submit(request_dict, route)
    return job.status_dict()


def find(request, id):
    found = request.app.state.runtime["jobs"].get(id)
    if found is None:
        raise ApiError(404, "unknown_analysis", f"No analysis {id}")
    return found


@router.get("/api/analysis/{id}/status", response_model=JobStatus)
def status(request: Request, id: str):
    found = find(request, id)
    return {k: found[k] for k in JobStatus.model_fields}


@router.get("/api/analysis/{id}", response_model=AnalysisResult)
def result(request: Request, id: str):
    return find(request, id)


@router.delete("/api/analysis/{id}", response_model=JobStatus)
def cancel(request: Request, id: str):
    found = find(request, id)
    if not request.app.state.runtime["jobs"].cancel(id):
        raise ApiError(409, "not_running", f"Analysis {id} is {found['status']}")
    return {k: found[k] for k in JobStatus.model_fields}


def vehicle_inputs(v):
    """A requested vehicle under the names the model and the simulator use."""
    return {
        "vehicle_type": v.vehicleType,
        "drivetrain": v.drivetrain,
        "tire_type": v.tireType,
        "traction_device": v.tractionDevice,
        "transmission": v.transmission,
        "speed_kmh": v.speedKmh,
    }


def assumed(parts, assumptions):
    """The model inputs under the request's assumptions, and where these took effect."""
    if not assumptions:
        return parts, []
    parts, applied = section_estimates.assume(parts, [a.model_dump() for a in assumptions])
    if not applied:
        raise ApiError(
            422,
            "nothing_to_assume",
            "Nothing is uncertain on that stretch, or the sources rule the material out",
        )
    return parts, applied


@router.post("/api/analysis/{id}/estimate")
def estimate(request: Request, id: str, body: EstimateRequest):
    """Frozen v1.0 model estimates for one finished analysis and up to 24 vehicles."""
    limit(request, "estimate")
    found = find(request, id)
    if found["status"] not in ("completed", "partial"):
        raise ApiError(409, "not_finished", f"Analysis {id} is {found['status']}")
    job = request.app.state.runtime["jobs"].jobs.get(id)
    if job is None or not job.model_inputs:
        reason = ((found.get("result") or {}).get("errors") or {}).get("model")
        raise ApiError(
            422,
            "model_inputs_unavailable",
            reason or "Model inputs are not in memory; run the analysis again",
        )
    info = model_info()
    if not info["available"]:
        raise ApiError(503, "model_unavailable", info["reason"])
    vehicles = [vehicle_inputs(v) for v in body.vehicles]
    parts, applied = assumed(job.model_inputs, body.assumptions)
    sections = found["result"]["sections"]
    gaps = section_estimates.unassessed(sections)
    try:
        out = section_estimates.estimate(
            parts, vehicles, body.provider, sections["distance_m"], gaps
        )
    except ValueError as e:
        raise ApiError(422, "model_inputs_unavailable", str(e)) from e
    departure = parts[0]["inputs"]["departure"]
    return out | {
        "departure_utc": departure.isoformat(),
        "analysis_id": id,
        "assumptions": applied,
        "unspecified_unpaved": section_estimates.unspecified(job.model_inputs),
    }


@router.get("/api/analysis/{id}/speed")
def speed(
    request: Request,
    id: str,
    cruise_kmh: float = Query(30, ge=5, le=60),
    driver: str = Query("typical", pattern="^(typical|cautious|assertive)$"),
):
    """Assumed geometry-adjusted speed along the route; a simulation input, not advice."""
    job = request.app.state.runtime["jobs"].jobs.get(id)
    if job is None or not job.model_inputs:
        raise ApiError(422, "model_inputs_unavailable", "Run the analysis again")
    total = job.result["sections"]["distance_m"]
    out = section_estimates.speed(job.model_inputs, cruise_kmh, DRIVERS[driver], total)
    return {
        "cruise_kmh": cruise_kmh,
        "distance_m": [round(float(x), 1) for x in out.pop("distance_m")],
        "local_kmh": [round(float(x), 2) for x in out.pop("local_kmh")],
    } | out
