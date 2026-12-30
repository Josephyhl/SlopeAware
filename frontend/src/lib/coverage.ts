import type { ConditionalStretch, Coverage, CoverageClass, Fallback, ModelEstimate, ModelReason, ModelScenario, ModelWindow, SimWindow } from "../services/types";
import { jurisdictionOf } from "../services/surface";
import type { RouteAnalysis } from "../types";
import type { Category } from "./road";

export const COVERAGE_ORDER: CoverageClass[] = ["supported", "limited", "physics", "conditional", "outside", "insufficient", "basic"];
export const COVERAGE_COLOR: Record<CoverageClass, string> = {
  supported: "#2563EB",
  limited: "#F59E0B",
  physics: "#0D9488",
  conditional: "#A855F7",
  outside: "#DC2626",
  insufficient: "#64748B",
  basic: "#CBD5E1",
};

/** How a section was judged, and whether data or a fitting method is what is missing. */
export const METHOD: Record<CoverageClass, string> = {
  supported: "Frozen model; the inputs are like its training roads",
  limited: "Frozen model with limited confidence",
  physics: "Physics simulator",
  conditional: "Material unknown; results only under each assumed material",
  outside: "Data is available, but no method here supports a prediction",
  insufficient: "Data is missing",
  basic: "Elevation and grade only",
};

export const STEEP_PCT = 8;
export const SHARP_RADIUS_M = 60;
export const APPROACH_M = 1000;

const WORST: CoverageClass[] = ["outside", "insufficient", "limited", "supported"];

export type Span = { startM: number; endM: number };
export const overlaps = (a: Span, b: Span) => Math.min(a.endM, b.endM) - Math.max(a.startM, b.startM) > 1;

/** The scenario whose status the model card shows; coverage is read from it. */
export function coverageScenario(data: ModelEstimate | null): ModelScenario | null {
  const presets = data?.results[0]?.scenarios.filter((s) => s.scenario !== "custom") ?? [];
  const usable = presets.filter((s) => s.lower !== null);
  const pool = usable.length ? usable : presets;
  const status = WORST.find((c) => pool.some((s) => s.status === c));
  return pool.find((s) => s.status === status) ?? null;
}

/** A section of the route with everything each method says about it. */
export interface JudgedSection extends Span {
  cls: CoverageClass;
  label: string;
  /** Why the model has no estimate, or only an uncertain one. */
  reasons: string[];
  /** The largest model value of the section's windows. */
  model: number | null;
  /** The simulated window with the largest rate. */
  physics: SimWindow | null;
  /** Why the simulator has no result either. */
  notSimulated: string[];
  conditional: ConditionalStretch[];
}

export function judgedSections(coverage: Coverage, windows: ModelWindow[], fallback: Fallback | null): JudgedSection[] {
  return coverage.sections.map((s) => {
    const values = windows.flatMap((w) => (w.value !== null && overlaps(w, s) ? [w.value] : []));
    const simulated = s.cls === "supported" || s.cls === "limited" ? [] : (fallback?.windows ?? []).filter((w) => overlaps(w, s));
    const rated = simulated.filter((w) => w.rate !== null);
    return {
      ...s,
      model: values.length ? Math.max(...values) : null,
      physics: rated.reduce<SimWindow | null>((a, w) => (!a || w.rate! > a.rate! ? w : a), null),
      notSimulated: [...new Set(simulated.flatMap((w) => (w.status !== "simulated" && w.text ? [w.text] : [])))],
      conditional: (fallback?.conditional ?? []).filter((c) => overlaps(c, s)),
    };
  });
}

/** Reasons that leave a window without an estimate; the others only make one less certain. */
const blocking = (r: ModelReason) => r.status === "outside" || r.status === "insufficient";

/** The judged sections of one stretch, with the values and reasons of only the windows it touches. */
export function judgedWithin(coverage: Coverage, windows: ModelWindow[], fallback: Fallback | null, at: Span): JudgedSection[] {
  return judgedSections(clipCoverage(coverage, at.startM, at.endM), windows, fallback).map((s) => {
    const own = windows.filter((w) => overlaps(w, s));
    if (!own.length) return s;
    return { ...s, reasons: [...new Set(own.flatMap((w) => w.reasons.filter((r) => (w.value === null ? blocking(r) : r.status === w.status)).map((r) => r.text ?? r.message)))] };
  });
}

export interface CauseGroup {
  cause: string;
  /** Data is missing, as opposed to a prediction the model does not support. */
  unavailable: boolean;
  distanceM: number;
  windows: (Span & { text: string })[];
}

/** Every reason for a missing model estimate, by what it is about. A window can have several. */
export function rejectionCauses(coverage: Coverage, windows: ModelWindow[]): CauseGroup[] {
  const groups = new Map<string, CauseGroup>();
  const add = (cause: string, unavailable: boolean, at: Span, text: string) => {
    const g = groups.get(cause) ?? { cause, unavailable, distanceM: 0, windows: [] };
    const last = g.windows[g.windows.length - 1];
    if (last?.startM === at.startM) last.text += ` ${text}`;
    else {
      g.windows.push({ startM: at.startM, endM: at.endM, text });
      g.distanceM += at.endM - at.startM;
    }
    groups.set(cause, g);
  };
  for (const w of windows)
    if (w.value === null)
      for (const r of w.reasons.filter(blocking)) add(r.cause ?? r.message, r.status === "insufficient", w, r.text ?? r.message);
  // Stretches that were not analysed in detail have no windows, only a reason.
  for (const s of coverage.sections) if ((s.cls === "basic" || s.cls === "insufficient") && !windows.some((w) => overlaps(w, s))) for (const r of s.reasons) add(s.label, true, s, r);
  return [...groups.values()].sort((a, b) => b.distanceM - a.distanceM);
}

/** Every reason for a missing result of the simulator, in the same form. */
export const causesOf = ({ coverage, windows }: Fallback) =>
  rejectionCauses(
    coverage,
    windows.map((w) => ({ ...w, status: "insufficient" as const, value: w.rate, reasons: w.text ? [{ status: "insufficient" as const, feature: "simulator", message: w.text, where: "" }] : [] })),
  );

/** The coverage between two points of the route. */
export function clipCoverage(coverage: Coverage, startM: number, endM: number): Coverage {
  const sections = coverage.sections.flatMap((s) => (overlaps(s, { startM, endM }) ? [{ ...s, startM: Math.max(s.startM, startM), endM: Math.min(s.endM, endM) }] : []));
  const classes = { ...coverage.classes };
  for (const c of Object.keys(classes) as CoverageClass[]) {
    const m = sections.reduce((a, s) => a + (s.cls === c ? s.endM - s.startM : 0), 0);
    classes[c] = { ...classes[c], m, share: m / (endM - startM) };
  }
  return { distanceM: endM - startM, classes, sections };
}

export const coverageCategory = (s: { cls: CoverageClass; label: string }): Category => ({ key: s.cls, label: s.label, color: COVERAGE_COLOR[s.cls], unknown: false });

/** Stretches the map marks: no full analysis, no result, or one per assumed material only. */
export function coverageGaps(analysis: RouteAnalysis, coverage: Coverage | null) {
  if (coverage) return coverage.sections.filter((s) => s.cls !== "supported" && s.cls !== "limited" && s.cls !== "physics");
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
  return { longestSteep: longest, sharpCurves, approach: approachHighlights(a) };
}

function approachHighlights(a: RouteAnalysis) {
  const last = a.bundle.approach?.[0];
  if (last)
    return {
      lengthM: last.lengthM,
      maxGradePct: last.terrain && Math.max(last.terrain.maxUphillGradePct, -last.terrain.maxDownhillGradePct),
      unpaved: !!last.road && last.road.unpavedM > 0,
      privateRoad: !!last.road?.restrictions.some((r) => r.kind === "private"),
      unknownMaintenance: last.missing.some((m) => m.what === "winter_policy"),
    };
  // The offline demo has no summary from the backend.
  const p = a.profile;
  const total = p[p.length - 1].distanceM;
  const from = Math.max(0, total - APPROACH_M);
  let approachGrade = 0;
  for (let i = p.length - 1; i >= 0 && p[i].distanceM >= from; i--) approachGrade = Math.max(approachGrade, Math.abs(p[i].gradePct));
  const roads = a.road.intervals.filter((r) => r.endM > from);
  return {
    lengthM: total - from,
    maxGradePct: approachGrade,
    unpaved: roads.some((r) => r.pavement === "unpaved"),
    privateRoad: roads.some((r) => r.access === "private" || r.access === "no" || jurisdictionOf(r.winter.responsibility) === "private"),
    unknownMaintenance: roads.some((r) => jurisdictionOf(r.winter.responsibility) === "unknown"),
  };
}
