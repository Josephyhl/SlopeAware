import { analyzeRoute } from "./analysis";
import { createDemoServices, demoRoute, STOWE_BUNDLE } from "./demo";
import { DEFAULT_DEPARTURE, departureRange, NOW_INDEX, SCENARIOS, surfaceSnapshot } from "./stowe";
import { DEFAULT_ASSUMPTIONS, defaultAssumptions, estimateAt as at, maintenanceOptions } from "./surface";
import type { MaintenanceAssumptions, SurfaceSnapshot } from "./types";
import type { Vehicle } from "../types";

const A = "stowe-visitor-center";
const B = "mansfield-base-parking";
const vehicle: Vehicle = { vehicleType: "suv", drivetrain: "awd", tireType: "winter", tractionDevice: "none", transmission: "automatic", speedKmh: 30 };
const { estimates } = createDemoServices(0);
const analyze = async (from: string, to: string, departure = DEFAULT_DEPARTURE, assumptions: MaintenanceAssumptions = DEFAULT_ASSUMPTIONS) =>
  analyzeRoute(STOWE_BUNDLE, demoRoute(from, to), departure, vehicle, assumptions, "open_meteo", estimates);
const estimateAt = (...a: Parameters<typeof at> extends [unknown, ...infer R] ? R : never) => at(surfaceSnapshot, ...a);
const FIRST_ESTIMATE_HOUR = surfaceSnapshot.minHistoryHours;
const units = Object.keys(surfaceSnapshot.runs).map(Number);

describe("reconstructed surface", () => {
  it("spans every maintenance scenario when maintenance is unknown", () => {
    for (const unit of units) {
      const range = estimateAt(unit, NOW_INDEX, "unknown", "open_meteo");
      for (const m of SCENARIOS) {
        if (m === "custom" || m === "typical") continue;
        const e = estimateAt(unit, NOW_INDEX, m, "open_meteo");
        expect(e.snowCm!).toBeGreaterThanOrEqual(range.snowRange![0]);
        expect(e.snowCm!).toBeLessThanOrEqual(range.snowRange![1]);
        expect(e.iceMm!).toBeLessThanOrEqual(range.iceRange![1]);
      }
      expect(range.snowCm).toBe(range.snowRange![1]);
    }
  });

  it("applies the custom events only from their own time", () => {
    const events = surfaceSnapshot.customEvents.map((e) => surfaceSnapshot.hours.indexOf(e.timeUtc));
    expect(events.length).toBeGreaterThan(0);
    expect(SCENARIOS).toContain("custom");
    const first = Math.min(...events);
    for (const unit of units) {
      for (let h = FIRST_ESTIMATE_HOUR; h < first; h++) {
        expect(estimateAt(unit, h, "custom", "open_meteo")).toEqual(estimateAt(unit, h, "none", "open_meteo"));
      }
      for (let h = first; h < surfaceSnapshot.hours.length; h++) {
        const own = estimateAt(unit, h, "custom", "open_meteo").snowCm;
        const none = estimateAt(unit, h, "none", "open_meteo").snowCm;
        if (own !== null && none !== null) expect(own).toBeLessThanOrEqual(none + 1e-9);
      }
    }
    const resort = Math.max(...units);
    expect(estimateAt(resort, first, "custom", "open_meteo").snowCm!).toBeLessThan(estimateAt(resort, first, "none", "open_meteo").snowCm!);
  });

  it("treats salting like plowing and keeps estimates nonnegative", () => {
    for (const unit of units) {
      for (let h = FIRST_ESTIMATE_HOUR; h < surfaceSnapshot.hours.length; h += 7) {
        expect(estimateAt(unit, h, "plowed_salted_1h", "nws")).toEqual(estimateAt(unit, h, "plowed_1h", "nws"));
        const e = estimateAt(unit, h, "none", "open_meteo");
        for (const v of [e.snowCm, e.iceMm, e.waterMm]) expect(v === null || v >= 0).toBe(true);
      }
    }
  });

  it("uses the same history for both forecast sources", () => {
    for (const unit of units)
      for (let h = FIRST_ESTIMATE_HOUR; h <= NOW_INDEX; h++)
        expect(estimateAt(unit, h, "none", "nws")).toEqual(estimateAt(unit, h, "none", "open_meteo"));
  });

  it("returns unknown without enough history instead of a dry road", async () => {
    const a = await analyze(A, B, departureRange.min);
    expect(a.profile.every((p) => p.surface.snowCm === null)).toBe(true);
    expect(a.profile.some((p) => p.surface.status === "insufficient_history")).toBe(true);
    expect(a.summary.unknownSurfaceShare).toBe(1);
  });

  it("leaves unknown material unknown", async () => {
    const a = await analyze(A, B);
    const first = a.profile[1];
    expect(first.surface.status).toBe("unknown_material");
    expect(first.surface.snowCm).toBeNull();
  });

  it("shows the weather on a road known to be unpaved although its material is not", async () => {
    const intervals = STOWE_BUNDLE.road!.intervals.map((r) => (r.material === "unknown" ? { ...r, pavement: "unpaved" as const } : r));
    const bundle = { ...STOWE_BUNDLE, road: { ...STOWE_BUNDLE.road!, intervals } };
    const a = await analyzeRoute(bundle, demoRoute(A, B), DEFAULT_DEPARTURE, vehicle, DEFAULT_ASSUMPTIONS, "open_meteo", estimates);
    expect(a.profile[1].surface.status).toBe("estimated");
    expect(a.profile[1].surface.snowCm).not.toBeNull();
  });

  it("reads each road as it is usually treated", async () => {
    const runs = Object.fromEntries(
      Object.entries(surfaceSnapshot.runs).map(([unit, by]) => [unit, { ...by, open_meteo: { ...by.open_meteo, plowed: by.open_meteo.plowed_1h, salted: by.open_meteo.plowed_12h } }]),
    );
    expect(maintenanceOptions(surfaceSnapshot)).not.toContain("typical");
    for (const treatment of ["none", "plowed", "salted"] as const) {
      const surface: SurfaceSnapshot = { ...surfaceSnapshot, runs, intervals: surfaceSnapshot.intervals.map((x) => ({ ...x, treatment })) };
      expect(maintenanceOptions(surface)).toContain("typical");
      const a = await analyzeRoute({ ...STOWE_BUNDLE, surface }, demoRoute(A, B), DEFAULT_DEPARTURE, vehicle, defaultAssumptions(true), "open_meteo", estimates);
      const known = a.profile.filter((p) => p.surface.status === "estimated").map((p) => p.surface);
      expect(known.length).toBeGreaterThan(0);
      for (const s of known) expect(s).toMatchObject({ maintenance: "typical", ...at(surface, s.unit, a.weather.hourIndex, treatment, "open_meteo") });
    }
  });

  it("mirrors the surface on the reversed route", async () => {
    const forward = await analyze(A, B);
    const back = await analyze(B, A);
    const total = forward.profile[forward.profile.length - 1].distanceM;
    for (const i of [100, 900, 1700, 2300]) {
      const f = forward.profile[i];
      const b = back.profile.find((s) => Math.abs(s.distanceM - (total - f.distanceM)) < 1e-6)!;
      expect(b.surface.unit).toBe(f.surface.unit);
      expect(b.surface.snowCm).toBe(f.surface.snowCm);
      expect(b.surface.iceMm).toBe(f.surface.iceMm);
    }
  });

  it("applies maintenance assumptions by jurisdiction only", async () => {
    const none = await analyze(A, B, DEFAULT_DEPARTURE, { ...DEFAULT_ASSUMPTIONS, state: "none", municipal: "none" });
    const plowed = await analyze(A, B, DEFAULT_DEPARTURE, { ...DEFAULT_ASSUMPTIONS, state: "plowed_1h", municipal: "none" });
    none.profile.forEach((s, i) => {
      const p = plowed.profile[i].surface;
      if (s.surface.jurisdiction !== "state") expect(p).toEqual(s.surface);
      else expect(p.maintenance).toBe("plowed_1h");
    });
    expect(none.features.unplowedRatio).toBeGreaterThan(plowed.features.unplowedRatio);
    // The demo heuristic uses road snow, never the ground snow depth from the weather.
    expect(none.features.snowDepthCm).not.toBe(none.conditions.snowDepthCm);
  });
});
