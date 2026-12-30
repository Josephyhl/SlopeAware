import { describe, expect, it } from "vitest";
import type { Coverage, Fallback, ModelWindow } from "../services/types";
import type { RouteAnalysis } from "../types";
import { causesOf, clipCoverage, coverageGaps, judgedSections, judgedWithin, rejectionCauses, routeHighlights } from "./coverage";
import { share } from "./format";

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

describe("judged sections", () => {
  const reason = (cause: string, status: string) => ({ status, feature: null, message: cause, text: `${cause} here.`, cause, where: "" });
  const windows = [
    { startM: 0, endM: 1000, status: "limited", value: 0.02, reasons: [reason("Road width", "limited")] },
    { startM: 1000, endM: 2000, status: "outside", value: null, reasons: [reason("Sharp bend", "outside"), reason("Steepest climb", "outside")] },
    { startM: 2000, endM: 3000, status: "insufficient", value: null, reasons: [reason("Unknown road material", "insufficient"), reason("Sharp bend", "outside")] },
  ] as unknown as ModelWindow[];
  const section = (startM: number, endM: number, cls: string, reasons: string[] = []) => ({ startM, endM, cls, label: cls, reasons });
  const cls = { label: "", m: 0, share: 0 };
  const coverage = {
    distanceM: 4000,
    classes: { limited: cls, physics: cls, insufficient: cls, basic: cls },
    sections: [section(0, 1000, "limited"), section(1000, 2000, "physics"), section(2000, 3000, "insufficient"), section(3000, 4000, "basic", ["Terrain only"])],
  } as unknown as Coverage;
  const simulated = (startM: number, rate: number | null, text: string | null = null) => ({ startM, endM: startM + 500, status: rate === null ? "unsupported" : "simulated", reason: null, rate, text });
  const fallback = { windows: [simulated(1000, 0.1), simulated(1500, 0.3), simulated(2000, null, "No material"), simulated(2500, null, "No material")], conditional: [] } as unknown as Fallback;

  it("keeps model values and simulated rates in their own fields", () => {
    const [model, physics, none, basic] = judgedSections(coverage, windows, fallback);
    expect([model.model, model.physics]).toEqual([0.02, null]);
    expect([physics.model, physics.physics?.rate]).toEqual([null, 0.3]);
    expect(none.notSimulated).toEqual(["No material"]);
    expect([basic.model, basic.physics, basic.reasons]).toEqual([null, null, ["Terrain only"]]);
  });

  it("explains a stretch with only the windows it touches", () => {
    const [physics, none] = judgedWithin(coverage, windows, fallback, { startM: 1600, endM: 2300 });
    expect([physics.startM, physics.endM, physics.reasons]).toEqual([1600, 2000, ["Sharp bend here.", "Steepest climb here."]]);
    expect([none.endM, none.reasons]).toEqual([2300, ["Unknown road material here.", "Sharp bend here."]]);
  });

  it("groups why the simulator has no result in the same way", () => {
    expect(causesOf({ ...fallback, coverage }).map((c) => [c.cause, c.unavailable, c.distanceM])).toEqual([["No material", true, 1000], ["basic", true, 1000]]);
  });

  it("groups every reason by cause and tells missing data from unsupported predictions", () => {
    const causes = rejectionCauses(coverage, windows);
    expect(causes.map((c) => [c.cause, c.unavailable, c.distanceM])).toEqual([
      ["Sharp bend", false, 2000],
      ["Steepest climb", false, 1000],
      ["Unknown road material", true, 1000],
      ["basic", true, 1000],
    ]);
  });

  it("cuts the coverage to the final approach", () => {
    const last = clipCoverage(coverage, 2500, 4000);
    expect(last.sections.map((s) => [s.startM, s.endM])).toEqual([[2500, 3000], [3000, 4000]]);
    expect([last.classes.insufficient.share, last.classes.basic.share]).toEqual([1 / 3, 2 / 3]);
  });

  it("never rounds a part of the route to nothing or to all of it", () => {
    expect([0, 0.003, 0.4, 0.997, 1].map(share)).toEqual(["0%", "<1%", "40%", ">99%", "100%"]);
  });
});
