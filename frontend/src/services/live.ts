import { cumulativeDistance } from "../lib/geo";
import type { LonLat, Place, Route, Vehicle } from "../types";
import type {
  Bundle,
  CustomEventInput,
  DataService,
  DataStatus,
  ForecastProvider,
  Coverage,
  ModelEstimate,
  ModelService,
  ModeChoice,
  PhysicsService,
  RouteSections,
  Progress,
  RouteService,
  RoadFixture,
  Services,
  SimCritical,
  SimRate,
  SimSection,
  SimTrials,
  SimulationResult,
  SimVehicleResult,
  SimSurface,
  SurfacePlace,
  SurfaceSnapshot,
  TerrainFixture,
  WeatherSnapshot,
} from "./types";

// Client for the FastAPI backend. Failures surface as errors; nothing falls back to demo data.

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
  }
}

const HOUR = 3600_000;
const POLL_MS = 800;

const unreachable = () => new ApiError("The SlopeAware backend is not reachable. Start it with uvicorn and retry.", 0, "unreachable");

async function call<T>(base: string, path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw unreachable();
  }
  const body = await response.json().catch(() => null);
  // The dev proxy answers 502-504 without a JSON body when uvicorn is not running.
  if (!response.ok && !body?.error && response.status >= 502 && response.status <= 504) throw unreachable();
  if (!response.ok) {
    const error = body?.error;
    const detail = Array.isArray(error?.details) ? `: ${error.details.map((d: { msg: string }) => d.msg).join("; ")}` : "";
    throw new ApiError(`${error?.message ?? `Request failed with HTTP ${response.status}`}${detail}`, response.status, error?.code ?? "http");
  }
  return body as T;
}

interface ApiCandidate {
  lat: number;
  lon: number;
  label: string;
  detail: string;
  source: string;
}

interface ApiRoute {
  id: string;
  coordinates: LonLat[];
  distance_m: number;
  duration_s: number;
  geodesic_m: number;
  snapped_origin: LonLat;
  snapped_destination: LonLat;
  snap_m: [number, number];
  analyzable: boolean;
  sectioned?: boolean;
  limit_reason: string | null;
  time_zone: string | null;
  source: { router: string; geocoder: string; license: string; retrieved_utc: string | null };
}

interface ApiStatus {
  id: string;
  status: "queued" | "running" | "completed" | "partial" | "failed" | "cancelled" | "timeout";
  stage: string | null;
  progress: number;
  message: string | null;
}

interface ApiResult extends ApiStatus {
  result: {
    terrain: TerrainFixture | null;
    road: RoadFixture | null;
    weather: WeatherSnapshot | null;
    surface: SurfaceSnapshot | null;
    focus: Record<string, number>;
    availability: Record<string, Record<string, unknown>>;
    errors: Record<string, string>;
    timings: Record<string, number>;
    sections?: {
      distance_m: number;
      analysed_m: number;
      mode?: RouteSections["mode"];
      analysed: { start_m: number; end_m: number; eta_utc: string; ok: boolean }[];
      basic: { start_m: number; end_m: number; failed?: boolean }[];
    };
  } | null;
}

interface ApiCoverage {
  distance_m: number;
  classes: Record<string, { label: string; m: number; share: number }>;
  sections: { start_m: number; end_m: number; class: string; label: string; reasons: string[] }[];
}

const toCoverage = (c: ApiCoverage): Coverage => ({
  distanceM: c.distance_m,
  classes: c.classes as Coverage["classes"],
  sections: c.sections.map((s) => ({ startM: s.start_m, endM: s.end_m, cls: s.class as Coverage["sections"][number]["cls"], label: s.label, reasons: s.reasons })),
});

function toSections(s: NonNullable<NonNullable<ApiResult["result"]>["sections"]>): RouteSections {
  return {
    distanceM: s.distance_m,
    analysedM: s.analysed_m,
    mode: s.mode ?? "full",
    analysed: s.analysed.map((a) => ({ startM: a.start_m, endM: a.end_m, etaUtc: a.eta_utc, ok: a.ok })),
    basic: s.basic.map((b) => ({ startM: b.start_m, endM: b.end_m, failed: !!b.failed })),
  };
}

export const placeId = (lat: number, lon: number) => `${lat.toFixed(5)},${lon.toFixed(5)}`;

function toPlace(c: ApiCandidate): Place {
  const at: LonLat = [c.lon, c.lat];
  return { id: placeId(c.lat, c.lon), name: c.label, detail: c.detail || c.source, requested: at, snapped: at, snapDistanceM: 0 };
}

const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

function toRoute(r: ApiRoute, origin: Place, destination: Place): Route {
  return {
    id: r.id,
    origin: { ...origin, snapped: r.snapped_origin, snapDistanceM: r.snap_m[0] },
    destination: { ...destination, snapped: r.snapped_destination, snapDistanceM: r.snap_m[1] },
    coordinates: r.coordinates,
    distanceAlongM: cumulativeDistance(r.coordinates),
    osrmDistanceM: r.distance_m,
    osrmDurationS: r.duration_s,
    geodesicDistanceM: r.geodesic_m,
    reversed: false,
    timeZone: r.time_zone ?? browserZone(),
    limitReason: r.analyzable ? null : r.limit_reason,
    sectioned: !!r.sectioned,
    source: { router: r.source.router, geocoder: r.source.geocoder, license: r.source.license, retrieved: r.source.retrieved_utc ?? "" },
  };
}

const LABELS: Record<string, string> = {
  terrain: "Terrain (USGS 3DEP)",
  roads: "Road attributes (OSM, VTrans in Vermont)",
  weather: "Weather (Open-Meteo, NWS)",
  surface: "Road surface estimate",
  model: "Model inputs (frozen v1.0)",
};

function statusRows(result: NonNullable<ApiResult["result"]>): DataStatus[] {
  const errors = result.errors;
  const av = result.availability;
  const weatherErrors = (av.weather?.errors ?? {}) as Record<string, string>;
  const retrieved: Record<string, string | null> = {
    terrain: result.terrain?.provenance.retrievedUtc ?? null,
    roads: result.road?.provenance.osm.retrieved_utc ?? null,
    weather: result.weather?.retrievedUtc ?? null,
    surface: result.surface?.validTimeUtc ?? null,
    model: null,
  };
  const detail: Record<string, string> = {
    terrain: av.terrain ? `${Math.round(100 * Number(av.terrain.coverage))}% of samples from the DEM, ${av.terrain.windows} windows` : "",
    roads: av.roads ? `${Math.round(100 * Number(av.roads.material_known_share))}% with known material${av.roads.vtrans_applied ? "; VTrans applied" : "; outside VTrans coverage"}` : "",
    weather: av.weather ? `${av.weather.samples} route points, ${av.weather.open_meteo_cells} Open-Meteo cells, ${av.weather.nws_cells} NWS cells` : "",
    surface: av.surface ? `${av.surface.units} weather units, ${av.surface.hours} hours` : "",
    model: av.model ? `${av.model.windows} windows of about ${(Number(av.model.window_m) / 1000).toFixed(1)} km` : "",
  };
  return Object.keys(LABELS).map((id) => {
    const failed = errors[id] ?? (id === "surface" && !result.surface ? "Needs weather" : undefined);
    const missingTiles = id === "terrain" ? Number(av.terrain?.windows_failed ?? 0) : 0;
    const partial = (id === "weather" && Object.keys(weatherErrors).length > 0) || missingTiles > 0;
    const note = id === "weather" ? Object.values(weatherErrors).join(" ") : `${missingTiles} DEM tiles listed by USGS could not be read; coarser 3DEP data filled in.`;
    return {
      id,
      label: LABELS[id],
      status: failed ? "unavailable" : partial ? "partial" : "available",
      detail: failed ?? (partial ? `${detail[id]}. ${note}` : detail[id]),
      retrievedUtc: retrieved[id],
    };
  });
}

function places(focus: Record<string, number>): SurfacePlace[] {
  const out = Object.entries(focus)
    .sort((a, b) => a[1] - b[1])
    .map(([label, at]) => ({ label: `${label}, km ${(at / 1000).toFixed(2)}`, short: label.replace("Steepest ", ""), forwardM: at, sensitivity: null }));
  return out.filter((p, i) => out.findIndex((q) => Math.abs(q.forwardM - p.forwardM) < 100) === i);
}

interface ApiScenario {
  scenario: string;
  status: ModelEstimate["results"][number]["scenarios"][number]["status"];
  lower: number | null;
  upper: number | null;
  windows: number;
  window_status: Record<string, number>;
  completeness: number;
  smoothing_spread: number;
  partial?: {
    lower: number;
    upper: number;
    covered_m: number;
    covered_share: number;
    excluded: { start_m: number; end_m: number; reasons: string[] }[];
  } | null;
  reasons: { status: ApiScenario["status"]; feature: string | null; message: string; text?: string; where: string }[];
  coverage?: ApiCoverage;
}

interface ApiSpeed {
  cruise_kmh: number;
  driver: string;
  speed_profile: string;
  distance_m: number[];
  local_kmh: number[];
  stops_m: number[];
  min_local_speed_mps: number;
  slowed_distance_ratio: number;
}

interface ApiEstimate {
  model: { name: string; version: string; sha256: string; test_mae: number; test_p95_abs_error: number; training_rows: number; used_inputs: number };
  provider: ForecastProvider;
  windows: { start_m: number; end_m: number }[];
  results: {
    vehicle: Record<string, string | number>;
    scenarios: ApiScenario[];
    maintenance_range: { lower: number | null; upper: number | null; included: string[]; excluded: string[] };
  }[];
  simulator_check: {
    route_bounds_validated: boolean;
    route_bounds_coverage: number;
    route_runs: number;
    window_mae: number;
    window_max_abs_error: number;
    ordering_agreement: number;
  };
  limitations: string[];
  inference_s: number;
  departure_utc: string;
}

function toEstimate(e: ApiEstimate): ModelEstimate {
  const v = (r: ApiEstimate["results"][number]["vehicle"]): Vehicle => ({
    vehicleType: r.vehicle_type as Vehicle["vehicleType"],
    drivetrain: r.drivetrain as Vehicle["drivetrain"],
    tireType: r.tire_type as Vehicle["tireType"],
    tractionDevice: r.traction_device as Vehicle["tractionDevice"],
    transmission: r.transmission as Vehicle["transmission"],
    speedKmh: Number(r.speed_kmh),
  });
  return {
    model: {
      name: e.model.name,
      version: e.model.version,
      sha256: e.model.sha256,
      testMae: e.model.test_mae,
      testP95AbsError: e.model.test_p95_abs_error,
      trainingRows: e.model.training_rows,
      usedInputs: e.model.used_inputs,
    },
    provider: e.provider,
    windows: e.windows.map((w) => ({ startM: w.start_m, endM: w.end_m })),
    results: e.results.map((r) => ({
      vehicle: v(r.vehicle),
      scenarios: r.scenarios.map((s) => ({
        scenario: s.scenario,
        status: s.status,
        lower: s.lower,
        upper: s.upper,
        windows: s.windows,
        windowStatus: { supported: 0, limited: 0, insufficient: 0, outside: 0, ...s.window_status },
        completeness: s.completeness,
        smoothingSpread: s.smoothing_spread,
        partial: s.partial && {
          lower: s.partial.lower,
          upper: s.partial.upper,
          coveredM: s.partial.covered_m,
          coveredShare: s.partial.covered_share,
          excluded: s.partial.excluded.map((x) => ({ startM: x.start_m, endM: x.end_m, reasons: x.reasons })),
        },
        reasons: s.reasons,
        coverage: s.coverage ? toCoverage(s.coverage) : null,
      })),
      maintenanceRange: r.maintenance_range,
    })),
    simulatorCheck: {
      routeBoundsValidated: e.simulator_check.route_bounds_validated,
      routeBoundsCoverage: e.simulator_check.route_bounds_coverage,
      routeRuns: e.simulator_check.route_runs,
      windowMae: e.simulator_check.window_mae,
      windowMaxAbsError: e.simulator_check.window_max_abs_error,
      orderingAgreement: e.simulator_check.ordering_agreement,
    },
    limitations: e.limitations,
    inferenceS: e.inference_s,
    departureUtc: e.departure_utc,
  };
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const cancelled = () => reject(new DOMException("Cancelled", "AbortError"));
    if (signal?.aborted) return cancelled();
    const t = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      cancelled();
    }, { once: true });
  });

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
      const cancel = () => void call(base, `/api/analysis/${job.id}`, { method: "DELETE" }).catch(() => undefined);
      signal?.addEventListener("abort", cancel);
      let status: ApiStatus = job;
      while (status.status === "queued" || status.status === "running") {
        onProgress({ status: status.status, stage: status.stage, progress: status.progress });
        await sleep(POLL_MS, signal);
        status = await call<ApiStatus>(base, `/api/analysis/${job.id}/status`, { signal });
      }
      signal?.removeEventListener("abort", cancel);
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
      };
    },
  };

  const model: ModelService = {
    async estimate(analysisId: string, vehicles: Vehicle[], provider: ForecastProvider) {
      const body = await call<ApiEstimate>(base, `/api/analysis/${analysisId}/estimate`, {
        method: "POST",
        body: JSON.stringify({ vehicles, provider }),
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

  const physics: PhysicsService = {
    async simulate(analysisId, vehicles, surface, trials, onProgress, signal) {
      const job = await call<ApiSimulation>(base, `/api/analysis/${analysisId}/simulate`, {
        method: "POST",
        signal,
        body: JSON.stringify({ vehicles: vehicles.map(simVehicle), surface: simSurface(surface), trials }),
      });
      const cancel = () => void call(base, `/api/simulation/${job.id}`, { method: "DELETE" }).catch(() => undefined);
      signal?.addEventListener("abort", cancel);
      let status = job;
      // A cached simulation may already be complete; its result comes with the next read.
      while (status.status === "queued" || status.status === "running" || (status.status === "completed" && !status.result)) {
        onProgress({ status: status.status, stage: status.stage, progress: status.progress, windows: status.windows });
        if (status.status !== "completed") await sleep(POLL_MS / 2, signal);
        status = await call<ApiSimulation>(base, `/api/simulation/${job.id}`, { signal });
      }
      signal?.removeEventListener("abort", cancel);
      if (status.status !== "completed" || !status.result) throw new ApiError(status.message ?? `The simulation ${status.status}.`, 500, status.status);
      return toSimulation(status);
    },
  };

  return { mode: "live", routes, data, estimates: null, model, physics };
}

interface ApiSimulation {
  id: string;
  status: string;
  stage: string | null;
  progress: number;
  message: string | null;
  windows: number;
  cached_windows: number;
  runtime_s: number | null;
  result: null | {
    physics: string;
    trials: SimTrials;
    distance_m: number;
    limitations: string[];
    results: {
      vehicle: Record<string, string | number>;
      route: Record<string, SimRate | null>;
      largest: Record<string, { value: number; start_m: number; end_m: number } | null>;
      critical: { kind: SimCritical["kind"]; rate: number; start_m: number; end_m: number; peak_m: number }[];
      length: { exceeded_m: number; share: number | null } | null;
      coverage: { simulated_m: number; share: number; sections: { start_m: number; end_m: number; status: SimSection["status"]; reasons: string[] }[] };
      windows: { start_m: number; end_m: number; status: string; reason: string | null; rate: number | null }[];
      mapped_share: number | null;
      signal_stops: number;
      compute_s: number;
    }[];
  };
}

const simVehicle = (v: Vehicle) => ({ vehicleType: v.vehicleType, drivetrain: v.drivetrain, tireType: v.tireType, tractionDevice: v.tractionDevice, transmission: v.transmission, speedKmh: v.speedKmh });

const simSurface = (s: SimSurface) =>
  s.mode === "reconstructed" ? s : { mode: "manual", condition: s.condition, depth_cm: s.depthCm, density_kg_m3: s.densityKgM3 };

function toSimulation(s: ApiSimulation): SimulationResult {
  const r = s.result!;
  const span = <T extends { start_m: number; end_m: number }>(x: T) => ({ startM: x.start_m, endM: x.end_m });
  return {
    id: s.id,
    physics: r.physics,
    trials: r.trials,
    distanceM: r.distance_m,
    limitations: r.limitations,
    windows: s.windows,
    cachedWindows: s.cached_windows,
    runtimeS: s.runtime_s ?? 0,
    results: r.results.map((v) => ({
      vehicle: {
        vehicleType: v.vehicle.vehicle_type,
        drivetrain: v.vehicle.drivetrain,
        tireType: v.vehicle.tire_type,
        tractionDevice: v.vehicle.traction_device,
        transmission: v.vehicle.transmission,
        speedKmh: Number(v.vehicle.speed_kmh),
      } as Vehicle,
      route: v.route as SimVehicleResult["route"],
      largest: Object.fromEntries(Object.entries(v.largest).map(([k, x]) => [k, x && { value: x.value, ...span(x) }])) as SimVehicleResult["largest"],
      critical: v.critical.map((c) => ({ kind: c.kind, rate: c.rate, ...span(c), peakM: c.peak_m })),
      length: v.length && { exceededM: v.length.exceeded_m, share: v.length.share },
      coverage: { simulatedM: v.coverage.simulated_m, share: v.coverage.share, sections: v.coverage.sections.map((x) => ({ ...span(x), status: x.status, reasons: x.reasons })) },
      windows: v.windows.map((w) => ({ ...span(w), status: w.status, reason: w.reason, rate: w.rate })),
      mappedShare: v.mapped_share,
      signalStops: v.signal_stops,
      computeS: v.compute_s,
    })),
  };
}
