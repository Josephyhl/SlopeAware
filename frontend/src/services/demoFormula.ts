import type { Vehicle } from "../types";
import type { RouteFeatures } from "./types";

// The hand-written demo formula, apart from the demo's saved data so the comparison view can show it.

const clamp = (x: number, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));

export const TIRE = { summer: 1.9, all_season: 1.3, all_weather: 1.05, winter: 0.78, studded_winter: 0.62 };
export const DRIVE = { fwd: 1, rwd: 1.35, awd: 0.8, four_wd: 0.76 };
export const DEVICE = { none: 1, snow_socks: 0.78, snow_chains: 0.55 };
export const BODY = { sedan: 1.04, hatchback: 1.04, crossover: 0.96, suv: 0.92, pickup: 1.08, van: 1.1 };
/** Scales hazard × multiplier into the 0–1 output. */
export const DEMO_RATE = 1.6;

export interface HazardTerm {
  key: string;
  label: string;
  /** The route quantity the term uses, in words. */
  input: string;
  weight: number;
  /** Contribution to the route hazard. */
  value: number;
}

/** The demo formula's route part: the same for every vehicle on this route and departure. */
export function routeHazard(f: RouteFeatures): { terms: HazardTerm[]; total: number } {
  const share = (m: number) => m / f.totalDistanceM;
  const steepest = Math.max(f.maxUphillGradePct, f.maxDownhillGradePct);
  const terms: HazardTerm[] = [
    { key: "steepIce", label: "Ice on grades of 5% or more", input: `${Math.round(f.steepIceDistanceM)} m (${(share(f.steepIceDistanceM) * 100).toFixed(1)}% of route)`, weight: 2.4, value: 2.4 * share(f.steepIceDistanceM) },
    { key: "ice", label: "Ice coverage", input: `${Math.round(f.icyRatio * 100)}% of route`, weight: 0.9, value: 0.9 * f.icyRatio },
    { key: "steepSnow", label: "Snow on grades of 5% or more", input: `${Math.round(f.steepSnowDistanceM)} m (${(share(f.steepSnowDistanceM) * 100).toFixed(1)}% of route)`, weight: 0.9, value: 0.9 * share(f.steepSnowDistanceM) },
    { key: "snow", label: "Snow coverage", input: `${Math.round(f.snowCoveredRatio * 100)}% of route`, weight: 0.35, value: 0.35 * f.snowCoveredRatio },
    { key: "unplowed", label: "Unplowed snow", input: `${Math.round(f.unplowedRatio * 100)}% unplowed, ${f.snowDepthCm.toFixed(0)} cm deep`, weight: 0.3, value: 0.3 * f.unplowedRatio * Math.min(1, f.snowDepthCm / 15) },
    { key: "grade", label: "Steepest grade over 4%", input: `${steepest.toFixed(1)}%`, weight: 0.02, value: 0.02 * Math.max(0, steepest - 4) },
  ];
  return { terms, total: terms.reduce((a, t) => a + t.value, 0) };
}

/** Every step of the demo formula for one vehicle: value = 1 − e^(−rate × hazard × multiplier). */
export function demoBreakdown(f: RouteFeatures, v: Vehicle) {
  const hazard = routeHazard(f);
  const parts = { tire: TIRE[v.tireType], drive: DRIVE[v.drivetrain], device: DEVICE[v.tractionDevice], body: BODY[v.vehicleType] };
  const m = parts.tire * parts.drive * parts.device * parts.body;
  return { hazard, parts, multiplier: m, value: clamp(1 - Math.exp(-DEMO_RATE * hazard.total * m)) };
}
