import stowe from "../data/stowe_route.json";
import { cumulativeDistance } from "../lib/geo";
import { stoweRoadFixture } from "./road";
import { STOWE_PLACES, surfaceSnapshot } from "./surface";
import { stoweTerrainFixture } from "./terrain";
import { NOW_INDEX, snapshot, STOWE_TZ } from "./weather";
import type { Factor, LonLat, Place, Route, Vehicle } from "../types";
import type {
  Bundle,
  DataService,
  EstimateService,
  RouteFeatures,
  RouteService,
  Services,
} from "./types";

// The exceedance estimate is a hand-written demo formula. The route (OSRM + Nominatim), terrain
// (USGS 3DEP), road attributes (OSM + VTrans) and weather (NWS, NOAA, Open-Meteo snapshot) are
// real; the road surface is reconstructed offline from that weather.

const clamp = (x: number, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));

export function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

type Feature = { geometry: { type: string; coordinates: unknown }; properties: Record<string, unknown> };
const features = (stowe as { features: Feature[] }).features;
const line = features.find((f) => f.properties.role === "route")!;
const props = line.properties as {
  osrm_distance_m: number;
  osrm_duration_s: number;
  geodesic_distance_m: number;
  osrm_snap_distance_m: [number, number];
  router: string;
  geocoder: string;
  data_license: string;
};
const point = (role: string) =>
  features.find((f) => f.properties.role === role)!.geometry.coordinates as LonLat;

export const DEMO_PLACES: Place[] = [
  {
    id: "stowe-visitor-center",
    name: "Stowe Visitor Information Center",
    detail: "51 Main Street, Stowe, VT",
    requested: point("origin_requested"),
    snapped: point("origin_snapped"),
    snapDistanceM: props.osrm_snap_distance_m[0],
  },
  {
    id: "mansfield-base-parking",
    name: "Mansfield Base Area parking",
    detail: "Stowe Mountain Resort, VT",
    requested: point("destination_requested"),
    snapped: point("destination_snapped"),
    snapDistanceM: props.osrm_snap_distance_m[1],
  },
];

const FORWARD = line.geometry.coordinates as LonLat[];

export class UnsupportedRouteError extends Error {}

/** The real Phase 9A route between the two demo places, mirrored for the return trip. */
export function demoRoute(originId: string, destinationId: string): Route {
  const ids = DEMO_PLACES.map((p) => p.id);
  if (!ids.includes(originId) || !ids.includes(destinationId) || originId === destinationId) {
    throw new UnsupportedRouteError(
      "Demo mode only has the real route between the Stowe Visitor Center and Mansfield Base parking.",
    );
  }
  const reversed = originId !== ids[0];
  const coordinates = reversed ? [...FORWARD].reverse() : FORWARD;
  const [origin, destination] = reversed ? [DEMO_PLACES[1], DEMO_PLACES[0]] : DEMO_PLACES;
  return {
    id: `stowe${reversed ? "-reversed" : ""}`,
    origin,
    destination,
    coordinates,
    distanceAlongM: cumulativeDistance(coordinates),
    osrmDistanceM: props.osrm_distance_m,
    osrmDurationS: props.osrm_duration_s,
    geodesicDistanceM: props.geodesic_distance_m,
    reversed,
    timeZone: STOWE_TZ,
    source: {
      router: props.router,
      geocoder: props.geocoder,
      license: props.data_license,
      retrieved: "2026-12-25",
    },
  } satisfies Route;
}

export const demoRoutes: RouteService = {
  places: () => DEMO_PLACES,
  getRoutes: async (origin, destination) => [demoRoute(origin.id, destination.id)],
};

/** The offline Stowe study as one bundle; the same layout the backend returns. */
export const STOWE_BUNDLE: Bundle = {
  source: "demo",
  analysisId: null,
  timeZone: STOWE_TZ,
  terrain: stoweTerrainFixture,
  road: stoweRoadFixture,
  weather: snapshot,
  surface: surfaceSnapshot,
  places: STOWE_PLACES,
  status: [
    { id: "terrain", label: "Terrain (USGS 3DEP)", status: "available", detail: "Saved by scripts/real_terrain.py", retrievedUtc: stoweTerrainFixture.provenance.retrievedUtc },
    { id: "roads", label: "Road attributes (OSM, VTrans)", status: "available", detail: "Saved by scripts/real_road_attributes.py", retrievedUtc: stoweRoadFixture.provenance.osm.retrieved_utc },
    { id: "weather", label: "Weather (NWS, Open-Meteo)", status: "available", detail: "Snapshot saved by scripts/real_weather.py", retrievedUtc: snapshot.retrievedUtc },
    { id: "surface", label: "Road surface estimate", status: "available", detail: "Reconstructed by scripts/real_surface.py", retrievedUtc: surfaceSnapshot.validTimeUtc },
  ],
  errors: {},
  timings: null,
};

const STOWE_HOURS = snapshot.hours.map((h) => Date.parse(h));
export const demoData: DataService = {
  window: () => ({
    // The demo's clock is the snapshot time, so it offers the hours after it, as live mode offers the hours after now.
    minUtc: STOWE_HOURS[NOW_INDEX + 1] ?? STOWE_HOURS[NOW_INDEX],
    maxUtc: STOWE_HOURS[STOWE_HOURS.length - 1],
    note: "The offline demo plans departures after its saved weather snapshot.",
  }),
  async prepare(route) {
    if (!route.id.startsWith("stowe")) throw new UnsupportedRouteError("The offline demo only has the Stowe route.");
    return STOWE_BUNDLE;
  },
};

const TIRE = { summer: 1.9, all_season: 1.3, all_weather: 1.05, winter: 0.78, studded_winter: 0.62 };
const DRIVE = { fwd: 1, rwd: 1.35, awd: 0.8, four_wd: 0.76 };
const DEVICE = { none: 1, snow_socks: 0.78, snow_chains: 0.55 };
const BODY = { sedan: 1.04, hatchback: 1.04, crossover: 0.96, suv: 0.92, pickup: 1.08, van: 1.1 };

export function vehicleMultiplier(v: Vehicle): number {
  return TIRE[v.tireType] * DRIVE[v.drivetrain] * DEVICE[v.tractionDevice] * BODY[v.vehicleType];
}

/** Hand-written stand-in for the v1.0 model. Monotone in the obvious directions, nothing more. */
export function demoEstimate(f: RouteFeatures, v: Vehicle) {
  const terms = {
    steepIce: 2.4 * (f.steepIceDistanceM / f.totalDistanceM),
    ice: 0.9 * f.icyRatio,
    steepSnow: 0.9 * (f.steepSnowDistanceM / f.totalDistanceM),
    snow: 0.35 * f.snowCoveredRatio,
    unplowed: 0.3 * f.unplowedRatio * Math.min(1, f.snowDepthCm / 15),
    grade: 0.02 * Math.max(0, Math.max(f.maxUphillGradePct, f.maxDownhillGradePct) - 4),
  };
  const hazard = Object.values(terms).reduce((a, b) => a + b, 0);
  const m = vehicleMultiplier(v);
  const value = clamp(1 - Math.exp(-1.6 * hazard * m));

  const factors: Factor[] = [
    { label: "Ice on grades above 5%", detail: `${Math.round(f.steepIceDistanceM)} m of icy steep road`, weight: terms.steepIce },
    { label: "Ice coverage", detail: `${Math.round(f.icyRatio * 100)}% of the route`, weight: terms.ice },
    { label: "Snow on grades above 5%", detail: `${Math.round(f.steepSnowDistanceM)} m of snowy steep road`, weight: terms.steepSnow },
    { label: "Snow coverage", detail: `${Math.round(f.snowCoveredRatio * 100)}% of the route`, weight: terms.snow },
    { label: "Unplowed distance", detail: `${Math.round(f.unplowedRatio * 100)}% not plowed`, weight: terms.unplowed },
    { label: "Steepest grade", detail: `${Math.max(f.maxUphillGradePct, f.maxDownhillGradePct).toFixed(1)}%`, weight: terms.grade },
  ];
  const vehicleWeight = hazard * Math.abs(Math.log(m));
  factors.push({
    label: m > 1 ? "Vehicle setup raises the estimate" : "Vehicle setup lowers the estimate",
    detail: `Tires, drivetrain and devices scale the route hazard by ×${m.toFixed(2)}`,
    weight: vehicleWeight,
  });
  const total = factors.reduce((a, b) => a + b.weight, 0) || 1;
  return {
    value,
    source: "demo_heuristic" as const,
    factors: factors
      .map((x) => ({ ...x, weight: x.weight / total }))
      .filter((x) => x.weight > 0.02)
      .sort((a, b) => b.weight - a.weight),
  };
}

export const demoEstimates: EstimateService = {
  estimate: async (features, vehicle) => demoEstimate(features, vehicle),
};

const delay = <T>(value: Promise<T>, ms: number) =>
  value.then((v) => new Promise<T>((resolve) => setTimeout(() => resolve(v), ms)));

/** Demo services; latencyMs mimics a network so loading states are visible. */
export function createDemoServices(latencyMs = 450): Services {
  return {
    mode: "demo",
    routes: demoRoutes,
    data: { window: demoData.window, prepare: (...a) => delay(demoData.prepare(...a), latencyMs / 2) },
    estimates: { estimate: (f, v) => delay(demoEstimates.estimate(f, v), latencyMs / 4) },
    model: null,
  };
}
