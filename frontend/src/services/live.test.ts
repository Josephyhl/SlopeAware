import { demoRoute } from "./demo";
import { ApiError, createLiveServices } from "./live";

type Handler = (url: string, init?: RequestInit) => unknown;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockFetch(handler: Handler) {
  const calls: { url: string; method: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method ?? "GET" });
      const out = handler(url, init);
      if (out instanceof Error) throw out;
      return out instanceof Response ? out : json(out);
    }),
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

const route = { ...demoRoute("stowe-visitor-center", "mansfield-base-parking"), id: "0123456789abcdef" };

describe("live services", () => {
  it("reports an unreachable backend instead of falling back to demo data", async () => {
    mockFetch(() => new TypeError("Failed to fetch"));
    const live = createLiveServices();
    await expect(live.routes.search!("Stowe, VT")).rejects.toThrow(/backend is not reachable/);
    mockFetch(() => new Response("proxy error", { status: 502 }));
    await expect(live.routes.search!("Stowe, VT")).rejects.toThrow(/backend is not reachable/);
    expect(live.routes.places()).toEqual([]);
    expect(live.estimates).toBeNull();
  });

  it("sends every vehicle in one model request and maps the reply", async () => {
    const calls = mockFetch((_url, init) => {
      const { vehicles } = JSON.parse(String(init!.body));
      return {
        model: { name: "xgboost_logistic_opt_D", version: "1.0", sha256: "ab", test_mae: 0.024, test_p95_abs_error: 0.115, training_rows: 17125, used_inputs: 84 },
        provider: "nws",
        windows: [{ start_m: 0, end_m: 1800 }],
        results: vehicles.map((v: Record<string, unknown>) => ({
          vehicle: { vehicle_type: v.vehicleType, drivetrain: v.drivetrain, tire_type: v.tireType, traction_device: v.tractionDevice, transmission: v.transmission, speed_kmh: v.speedKmh },
          scenarios: [{ scenario: "none", status: "supported", lower: 0.1, upper: 0.1, windows: 1, window_status: { supported: 1 }, completeness: 1, smoothing_spread: 0, reasons: [] }],
          maintenance_range: { lower: 0.1, upper: 0.1, included: ["none"], excluded: [] },
        })),
        simulator_check: { route_bounds_validated: false, route_bounds_coverage: 0.46, route_runs: 50, window_mae: 0.081, window_max_abs_error: 0.598, ordering_agreement: 0.965 },
        limitations: [],
        inference_s: 0.01,
        departure_utc: "2026-12-25T22:00:00+00:00",
      };
    });
    const v = { vehicleType: "suv", drivetrain: "awd", tireType: "winter", tractionDevice: "none", transmission: "manual", speedKmh: 25 } as const;
    const out = await createLiveServices().model!.estimate("job1", [v, { ...v, tireType: "summer" }], "nws");
    expect(calls).toEqual([{ url: "/api/analysis/job1/estimate", method: "POST" }]);
    expect(out.results.map((r) => r.vehicle)).toEqual([v, { ...v, tireType: "summer" }]);
    expect(out.results[0].scenarios[0].windowStatus).toEqual({ supported: 1, limited: 0, insufficient: 0, outside: 0 });
    expect(out.windows).toEqual([{ startM: 0, endM: 1800 }]);
    expect(out.model.testMae).toBe(0.024);
    expect(out.simulatorCheck).toMatchObject({ routeBoundsValidated: false, routeBoundsCoverage: 0.46 });
  });

  it("maps structured API errors", async () => {
    mockFetch(() => json({ error: { code: "route_too_long", message: "Route is 80 km; the limit is 50 km.", details: null } }, 422));
    const err = await createLiveServices().data.prepare(route, "2026-12-25T15:00:00Z", [], () => undefined).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("route_too_long");
    expect(err.message).toMatch(/limit is 50 km/);
  });

  it("refuses an over-long route without calling the backend", async () => {
    const calls = mockFetch(() => ({}));
    await expect(createLiveServices().data.prepare({ ...route, limitReason: "Too long" }, "", [], () => undefined)).rejects.toThrow("Too long");
    expect(calls).toHaveLength(0);
  });

  it("turns a failed job into an error, not a partial demo", async () => {
    mockFetch((url) => (url.endsWith("/status") ? { id: "j", status: "failed", stage: "terrain", progress: 0.1, message: "No USGS 3DEP coverage" } : url.includes("/api/analysis/j") ? { id: "j", status: "failed", stage: "terrain", progress: 0.1, message: "No USGS 3DEP coverage", result: null } : { id: "j", status: "failed", stage: null, progress: 0, message: null }));
    await expect(createLiveServices().data.prepare(route, "2026-12-25T15:00:00Z", [], () => undefined)).rejects.toThrow(/No USGS 3DEP coverage/);
  });

  it("cancels the backend job when aborted", async () => {
    const calls = mockFetch((_url, init) => (init?.method === "DELETE" ? { id: "j", status: "cancelled" } : { id: "j", status: "running", stage: "terrain", progress: 0.3, message: null }));
    const controller = new AbortController();
    const progress: number[] = [];
    const run = createLiveServices().data.prepare(route, "2026-12-25T15:00:00Z", [], (p) => {
      progress.push(p.progress);
      controller.abort();
    }, controller.signal);
    await expect(run).rejects.toThrow(/Cancelled/);
    expect(progress).toEqual([0.3]);
    expect(calls.some((c) => c.method === "DELETE" && c.url.endsWith("/api/analysis/j"))).toBe(true);
  });

  it("sends custom events and returns routes in API order", async () => {
    const bodies: unknown[] = [];
    mockFetch((_url, init) => {
      if (init?.body) bodies.push(JSON.parse(String(init.body)));
      return {
        routes: [0, 1].map((i) => ({
          id: `${i}`.repeat(16),
          coordinates: route.coordinates,
          distance_m: 12000 + i,
          duration_s: 900,
          geodesic_m: 12000,
          snapped_origin: route.coordinates[0],
          snapped_destination: route.coordinates.at(-1),
          snap_m: [1, 2],
          analyzable: i === 0,
          limit_reason: i === 0 ? null : "Too long",
          time_zone: "America/New_York",
          source: { router: "OSRM", geocoder: "Nominatim", license: "ODbL", retrieved_utc: "2026-12-25T15:00:00Z" },
        })),
      };
    });
    const routes = await createLiveServices().routes.getRoutes(route.origin, route.destination);
    expect(routes.map((r) => r.osrmDistanceM)).toEqual([12000, 12001]);
    expect(routes[1].limitReason).toBe("Too long");
    expect(routes[0].reversed).toBe(false);
    expect(bodies[0]).toMatchObject({ alternatives: true, origin: { lat: route.origin.requested[1] } });
  });
});
