import type { Coverage, CoverageClass, ModelEstimate } from "../services/types";
import { jurisdictionOf } from "../services/surface";
import type { RouteAnalysis } from "../types";

export const COVERAGE_ORDER: CoverageClass[] = ["supported", "limited", "outside", "insufficient", "basic"];
export const COVERAGE_COLOR: Record<CoverageClass, string> = {
  supported: "#2563EB",
  limited: "#F59E0B",
  outside: "#DC2626",
  insufficient: "#64748B",
  basic: "#CBD5E1",
};

export const STEEP_PCT = 8;
export const SHARP_RADIUS_M = 60;
export const APPROACH_M = 1000;

const WORST: CoverageClass[] = ["outside", "insufficient", "limited", "supported"];

/** Coverage of the scenario whose status the model card shows. */
export function modelCoverage(data: ModelEstimate | null): Coverage | null {
  const presets = data?.results[0]?.scenarios.filter((s) => s.scenario !== "custom") ?? [];
  const usable = presets.filter((s) => s.lower !== null);
  const pool = usable.length ? usable : presets;
  const status = WORST.find((c) => pool.some((s) => s.status === c));
  return pool.find((s) => s.status === status)?.coverage ?? null;
}

/** Stretches the map marks: no full analysis, or no model estimate. */
export function coverageGaps(analysis: RouteAnalysis, coverage: Coverage | null) {
  if (coverage) return coverage.sections.filter((s) => s.cls !== "supported" && s.cls !== "limited");
  return (analysis.bundle.sections?.basic ?? []).map((b) => ({ startM: b.startM, endM: b.endM, cls: "basic" as const, label: b.failed ? "Analysis failed" : "Basic analysis only", reasons: [] as string[] }));
}

/** What a driver checks first: long steep pulls, tight curves and the final approach. */
export function routeHighlights(a: RouteAnalysis) {
  const p = a.profile;
  let longest: { startM: number; endM: number } | null = null;
  let start = -1;
  for (let i = 0; i <= p.length; i++) {
    const steep = i < p.length && Math.abs(p[i].gradePct) >= STEEP_PCT;
    if (steep && start < 0) start = i;
    if (!steep && start >= 0) {
      const run = { startM: p[start].distanceM, endM: p[Math.min(i, p.length - 1)].distanceM };
      if (!longest || run.endM - run.startM > longest.endM - longest.startM) longest = run;
      start = -1;
    }
  }
  let sharpCurves = 0;
  let inCurve = false;
  for (const s of p) {
    const tight = s.radiusM !== null && Math.abs(s.radiusM) < SHARP_RADIUS_M;
    if (tight && !inCurve) sharpCurves++;
    inCurve = tight;
  }
  const total = p[p.length - 1].distanceM;
  const from = Math.max(0, total - APPROACH_M);
  let approachGrade = 0;
  for (let i = p.length - 1; i >= 0 && p[i].distanceM >= from; i--) approachGrade = Math.max(approachGrade, Math.abs(p[i].gradePct));
  const roads = a.road.intervals.filter((r) => r.endM > from);
  return {
    longestSteep: longest,
    sharpCurves,
    approach: {
      lengthM: total - from,
      maxGradePct: approachGrade,
      unpaved: roads.some((r) => r.pavement === "unpaved"),
      privateRoad: roads.some((r) => r.access === "private" || r.access === "no" || jurisdictionOf(r.winter.responsibility) === "private"),
      unknownMaintenance: roads.some((r) => jurisdictionOf(r.winter.responsibility) === "unknown"),
    },
  };
}
