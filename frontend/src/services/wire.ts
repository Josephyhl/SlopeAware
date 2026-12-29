// The backend's JSON and its conversion to the types of the interface.
import { cumulativeDistance } from "../lib/geo";
import type { LonLat, Material, Place, Route, Vehicle } from "../types";
import type { Applicability, Approach, ApproachSurface, Assumption, Coverage, DataStatus, Fallback, ForecastProvider, ModelEstimate, ModelReason, RoadFixture, RouteSections, SimCritical, SimRate, SimSection, SimSurface, SimTrials, SimulationResult, SimVehicleResult, SimWindow, SurfacePlace, SurfaceSnapshot, TerrainFixture, UnnamedStretch, WeatherSnapshot } from "./types";

export interface ApiCandidate {
  lat: number;
  lon: number;
  label: string;
  detail: string;
  source: string;
}

export interface ApiRoute {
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

export interface ApiStatus {
  id: string;
  status: "queued" | "running" | "completed" | "partial" | "failed" | "cancelled" | "timeout";
  stage: string | null;
  progress: number;
  message: string | null;
}

export interface ApiResult extends ApiStatus {
  result: {
    terrain: TerrainFixture | null;
    road: RoadFixture | null;
    weather: WeatherSnapshot | null;
    surface: SurfaceSnapshot | null;
    approach?: ApiApproach[] | null;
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

interface ApiSpan {
  start_m: number;
  end_m: number;
}
const span = (x: ApiSpan) => ({ startM: x.start_m, endM: x.end_m });

type ApiUnnamed = ApiSpan & Pick<UnnamedStretch, "status">;
const unnamed = (x: ApiUnnamed): UnnamedStretch => ({ ...span(x), status: x.status });

type Range = [number, number] | null;
export interface ApiApproach extends ApiSpan {
  length_m: number;
  whole_route: boolean;
  terrain: Record<"max_uphill_grade_pct" | "max_uphill_at_m" | "max_downhill_grade_pct" | "max_downhill_at_m" | "mean_abs_grade_pct" | "net_grade_pct" | "elevation_gain_m" | "elevation_loss_m", number> | null;
  curves: { at_m: number; radius_m: number; turn: string }[];
  road: {
    surfaces: { type: string; status: NonNullable<Approach["road"]>["surfaces"][number]["status"]; pavement: string | null; distance_m: number }[];
    unpaved_m: number;
    classes: { highway: string | null; service: string | null; distance_m: number }[];
    responsibility_m: Record<string, number>;
    restrictions: (ApiSpan & Pick<NonNullable<Approach["road"]>["restrictions"][number], "kind" | "value" | "source">)[];
  } | null;
  stops: { at_m: number; kind: string; grade_ahead_pct: number | null; hill_start: boolean }[];
  surface: Partial<Record<ForecastProvider, Record<string, { snow_cm: Range; ice_mm: Range; water_mm: Range; temperature_c: Range }>>> | null;
  demanding: (ApiSpan & { factors: Approach["demanding"][number]["factors"] })[];
  missing: { what: Approach["missing"][number]["what"]; distance_m: number }[];
}

const mapValues = <T, U>(o: Record<string, T>, f: (x: T) => U) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, f(v)])) as Record<string, U>;

export function toApproach(a: ApiApproach): Approach {
  const t = a.terrain;
  const state = (s: NonNullable<NonNullable<ApiApproach["surface"]>["nws"]>[string]): ApproachSurface => ({ snowCm: s.snow_cm, iceMm: s.ice_mm, waterMm: s.water_mm, temperatureC: s.temperature_c });
  return {
    ...span(a),
    lengthM: a.length_m,
    wholeRoute: a.whole_route,
    terrain: t && {
      maxUphillGradePct: t.max_uphill_grade_pct,
      maxUphillAtM: t.max_uphill_at_m,
      maxDownhillGradePct: t.max_downhill_grade_pct,
      maxDownhillAtM: t.max_downhill_at_m,
      meanAbsGradePct: t.mean_abs_grade_pct,
      netGradePct: t.net_grade_pct,
      elevationGainM: t.elevation_gain_m,
      elevationLossM: t.elevation_loss_m,
    },
    curves: a.curves.map((c) => ({ atM: c.at_m, radiusM: c.radius_m, turn: c.turn })),
    road: a.road && {
      surfaces: a.road.surfaces.map((s) => ({ type: s.type, status: s.status, pavement: s.pavement, distanceM: s.distance_m })),
      unpavedM: a.road.unpaved_m,
      classes: a.road.classes.map((c) => ({ highway: c.highway, service: c.service, distanceM: c.distance_m })),
      responsibilityM: a.road.responsibility_m,
      restrictions: a.road.restrictions.map((r) => ({ ...span(r), kind: r.kind, value: r.value, source: r.source })),
    },
    stops: a.stops.map((s) => ({ atM: s.at_m, kind: s.kind, gradeAheadPct: s.grade_ahead_pct, hillStart: s.hill_start })),
    surface: a.surface && mapValues(a.surface, (runs) => mapValues(runs, state)),
    demanding: a.demanding.map((d) => ({ ...span(d), factors: d.factors })),
    missing: a.missing.map((m) => ({ what: m.what, distanceM: m.distance_m })),
  };
}

interface ApiCoverage {
  distance_m: number;
  classes: Record<string, { label: string; m: number; share: number }>;
  sections: { start_m: number; end_m: number; class: string; label: string; reasons: string[] }[];
}

const toCoverage = (c: ApiCoverage): Coverage => ({
  distanceM: c.distance_m,
  classes: c.classes as Coverage["classes"],
  sections: c.sections.map((s) => ({ ...span(s), cls: s.class as Coverage["sections"][number]["cls"], label: s.label, reasons: s.reasons })),
});

export function toSections(s: NonNullable<NonNullable<ApiResult["result"]>["sections"]>): RouteSections {
  return {
    distanceM: s.distance_m,
    analysedM: s.analysed_m,
    mode: s.mode ?? "full",
    analysed: s.analysed.map((a) => ({ startM: a.start_m, endM: a.end_m, etaUtc: a.eta_utc, ok: a.ok })),
    basic: s.basic.map((b) => ({ startM: b.start_m, endM: b.end_m, failed: !!b.failed })),
  };
}

export const placeId = (lat: number, lon: number) => `${lat.toFixed(5)},${lon.toFixed(5)}`;

export function toPlace(c: ApiCandidate): Place {
  const at: LonLat = [c.lon, c.lat];
  return { id: placeId(c.lat, c.lon), name: c.label, detail: c.detail || c.source, requested: at, snapped: at, snapDistanceM: 0 };
}

const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

export function toRoute(r: ApiRoute, origin: Place, destination: Place): Route {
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

export function statusRows(result: NonNullable<ApiResult["result"]>): DataStatus[] {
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

export function places(focus: Record<string, number>): SurfacePlace[] {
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
  reasons: ModelReason[];
  coverage?: ApiCoverage;
  /** `reasons` are positions in the scenario's own list. */
  window_values?: (ApiSpan & { status: ApiScenario["status"]; value: number | null; reasons: number[] })[];
}

interface ApiAssumption extends ApiSpan {
  material: Assumption["material"];
  maintenance: string | null;
}
export const simAssumption = (a: Assumption): ApiAssumption => ({ start_m: a.startM, end_m: a.endM, material: a.material, maintenance: a.maintenance });

export interface ApiSpeed {
  cruise_kmh: number;
  driver: string;
  speed_profile: string;
  distance_m: number[];
  local_kmh: number[];
  stops_m: number[];
  min_local_speed_mps: number;
  slowed_distance_ratio: number;
}

export interface ApiEstimate {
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
  comparison?: {
    scenario: string;
    compared_m: number;
    compared_share: number;
    values: { lower: number; upper: number; status: Applicability }[];
    excluded: (ApiSpan & { reasons: string[] })[];
  }[];
  assumptions?: ApiAssumption[];
  unspecified_unpaved?: ApiUnnamed[];
}

export function toEstimate(e: ApiEstimate): ModelEstimate {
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
    windows: e.windows.map(span),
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
          excluded: s.partial.excluded.map((x) => ({ ...span(x), reasons: x.reasons })),
        },
        reasons: s.reasons,
        coverage: s.coverage ? toCoverage(s.coverage) : null,
        windowValues: (s.window_values ?? []).map((w) => ({ ...span(w), status: w.status, value: w.value, reasons: w.reasons.map((i) => s.reasons[i]) })),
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
    comparison: (e.comparison ?? []).map((c) => ({
      scenario: c.scenario,
      comparedM: c.compared_m,
      comparedShare: c.compared_share,
      values: c.values,
      excluded: c.excluded.map((x) => ({ ...span(x), reasons: x.reasons })),
    })),
    assumed: (e.assumptions ?? []).map((a) => ({ ...span(a), material: a.material, maintenance: a.maintenance })),
    unspecifiedUnpaved: (e.unspecified_unpaved ?? []).map(unnamed),
  };
}

interface ApiSimWindow extends ApiSpan {
  status: string;
  reason: string | null;
  rate: number | null;
  low?: number | null;
  high?: number | null;
  text?: string | null;
}
const simWindow = (w: ApiSimWindow): SimWindow => ({ ...span(w), status: w.status, reason: w.reason, rate: w.rate, low: w.low ?? null, high: w.high ?? null, text: w.text ?? null });

export interface ApiSimulation {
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
      windows: ApiSimWindow[];
      mapped_share: number | null;
      signal_stops: number;
      compute_s: number;
    }[];
    /** Only when the simulation was asked for what the model cannot judge. */
    coverage?: ApiCoverage;
    conditional?: (ApiUnnamed & { scenarios: { material: Material; model: { status: Applicability; value: number | null; reasons: { cause: string; text: string }[] }; physics: ApiSimWindow | null }[] })[];
    not_run?: { windows: number; distance_m: number };
  };
}

export const simVehicle = (v: Vehicle) => ({ vehicleType: v.vehicleType, drivetrain: v.drivetrain, tireType: v.tireType, tractionDevice: v.tractionDevice, transmission: v.transmission, speedKmh: v.speedKmh });

export const simSurface = (s: SimSurface) =>
  s.mode === "reconstructed" ? s : { mode: "manual", condition: s.condition, depth_cm: s.depthCm, density_kg_m3: s.densityKgM3 };

export function toSimulation(s: ApiSimulation): SimulationResult {
  const r = s.result!;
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
      windows: v.windows.map(simWindow),
      mappedShare: v.mapped_share,
      signalStops: v.signal_stops,
      computeS: v.compute_s,
    })),
  };
}

export function toFallback(s: ApiSimulation): Fallback {
  const r = s.result!;
  return {
    coverage: toCoverage(r.coverage!),
    windows: r.results[0].windows.map(simWindow),
    conditional: (r.conditional ?? []).map((c) => ({
      ...unnamed(c),
      scenarios: c.scenarios.map((x) => ({
        material: x.material,
        model: { status: x.model.status, value: x.model.value, reasons: x.model.reasons.map((y) => y.text) },
        physics: x.physics && simWindow(x.physics),
      })),
    })),
    notRun: { windows: r.not_run?.windows ?? 0, distanceM: r.not_run?.distance_m ?? 0 },
  };
}
