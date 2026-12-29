import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PartialResult } from "./ModelCard";

describe("PartialResult", () => {
  it("shows the covered share and names each unsupported section", () => {
    const excluded = [{ startM: 17195, endM: 19105, reasons: ["max_uphill_grade_pct = 24.81 at km 19.1, training range 0–19.99", "radius"] }];
    render(
      <PartialResult
        partials={[
          { lower: 0.008, upper: 0.011, coveredM: 15285, coveredShare: 0.8, excluded },
          { lower: 0.009, upper: 0.012, coveredM: 15285, coveredShare: 0.8, excluded },
        ]}
      />,
    );
    expect(screen.getByText(/supported sections only/i)).toBeInTheDocument();
    expect(screen.getByText(/at least 80% of the route/)).toBeInTheDocument();
    expect(screen.getByText("Not estimated: km 17.2–19.1")).toBeInTheDocument();
    expect(screen.getByText(/24\.81 at km 19\.1/)).toBeInTheDocument();
    expect(screen.getByText("radius")).toBeInTheDocument();
  });
});

describe("ModelCard speed mode", () => {
  it("withholds v1.0 numbers for geometry-adjusted speeds", async () => {
    const { default: ModelCard } = await import("./ModelCard");
    const state = { status: "ready", data: {} } as unknown as Parameters<typeof ModelCard>[0]["state"];
    render(<ModelCard state={state} onRetry={() => undefined} speedMode="dynamic" />);
    expect(screen.getByText("No v1.0 estimate for geometry-adjusted speeds")).toBeInTheDocument();
  });
});
