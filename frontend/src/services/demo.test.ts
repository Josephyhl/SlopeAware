import stowe from "../data/stowe_route.json";
import type { Vehicle } from "../types";
import { analyzeRoute } from "./analysis";
import { DEMO_PLACES, STOWE_BUNDLE, UnsupportedRouteError, createDemoServices, demoData, demoEstimate, demoRoute, demoRoutes } from "./demo";
import { reverseControls } from "./road";
import { DEFAULT_DEPARTURE } from "./weather";
import type { RouteFeatures } from "./types";

const [A, B] = DEMO_PLACES.map((p) => p.id);
const vehicle: Vehicle = { vehicleType: "suv", drivetrain: "awd", tireType: "all_season", tractionDevice: "none", transmission: "automatic", speedKmh: 30 };
const features: RouteFeatures = {
  totalDistanceM: 12000,
  maxUphillGradePct: 7,
  maxDownhillGradePct: 3,
  snowCoveredRatio: 0.5,
  icyRatio: 0.2,
  steepIceDistanceM: 300,
  steepSnowDistanceM: 900,
  unplowedRatio: 0.3,
  snowDepthCm: 12,
};

describe("demo route service", () => {
  it("serves the real Phase 9A route unchanged", async () => {
    const route = demoRoute(A, B);
    const line = stowe.features.find((f) => f.properties.role === "route")!;
    expect(route.coordinates).toHaveLength(425);
    expect(route.coordinates[0]).toEqual(line.geometry.coordinates[0]);
    expect(route.osrmDistanceM).toBe(12337.5);
    expect(route.osrmDurationS).toBe(1056.9);
    expect(route.origin.snapped).toEqual([-72.686255, 44.465633]);
    // Haversine stays within 0.5% of the WGS84 geodesic length.
    const along = route.distanceAlongM[route.distanceAlongM.length - 1];
    expect(Math.abs(along - route.geodesicDistanceM) / route.geodesicDistanceM).toBeLessThan(0.005);
  });

  it("reverses the same geometry when swapped", async () => {
    const forward = demoRoute(A, B);
    const back = demoRoute(B, A);
    expect(back.reversed).toBe(true);
    expect(back.origin.id).toBe(B);
    expect(back.coordinates[0]).toEqual(forward.coordinates[424]);
  });

  it("refuses routes it does not have", async () => {
    const [a, b] = DEMO_PLACES;
    expect(() => demoRoute(A, A)).toThrow(UnsupportedRouteError);
    await expect(demoRoutes.getRoutes(a, { ...b, id: "boston" })).rejects.toThrow(/Demo mode/);
    expect(await demoRoutes.getRoutes(a, b)).toHaveLength(1);
    await expect(demoData.prepare({ ...demoRoute(A, B), id: "elsewhere" }, "", [], () => undefined)).rejects.toThrow(/only has the Stowe route/);
  });
});

describe("demo fixtures", () => {
  it("labels the estimate as a demo heuristic in [0, 1]", () => {
    const e = demoEstimate(features, vehicle);
    expect(e.source).toBe("demo_heuristic");
    expect(e.value).toBeGreaterThan(0);
    expect(e.value).toBeLessThan(1);
    expect(e.factors.reduce((s, f) => s + f.weight, 0)).toBeLessThanOrEqual(1 + 1e-9);
  });

  it("moves in the expected direction with vehicle setup", () => {
    const v = (patch: Partial<Vehicle>) => demoEstimate(features, { ...vehicle, ...patch }).value;
    expect(v({ tireType: "winter" })).toBeLessThan(v({}));
    expect(v({ tractionDevice: "snow_chains" })).toBeLessThan(v({}));
    expect(v({ drivetrain: "rwd" })).toBeGreaterThan(v({}));
    const dry = { ...features, snowCoveredRatio: 0, icyRatio: 0, steepIceDistanceM: 0, steepSnowDistanceM: 0, unplowedRatio: 0, maxUphillGradePct: 3 };
    expect(demoEstimate(dry, vehicle).value).toBe(0);
  });

  it("flips stops that apply to one direction only", () => {
    const one = { node: "n", kind: "stop", atM: 100, direction: "forward", applies: true };
    const flipped = reverseControls([one, { ...one, node: "m", direction: null, applies: null }], 1000);
    expect(flipped.map((c) => [c.node, c.atM, c.applies])).toEqual([["m", 900, null], ["n", 900, false]]);
  });
});

describe("analyzeRoute", () => {
  it("covers the route with segments and mirrors grades when reversed", async () => {
    const { estimates } = createDemoServices(0);
    const forward = await analyzeRoute(STOWE_BUNDLE, demoRoute(A, B), DEFAULT_DEPARTURE, vehicle, undefined, undefined, estimates);
    const back = await analyzeRoute(STOWE_BUNDLE, demoRoute(B, A), DEFAULT_DEPARTURE, vehicle, undefined, undefined, estimates);
    const segs = forward.segments;
    expect(segs[0].startM).toBe(0);
    expect(segs[segs.length - 1].endM).toBeCloseTo(forward.profile[forward.profile.length - 1].distanceM);
    // Matches data/processed/stowe_terrain_summary.json from the Python pipeline.
    expect(forward.summary.elevationGainM).toBeCloseTo(288.9, 0);
    expect(forward.summary.elevationLossM).toBeCloseTo(44.1, 0);
    expect(forward.summary.maxUphillGradePct).toBeCloseTo(11.47, 1);
    expect(forward.summary.maxDownhillGradePct).toBeCloseTo(10.68, 1);
    expect(back.summary.elevationGainM).toBeCloseTo(forward.summary.elevationLossM, 6);
    expect(back.summary.elevationLossM).toBeCloseTo(forward.summary.elevationGainM, 6);
    expect(back.summary.maxUphillGradePct).toBe(forward.summary.maxDownhillGradePct);
    expect(back.summary.netGradePct).toBeCloseTo(-forward.summary.netGradePct, 6);
    expect(forward.simulated.elevation).toBe(false);
    expect(forward.simulated.estimate).toBe(true);
    expect(forward.summary.maintenanceShare.reduce((a, b) => a + b.share, 0)).toBeCloseTo(1);
    expect(forward.simulated.surface).toBe(false);
    expect(forward.simulated.road).toBe(false);
    for (const key of ["material", "class", "winter", "access"] as const)
      expect(forward.summary.roadShare[key].reduce((a, c) => a + c.share, 0)).toBeCloseTo(1);
    expect(forward.segments[20].road.name).toBe("Mountain Road");
    expect(back.segments[0].road.highway).toBe("service");
    expect(back.segments[back.segments.length - 2].road.name).toBe("Mountain Road");
  });

  it("produces no estimate without an estimate service", async () => {
    const a = await analyzeRoute(STOWE_BUNDLE, demoRoute(A, B), DEFAULT_DEPARTURE, vehicle);
    expect(a.estimate).toBeNull();
    expect(a.simulated.estimate).toBe(false);
  });

  it("keeps terrain and marks road and surface unknown when those stages failed", async () => {
    const partial = { ...STOWE_BUNDLE, road: null, weather: null, surface: null, errors: { roads: "Overpass timed out", weather: "Open-Meteo failed" } };
    const a = await analyzeRoute(partial, demoRoute(A, B), DEFAULT_DEPARTURE, vehicle);
    expect(a.summary.maxUphillGradePct).toBeCloseTo(11.47, 1);
    expect(a.summary.unknownSurfaceShare).toBe(1);
    expect(a.summary.roadShare.material.every((c) => c.unknown)).toBe(true);
    expect(a.conditions.description).toBe("Weather unavailable");
  });
});
