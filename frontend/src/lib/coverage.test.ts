import { describe, expect, it } from "vitest";
import type { Coverage } from "../services/types";
import type { RouteAnalysis } from "../types";
import { coverageGaps, routeHighlights } from "./coverage";

const sample = (d: number, g: number, r: number | null = null) => ({ distanceM: d, gradePct: g, radiusM: r });
const road = (startM: number, endM: number, extra = {}) => ({ startM, endM, pavement: "paved", access: null, winter: { responsibility: "state" }, ...extra });

describe("routeHighlights", () => {
  const analysis = {
    profile: [sample(0, 2), sample(100, 9), sample(200, 10, 40), sample(300, 3, 45), sample(400, 2), sample(1500, -12, 30), sample(1600, 1), sample(2000, 4)],
    road: { intervals: [road(0, 1000), road(1000, 2000, { pavement: "unpaved", access: "private" })] },
    bundle: {},
  } as unknown as RouteAnalysis;

  it("finds the longest steep stretch, distinct sharp curves and the final approach", () => {
    const h = routeHighlights(analysis);
    expect(h.longestSteep).toEqual({ startM: 100, endM: 300 });
    expect(h.sharpCurves).toBe(2);
    expect(h.approach.maxGradePct).toBe(12);
    expect(h.approach.unpaved).toBe(true);
    expect(h.approach.privateRoad).toBe(true);
  });

  it("marks basic-only stretches when the model has no coverage", () => {
    const a = { ...analysis, bundle: { sections: { basic: [{ startM: 0, endM: 500 }] } } } as unknown as RouteAnalysis;
    expect(coverageGaps(a, null)).toEqual([{ startM: 0, endM: 500, cls: "basic", label: "Basic analysis only", reasons: [] }]);
    const cov = { sections: [{ startM: 0, endM: 500, cls: "supported" }, { startM: 500, endM: 900, cls: "outside" }] } as unknown as Coverage;
    expect(coverageGaps(a, cov).map((g) => g.cls)).toEqual(["outside"]);
  });
});
