import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { JudgedSection } from "../lib/coverage";
import type { SimWindow } from "../services/types";
import { SectionFacts } from "./Coverage";

const window = (x: Partial<SimWindow>): SimWindow => ({ startM: 0, endM: 1000, status: "unsupported", reason: null, rate: null, text: null, ...x });
const section = (x: Partial<JudgedSection>): JudgedSection => ({ startM: 0, endM: 1000, cls: "limited", label: "", reasons: [], model: null, physics: null, notSimulated: [], conditional: [], ...x });

describe("SectionFacts", () => {
  it("lists a road of unnamed material under each material, never as one result", () => {
    const model = { status: "limited" as const, value: 0.009, reasons: [] };
    const outside = { status: "outside" as const, value: null, reasons: ["No road in the training dataset had this combination of material and snow."] };
    const scenarios = [
      { material: "gravel" as const, model, physics: window({ status: "simulated", rate: 0.09 }) },
      { material: "dirt" as const, model, physics: window({ reason: "unresolved" }) },
      { material: "compacted" as const, model: outside, physics: window({ reason: "partial" }) },
    ];
    render(<SectionFacts section={section({ cls: "conditional", conditional: [{ startM: 0, endM: 1000, status: "inferred", scenarios }] })} />);
    expect(screen.getByText(/km 0\.0–1\.0 is unpaved \(inferred\)/)).toBeInTheDocument();
    const row = (name: string) => within(screen.getByRole("row", { name })).getAllByRole("cell").map((c) => c.textContent);
    expect(row("Gravel 0.9% 9%")).toEqual(["0.9%", "9%"]);
    expect(row("Dirt 0.9% No friction data")).toHaveLength(2);
    expect(row("Compacted gravel Not supported No result")).toHaveLength(2);
    expect(screen.getByText(/not a range and are not averaged/)).toHaveTextContent("The model assumes a steady speed");
    expect(screen.getByText(/^Model: No road in the training dataset/)).toBeInTheDocument();
    expect(screen.queryByText(/Largest window value|This is not a model value/)).not.toBeInTheDocument();
  });

  it("says which method a result comes from", () => {
    const { rerender } = render(<SectionFacts section={section({ model: 0.08 })} />);
    expect(screen.getByText(/^Frozen model with limited confidence/)).toHaveTextContent("Largest window value 8%");
    rerender(<SectionFacts section={section({ cls: "physics", reasons: ["Sharp bend."], physics: window({ status: "simulated", rate: 0.12 }) })} />);
    expect(screen.getByText(/^Physics simulator; the model does not apply here/)).toBeInTheDocument();
    expect(screen.getByText(/12% of cases\. This is not a model value/)).toBeInTheDocument();
  });

  it("does not mention the model when only the simulator was asked", () => {
    const scenarios = [{ material: "gravel" as const, model: null, physics: window({ status: "simulated", rate: 0.09 }) }];
    render(<SectionFacts section={section({ cls: "physics", physics: window({ rate: 0.12 }), conditional: [{ startM: 0, endM: 9, status: "unknown", scenarios }] })} />);
    expect(screen.getByRole("row", { name: "Gravel 9%" })).toBeInTheDocument();
    expect(screen.getByText(/km 0\.00–0\.01 is a driveway of unknown material\./)).toBeInTheDocument();
    expect(screen.getByText("Physics simulator.")).toBeInTheDocument();
    expect(screen.queryByText(/model/i)).not.toBeInTheDocument();
  });
});
