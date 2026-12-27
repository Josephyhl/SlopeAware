import { describe, expect, it } from "vitest";
import { analyzeRoute } from "../services/analysis";
import { createDemoServices, demoRoute, STOWE_BUNDLE } from "../services/demo";
import { DEFAULT_ASSUMPTIONS } from "../services/surface";
import { DEFAULT_DEPARTURE } from "../services/weather";
import type { ProfileSample, Vehicle } from "../types";
import { hoverInfo } from "./hoverInfo";

const vehicle: Vehicle = { vehicleType: "suv", drivetrain: "awd", tireType: "all_season", tractionDevice: "none", transmission: "automatic", speedKmh: 30 };
const analysis = () =>
  analyzeRoute(STOWE_BUNDLE, demoRoute("stowe-visitor-center", "mansfield-base-parking"), DEFAULT_DEPARTURE, vehicle, DEFAULT_ASSUMPTIONS, "open_meteo", createDemoServices(0).estimates);

describe("hoverInfo", () => {
  it("gives the segment level and the reasons at the hardest stretch", async () => {
    const a = await analysis();
    const worst = [...a.segments].sort((x, y) => y.score - x.score)[0];
    const mid = (worst.startM + worst.endM) / 2;
    const info = hoverInfo(mid, a.profile, a.segments, a.road, true)!;
    expect(info.level).toBe(worst.severity);
    expect(info.segment?.id).toBe(worst.id);
    expect(Math.abs(info.distanceM - mid)).toBeLessThan(5);
    expect(info.reasons.length).toBeGreaterThan(0);
    expect(info.reasons.length).toBeLessThanOrEqual(4);
    // Most concerning first.
    const order = info.reasons.map((r) => r.concern);
    expect([...order].sort((x, y) => y - x)).toEqual(order);
    expect(info.context).toMatch(/maintenance/);
  });

  it("shows no demand level where no estimate exists", async () => {
    const a = await analysis();
    const info = hoverInfo(5000, a.profile, a.segments, a.road, false)!;
    expect(info.level).toBeNull();
    expect(info.condition.label).not.toBe("");
  });

  it("flags a stop on a slippery climb as the main concern", () => {
    const sample = (d: number): ProfileSample => ({
      distanceM: d,
      elevationM: 300 + d * 0.06,
      rawElevationM: 300 + d * 0.06,
      gradePct: 6,
      radiusM: null,
      structure: false,
      surface: { snowCm: 0, iceMm: 1.2, waterMm: 0, condition: "ice", snowRange: null, iceRange: null, conditions: ["ice"], maintenance: "none", jurisdiction: "municipal", status: "estimated", unit: 1 },
    });
    const profile = Array.from({ length: 41 }, (_, i) => sample(i * 5));
    const road = { intervals: [], controls: [{ node: "n1", kind: "stop", atM: 150, direction: null, applies: true }] } as never;
    const info = hoverInfo(100, profile, null, road, false)!;
    expect(info.reasons.map((r) => [r.label, r.concern])).toEqual([
      ["Ice on road", 2],
      ["Uphill grade", 2],
      ["Stop sign ahead", 2],
    ]);
    expect(info.reasons.map((r) => r.value)).toEqual(["1.2 mm", "6.0%", "50 m"]);
  });
});
