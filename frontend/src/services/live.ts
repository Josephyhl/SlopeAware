import type { Place, Route } from "../types";
import { ApiError, call, follow } from "./http";
import type { Bundle, CustomEventInput, DataService, ModeChoice, ModelService, PhysicsService, Progress, RouteService, Services, SimProgress } from "./types";
import { type ApiCandidate, type ApiEstimate, type ApiResult, type ApiRoute, type ApiSimulation, type ApiSpeed, type ApiStatus, places, simAssumption, simSurface, simVehicle, statusRows, toApproach, toEstimate, toFallback, toPlace, toRoute, toSections, toSimulation } from "./wire";

// Services backed by the FastAPI backend; nothing falls back to demo data.

const HOUR = 3600_000;
/** The longest wait between two status reads. */
const POLL_MS = 800;

export function createLiveServices(base = ""): Services {
  const routes: RouteService = {
    places: () => [],
    async search(query) {
      const body = await call<{ candidates: ApiCandidate[] }>(base, `/api/geocode?q=${encodeURIComponent(query)}`);
      return body.candidates.map(toPlace);
    },
    async suggest(query, near, signal) {
      const at = near ? `&lat=${near[1].toFixed(3)}&lon=${near[0].toFixed(3)}` : "";
      const body = await call<{ candidates: ApiCandidate[] }>(base, `/api/suggest?q=${encodeURIComponent(query)}${at}`, { signal });
      return body.candidates.map(toPlace);
    },
    async getRoutes(origin, destination) {
      const point = (p: Place) => ({ lat: p.requested[1], lon: p.requested[0], label: p.name.slice(0, 300) });
      const body = await call<{ routes: ApiRoute[] }>(base, "/api/routes", {
        method: "POST",
        body: JSON.stringify({ origin: point(origin), destination: point(destination), alternatives: true }),
      });
      return body.routes.map((r) => toRoute(r, origin, destination));
    },
  };

  const data: DataService = {
    window: () => {
      const now = Date.now();
      return {
        // Departures start at the next full hour: only future trips can be planned.
        minUtc: Math.ceil(now / HOUR) * HOUR,
        maxUtc: Math.floor((now + 72 * HOUR) / HOUR) * HOUR,
        note: "Live analyses plan departures from the next hour to 72 h ahead.",
      };
    },
    async prepare(route: Route, departureUtc: string, events: CustomEventInput[], onProgress: (p: Progress) => void, signal?: AbortSignal, mode?: ModeChoice): Promise<Bundle> {
      if (route.limitReason) throw new ApiError(route.limitReason, 422, "route_too_long");
      const job = await call<ApiStatus>(base, "/api/analysis", {
        method: "POST",
        signal,
        body: JSON.stringify({
          route_id: route.id,
          departure_utc: departureUtc,
          custom_events: events.map((e) => ({ time_utc: e.timeUtc, action: e.action, note: e.note })),
          mode: mode?.mode ?? "full",
          last_mile_km: mode?.lastMileKm ?? 5,
        }),
      });
      const status = await follow(base, job, {
        statusPath: `/api/analysis/${job.id}/status`,
        cancelPath: `/api/analysis/${job.id}`,
        maxWaitMs: POLL_MS,
        pending: (s) => s.status === "queued" || s.status === "running",
        onProgress: (s) => onProgress({ status: s.status, stage: s.stage, progress: s.progress }),
        signal,
      });
      if (status.status === "timeout") throw new ApiError(status.message ?? "The analysis timed out.", 504, "timeout");
      if (status.status === "cancelled") throw new ApiError("The analysis was cancelled.", 499, "cancelled");
      const full = await call<ApiResult>(base, `/api/analysis/${job.id}`, { signal });
      const result = full.result;
      if (status.status === "failed" || !result || !result.terrain)
        throw new ApiError(full.message ?? "The analysis failed.", 500, "failed");
      onProgress({ status: status.status, stage: "done", progress: 1 });
      return {
        source: "live",
        analysisId: job.id,
        timeZone: route.timeZone,
        terrain: result.terrain,
        road: result.road,
        weather: result.weather,
        surface: result.surface,
        places: places(result.focus),
        status: statusRows(result),
        errors: result.errors,
        timings: result.timings,
        sections: result.sections ? toSections(result.sections) : null,
        approach: result.approach?.map(toApproach) ?? null,
      };
    },
  };

  const model: ModelService = {
    async estimate(analysisId, vehicles, provider, assumptions = []) {
      const body = await call<ApiEstimate>(base, `/api/analysis/${analysisId}/estimate`, {
        method: "POST",
        body: JSON.stringify({ vehicles, provider, assumptions: assumptions.map(simAssumption) }),
      });
      return toEstimate(body);
    },
    async speedProfile(analysisId: string, cruiseKmh: number) {
      const b = await call<ApiSpeed>(base, `/api/analysis/${analysisId}/speed?cruise_kmh=${cruiseKmh}&driver=typical`);
      return {
        cruiseKmh: b.cruise_kmh,
        driver: b.driver,
        version: b.speed_profile,
        distanceM: b.distance_m,
        localKmh: b.local_kmh,
        stopsM: b.stops_m,
        minLocalKmh: b.min_local_speed_mps * 3.6,
        slowedShare: b.slowed_distance_ratio,
      };
    },
  };

  const simulation = async (analysisId: string, body: object, onProgress: (p: SimProgress) => void, signal?: AbortSignal) => {
    const job = await call<ApiSimulation>(base, `/api/analysis/${analysisId}/simulate`, { method: "POST", signal, body: JSON.stringify(body) });
    const status = await follow(base, job, {
      statusPath: `/api/simulation/${job.id}`,
      cancelPath: `/api/simulation/${job.id}`,
      maxWaitMs: POLL_MS / 2,
      // A cached simulation may already be complete; its result comes with the next read.
      pending: (s) => s.status === "queued" || s.status === "running" || (s.status === "completed" && !s.result),
      onProgress: (s) => onProgress({ status: s.status, stage: s.stage, progress: s.progress, windows: s.windows }),
      signal,
    });
    if (status.status !== "completed" || !status.result) throw new ApiError(status.message ?? `The simulation ${status.status}.`, 500, status.status);
    return status;
  };

  const physics: PhysicsService = {
    async simulate(analysisId, vehicles, surface, trials, onProgress, signal, assumptions = []) {
      const body = { vehicles: vehicles.map(simVehicle), surface: simSurface(surface), trials, assumptions: assumptions.map(simAssumption) };
      return toSimulation(await simulation(analysisId, body, onProgress, signal));
    },
    async withoutEstimate(analysisId, vehicle, scenario, provider, assumptions, complete, signal) {
      const surface = simSurface({ mode: "reconstructed", scenario, provider, density: "typical" });
      const body = { vehicles: [simVehicle(vehicle)], surface, scope: "without_estimate", complete, assumptions: assumptions.map(simAssumption) };
      return toFallback(await simulation(analysisId, body, () => undefined, signal));
    },
  };

  return { mode: "live", routes, data, estimates: null, model, physics };
}
