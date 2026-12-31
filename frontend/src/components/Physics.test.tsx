import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useSimulation } from "../hooks/useSimulation";
import type { Coverage, ForecastProvider, PhysicsService, SimRate, SimulationResult, SimVehicleResult } from "../services/types";
import type { Vehicle } from "../types";
import { NO_ASSUMPTIONS } from "./Assumptions";
import PhysicsPanel from "./Physics";

const VEHICLE: Vehicle = { vehicleType: "suv", drivetrain: "awd", tireType: "winter", tractionDevice: "none", transmission: "automatic", speedKmh: 30 };
const rate = (r: number | null, applicable = true, minimum = r): SimRate => ({ rate: r, minimum, applicable });

function vehicleResult(v: Vehicle, route: number): SimVehicleResult {
  return {
    vehicle: v,
    route: { route: rate(route), traction: rate(route), braking: rate(null), cornering: rate(0), combined: rate(route), hill_start: rate(null, false), clearance: rate(null, true, 0.51), no_finite_stop: rate(0) },
    largest: { route: { value: route, startM: 0, endM: 2000 }, traction: null, braking: null, cornering: null, combined: null, hill_start: null, clearance: null, no_finite_stop: null },
    critical: [{ kind: "traction", rate: 0.62, startM: 11300, endM: 12100, peakM: 11800 }],
    length: { exceededM: route < 0.4 ? 1250 : 125, share: 0.0125, atLeast: route < 0.4 },
    coverage: { simulatedM: 10000, share: 0.83, sections: [{ startM: 0, endM: 10000, status: "simulated", reasons: [] }, { startM: 10000, endM: 12000, status: "unsupported", reasons: ["Road material or surface outside the simulator's friction data"] }] },
    windows: [],
    mappedShare: 0,
    lights: 2,
    computeS: 1.2,
  };
}

function fake(result: (vs: Vehicle[]) => SimulationResult) {
  const simulate = vi.fn<PhysicsService["simulate"]>(async (_id, vehicles, _s, onProgress) => {
    onProgress({ status: "running", stage: "simulating", progress: 0.5, windows: 10 });
    return result(vehicles);
  });
  return { simulate };
}

const resultFor = (vs: Vehicle[]): SimulationResult => ({
  id: "s",
  physics: "phys-exp2",
  distanceM: 12000,
  results: vs.map((v, i) => vehicleResult(v, 0.4 - 0.1 * i)),
  limitations: ["Simulated constraint exceedance under assumed physics, not a crash, accident or accessibility probability."],
  windows: 7 * vs.length,
  runtimeS: 0.8,
  stretches: { coverage: { distanceM: 12000, classes: {}, sections: [] } as unknown as Coverage, windows: [], conditional: [] },
});

/** The panel with the simulation behind it, as the app joins them. */
function Panel({ service, on = true, provider = "open_meteo", customEvents = false, onFocusRange }: { service: PhysicsService; on?: boolean; provider?: ForecastProvider; customEvents?: boolean; onFocusRange?: () => void }) {
  const sim = useSimulation(service, "a1", VEHICLE, provider, NO_ASSUMPTIONS, on);
  return on ? <PhysicsPanel sim={sim} assumed={false} customEvents={customEvents} onFocusRange={onFocusRange} /> : null;
}
const LATER = { timeout: 3000 };

describe("PhysicsPanel", () => {
  it("runs by itself, once per pause, and shows categories, critical and unsupported sections", async () => {
    const service = fake(resultFor);
    const onFocus = vi.fn();
    render(<Panel service={service} onFocusRange={onFocus} />);
    expect(screen.getByText(/not a crash or accessibility probability/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Choose a condition" }));
    fireEvent.click(screen.getByRole("radio", { name: "Fresh snow" }));
    fireEvent.change(screen.getByLabelText("Depth (cm)"), { target: { value: "25" } });
    await screen.findByTestId("physics-results", undefined, LATER);
    const [, , surface] = service.simulate.mock.calls[0];
    expect(surface).toEqual({ mode: "manual", condition: "fresh_snow", depthCm: 25, densityKgM3: 120 });
    expect(service.simulate).toHaveBeenCalledTimes(1);
    expect(screen.getAllByText("40%").length).toBeGreaterThan(1);
    expect(screen.getByText("83%")).toBeInTheDocument();
    expect(screen.getByText("No stop or not applicable")).toBeInTheDocument();
    expect(screen.getByText("Could not be evaluated")).toBeInTheDocument();
    expect(screen.getByText("≥ 51%")).toBeInTheDocument();
    expect(screen.getByText(/2 traffic lights, each red half of the time/)).toBeInTheDocument();
    expect(screen.getByText("125 m").parentElement).toHaveTextContent("Over a vehicle limit125 mexpected, 1% of simulated road");
    fireEvent.click(screen.getByText("km 11.3–12.1"));
    expect(onFocus).toHaveBeenCalledWith(11150, 12250);
    expect(screen.getByText(/outside the simulator's friction data/)).toBeInTheDocument();
  });

  it("compares vehicles under the same request", async () => {
    const service = fake(resultFor);
    render(<Panel service={service} provider="nws" customEvents />);
    expect(screen.getByRole("option", { name: "Your events" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Compare another vehicle/ }));
    await screen.findByTestId("physics-results", undefined, LATER);
    const [, vehicles, surface] = service.simulate.mock.calls[0];
    expect(vehicles).toHaveLength(2);
    expect(vehicles[1].tireType).toBe("all_season");
    expect(surface).toEqual({ mode: "reconstructed", scenario: "typical", provider: "nws", density: "typical" });
    expect(screen.getByText(/public roads are plowed every 2 h while it snows/)).toBeInTheDocument();
    expect(screen.getByRole("table")).toHaveTextContent("2 · All-seasonSUV · AWD / 4WD30%30%—≥ 1.25 km");
  });

  it("keeps settings and results while the ML model is shown", async () => {
    const service = fake(resultFor);
    const { rerender } = render(<Panel service={service} />);
    fireEvent.click(screen.getByRole("radio", { name: "Choose a condition" }));
    await screen.findByTestId("physics-results", undefined, LATER);
    rerender(<Panel service={service} on={false} />);
    rerender(<Panel service={service} />);
    expect(screen.getByRole("radio", { name: "Choose a condition" })).toHaveAttribute("aria-checked", "true");
    expect(await screen.findByTestId("physics-results")).toBeInTheDocument();
    expect(service.simulate).toHaveBeenCalledTimes(1);
  });

  it("shows errors without values", async () => {
    const service = { simulate: vi.fn(async () => Promise.reject(new Error("Run the analysis again"))) };
    render(<Panel service={service} />);
    expect(await screen.findByRole("alert", undefined, LATER)).toHaveTextContent("Run the analysis again");
    expect(screen.queryByTestId("physics-results")).toBeNull();
  });
});
