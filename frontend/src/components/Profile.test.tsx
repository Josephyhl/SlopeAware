import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { createHover } from "../lib/hover";
import Profile from "./Profile";
import type { ProfileSample } from "../types";

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

const sample = (distanceM: number): ProfileSample => ({
  distanceM,
  elevationM: 300,
  rawElevationM: 300,
  gradePct: 0,
  radiusM: null,
  structure: false,
  surface: { snowCm: 0, iceMm: 0 } as ProfileSample["surface"],
});
const base = {
  profile: [sample(0), sample(1000)],
  segments: null,
  selectedSegment: null,
  metric: "speed" as const,
  hover: createHover(),
  onMetric: () => undefined,
  cruiseKmh: 30,
};

describe("speed profile", () => {
  it("labels constant mode as the requested speed, not advice", () => {
    render(<Profile {...base} speedMode="constant" speed={{ status: "idle" }} onSpeedMode={() => undefined} />);
    expect(screen.getByTestId("speed-note")).toHaveTextContent("holds the requested 30 km/h everywhere");
    expect(screen.getByTestId("speed-note")).toHaveTextContent("Not a recommended speed");
  });

  it("shows the assumed local speed and switches modes", () => {
    const onSpeedMode = vi.fn();
    const data = { cruiseKmh: 30, driver: "typical", version: "dsp-1", distanceM: [0, 500, 1000], localKmh: [30, 12, 30], stopsM: [], minLocalKmh: 12, slowedShare: 0.2 };
    render(<Profile {...base} speedMode="dynamic" speed={{ status: "ready", data }} onSpeedMode={onSpeedMode} />);
    expect(screen.getByTestId("speed-note")).toHaveTextContent("min 12 km/h");
    expect(screen.getByTestId("speed-note")).toHaveTextContent("not a recommended speed");
    fireEvent.click(screen.getByRole("radio", { name: "Constant" }));
    expect(onSpeedMode).toHaveBeenCalledWith("constant");
  });

  it("keeps geometry-adjusted mode unavailable without a live analysis", () => {
    render(<Profile {...base} speedMode="constant" onSpeedMode={() => undefined} />);
    expect(screen.getByRole("radio", { name: "Geometry-adjusted" })).toBeDisabled();
  });
});
