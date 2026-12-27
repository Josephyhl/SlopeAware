import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { createDemoServices, demoRoute, STOWE_BUNDLE } from "./services/demo";
import { createLiveServices } from "./services/live";

vi.mock("./map/RouteMap", () => ({ default: () => <div data-testid="map" /> }));

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

const setup = () => {
  const user = userEvent.setup();
  render(<App services={createDemoServices(0)} />);
  return user;
};

describe("App", () => {
  it("shows the real route and an empty analysis state", async () => {
    setup();
    expect(await screen.findByText("12.3 km")).toBeInTheDocument();
    expect(screen.getByText("Real route")).toBeInTheDocument();
    expect(screen.getByText("No analysis yet")).toBeInTheDocument();
  });

  it("labels the analysis as simulated, never as a prediction", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    expect((await screen.findAllByText("Simulated exceedance")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Demo heuristic").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Not a crash probability/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/probability of (an )?accident/i)).not.toBeInTheDocument();
    expect(screen.getByText(/does not come from simulator trials or the frozen v1.0 model/)).toBeInTheDocument();
  });

  it("puts a summary first and keeps the details closed", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    const summary = await screen.findByRole("region", { name: /expected|clear|unknown|snow/i });
    expect(summary).toHaveTextContent("Road surface");
    expect(summary).toHaveTextContent("Steepest grade");
    expect(summary).toHaveTextContent(/Hardest stretch: km/);
    const details = [...document.querySelectorAll("details")].filter((d) => d.querySelector("summary h3"));
    expect(details.map((d) => d.querySelector("summary h3")!.textContent)).toEqual(["Simulated exceedance", "Most demanding segments", "Road surface", "Weather", "Terrain", "Road", "Data sources"]);
    expect(details.every((d) => !d.open)).toBe(true);
  });

  it("shows real terrain from USGS 3DEP with its provenance", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    expect(await screen.findByText("USGS 3DEP 1 m")).toBeInTheDocument();
    expect(screen.getAllByText("11.5%").length).toBeGreaterThan(0);
    expect(screen.getByText("289 m")).toBeInTheDocument();
    await user.click(screen.getByText("Data sources"));
    expect(await screen.findByText("Terrain record")).toBeInTheDocument();
    expect(screen.getByText(/NAVD 88/)).toBeInTheDocument();
    expect(screen.queryByText(/not DEM data/)).not.toBeInTheDocument();
  });

  it("shows real road attributes with unknowns and maintenance kept as an assumption", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    expect(await screen.findByText("Road")).toBeInTheDocument();
    expect(screen.getAllByText("OSM · VTrans").length).toBeGreaterThan(0);
    expect(screen.getByText(/Asphalt 99\.6%/)).toBeInTheDocument();
    expect(screen.getByText(/State plan, priority 3 89%/)).toBeInTheDocument();
    expect(screen.getByText(/not that the road was plowed or treated/)).toBeInTheDocument();
    expect(screen.getByText(/VTrans priority is a service target, not a plowing record/)).toBeInTheDocument();
    await user.click(screen.getByText("Data sources"));
    expect(await screen.findByText("Road record")).toBeInTheDocument();
    expect(screen.getByText(/corridor map on page 10/)).toBeInTheDocument();
    expect(screen.getByText("Plowing and salting").closest("li")).toHaveTextContent("Assumed");
  });

  it("shows the real weather snapshot as not live and the road surface as an estimate", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    expect(await screen.findByText("Weather")).toBeInTheDocument();
    expect(screen.getAllByText(/not live/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Observed at KMVL/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing on this road was measured/)).toBeInTheDocument();
    await user.click(screen.getByText("Data sources"));
    expect(await screen.findByText("Weather record")).toBeInTheDocument();
    expect(screen.getByText("Snow, ice and water on the road surface").closest("li")).toHaveTextContent("Estimate");
    expect(screen.getByText("Surface record")).toBeInTheDocument();
    expect(screen.getByText(/no interval is statistically calibrated/)).toBeInTheDocument();
    expect(screen.getByText(/Freezing rain: not provided/)).toBeInTheDocument();
  });

  it("recomputes the surface when the maintenance assumption changes", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    const state = await screen.findByRole("combobox", { name: /maintenance on state highway/i });
    expect(state).toHaveValue("unknown");
    expect(screen.getAllByText(/max, upper end/).length).toBeGreaterThan(0);
    await user.selectOptions(state, "none");
    await waitFor(() => expect(screen.getByRole("combobox", { name: /maintenance on state highway/i })).toHaveValue("none"));
    expect(screen.getByRole("table", { name: /scenario comparison/i })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: /sensitivity/i })).toBeInTheDocument();
  });

  it("blocks unknown locations instead of pretending to search", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    const [origin] = screen.getAllByRole("combobox");
    await user.clear(origin);
    await user.type(origin, "Boston Common");
    expect(screen.getByText(/Choose an origin: choose one from the list/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /analyze route/i })).toBeDisabled();
    expect(screen.getByText(/No demo location matches/)).toBeInTheDocument();
  });

  it("swaps origin and destination", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /swap origin and destination/i }));
    await waitFor(() => expect(screen.getAllByRole("combobox")[0]).toHaveValue("Mansfield Base Area parking"));
    expect(await screen.findByText(/Shown in reverse/)).toBeInTheDocument();
  });

  it("compares vehicle setups on the analyzed route", async () => {
    const user = setup();
    await screen.findByText("12.3 km");
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    await screen.findAllByText("Simulated exceedance");
    await user.click(screen.getByRole("button", { name: /compare/i }));
    const cell = await screen.findByRole("button", { name: /AWD \/ 4WD with Studded winter tires/ });
    await user.click(cell);
    expect(cell).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("What lowers it most (one change)")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: /your setup compared with the selected setup/i })).toHaveTextContent("Vehicle multiplier m");

    await user.click(screen.getByRole("button", { name: /how is this % calculated/i }));
    expect(screen.getByRole("table", { name: "Route hazard terms" })).toBeInTheDocument();
    expect(screen.getAllByText(/^1 − e\^\(−1\.6 × /).length).toBe(2);

    await user.click(screen.getByRole("button", { name: /use this setup/i }));
    expect(await screen.findByRole("button", { name: /AWD \/ 4WD with Studded winter tires: \d+% \(your setup\)/ })).toBeInTheDocument();
  });
});

describe("App in live mode", () => {
  const A = demoRoute("stowe-visitor-center", "mansfield-base-parking");
  const apiRoute = {
    id: "0123456789abcdef",
    coordinates: A.coordinates,
    distance_m: 12408,
    duration_s: 1000,
    geodesic_m: 12400,
    snapped_origin: A.coordinates[0],
    snapped_destination: A.coordinates.at(-1),
    snap_m: [3, 4],
    analyzable: true,
    limit_reason: null,
    time_zone: "America/New_York",
    source: { router: "OSRM", geocoder: "Nominatim", license: "ODbL", retrieved_utc: "2026-12-25T20:00:00Z" },
  };
  const candidate = (label: string, lat: number, lon: number) => ({ label, detail: "Vermont, United States", lat, lon, source: "nominatim" });
  const result = {
    terrain: STOWE_BUNDLE.terrain,
    road: STOWE_BUNDLE.road,
    weather: STOWE_BUNDLE.weather,
    surface: STOWE_BUNDLE.surface,
    focus: { Start: 0, "Highest point": 12300, Destination: 12408 },
    availability: { terrain: { coverage: 1, windows: 22 }, roads: { material_known_share: 0.99, vtrans_applied: true }, weather: { samples: 18, open_meteo_cells: 5, nws_cells: 0, errors: { nws: "NWS returned HTTP 503" } }, surface: { units: 5, hours: 97 } },
    errors: {},
    timings: { terrain: 21.8, weather: 13 },
  };

  const scenario = (name: string, lower: number | null, upper: number | null, status: string) => ({
    scenario: name,
    status,
    lower,
    upper,
    windows: 7,
    window_status: { supported: 0, limited: status === "limited" ? 7 : 6, insufficient: 0, outside: status === "outside" ? 1 : 0 },
    completeness: 0.99,
    smoothing_spread: 0.12,
    reasons:
      status === "outside"
        ? [{ status: "outside", feature: "min_turn_radius_m", message: "min_turn_radius_m = 10.4, training range 15.1–495", where: "km 0.0–1.7" }]
        : [{ status: "limited", feature: "avg_road_width_m", message: "Road width unknown; the fitted median is used", where: "km 0.0–1.7" }],
  });
  const estimate = (vehicles: Record<string, string | number>[], outside: boolean) => ({
    model: { name: "xgboost_logistic_opt_D", version: "1.0", sha256: "dfc9db23a32df72d", test_mae: 0.0241, test_p95_abs_error: 0.1152, training_rows: 17125, used_inputs: 84 },
    provider: "open_meteo",
    windows: [{ start_m: 0, end_m: 1735 }, { start_m: 1735, end_m: 12408 }],
    results: vehicles.map((v) => ({
      vehicle: { vehicle_type: v.vehicleType, drivetrain: v.drivetrain, tire_type: v.tireType, traction_device: v.tractionDevice, transmission: v.transmission, speed_kmh: v.speedKmh },
      scenarios: ["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"].map((n, i) => (outside ? scenario(n, null, null, "outside") : scenario(n, 0.4 + i * 0.01 + (v.tireType === "winter" ? -0.2 : 0), 1, "limited"))),
      maintenance_range: outside ? { lower: null, upper: null, included: [], excluded: ["none"] } : { lower: v.tireType === "winter" ? 0.2 : 0.4, upper: 1, included: ["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"], excluded: [] },
    })),
    simulator_check: { route_bounds_validated: false, route_bounds_coverage: 0.46, route_runs: 50, window_mae: 0.081, window_max_abs_error: 0.598, ordering_agreement: 0.965 },
    limitations: ["It is not an accident probability, a guarantee that the road is passable, or advice to drive."],
    inference_s: 0.07,
    departure_utc: "2026-12-25T22:00:00+00:00",
  });

  function backend(analysis: "ok" | "fail", model: "limited" | "outside" = "limited") {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
        if (url.startsWith("/api/suggest")) return reply({ candidates: url.includes("Stowe") ? [candidate("Stowe Visitor Center", A.coordinates[0][1], A.coordinates[0][0]), candidate("Stowe High School", 44.46, -72.69)] : [] });
        if (url.startsWith("/api/geocode")) return reply({ candidates: url.includes("Stowe") ? [candidate("Stowe Visitor Center", A.coordinates[0][1], A.coordinates[0][0]), candidate("Stowe High School", 44.46, -72.69)] : [candidate("Mansfield Base Lodge", A.coordinates.at(-1)![1], A.coordinates.at(-1)![0])] });
        if (url === "/api/routes") return reply({ routes: [apiRoute] });
        if (url === "/api/analysis") return reply({ id: "job1", status: "running", stage: "terrain", progress: 0.35, message: null }, 202);
        if (url.endsWith("/estimate")) return reply(estimate(JSON.parse(String(init!.body)).vehicles, model === "outside"));
        if (url.endsWith("/status")) return reply({ id: "job1", status: analysis === "ok" ? "partial" : "failed", stage: null, progress: 1, message: analysis === "ok" ? null : "Terrain failed: no USGS 3DEP coverage" });
        return reply({ id: "job1", status: analysis === "ok" ? "partial" : "failed", stage: null, progress: 1, message: analysis === "ok" ? null : "Terrain failed: no USGS 3DEP coverage", result: analysis === "ok" ? result : null });
      }),
    );
    return calls;
  }

  beforeEach(() => vi.useFakeTimers({ toFake: ["Date"], now: Date.parse(STOWE_BUNDLE.weather!.validTimeUtc) }));
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  async function plan(user: ReturnType<typeof userEvent.setup>) {
    const [origin, destination] = screen.getAllByRole("combobox");
    // Suggestions appear after a pause in typing; arrow keys and Enter pick one.
    await user.type(origin, "Stowe Visitor");
    expect(await screen.findByText("Stowe High School")).toBeInTheDocument();
    await user.keyboard("{ArrowDown}{Enter}");
    expect(origin).toHaveValue("Stowe Visitor Center");
    // Enter with nothing highlighted runs the full geocoder search.
    await user.type(destination, "Mansfield base{Enter}");
    await user.click(await screen.findByText("Mansfield Base Lodge"));
    await screen.findByText("12.4 km");
  }

  it("suggests while typing, searches on Enter, analyzes with progress and shows the frozen model", async () => {
    const calls = backend("ok");
    const user = userEvent.setup();
    render(<App services={createLiveServices()} />);
    expect(screen.queryByText(/Offline demo/)).not.toBeInTheDocument();
    await plan(user);
    expect(calls.filter((c) => c.includes("geocode"))).toHaveLength(1);
    // One suggestion request per pause, not one per keystroke.
    expect(calls.filter((c) => c.includes("/api/suggest?q=Stowe%20Visitor"))).toHaveLength(1);
    expect(calls.filter((c) => c.includes("/api/suggest")).length).toBeLessThanOrEqual(3);
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    expect(await screen.findByText("Sampling USGS 3DEP lidar elevation")).toBeInTheDocument();
    expect((await screen.findAllByText("40%–44%", undefined, { timeout: 3000 })).length).toBe(2);
    expect(screen.getByText("Diagnostic")).toBeInTheDocument();
    expect(screen.getByText(/Not a route probability or interval/)).toHaveTextContent("46% of 50 cases");
    expect(screen.getAllByText("40%–100%").every((e) => e.closest("details"))).toBe(true);
    expect(screen.getAllByText("Limited confidence").length).toBeGreaterThan(0);
    expect(screen.getByText(/split into 2 windows/)).toBeInTheDocument();
    expect(screen.queryByText("Demo formula")).not.toBeInTheDocument();
    expect(screen.queryByText("Demo heuristic")).not.toBeInTheDocument();
    expect(screen.getByText("289 m")).toBeInTheDocument();
    const sent = () => vi.mocked(fetch).mock.calls.filter(([u]) => String(u).endsWith("/estimate")).map(([, i]) => JSON.parse(String(i!.body)));
    expect(sent()[0].vehicles[0]).toMatchObject({ vehicleType: "suv", speedKmh: 30, transmission: "automatic" });

    await user.click(screen.getByRole("button", { name: /SUV/ }));
    await user.selectOptions(screen.getByLabelText("Tires"), "winter");
    expect((await screen.findAllByText("20%–24%")).length).toBe(2);
    expect(calls.filter((c) => c === "POST /api/analysis")).toHaveLength(1);
    expect(sent().at(-1).vehicles[0].tireType).toBe("winter");

    await user.click(screen.getByText("Data sources"));
    expect(await screen.findByText("Data availability for this analysis")).toBeInTheDocument();
    expect(screen.getByText(/NWS returned HTTP 503/)).toBeInTheDocument();
    expect(screen.getAllByText(/Retrieved 2026-12/).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: /compare/i }));
    const cell = await screen.findByRole("button", { name: "AWD / 4WD with Studded winter tires: 40%" });
    expect(sent().at(-1).vehicles).toHaveLength(12);
    await user.click(cell);
    expect(calls.filter((c) => c === "POST /api/analysis")).toHaveLength(1);
  });

  it("explains a route outside the training domain instead of showing a number", async () => {
    backend("ok", "outside");
    const user = userEvent.setup();
    render(<App services={createLiveServices()} />);
    await plan(user);
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    expect(await screen.findByText("No model estimate for this route", undefined, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getAllByText("Outside training domain").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/min_turn_radius_m = 10.4/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/%–100%/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /compare/i }));
    expect(await screen.findByText(/No comparison: outside training domain/)).toBeInTheDocument();
  });

  it("shows the backend error and never substitutes demo data", async () => {
    backend("fail");
    const user = userEvent.setup();
    render(<App services={createLiveServices()} />);
    await plan(user);
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    expect(await screen.findByText("Analysis failed", undefined, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByText(/no USGS 3DEP coverage/)).toBeInTheDocument();
    expect(screen.getByText("No substitute data is shown.")).toBeInTheDocument();
    expect(screen.queryByText("289 m")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("requests the real return route when swapped", async () => {
    const calls = backend("ok");
    const user = userEvent.setup();
    render(<App services={createLiveServices()} />);
    await plan(user);
    await user.click(screen.getByRole("button", { name: /swap origin and destination/i }));
    await waitFor(() => expect(calls.filter((c) => c === "POST /api/routes")).toHaveLength(2));
    const bodies = vi.mocked(fetch).mock.calls.filter(([u]) => u === "/api/routes").map(([, i]) => JSON.parse(String(i!.body)));
    expect(bodies[1].origin).toEqual(bodies[0].destination);
    expect(screen.queryByText(/Shown in reverse/)).not.toBeInTheDocument();
  });
});
