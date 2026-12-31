import type {
  Conditions,
  ExceedanceEstimate,
  LonLat,
  Material,
  Place,
  Route,
  Vehicle,
} from "../types";

/** Shapes shared by the offline Stowe demo and the FastAPI backend. */

export interface RouteService {
  /** Places offered before any search. The demo has only the two Phase 9A endpoints. */
  places(): Place[];
  /** Full address search on Enter (live mode only). */
  search?(query: string): Promise<Place[]>;
  /** Suggestions while typing (live mode only), nearest to `near` first; called after a pause, not per keystroke. */
  suggest?(query: string, near: LonLat | null, signal?: AbortSignal): Promise<Place[]>;
  /** Driving routes from origin to destination, best first. */
  getRoutes(origin: Place, destination: Place): Promise<Route[]>;
}

export interface ElevationSample {
  distanceM: number;
  elevationM: number;
}

export interface TerrainSample extends ElevationSample {
  /** Bilinear DEM value before spike and bridge correction and smoothing. */
  rawElevationM: number;
  /** Signed: positive climbs in the direction of travel. */
  gradePct: number;
  /** Reliable turning radius, positive for left turns; null on straights or unclear geometry. */
  radiusM: number | null;
  structure: boolean;
}

export interface StructureSpan {
  startM: number;
  endM: number;
  kind: string;
  source: string;
  name?: string;
}

export interface DemDataset {
  title: string;
  product: string;
  acquisition_start: string;
  acquisition_end: string;
  vertical_datum: string;
  crs: string;
  nominal_resolution_m: number;
  points: number;
  url: string;
}

export interface TerrainProvenance {
  provider: string;
  datasets: DemDataset[];
  retrievedUtc: string | null;
  interpolation: string;
  sampleSpacingM: number;
  smoothingSigmaM: number;
  gradeWindowM: number;
  spikeSamples: number;
  structureSource: string;
  crossCheck2014P95M: number | null;
}

export interface TerrainProfile {
  samples: TerrainSample[];
  structures: StructureSpan[];
  provenance: TerrainProvenance;
}

/** Processed terrain as written by scripts/routes/real_terrain.py or the backend. */
export interface TerrainFixture {
  distanceM: number[];
  elevationM: number[];
  rawElevationM: number[];
  gradePct: number[];
  radiusM: (number | null)[];
  structures: { start_m: number; end_m: number; kind: string; source: string; name?: string }[];
  provenance: TerrainProvenance;
}

export type Confidence = "high" | "medium" | "low" | "none";

/** Observed or inferred road facts for one route interval. Null means no source had a value. */
export interface RoadAttributes {
  startM: number;
  endM: number;
  osmWay: string | null;
  osmConfidence: Confidence;
  vtransConfidence: Confidence;
  highway: string | null;
  name: string | null;
  ref: string | null;
  material: Material;
  materialSource: string;
  pavement: "paved" | "unpaved" | "unknown";
  /** What the source calls the surface: a material, earth, rock, only "paved" or "unpaved", or "unknown". */
  surfaceType: string;
  surfaceStatus: "confirmed" | "inferred" | "unknown";
  /** The original values: the OSM surface tag, the VTrans surface type and the OSM track grade. */
  surfaceTag: string | null;
  vtransSurface: string | null;
  tracktype: string | null;
  smoothness: string | null;
  lanes: number | null;
  speedLimitMph: number | null;
  speedLimitSource: string;
  vtransSpeedLimitMph: number | null;
  access: string | null;
  accessSource: string;
  hgv: string | null;
  maxlengthM: number | null;
  oneway: string | null;
  /** OSM's kind of service road, such as "driveway". */
  service: string | null;
  bridge: boolean;
  conditionalRestrictions: { key: string; value: string; condition: string; seasonal: boolean }[];
  jurisdiction: string;
  winter: {
    responsibility: string;
    /** Whether a published policy covers the road; never evidence that it was plowed. */
    policy: boolean | null;
    policySource: string;
    policyBasis: string;
    /** VTrans corridor priority (1 highest) read from the Snow and Ice Plan map. */
    snowPriority: number | null;
    snowPriorityLabel: string | null;
    snowPriorityConfidence: string | null;
    seasonalClosure: boolean | null;
    /** UTC time, to ten minutes, when a VTrans plow truck drove here in the route's direction shortly before the trip. */
    plowTruckAt: string | null;
  };
}

export interface RoadControl {
  node: string;
  kind: string;
  atM: number;
  direction: string | null;
  applies: boolean | null;
}

export interface RoadData {
  intervals: RoadAttributes[];
  controls: RoadControl[];
  provenance: {
    osm: { source: string; data_timestamp: string | null; retrieved_utc: string | null };
    /** `applied` is false outside Vermont, where VTrans has no data. */
    vtrans: { source: string; url: string; retrieved_utc: string | null; applied?: boolean };
    /** The live map of plow trucks, if it was read. */
    plow_trucks?: { source: string; url: string; retrieved_utc: string | null } | null;
    winter_policy: string | null;
    snow_priority: {
      source: string;
      document?: string;
      page?: number;
      scale?: string;
      method?: string;
      note: string;
      routes: Record<string, { priority: number; label: string; level_of_service: string; confidence: string }>;
    } | null;
    unavailable: Record<string, string>;
  };
  coverage: Record<string, Record<string, number>>;
  matchQuality: Record<"osm" | "vtrans", Record<Confidence, number>>;
}

/** Road attributes as written by scripts/routes/real_road_attributes.py or the backend. */
export interface RoadFixture {
  intervals: (Record<string, unknown> & { winter: Record<string, unknown> })[];
  controls: { osm_node: string; kind: string; at_m: number; direction: string | null; applies_to_travel_direction: boolean | null }[];
  provenance: RoadData["provenance"];
  coverage: RoadData["coverage"];
  matchQuality: RoadData["matchQuality"];
}


type Series = (number | null)[];

export interface WeatherIndicators {
  analysis_time_utc: string;
  history_hours: number;
  hours_since_snowfall: number | null;
  snowfall_seen_in_history: boolean;
  freezing_degree_hours: number | null;
  thawing_degree_hours: number | null;
  freeze_thaw_cycle_count: number | null;
  rain_then_freeze: boolean | null;
  rainfall_before_freezing_mm: number | null;
  min_temperature_c: number | null;
  max_temperature_c: number | null;
  snow_depth_cm: number | null;
  [key: string]: unknown;
}

export interface WeatherLocation {
  label: string;
  distanceM: number;
  roadElevationM: number;
  nwsGrid: string;
  nwsElevationM: number | null;
  openMeteoCell: [number, number];
  openMeteoElevationM: number;
  openMeteo: { temperatureC: Series; snowfallCm: Series; rainMm: Series; precipitationMm: Series; snowDepthCm: Series; windGustMps: Series; type: string[] };
  nws: { temperatureC: Series; snowfallCm: Series; precipitationMm: Series; iceMm: Series; windGustMps: Series; visibilityM: Series; type: string[] };
  indicators: WeatherIndicators;
}

export interface WeatherEvent {
  id: string;
  title: string;
  analysisLocal: string;
  indicators: (WeatherIndicators & { location: string; source: string; grid_elevation_m?: number })[];
  dailyComparison: Record<string, string | number | null>[];
}

/** Exported snapshot from scripts/routes/real_weather.py; not live data. */
export interface WeatherSnapshot {
  validTimeUtc: string;
  retrievedUtc: string;
  timezone: string | null;
  hours: string[];
  historyHours: number;
  forecastHours: number;
  locations: WeatherLocation[];
  station: {
    id: string;
    name: string;
    lat: number;
    lon: number;
    elevation_m: number | null;
    temperatureC: Series;
    precipitationMm: Series;
    latest: { timeUtc: string; temperatureC: number | null; dewPointC: number | null; relativeHumidityPct: number | null; windSpeedMps: number | null; windGustMps: number | null; windDirectionDeg: number | null; visibilityM: number | null; type: string } | null;
    indicators: WeatherIndicators;
  } | null;
  sources: { name: string; kind: string; resolution: string; issuedUtc: string | null; note: string }[];
  events: WeatherEvent[];
}

export interface LocationWeather {
  label: string;
  /** Along the route in the direction of travel. */
  distanceM: number;
  roadElevationM: number;
  nwsElevationM: number | null;
  openMeteoElevationM: number;
  nwsTemperatureC: number | null;
  openMeteoTemperatureC: number | null;
  snowfall6hCm: number | null;
  precipitationType: string;
}

export interface DepartureWeather {
  departureUtc: string;
  hourIndex: number;
  /** "history" hours are model analyses before the snapshot time, "forecast" hours after it. */
  kind: "history" | "forecast";
  locations: LocationWeather[];
  conditions: Conditions;
}



export const SURFACE_CONDITIONS = ["dry", "wet", "fresh_snow", "packed_snow", "ice", "slush", "mixed", "unknown"] as const;
export type SurfaceCondition = (typeof SURFACE_CONDITIONS)[number];
export const MAINTENANCE = ["unknown", "typical", "none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h", "plowed_salted_1h", "custom"] as const;
/** An assumption unless "custom" lists events whose source is "record"; none exist for this route yet. */
export type Maintenance = (typeof MAINTENANCE)[number];
/** What "typical" maintenance means for one road; "seen" ones have the hours since a plow truck drove by. */
export type Treatment = "none" | "plowed" | "salted" | `${"plowed" | "salted"}_seen_${number}h`;
export type Jurisdiction = "state" | "municipal" | "private" | "unknown";
export type MaintenanceAssumptions = Record<Jurisdiction, Maintenance>;
export type ForecastProvider = "open_meteo" | "nws";

/** Single-layer model estimate at one point. "unknown" maintenance carries the scenario range. */
export interface SurfaceEstimate {
  snowCm: number | null;
  iceMm: number | null;
  waterMm: number | null;
  condition: SurfaceCondition;
  snowRange: [number, number] | null;
  iceRange: [number, number] | null;
  /** Conditions reached under any maintenance scenario, for "unknown". */
  conditions: SurfaceCondition[];
  maintenance: Maintenance;
  jurisdiction: Jurisdiction;
  status: "estimated" | "insufficient_history" | "unknown_material" | "missing_weather" | "not_analysed";
  unit: number;
}

export interface SurfaceForecast {
  samples: SurfaceEstimate[];
  provider: ForecastProvider;
  hourIndex: number;
}

type RunSeries = { snowCm: (number | null)[]; iceMm: (number | null)[]; waterMm: (number | null)[]; condition: number[] };

/** Exported by scripts/routes/real_surface.py from the same snapshot as the weather. */
export interface SurfaceSnapshot {
  validTimeUtc: string;
  hours: string[];
  minHistoryHours: number;
  plowHours: number[];
  /** Events behind the "custom" run, from data/maintenance/stowe_custom_events.csv. */
  customEvents: { timeUtc: string; action: string; source: "record" | "assumed"; note: string }[];
  conditions: SurfaceCondition[];
  units: { id: number; openMeteoCell: [number, number]; nwsGrid: string; openMeteoElevationM: number; nwsElevationM: number | null; samples: string[]; nwsForecast?: boolean }[];
  /** `unit` −1: not analysed in this mode. `hour`: the section's arrival hour on long routes. */
  intervals: { startM: number; endM: number; unit: number; bridge: boolean; hour?: number | null; treatment?: Treatment | null }[];
  runs: Record<string, Record<ForecastProvider, Record<string, RunSeries>>>;
  sensitivity: SensitivityRow[];
  events: SensitivityRow[];
  /** Offline study extras; null in live analyses. */
  readiness: { trainRows: number; counts: Record<string, number>; outOfDistribution: string[]; missing: string[] } | null;
  audit: Record<string, { hours: number; snow_to_liquid_ratio: number; max_abs_residual_mm: number; snow_capped_hours: number }> | null;
  temperatureRmseC: number | null;
  snowfallFactors: [number, number] | null;
}

export interface SensitivityRow {
  experiment: string;
  location: string;
  group: string;
  variant: string;
  time_utc: string;
  note: string | null;
  snow_depth_cm: number | null;
  ice_thickness_mm: number | null;
  liquid_water_mm: number | null;
  condition: SurfaceCondition;
  status: string;
}


/** A few of the 84 v1.0 model inputs, enough for the demo heuristic and the factor list. */
export interface RouteFeatures {
  totalDistanceM: number;
  maxUphillGradePct: number;
  maxDownhillGradePct: number;
  snowCoveredRatio: number;
  icyRatio: number;
  steepIceDistanceM: number;
  steepSnowDistanceM: number;
  unplowedRatio: number;
  snowDepthCm: number;
}

export interface EstimateService {
  estimate(features: RouteFeatures, vehicle: Vehicle): Promise<ExceedanceEstimate>;
}

/** A place on the route used for the surface timeline and comparison. */
export interface SurfacePlace {
  label: string;
  short: string;
  /** Distance in the direction the data were computed. */
  forwardM: number;
  /** Location name in the sensitivity table, where the offline study has one. */
  sensitivity: string | null;
}

export interface DataStatus {
  id: string;
  label: string;
  status: "available" | "partial" | "unavailable";
  detail: string;
  retrievedUtc: string | null;
}

/** Everything one analysis needs, in the layout of the Stowe fixtures. */
export interface Bundle {
  source: "demo" | "live";
  analysisId: string | null;
  timeZone: string;
  terrain: TerrainFixture;
  road: RoadFixture | null;
  weather: WeatherSnapshot | null;
  surface: SurfaceSnapshot | null;
  places: SurfacePlace[];
  status: DataStatus[];
  errors: Record<string, string>;
  timings: Record<string, number> | null;
  /** Live analyses: which stretches had a full analysis and which only basic terrain. */
  sections?: RouteSections | null;
  /** Live analyses: the last 1, 3 and 5 km, or the whole route where it is shorter. */
  approach?: Approach[] | null;
}

/** The last stretch before the destination, summarised by the backend from the full 5 m profile. */
export interface Approach {
  lengthM: number;
  startM: number;
  endM: number;
  wholeRoute: boolean;
  terrain: {
    maxUphillGradePct: number;
    maxUphillAtM: number;
    maxDownhillGradePct: number;
    maxDownhillAtM: number;
    meanAbsGradePct: number;
    netGradePct: number;
    elevationGainM: number;
    elevationLossM: number;
  } | null;
  curves: { atM: number; radiusM: number; turn: string }[];
  road: {
    surfaces: { type: string; status: RoadAttributes["surfaceStatus"]; pavement: string | null; distanceM: number }[];
    unpavedM: number;
    /** Road classes, with OSM's kind of service road such as "driveway". */
    classes: { highway: string | null; service: string | null; distanceM: number }[];
    responsibilityM: Record<string, number>;
    restrictions: { kind: "private" | "seasonal_closure" | "conditional"; value: string | null; source: string | null; startM: number; endM: number }[];
  } | null;
  stops: { atM: number; kind: string; gradeAheadPct: number | null; hillStart: boolean }[];
  /** Range of the reconstructed surface at arrival, per provider and maintenance scenario. */
  surface: Partial<Record<ForecastProvider, Record<string, ApproachSurface>>> | null;
  demanding: { startM: number; endM: number; factors: { kind: "steep_uphill" | "steep_downhill" | "sharp_curve" | "surface" | "hill_start"; value: number | string | null; turn?: string }[] }[];
  missing: { what: "elevation" | "road" | "material" | "surface_state" | "winter_policy"; distanceM: number }[];
}

export interface ApproachSurface {
  snowCm: [number, number] | null;
  iceMm: [number, number] | null;
  waterMm: [number, number] | null;
  temperatureC: [number, number] | null;
}

export type AnalysisMode = "full" | "mountain" | "last_mile";
export const LAST_MILE_KM = [1, 3, 5, 10] as const;
export type LastMileKm = (typeof LAST_MILE_KM)[number];
export interface ModeChoice {
  mode: AnalysisMode;
  lastMileKm: LastMileKm;
}

export interface RouteSections {
  distanceM: number;
  analysedM: number;
  mode: AnalysisMode;
  analysed: { startM: number; endM: number; etaUtc: string; ok: boolean }[];
  /** Stretches with terrain at most; `failed` when the full analysis was tried and a data service failed. */
  basic: { startM: number; endM: number; failed?: boolean }[];
}

export type CoverageClass = "supported" | "limited" | "physics" | "conditional" | "outside" | "insufficient" | "basic";
export interface Coverage {
  distanceM: number;
  classes: Record<CoverageClass, { label: string; m: number; share: number }>;
  sections: { startM: number; endM: number; cls: CoverageClass; label: string; reasons: string[] }[];
}

export interface CustomEventInput {
  timeUtc: string;
  action: "plowing" | "salting" | "sanding";
  note: string;
}

export interface Progress {
  status: string;
  stage: string | null;
  progress: number;
}

export interface DataService {
  /** Departures the service can analyse for this route, in UTC milliseconds. */
  window(route: Route | null): { minUtc: number; maxUtc: number; note: string };
  prepare(route: Route, departureUtc: string, events: CustomEventInput[], onProgress: (p: Progress) => void, signal?: AbortSignal, mode?: ModeChoice): Promise<Bundle>;
}

export type Applicability = "supported" | "limited" | "insufficient" | "outside";

export interface ModelReason {
  status: Applicability;
  feature: string | null;
  message: string;
  /** The message in plain words, from the backend. */
  text?: string;
  /** What the reason is about, to group the reasons of many windows. */
  cause?: string;
  where: string;
}

/** The model's answer for one window, or why it has none. */
export interface ModelWindow {
  startM: number;
  endM: number;
  status: Applicability;
  value: number | null;
  reasons: ModelReason[];
}

/** A material or maintenance state the user takes for true on one stretch. Source data stays as it is. */
export interface Assumption {
  startM: number;
  endM: number;
  material: Material | null;
  maintenance: string | null;
}

export interface ModelScenario {
  scenario: string;
  status: Applicability;
  /** Largest window value and capped sum of window values: diagnostics, not a route interval. */
  lower: number | null;
  upper: number | null;
  windows: number;
  windowStatus: Record<Applicability, number>;
  completeness: number;
  smoothingSpread: number;
  /** Bounds over supported windows only, when other windows stop the route estimate. */
  partial?: ModelPartial | null;
  reasons: ModelReason[];
  coverage?: Coverage | null;
  windowValues: ModelWindow[];
}

/** Every vehicle's largest window value on the road where all of them have one. */
export interface CommonCoverage {
  scenario: string;
  comparedM: number;
  comparedShare: number;
  /** One per vehicle, in the order of the request; empty when no window is shared. */
  values: { lower: number; upper: number; status: Applicability }[];
  excluded: { startM: number; endM: number; reasons: string[] }[];
}

export interface ModelPartial {
  lower: number;
  upper: number;
  coveredM: number;
  coveredShare: number;
  excluded: { startM: number; endM: number; reasons: string[] }[];
}

export interface ModelResult {
  vehicle: Vehicle;
  scenarios: ModelScenario[];
  maintenanceRange: { lower: number | null; upper: number | null; included: string[]; excluded: string[] };
}

/** Frozen v1.0 model output for one analysis: simulator exceedance, never a crash probability. */
export interface ModelEstimate {
  model: { name: string; version: string; sha256: string; testMae: number; testP95AbsError: number; trainingRows: number; usedInputs: number };
  provider: ForecastProvider;
  windows: { startM: number; endM: number }[];
  results: ModelResult[];
  /** Phase 10B simulator check: route bounds are diagnostics until validated. */
  simulatorCheck: SimulatorCheck;
  limitations: string[];
  inferenceS: number;
  departureUtc: string;
  /** Only with several vehicles. */
  comparison: CommonCoverage[];
  /** Where the request's assumptions took effect. */
  assumed: Assumption[];
  unspecifiedUnpaved: UnnamedStretch[];
}

export interface SimulatorCheck {
  routeBoundsValidated: boolean;
  routeBoundsCoverage: number;
  routeRuns: number;
  windowMae: number;
  windowMaxAbsError: number;
  orderingAgreement: number;
}

/** constant: the requested speed everywhere, as v1.0 was trained; dynamic: geometry-adjusted. */
export type SpeedMode = "constant" | "dynamic";

/** The modelled driver's assumed speed along the route: a simulation input, not advice. */
export interface SpeedProfile {
  cruiseKmh: number;
  driver: string;
  version: string;
  distanceM: number[];
  localKmh: number[];
  stopsM: number[];
  minLocalKmh: number;
  slowedShare: number;
}

export interface ModelService {
  estimate(analysisId: string, vehicles: Vehicle[], provider: ForecastProvider, assumptions?: Assumption[]): Promise<ModelEstimate>;
  speedProfile?(analysisId: string, cruiseKmh: number): Promise<SpeedProfile>;
}

/* ---- Experimental phys-exp2 physics simulator (Phase 10C.6E), the default since Phase 13.7 ---- */

/** What judges the route: the simulator, or the frozen model with the simulator where it has no value. */
export type Engine = "physics" | "ml";

export type SimCondition = "dry" | "wet" | "fresh_snow" | "packed_snow" | "ice" | "wet_ice" | "slush";
export type SimDensity = "light" | "typical" | "dense";
export type SimSurface =
  | { mode: "reconstructed"; scenario: string; provider: ForecastProvider; density: SimDensity }
  | { mode: "manual"; condition: SimCondition; depthCm: number; densityKgM3: number };
export type SimCategory = "traction" | "braking" | "cornering" | "combined" | "hill_start" | "clearance" | "no_finite_stop" | "route";

/** The share of cases over a limit, null where too few can be decided; `minimum` counts only
 *  those that certainly are. */
export interface SimRate {
  rate: number | null;
  minimum: number | null;
  applicable: boolean;
}

export interface SimCritical {
  kind: "traction" | "braking" | "cornering" | "combined" | "hill_start";
  rate: number;
  startM: number;
  endM: number;
  peakM: number;
}

export interface SimSection {
  startM: number;
  endM: number;
  status: "simulated" | "unsupported";
  reasons: string[];
}

/** The simulator's answer for one window: a rate, or what limits it. */
export interface SimWindow {
  startM: number;
  endM: number;
  status: string;
  reason: string | null;
  rate: number | null;
  text: string | null;
}

/** What the simulator says by stretch, everywhere or where the model has no estimate. Its rates never mix with model values. */
export interface Fallback {
  /** The route by the method that can judge it. */
  coverage: Coverage;
  windows: SimWindow[];
  /** Unpaved roads and driveways without a named material, under each material they could have. */
  conditional: ConditionalStretch[];
}

/** Road whose material no source names, and how certain it is that it is unpaved: "unknown" for a driveway. */
export interface UnnamedStretch {
  startM: number;
  endM: number;
  status: "confirmed" | "inferred" | "unknown";
}

export interface ConditionalStretch extends UnnamedStretch {
  /** `model` is null when only the simulator was asked. */
  scenarios: { material: Material; model: { status: Applicability; value: number | null; reasons: string[] } | null; physics: SimWindow | null }[];
}

export interface SimVehicleResult {
  vehicle: Vehicle;
  route: Record<SimCategory, SimRate | null>;
  largest: Record<SimCategory, { value: number; startM: number; endM: number } | null>;
  critical: SimCritical[];
  /** Expected simulated distance over any limit, or the least it can be, and its share of the simulated road. */
  length: { exceededM: number; share: number; atLeast: boolean } | null;
  coverage: { simulatedM: number; share: number; sections: SimSection[] };
  windows: SimWindow[];
  mappedShare: number | null;
  lights: number;
  computeS: number;
}

export interface SimulationResult {
  id: string;
  physics: string;
  distanceM: number;
  results: SimVehicleResult[];
  /** The route by stretch, for the first vehicle. */
  stretches: Fallback;
  limitations: string[];
  windows: number;
  runtimeS: number;
}

export interface SimProgress {
  status: string;
  stage: string | null;
  progress: number;
  windows: number;
}

export interface PhysicsService {
  simulate(analysisId: string, vehicles: Vehicle[], surface: SimSurface, onProgress: (p: SimProgress) => void, signal?: AbortSignal, assumptions?: Assumption[]): Promise<SimulationResult>;
  /** Simulates only what the model cannot judge. */
  withoutEstimate?(analysisId: string, vehicle: Vehicle, scenario: string, provider: ForecastProvider, assumptions: Assumption[], signal?: AbortSignal): Promise<Fallback>;
}

export interface Services {
  mode: "demo" | "live";
  routes: RouteService;
  data: DataService;
  /** The hand-written demo heuristic; null in live mode. */
  estimates: EstimateService | null;
  /** The frozen v1.0 model through the backend; null in the offline demo. */
  model: ModelService | null;
  /** Experimental phys-exp2 simulator through the backend; absent in the offline demo. */
  physics?: PhysicsService | null;
}
