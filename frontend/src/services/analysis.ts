import { sliceLine } from "../lib/geo";
import { CATEGORY, categoryShare } from "../lib/road";
import type {
  ProfileSample,
  Route,
  RouteAnalysis,
  Segment,
  Severity,
  Vehicle,
} from "../types";
import { zonedToUtc } from "../lib/time";
import { roadData, unknownRoad } from "./road";
import { DEFAULT_ASSUMPTIONS, surfaceForecast } from "./surface";
import { terrainProfile } from "./terrain";
import { noWeather, weatherAt } from "./weather";
import type {
  Bundle,
  EstimateService,
  ForecastProvider,
  Jurisdiction,
  Maintenance,
  MaintenanceAssumptions,
  RoadAttributes,
  RoadData,
  RouteFeatures,
  SurfaceEstimate,
} from "./types";

export const SEGMENT_LENGTH_M = 250;
const STEEP_PCT = 5;

export function severityOf(score: number): Severity {
  return score < 0.25 ? "low" : score < 0.45 ? "moderate" : "high";
}

function maintenanceShare(profile: ProfileSample[]) {
  const out = new Map<string, { jurisdiction: Jurisdiction; maintenance: Maintenance; share: number }>();
  for (const s of profile) {
    const { jurisdiction, maintenance } = s.surface;
    const key = `${jurisdiction}:${maintenance}`;
    const prev = out.get(key) ?? { jurisdiction, maintenance, share: 0 };
    out.set(key, { ...prev, share: prev.share + 1 / profile.length });
  }
  return [...out.values()].sort((a, b) => b.share - a.share);
}

const overlap = (a: { startM: number; endM: number }, start: number, end: number) =>
  Math.max(0, Math.min(a.endM, end) - Math.max(a.startM, start));

const SNOW_CM = 0.05;
const ICE_MM = 0.01;
const hasSnow = (s: ProfileSample) => (s.surface.snowCm ?? 0) >= SNOW_CM;
const hasIce = (s: ProfileSample) => (s.surface.iceMm ?? 0) >= ICE_MM;
const isUnknown = (s: ProfileSample) => s.surface.snowCm === null || s.surface.iceMm === null;

/** Largest known value; null only when nothing is known. Unknown shares are reported apart. */
function maxKnown(values: (number | null)[]) {
  const known = values.filter((v): v is number => v !== null);
  return known.length ? Math.max(...known) : null;
}

function rangeOf(samples: ProfileSample[], f: (e: SurfaceEstimate) => [number, number] | null): [number, number] | null {
  const r = samples.map((s) => f(s.surface));
  if (r.some((x) => x === null)) return null;
  return [Math.min(...r.map((x) => x![0])), Math.max(...r.map((x) => x![1]))];
}

/** 250 m segments up to 50 km; longer routes use proportionally longer ones (about 200). */
export const segmentLength = (total: number) => (total <= 50_000 ? SEGMENT_LENGTH_M : Math.ceil(total / 200 / 250) * 250);

export function buildSegments(route: Route, profile: ProfileSample[], road: RoadData): Segment[] {
  const total = profile[profile.length - 1].distanceM;
  const step = segmentLength(total);
  const segments: Segment[] = [];
  let i0 = 0;
  let r0 = 0;
  for (let start = 0, id = 0; start < total - 1; start += step, id++) {
    const end = Math.min(total, start + step);
    while (i0 < profile.length - 1 && profile[i0].distanceM < start) i0++;
    let i1 = i0;
    while (i1 < profile.length && profile[i1].distanceM <= end) i1++;
    const samples = profile.slice(i0, Math.max(i1, i0 + 1));
    const first = samples[0];
    const last = samples[samples.length - 1];
    const radii = samples.map((s) => s.radiusM).filter((r): r is number => r !== null).map(Math.abs);
    while (r0 < road.intervals.length - 1 && road.intervals[r0].endM <= start) r0++;
    const within: RoadAttributes[] = [];
    for (let r = r0; r < road.intervals.length && road.intervals[r].startM < end; r++) if (overlap(road.intervals[r], start, end) > 0) within.push(road.intervals[r]);
    if (!within.length) within.push(road.intervals[r0]);
    const main = within.reduce<RoadAttributes>((a, r) => (overlap(r, start, end) > overlap(a, start, end) ? r : a), within[0]);
    const share = (f: (s: ProfileSample) => boolean) => samples.filter(f).length / samples.length;
    const maxGradePct = samples.reduce((a, s) => (Math.abs(s.gradePct) > Math.abs(a) ? s.gradePct : a), 0);
    const snowCoverage = share(hasSnow);
    const iceCoverage = share(hasIce);
    const score = Math.min(1, 0.55 * iceCoverage + 0.25 * snowCoverage + 0.35 * Math.min(1, Math.abs(maxGradePct) / 10) * Math.max(iceCoverage, snowCoverage) + 0.1 * Math.min(1, Math.abs(maxGradePct) / 10));
    const mid = samples[Math.floor(samples.length / 2)].surface;
    segments.push({
      id,
      startM: start,
      endM: end,
      coordinates: sliceLine(route.coordinates, route.distanceAlongM, start, end),
      maxGradePct,
      meanGradePct: (100 * (last.elevationM - first.elevationM)) / Math.max(1, last.distanceM - first.distanceM),
      startElevationM: first.elevationM,
      endElevationM: last.elevationM,
      minRadiusM: radii.length ? Math.min(...radii) : null,
      bridge: samples.some((s) => s.structure),
      snowCoverage,
      iceCoverage,
      unknownSurfaceShare: share(isUnknown),
      snowCm: maxKnown(samples.map((s) => s.surface.snowCm)),
      iceMm: maxKnown(samples.map((s) => s.surface.iceMm)),
      snowRange: rangeOf(samples, (e) => e.snowRange),
      iceRange: rangeOf(samples, (e) => e.iceRange),
      conditions: [...new Set(samples.flatMap((s) => s.surface.conditions))],
      maintenance: mid.maintenance,
      jurisdiction: mid.jurisdiction,
      road: main,
      materials: [...new Set(within.map((r) => r.material))],
      controls: road.controls.filter((c) => c.atM >= start && c.atM < end),
      score,
      severity: severityOf(score),
    });
  }
  return segments;
}

/** Share of route length whose samples meet `f`; sample spacing varies on sectioned routes. */
function lengthShare(profile: ProfileSample[], f: (s: ProfileSample) => boolean) {
  if (profile.length < 2) return profile.length && f(profile[0]) ? 1 : 0;
  let hit = 0;
  for (let i = 1; i < profile.length; i++) if (f(profile[i])) hit += profile[i].distanceM - profile[i - 1].distanceM;
  return hit / (profile[profile.length - 1].distanceM - profile[0].distanceM);
}

export function routeFeatures(profile: ProfileSample[]): RouteFeatures {
  const total = profile[profile.length - 1].distanceM;
  let steepIce = 0;
  let steepSnow = 0;
  let unplowed = 0;
  let depth = 0;
  for (let i = 1; i < profile.length; i++) {
    const [a, b] = [profile[i - 1], profile[i]];
    const length = b.distanceM - a.distanceM;
    if (Math.abs(a.gradePct + b.gradePct) / 2 >= STEEP_PCT) {
      if (hasIce(b)) steepIce += length;
      if (hasSnow(b)) steepSnow += length;
    }
    if (b.surface.maintenance === "none") unplowed += length;
    depth += length * (b.surface.snowCm ?? 0);
  }
  const share = (f: (s: ProfileSample) => boolean) => lengthShare(profile, f);
  const grades = profile.map((s) => s.gradePct);
  return {
    totalDistanceM: total,
    maxUphillGradePct: Math.max(0, ...grades),
    maxDownhillGradePct: Math.max(0, ...grades.map((g) => -g)),
    snowCoveredRatio: share(hasSnow),
    icyRatio: share(hasIce),
    steepIceDistanceM: steepIce,
    steepSnowDistanceM: steepSnow,
    unplowedRatio: unplowed / total,
    snowDepthCm: depth / total,
  };
}

/**
 * Combines one data bundle into the route analysis. `departure` is wall-clock time in the
 * route's time zone. Without an estimate service (live mode) no exceedance value is produced.
 */
export async function analyzeRoute(
  bundle: Bundle,
  route: Route,
  departure: string,
  vehicle: Vehicle,
  assumptions: MaintenanceAssumptions = DEFAULT_ASSUMPTIONS,
  provider: ForecastProvider = "open_meteo",
  estimates: EstimateService | null = null,
): Promise<RouteAnalysis> {
  const terrain = terrainProfile(bundle.terrain, route);
  const length = bundle.terrain.distanceM[bundle.terrain.distanceM.length - 1];
  const road = roadData(bundle.road ?? unknownRoad(length, bundle.errors.roads ?? "Road attributes unavailable"), route);
  const departureUtc = zonedToUtc(departure, route.timeZone);
  const weather = bundle.weather ? weatherAt(bundle.weather, route, departureUtc, route.timeZone) : noWeather(departureUtc);
  const forecast = surfaceForecast(bundle.surface, route, weather.hourIndex, terrain.samples, road, assumptions, provider);
  const profile: ProfileSample[] = terrain.samples.map((e, i) => ({ ...e, surface: forecast.samples[i] }));
  const segments = buildSegments(route, profile, road);
  const features = routeFeatures(profile);
  const estimate = estimates ? await estimates.estimate(features, vehicle) : null;

  let gain = 0;
  let loss = 0;
  for (let i = 1; i < profile.length; i++) {
    const dz = profile[i].elevationM - profile[i - 1].elevationM;
    if (dz > 0) gain += dz;
    else loss -= dz;
  }
  const elevations = profile.map((s) => s.elevationM);
  const curved = profile.filter((s) => s.radiusM !== null);
  const sharpest = curved.reduce<ProfileSample | null>((a, s) => (!a || Math.abs(s.radiusM!) < Math.abs(a.radiusM!) ? s : a), null);
  const total = profile[profile.length - 1].distanceM - profile[0].distanceM;
  return {
    route,
    departure,
    vehicle,
    profile,
    segments,
    conditions: weather.conditions,
    weather,
    summary: {
      maxUphillGradePct: features.maxUphillGradePct,
      maxDownhillGradePct: features.maxDownhillGradePct,
      elevationGainM: gain,
      elevationLossM: loss,
      minElevationM: Math.min(...elevations),
      maxElevationM: Math.max(...elevations),
      netGradePct: (100 * (elevations[elevations.length - 1] - elevations[0])) / total,
      sharpestCurve: sharpest && { radiusM: Math.abs(sharpest.radiusM!), atM: sharpest.distanceM },
      snowCoverage: features.snowCoveredRatio,
      iceCoverage: features.icyRatio,
      unknownSurfaceShare: lengthShare(profile, isUnknown),
      maxSnowCm: maxKnown(profile.map((s) => s.surface.snowCm)),
      maxIceMm: maxKnown(profile.map((s) => s.surface.iceMm)),
      roadShare: {
        material: categoryShare(road.intervals, CATEGORY.material),
        class: categoryShare(road.intervals, CATEGORY.class),
        winter: categoryShare(road.intervals, CATEGORY.winter),
        access: categoryShare(road.intervals, CATEGORY.access),
      },
      maintenanceShare: maintenanceShare(profile),
    },
    features,
    estimate,
    bundle,
    terrain: { provenance: terrain.provenance, structures: terrain.structures },
    road,
    assumptions,
    provider,
    simulated: { elevation: false, road: false, weather: false, surface: false, estimate: estimate !== null && estimate.source !== "model_v1" },
  };
}
