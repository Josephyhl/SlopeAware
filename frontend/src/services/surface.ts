import data from "../data/stowe_surface.json";
import type { Route } from "../types";
import type {
  ElevationSample,
  ForecastProvider,
  Jurisdiction,
  Maintenance,
  MaintenanceAssumptions,
  RoadData,
  SurfaceCondition,
  SurfaceEstimate,
  SurfaceForecast,
  SurfacePlace,
  SurfaceSnapshot,
} from "./types";
import { MAINTENANCE } from "./types";

// Road surface reconstructed with the single-layer model, offline by scripts/routes/real_surface.py
// for the demo or by the backend for a live route. Estimates, not observations.
export const surfaceSnapshot = data as unknown as SurfaceSnapshot;

export const STOWE_PLACES: SurfacePlace[] = [
  { label: "Stowe village", short: "Village", forwardM: 100, sensitivity: "Stowe village" },
  { label: "Steep climb, km 8.33–8.80", short: "Climb", forwardM: 8565, sensitivity: "Steep climb (8.33–8.80 km)" },
  { label: "Steep descent, km 11.13–11.21", short: "Descent", forwardM: 11170, sensitivity: "Steep descent (11.13–11.21 km)" },
  { label: "Resort access road (private)", short: "Resort road", forwardM: 12100, sensitivity: "Resort access road (private)" },
];

export const DEFAULT_ASSUMPTIONS: MaintenanceAssumptions = { state: "unknown", municipal: "unknown", private: "unknown", unknown: "unknown" };

/** Scenario runs behind each choice; salting has no modelled effect, so it reuses plowing. */
const RUN: Record<Exclude<Maintenance, "unknown">, string> = {
  none: "none",
  plowed_1h: "plowed_1h",
  plowed_3h: "plowed_3h",
  plowed_6h: "plowed_6h",
  plowed_12h: "plowed_12h",
  plowed_salted_1h: "plowed_1h",
  custom: "custom",
};
const RANGE_RUNS = ["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"];

/** Choices offered in the UI; "custom" only when the reconstruction was given events. */
export function maintenanceOptions(s: SurfaceSnapshot | null): Maintenance[] {
  return MAINTENANCE.filter((m) => m !== "custom" || (s?.customEvents.length ?? 0) > 0);
}
export const scenarios = (s: SurfaceSnapshot | null) =>
  maintenanceOptions(s).filter((m) => m !== "unknown") as Exclude<Maintenance, "unknown">[];
export const MAINTENANCE_OPTIONS = maintenanceOptions(surfaceSnapshot);
export const SCENARIOS = scenarios(surfaceSnapshot);

export function jurisdictionOf(responsibility: string | null | undefined): Jurisdiction {
  return responsibility === "state" || responsibility === "municipal" || responsibility === "private" ? responsibility : "unknown";
}

const forwardOf = (route: Route, d: number, total: number) => (route.reversed ? total - d : d);

/** The item covering `d` in a list sorted by distance, by bisection: long routes have thousands. */
export function coveringAt<T extends { startM: number; endM: number }>(list: T[], d: number): T {
  let lo = 0;
  let hi = list.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (list[mid].startM <= d) lo = mid;
    else hi = mid - 1;
  }
  return list[lo];
}

export function intervalAt(s: SurfaceSnapshot, forwardM: number) {
  return coveringAt(s.intervals, forwardM);
}

function minmax(values: (number | null)[]): [number, number] | null {
  if (values.some((v) => v === null)) return null;
  const v = values as number[];
  return [Math.min(...v), Math.max(...v)];
}

/** One unit, one hour, one maintenance choice. */
export function estimateAt(s: SurfaceSnapshot, unit: number, hour: number, maintenance: Maintenance, provider: ForecastProvider) {
  const runs = s.runs[String(unit)]?.[provider];
  if (!runs) return { snowCm: null, iceMm: null, waterMm: null, condition: "unknown" as SurfaceCondition, snowRange: null, iceRange: null, conditions: ["unknown"] as SurfaceCondition[] };
  const cond = (k: string) => s.conditions[runs[k].condition[hour]] as SurfaceCondition;
  if (maintenance !== "unknown") {
    const r = runs[RUN[maintenance]];
    return { snowCm: r.snowCm[hour], iceMm: r.iceMm[hour], waterMm: r.waterMm[hour], condition: cond(RUN[maintenance]), snowRange: null, iceRange: null, conditions: [cond(RUN[maintenance])] };
  }
  const snowRange = minmax(RANGE_RUNS.map((k) => runs[k].snowCm[hour]));
  const iceRange = minmax(RANGE_RUNS.map((k) => runs[k].iceMm[hour]));
  const conditions = [...new Set(RANGE_RUNS.map(cond))];
  const waters = RANGE_RUNS.map((k) => runs[k].waterMm[hour]);
  return {
    // Upper ends describe the worst case of the explicit scenarios, not a likely value.
    snowCm: snowRange ? snowRange[1] : null,
    iceMm: iceRange ? iceRange[1] : null,
    waterMm: waters.some((w) => w === null) ? null : Math.max(...(waters as number[])),
    condition: snowRange && iceRange ? (conditions.length === 1 ? conditions[0] : cond("none")) : ("unknown" as SurfaceCondition),
    snowRange,
    iceRange,
    conditions: snowRange ? conditions : (["unknown"] as SurfaceCondition[]),
  };
}

/** Surface estimate along the profile at the departure hour. */
export function surfaceForecast(
  s: SurfaceSnapshot | null,
  route: Route,
  hour: number,
  profile: ElevationSample[],
  road: RoadData,
  assumptions: MaintenanceAssumptions,
  provider: ForecastProvider,
): SurfaceForecast {
  const total = profile[profile.length - 1].distanceM;
  const samples: SurfaceEstimate[] = profile.map((p) => {
    const rd = coveringAt(road.intervals, p.distanceM);
    const jurisdiction = jurisdictionOf(rd.winter.responsibility);
    const maintenance = assumptions[jurisdiction];
    const unknown = { snowCm: null, iceMm: null, waterMm: null, condition: "unknown" as const, snowRange: null, iceRange: null, conditions: ["unknown" as const] };
    if (!s || hour < 0) return { ...unknown, maintenance, jurisdiction, unit: -1, status: "missing_weather" };
    const part = intervalAt(s, forwardOf(route, p.distanceM, total) * (s.intervals[s.intervals.length - 1].endM / total));
    const base = { maintenance, jurisdiction, unit: part.unit };
    if (part.unit < 0) return { ...unknown, ...base, status: "not_analysed" };
    if (rd.material === "unknown") return { ...unknown, ...base, status: "unknown_material" };
    // On long routes each section is read at its own arrival hour.
    const at = part.hour ?? hour;
    const e = estimateAt(s, part.unit, at, maintenance, provider);
    const status = at < s.minHistoryHours ? "insufficient_history" : e.snowCm === null ? "missing_weather" : "estimated";
    return { ...base, ...e, status };
  });
  return { samples, provider, hourIndex: hour };
}

