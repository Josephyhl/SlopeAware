import { render, screen, waitFor, within } from "@testing-library/react";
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
  const NAMES = ["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"];
  const lowest = (v: Record<string, string | number>) => 0.4 + (v.tireType === "winter" ? -0.2 : 0);
  const estimate = (vehicles: Record<string, string | number>[], outside: boolean) => ({
    model: { name: "xgboost_logistic_opt_D", version: "1.0", sha256: "dfc9db23a32df72d", test_mae: 0.0241, test_p95_abs_error: 0.1152, training_rows: 17125, used_inputs: 84 },
    provider: "open_meteo",
    windows: [{ start_m: 0, end_m: 1735 }, { start_m: 1735, end_m: 12408 }],
    results: vehicles.map((v) => ({
      vehicle: { vehicle_type: v.vehicleType, drivetrain: v.drivetrain, tire_type: v.tireType, traction_device: v.tractionDevice, transmission: v.transmission, speed_kmh: v.speedKmh },
      scenarios: NAMES.map((n, i) => (outside ? scenario(n, null, null, "outside") : scenario(n, lowest(v) + i * 0.01, 1, "limited"))),
      maintenance_range: outside ? { lower: null, upper: null, included: [], excluded: ["none"] } : { lower: v.tireType === "winter" ? 0.2 : 0.4, upper: 1, included: ["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"], excluded: [] },
    })),
    simulator_check: { route_bounds_validated: false, route_bounds_coverage: 0.46, route_runs: 50, window_mae: 0.081, window_max_abs_error: 0.598, ordering_agreement: 0.965 },
    limitations: ["It is not an accident probability, a guarantee that the road is passable, or advice to drive."],
    inference_s: 0.07,
    departure_utc: "2026-12-25T22:00:00+00:00",
    comparison:
      vehicles.length > 1
        ? NAMES.map((n, i) => ({
            scenario: n,
            compared_m: outside ? 0 : 12408,
            compared_share: outside ? 0 : 1,
            values: outside ? [] : vehicles.map((v) => ({ lower: lowest(v) + i * 0.01, upper: 1, status: "limited" })),
            excluded: outside ? [{ start_m: 0, end_m: 12408, reasons: ["min_turn_radius_m = 10.4, training range 15.1–495"] }] : [],
          }))
        : undefined,
  });

  /** A route whose last 2.4 km the model cannot judge; the simulator can judge all but the last 400 m. */
  const classes = (m: Record<string, number>) =>
    Object.fromEntries(Object.entries({ supported: "Model supported", limited: "Limited confidence", physics: "Physics simulator", conditional: "Depends on the assumed material", outside: "Outside model domain", insufficient: "Insufficient data", basic: "Basic analysis only" }).map(([k, label]) => [k, { label, m: m[k] ?? 0, share: (m[k] ?? 0) / 12408 }]));
  const wet = { status: "outside", feature: "min_turn_radius_m", message: "min_turn_radius_m = 10.4, training range 15.1–495", text: "Tightest curve 10.4 m is below the trained range.", cause: "Sharp bend", where: "km 10.0–12.0" };
  const partial = (vehicles: Record<string, string | number>[]) => {
    const value = (v: Record<string, string | number>) => (v.tireType === "winter" ? 0.03 : 0.08);
    const scenarioOf = (n: string, v: Record<string, string | number>) => ({
      ...scenario(n, null, null, "outside"),
      reasons: [wet],
      partial: { lower: value(v), upper: 0.2, covered_m: 10008, covered_share: 0.807, excluded: [{ start_m: 10008, end_m: 12408, reasons: [wet.text] }] },
      window_values: [
        { start_m: 0, end_m: 10008, status: "limited", value: value(v), reasons: [] },
        { start_m: 10008, end_m: 12008, status: "outside", value: null, reasons: [0] },
        { start_m: 12008, end_m: 12408, status: "outside", value: null, reasons: [0] },
      ],
      coverage: {
        distance_m: 12408,
        classes: classes({ limited: 10008, outside: 2400 }),
        sections: [
          { start_m: 0, end_m: 10008, class: "limited", label: "Limited confidence", reasons: ["Road width unknown."] },
          { start_m: 10008, end_m: 12408, class: "outside", label: "Outside model domain", reasons: [wet.text] },
        ],
      },
    });
    const all = estimate(vehicles, true);
    return {
      ...all,
      results: all.results.map((r, i) => ({ ...r, scenarios: NAMES.map((n) => scenarioOf(n, vehicles[i])) })),
      comparison: all.comparison?.map((c) => ({ ...c, compared_m: 10008, compared_share: 0.807, values: vehicles.map((v) => ({ lower: value(v), upper: 0.2, status: "limited" })), excluded: [{ start_m: 10008, end_m: 12408, reasons: [wet.text] }] })),
    };
  };
  const simulated = ({ vehicles, scope }: { vehicles: Record<string, string | number>[]; scope?: string }) => {
    const cases = (rate: number) => ({ rate, minimum: rate, applicable: true });
    const instead = scope === "without_estimate";
    return {
      id: "sim1", status: "completed", stage: "done", progress: 1, message: null, windows: 2, runtime_s: 1,
      result: {
        physics: "phys-exp2", distance_m: 12408, limitations: [],
        results: vehicles.map((v) => ({
          vehicle: { vehicle_type: v.vehicleType, drivetrain: v.drivetrain, tire_type: v.tireType, traction_device: v.tractionDevice, transmission: v.transmission, speed_kmh: v.speedKmh },
          route: { route: cases(v.tireType === "winter" ? 0.21 : 0.64), traction: cases(0.05), clearance: cases(v.tireType === "winter" ? 0 : 0.3) },
          largest: {}, critical: [{ kind: "hill_start", rate: 0.9, start_m: 12100, end_m: 12100, peak_m: 12100 }],
          length: { exceeded_m: v.tireType === "winter" ? 210 : 1640, share: 0.05, at_least: v.tireType === "studded_winter" }, mapped_share: 0, lights: 0, compute_s: 1,
          coverage: { simulated_m: 12008, share: 0.968, sections: [{ start_m: 12008, end_m: 12408, status: "unsupported", reasons: ["No friction data"] }] },
          windows: [
            ...(instead ? [] : [{ start_m: 0, end_m: 10008, status: "simulated", reason: null, rate: 0.64, text: null }]),
            { start_m: 10008, end_m: 12008, status: "simulated", reason: null, rate: 0.12, text: null },
            { start_m: 12008, end_m: 12408, status: "unsupported", reason: "unresolved", rate: null, text: "No source names the road material" },
          ],
        })),
        coverage: {
          distance_m: 12408,
          classes: classes(instead ? { limited: 10008, physics: 2000, outside: 400 } : { physics: 12008, insufficient: 400 }),
          sections: instead
            ? [
                { start_m: 0, end_m: 10008, class: "limited", label: "Limited confidence", reasons: ["Road width unknown."] },
                { start_m: 10008, end_m: 12008, class: "physics", label: "Physics simulator", reasons: [wet.text] },
                { start_m: 12008, end_m: 12408, class: "outside", label: "Outside model domain", reasons: [wet.text] },
              ]
            : [
                { start_m: 0, end_m: 12008, class: "physics", label: "Physics simulator", reasons: [] },
                { start_m: 12008, end_m: 12408, class: "insufficient", label: "Insufficient data", reasons: [] },
              ],
        },
        conditional: [],
      },
    };
  };
  const approach = [1000, 3000].map((length_m) => ({
    length_m, start_m: 12408 - length_m, end_m: 12408, whole_route: false,
    terrain: { max_uphill_grade_pct: 23.5, max_uphill_at_m: 12300, max_downhill_grade_pct: -6.6, max_downhill_at_m: 11800, mean_abs_grade_pct: 5.6, net_grade_pct: 4.7, elevation_gain_m: 53, elevation_loss_m: 6 },
    curves: [{ at_m: 12290, radius_m: 14.2, turn: "right" }],
    road: {
      surfaces: [{ type: "gravel", status: "confirmed", pavement: "unpaved", distance_m: length_m - 150 }, { type: "unknown", status: "unknown", pavement: null, distance_m: 150 }],
      unpaved_m: length_m - 150, classes: [{ highway: "unclassified", service: null, distance_m: length_m - 150 }, { highway: "service", service: "driveway", distance_m: 150 }], responsibility_m: { municipal: length_m }, restrictions: [{ kind: "private", value: "driveway", source: "osm", start_m: 12260, end_m: 12408 }],
    },
    stops: [],
    surface: { open_meteo: { none: { snow_cm: [0, 2.1], ice_mm: [0, 0], water_mm: [0, 3.6], temperature_c: [1.9, 1.9], unknown_m: 150 }, plowed_1h: { snow_cm: [0, 1], ice_mm: [0, 0], water_mm: [0, 3.6], temperature_c: [1.9, 1.9], unknown_m: 150 } } },
    demanding: [{ start_m: 12250, end_m: 12400, factors: [{ kind: "steep_uphill", value: 23.5 }, { kind: "sharp_curve", value: 14.2, turn: "right" }, { kind: "surface", value: "unknown" }] }],
    missing: [{ what: "material", distance_m: 150 }, { what: "winter_policy", distance_m: length_m }],
  }));

  function backend(analysis: "ok" | "fail", model: "limited" | "outside" | "partial" = "limited") {
    const calls: string[] = [];
    let simulation: ReturnType<typeof simulated>;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
        if (url.startsWith("/api/suggest")) return reply({ candidates: url.includes("Stowe") ? [candidate("Stowe Visitor Center", A.coordinates[0][1], A.coordinates[0][0]), candidate("Stowe High School", 44.46, -72.69)] : [] });
        if (url.startsWith("/api/geocode")) return reply({ candidates: url.includes("Stowe") ? [candidate("Stowe Visitor Center", A.coordinates[0][1], A.coordinates[0][0]), candidate("Stowe High School", 44.46, -72.69)] : [candidate("Mansfield Base Lodge", A.coordinates.at(-1)![1], A.coordinates.at(-1)![0])] });
        if (url === "/api/routes") return reply({ routes: [apiRoute] });
        if (url === "/api/analysis") return reply({ id: "job1", status: "running", stage: "terrain", progress: 0.35, message: null }, 202);
        if (url.endsWith("/estimate")) {
          const { vehicles, assumptions } = JSON.parse(String(init!.body));
          return reply({ ...(model === "partial" ? partial(vehicles) : estimate(vehicles, model === "outside")), assumptions });
        }
        if (url.endsWith("/simulate")) return reply((simulation = simulated(JSON.parse(String(init!.body)))));
        if (url.startsWith("/api/simulation/")) return reply(simulation);
        if (url.endsWith("/status")) return reply({ id: "job1", status: analysis === "ok" ? "partial" : "failed", stage: null, progress: 1, message: analysis === "ok" ? null : "Terrain failed: no USGS 3DEP coverage" });
        return reply({ id: "job1", status: analysis === "ok" ? "partial" : "failed", stage: null, progress: 1, message: analysis === "ok" ? null : "Terrain failed: no USGS 3DEP coverage", result: analysis === "ok" ? { ...result, approach: model === "partial" ? approach : undefined } : null });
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

  const askModel = async (user: ReturnType<typeof userEvent.setup>) => user.click(await screen.findByRole("radio", { name: "ML model v1.0" }, { timeout: 3000 }));

  it("shows the physics simulator by default and compares setups with it", async () => {
    const calls = backend("ok");
    const user = userEvent.setup();
    render(<App services={createLiveServices()} />);
    await plan(user);
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    const summary = (await screen.findByText("of 12.0 km", undefined, { timeout: 4000 })).closest("section")!;
    expect(summary).toHaveTextContent("Physics simulator");
    expect(summary).toHaveTextContent("1.64 km");
    expect(within(summary).getByRole("button", { name: /Hardest stretch: km 12\.10Hill start · over the limit in 90% of cases/ })).toBeInTheDocument();
    expect(summary).toHaveTextContent("ground clearance somewhere in 30% of cases");
    expect(summary).toHaveTextContent("The simulator has a value on 97% of the route.");
    expect(screen.getByRole("radio", { name: "Physics simulator" })).toHaveAttribute("aria-checked", "true");
    const coverage = screen.getByRole("heading", { name: "Data coverage" }).closest("details")!;
    expect(coverage).toHaveTextContent("Simulated, hardest window: a vehicle limit exceeded in 64% of cases.");
    expect(within(coverage).queryByText(/model value|Model supported/)).not.toBeInTheDocument();
    const sent = () => vi.mocked(fetch).mock.calls.filter(([u]) => String(u).endsWith("/simulate")).map(([, i]) => JSON.parse(String(i!.body)));
    expect(sent()).toHaveLength(1);
    expect(sent()[0].scope).toBeUndefined();

    // Another vehicle is simulated by itself, on the same analysis.
    await user.click(screen.getByRole("button", { name: /SUV/ }));
    await user.selectOptions(screen.getByLabelText("Tires"), "winter");
    await waitFor(() => expect(summary).toHaveTextContent("210 m"), { timeout: 3000 });
    expect(summary).not.toHaveTextContent("ground clearance");

    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(await screen.findByRole("button", { name: "AWD / 4WD with Winter tires: 210 m (your setup)" }, { timeout: 3000 })).toBeInTheDocument();
    expect(sent().at(-1).vehicles).toHaveLength(12);
    expect(screen.getByRole("button", { name: "FWD with All-season tires: 1.64 km" })).toHaveTextContent("+1.43 km");
    expect(screen.getByRole("button", { name: "FWD with Studded winter tires: ≥ 1.64 km" })).not.toHaveTextContent("+");
    expect(calls.filter((c) => c === "POST /api/analysis")).toHaveLength(1);
  });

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
    await askModel(user);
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
    await askModel(user);
    expect(await screen.findByText("No model estimate for this route", undefined, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getAllByText("Outside training domain").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/min_turn_radius_m = 10.4/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/%–100%/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /compare/i }));
    expect(await screen.findByText(/No comparison: outside training domain/)).toBeInTheDocument();
  });

  it("simulates what the model cannot judge and keeps both kinds of result apart", async () => {
    const calls = backend("ok", "partial");
    const user = userEvent.setup();
    render(<App services={createLiveServices()} />);
    await plan(user);
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    await askModel(user);
    // The model's own part of the route is shown, with how much of it that is.
    expect(await screen.findByText("on 81% of the route", undefined, { timeout: 3000 })).toBeInTheDocument();
    const coverage = (await screen.findByRole("heading", { name: "Data coverage" })).closest("details")!;
    expect(await within(coverage).findByText(/km 10\.0–12\.0 · Physics simulator/, undefined, { timeout: 3000 })).toBeInTheDocument();
    expect(within(coverage).getByText(/in 12% of cases\. This is not a model value/)).toBeInTheDocument();
    expect(within(coverage).getByText("Simulator: No source names the road material")).toBeInTheDocument();
    const simulate = vi.mocked(fetch).mock.calls.filter(([u]) => String(u).endsWith("/simulate")).map(([, i]) => JSON.parse(String(i!.body)));
    expect(simulate).toHaveLength(1);
    expect(simulate[0]).toMatchObject({ scope: "without_estimate", surface: { mode: "reconstructed", scenario: "none" } });

    await user.click(within(coverage).getByRole("radio", { name: "By reason" }));
    expect(within(coverage).getByText("Sharp bend").closest("details")).toHaveTextContent("Outside what the model supports · 2 stretches · 2.40 km");

    await user.click(screen.getByRole("button", { name: /compare/i }));
    expect(await screen.findByRole("button", { name: "AWD / 4WD with Studded winter tires: 8%" })).toBeInTheDocument();
    expect(screen.getByText(/Compared on 81% of the route/)).toHaveTextContent("The other 2.40 km are left out");
    expect(calls.filter((c) => c === "POST /api/analysis")).toHaveLength(1);
  });

  it("opens the final approach, zooms the profile to it and takes assumptions there", async () => {
    backend("ok", "partial");
    const user = userEvent.setup();
    render(<App services={createLiveServices()} />);
    await plan(user);
    await user.click(screen.getByRole("button", { name: /analyze route/i }));
    await user.click(await screen.findByRole("button", { name: /Final 1 km to the destination.*Final approach/ }, { timeout: 3000 }));
    const section = screen.getByRole("heading", { name: "Final approach" }).closest("details")!;
    expect(section.open).toBe(true);
    expect(section).toHaveTextContent("14 m radius right at km 12.29");
    expect(section).toHaveTextContent("Gravel (confirmed), 0.85 km");
    expect(section).toHaveTextContent("Service, driveway, 0.15 km");
    expect(section).toHaveTextContent("Private (driveway), km 12.26–12.41, osm");
    expect(section).toHaveTextContent("0.0 to 2.1 cm");
    expect(section).toHaveTextContent("23.5% uphill · right turn of 14 m radius · surface unknown");
    expect(section).toHaveTextContent("A driveway or parking area that is not on the route is not part of this analysis.");
    expect(screen.getByRole("button", { name: "km 11.4–12.4 · show whole route" })).toBeInTheDocument();
    await user.click(within(section).getByRole("radio", { name: "3 km" }));
    expect(screen.getByRole("button", { name: "km 9.4–12.4 · show whole route" })).toBeInTheDocument();

    const sent = () => vi.mocked(fetch).mock.calls.filter(([u]) => String(u).endsWith("/estimate")).map(([, i]) => JSON.parse(String(i!.body)).assumptions);
    expect(sent().at(-1)).toEqual([]);
    await user.selectOptions(screen.getByLabelText("Assumed material"), "gravel");
    await user.click(screen.getByRole("button", { name: "Assume this" }));
    await waitFor(() => expect(sent().at(-1)).toEqual([{ start_m: 9408, end_m: 12408, material: "gravel", maintenance: null }]));
    expect(await screen.findByText(/^This result rests on what you assumed about the road/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove all" }));
    await waitFor(() => expect(sent().at(-1)).toEqual([]));
    await waitFor(() => expect(screen.queryByText(/^This result rests on what you assumed/)).not.toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "km 9.4–12.4 · show whole route" }));
    expect(screen.queryByRole("button", { name: /show whole route/ })).not.toBeInTheDocument();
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
