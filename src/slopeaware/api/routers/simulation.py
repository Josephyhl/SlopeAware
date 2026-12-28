from fastapi import APIRouter, Request

from ..errors import ApiError
from ..limits import limit
from ..schemas import SimulationRequest, SimulationStatus
from ..simulation import Busy
from .analysis import assumed, find, vehicle_inputs

router = APIRouter()


@router.post("/api/analysis/{id}/simulate", response_model=SimulationStatus, status_code=202)
def simulate(request: Request, id: str, body: SimulationRequest):
    """Experimental phys-exp2 Monte Carlo on the analysed windows of one finished analysis."""
    limit(request, "simulate")
    found = find(request, id)
    if found["status"] not in ("completed", "partial"):
        raise ApiError(409, "not_finished", f"Analysis {id} is {found['status']}")
    job = request.app.state.runtime["jobs"].jobs.get(id)
    if job is None or not job.model_inputs:
        raise ApiError(422, "model_inputs_unavailable", "Run the analysis again")
    if body.surface.mode == "reconstructed" and body.surface.scenario == "custom":
        if not found["request"].get("custom_events"):
            raise ApiError(422, "no_custom_events", "Add maintenance events first")
    req = {
        "vehicles": [vehicle_inputs(v) for v in body.vehicles],
        "surface": body.surface.model_dump(),
        "trials": body.trials,
    }
    if body.surface.mode == "reconstructed":
        req["surface"] = {k: req["surface"][k] for k in ("mode", "scenario", "provider", "density")}
    elif body.surface.condition != "fresh_snow":
        req["surface"] = {"mode": "manual", "condition": body.surface.condition}
    if body.scope != "route":
        req |= {"scope": body.scope, "complete": body.complete}
    if body.assumptions:
        req["assumptions"] = [a.model_dump() for a in body.assumptions]
    parts, _ = assumed(job.model_inputs, body.assumptions)
    sections = found["result"]["sections"]
    try:
        sim = request.app.state.runtime["sims"].submit(
            id, parts, sections["distance_m"], [*sections["basic"], *sections["incomplete"]], req
        )
    except Busy as e:
        raise ApiError(503, "simulator_busy", str(e)) from e
    return sim.as_dict() | {"result": None}


def find_sim(request, sid):
    sim = request.app.state.runtime["sims"].get(sid)
    if sim is None:
        raise ApiError(404, "unknown_simulation", f"No simulation {sid}")
    return sim


@router.get("/api/simulation/{sid}", response_model=SimulationStatus)
def simulation(request: Request, sid: str):
    """Status, and the result once completed. Simulated exceedance, not crash risk."""
    return find_sim(request, sid).as_dict()


@router.delete("/api/simulation/{sid}", response_model=SimulationStatus)
def cancel_simulation(request: Request, sid: str):
    sim = find_sim(request, sid)
    if not request.app.state.runtime["sims"].cancel(sid):
        raise ApiError(409, "not_running", f"Simulation {sid} is {sim.status}")
    return sim.as_dict()
