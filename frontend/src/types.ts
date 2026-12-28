import type { Category, RoadOverlayId } from "./lib/road";
import type {
  Bundle,
  DepartureWeather,
  ForecastProvider,
  Jurisdiction,
  Maintenance,
  MaintenanceAssumptions,
  RoadAttributes,
  RoadControl,
  RoadData,
  RouteFeatures,
  StructureSpan,
  SurfaceCondition,
  SurfaceEstimate,
  TerrainProvenance,
} from "./services/types";

export type RoadOverlay = RoadOverlayId;
export type CategoryShare = Category & { share: number };

export type LonLat = [number, number];

export type VehicleType = "sedan" | "hatchback" | "crossover" | "suv" | "pickup" | "van";
export type Drivetrain = "fwd" | "rwd" | "awd" | "four_wd";
export type TireType = "summer" | "all_season" | "all_weather" | "winter" | "studded_winter";
export type TractionDevice = "none" | "snow_socks" | "snow_chains";
export type Transmission = "automatic" | "manual";

/** Transmission and speed are model inputs; the speed is an assumed steady speed, not a limit. */
export interface Vehicle {
  vehicleType: VehicleType;
  drivetrain: Drivetrain;
  tireType: TireType;
  tractionDevice: TractionDevice;
  transmission: Transmission;
  speedKmh: number;
}

export interface Place {
  id: string;
  name: string;
  detail: string;
  requested: LonLat;
  snapped: LonLat;
  snapDistanceM: number;
}

/** Real OSRM route from Phase 9A, optionally reversed. */
export interface Route {
  id: string;
  origin: Place;
  destination: Place;
  coordinates: LonLat[];
  distanceAlongM: number[];
  osrmDistanceM: number;
  osrmDurationS: number;
  geodesicDistanceM: number;
  /** Demo only: the Stowe fixtures mirrored for the return trip. Live routes are real both ways. */
  reversed: boolean;
  timeZone: string;
  /** Set when the backend refuses to analyse the route, e.g. beyond the length limit. */
  limitReason?: string | null;
  /** Longer than one analysis: the backend works through it in sections. */
  sectioned?: boolean;
  source: { router: string; geocoder: string; license: string; retrieved: string };
}

/** Elevation, grade and radius are processed USGS 3DEP data; the surface is a model estimate. */
export interface ProfileSample {
  distanceM: number;
  elevationM: number;
  rawElevationM: number;
  gradePct: number;
  radiusM: number | null;
  structure: boolean;
  surface: SurfaceEstimate;
}

export type Severity = "low" | "moderate" | "high";
export const MATERIALS = ["asphalt", "concrete", "paving_stones", "gravel", "compacted", "fine_gravel", "dirt", "ground", "sand", "unknown"] as const;
export type Material = (typeof MATERIALS)[number];

export interface Segment {
  id: number;
  startM: number;
  endM: number;
  coordinates: LonLat[];
  maxGradePct: number;
  /** Net rise over run of the segment, in the direction of travel. */
  meanGradePct: number;
  startElevationM: number;
  endElevationM: number;
  minRadiusM: number | null;
  bridge: boolean;
  /** Length shares with estimated snow or ice; upper ends under unknown maintenance. */
  snowCoverage: number;
  iceCoverage: number;
  unknownSurfaceShare: number;
  /** Largest known estimate in the segment; null if nothing is known. */
  snowCm: number | null;
  iceMm: number | null;
  snowRange: [number, number] | null;
  iceRange: [number, number] | null;
  conditions: SurfaceCondition[];
  maintenance: Maintenance;
  jurisdiction: Jurisdiction;
  /** Real OSM/VTrans attributes of the interval covering most of the segment. */
  road: RoadAttributes;
  /** Distinct materials within the segment, in order of travel. */
  materials: Material[];
  controls: RoadControl[];
  score: number;
  severity: Severity;
}

/** Real weather at departure from the exported snapshot; null where the sources have no value. */
export interface Conditions {
  airTemperatureC: number | null;
  snowDepthCm: number | null;
  snowfallLast6hCm: number | null;
  description: string;
  kind: "history" | "forecast";
  validTimeUtc: string;
}

export interface Factor {
  label: string;
  detail: string;
  weight: number;
}

/**
 * Route-level exceedance estimate. In demo mode `source` is "demo_heuristic": a hand-written
 * formula, not the v1.0 model. Even the model only estimates the share of synthetic simulator
 * trials that exceed a vehicle limit; it is not a probability of a crash.
 */
export interface ExceedanceEstimate {
  value: number;
  source: "demo_heuristic" | "model_v1";
  factors: Factor[];
}

export interface RouteAnalysis {
  route: Route;
  departure: string;
  vehicle: Vehicle;
  profile: ProfileSample[];
  segments: Segment[];
  conditions: Conditions;
  weather: DepartureWeather;
  summary: {
    maxUphillGradePct: number;
    maxDownhillGradePct: number;
    elevationGainM: number;
    elevationLossM: number;
    minElevationM: number;
    maxElevationM: number;
    netGradePct: number;
    sharpestCurve: { radiusM: number; atM: number } | null;
    snowCoverage: number;
    iceCoverage: number;
    unknownSurfaceShare: number;
    maxSnowCm: number | null;
    maxIceMm: number | null;
    /** Length share of each real road category, per map overlay. */
    roadShare: Record<RoadOverlay, CategoryShare[]>;
    maintenanceShare: { jurisdiction: Jurisdiction; maintenance: Maintenance; share: number }[];
  };
  features: RouteFeatures;
  /** Demo heuristic only; null in live analyses. */
  estimate: ExceedanceEstimate | null;
  bundle: Bundle;
  terrain: { provenance: TerrainProvenance; structures: StructureSpan[] };
  road: RoadData;
  assumptions: MaintenanceAssumptions;
  provider: ForecastProvider;
  simulated: {
    elevation: boolean;
    road: boolean;
    weather: boolean;
    /** The surface is a reconstruction, labelled as an estimate. */
    surface: false;
    estimate: boolean;
  };
}
