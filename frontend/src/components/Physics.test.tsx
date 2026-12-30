import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { PhysicsService, SimRate, SimulationResult, SimVehicleResult } from "../services/types";
import type { Vehicle } from "../types";
import PhysicsPanel from "./Physics";

const VEHICLE: Vehicle = { vehicleType: "suv", drivetrain: "awd", tireType: "winter", tractionDevice: "none", transmission: "automatic", speedKmh: 30 };
const rate = (r: number | null, applicable = true, minimum = r): SimRate => ({ rate: r, minimum, applicable });

function vehicleResult(v: Vehicle, route: number): SimVehicleResult {
  return {
    vehicle: v,
    route: { route: rate(route), traction: rate(route), braking: rate(null), cornering: rate(0), combined: rate(route), hill_start: rate(null, false), clearance: rate(null, true, 0.51), no_finite_stop: rate(0) },
    largest: { route: { value: route, startM: 0, endM: 2000 }, traction: null, braking: null, cornering: null, combined: null, hill_start: null, clearance: null, no_finite_stop: null },
    critical: [{ kind: "traction", rate: 0.62, startM: 11300, endM: 12100, peakM: 11800 }],
    length: { exceededM: 1250, share: 0.125 },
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
});

describe("PhysicsPanel", () => {
  it("runs a manual scenario and shows categories, critical and unsupported sections", async () => {
    const service = fake(resultFor);
    const onResult = vi.fn();
    const onFocus = vi.fn();
    render(<PhysicsPanel service={service} analysisId="a1" vehicle={VEHICLE} provider="open_meteo" customEvents={false} onResult={onResult} onFocusRange={onFocus} />);
    expect(screen.getByText(/not a crash or accessibility probability/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Choose a condition" }));
    fireEvent.click(screen.getByRole("radio", { name: "Fresh snow" }));
    fireEvent.change(screen.getByLabelText("Depth (cm)"), { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: /^Run$/ }));
    await screen.findByTestId("physics-results");
    const [, , surface] = service.simulate.mock.calls[0];
    expect(surface).toEqual({ mode: "manual", condition: "fresh_snow", depthCm: 25, densityKgM3: 120 });
    expect(screen.getAllByText("40%").length).toBeGreaterThan(1);
    expect(screen.getByText("83%")).toBeInTheDocument();
    expect(screen.getByText("No stop or not applicable")).toBeInTheDocument();
    expect(screen.getByText("Could not be evaluated")).toBeInTheDocument();
    expect(screen.getByText("≥ 51%")).toBeInTheDocument();
    expect(screen.getByText(/2 traffic lights, each red half of the time/)).toBeInTheDocument();
    expect(screen.getByText("1.3 km")).toBeInTheDocument();
    fireEvent.click(screen.getByText("km 11.3–12.1"));
    expect(onFocus).toHaveBeenCalledWith(11150, 12250);
    expect(screen.getByText(/outside the simulator's friction data/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Up to date/ })).toBeDisabled();
    await waitFor(() => expect(onResult).toHaveBeenLastCalledWith(expect.objectContaining({ critical: expect.any(Array) })));
  });

  it("compares vehicles under the same request", async () => {
    const service = fake(resultFor);
    render(<PhysicsPanel service={service} analysisId="a2" vehicle={VEHICLE} provider="nws" customEvents onResult={() => undefined} />);
    expect(screen.getByRole("option", { name: "Your events" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Compare another vehicle/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Run$/ }));
    await screen.findByTestId("physics-results");
    const [, vehicles, surface] = service.simulate.mock.calls[0];
    expect(vehicles).toHaveLength(2);
    expect(vehicles[1].tireType).toBe("all_season");
    expect(surface).toEqual({ mode: "reconstructed", scenario: "none", provider: "nws", density: "typical" });
    expect(screen.getByRole("table")).toHaveTextContent("2 · All-seasonSUV · AWD / 4WD30%30%—1.3 km");
  });

  it("keeps settings and results when the panel remounts", async () => {
    const service = fake(resultFor);
    const props = { service, analysisId: "a4", vehicle: VEHICLE, provider: "open_meteo" as const, customEvents: false, onResult: () => undefined };
    const { unmount } = render(<PhysicsPanel {...props} />);
    fireEvent.click(screen.getByRole("radio", { name: "Choose a condition" }));
    fireEvent.click(screen.getByRole("button", { name: /^Run$/ }));
    await screen.findByTestId("physics-results");
    unmount();
    render(<PhysicsPanel {...props} />);
    expect(screen.getByRole("radio", { name: "Choose a condition" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("physics-results")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Up to date/ })).toBeDisabled();
  });

  it("shows errors without values", async () => {
    const service = { simulate: vi.fn(async () => Promise.reject(new Error("Run the analysis again"))) };
    render(<PhysicsPanel service={service} analysisId="a3" vehicle={VEHICLE} provider="open_meteo" customEvents={false} onResult={() => undefined} />);
    fireEvent.click(screen.getByRole("button", { name: /^Run$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Run the analysis again");
    expect(screen.queryByTestId("physics-results")).toBeNull();
  });
});
