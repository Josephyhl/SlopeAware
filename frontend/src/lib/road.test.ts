import { describe, expect, it } from "vitest";
import { roadData, unknownRoad } from "../services/road";
import type { Route } from "../types";
import { materialCategory, surfaceEvidence } from "./road";

const road = (extra: object) => {
  const fixture = unknownRoad(1000, "");
  fixture.intervals[0] = { ...fixture.intervals[0], ...extra };
  return roadData(fixture, { distanceAlongM: [0, 1000], reversed: false } as unknown as Route).intervals[0];
};

describe("road surface", () => {
  it("keeps the source's own name and says how certain it is", () => {
    const r = road({ material: "dirt", surface_type: "earth", surface_status: "confirmed", surface_tag: "earth", vtrans_surface: "soil" });
    expect(materialCategory(r)).toMatchObject({ label: "Earth", unknown: false });
    expect(surfaceEvidence(r)).toBe("Confirmed: OSM surface=earth, VTrans soil.");
  });

  it("does not name a material that no source names", () => {
    const r = road({ pavement: "unpaved", surface_type: "unpaved", surface_status: "inferred", tracktype: "grade3" });
    expect(materialCategory(r)).toMatchObject({ label: "Unpaved, material unspecified", unknown: true });
    expect(surfaceEvidence(r)).toBe("Inferred: OSM tracktype=grade3.");
    expect(surfaceEvidence(road({}))).toBe("No source names the surface.");
  });

  it("reads results from before surface types were kept", () => {
    expect(materialCategory(road({ material: "gravel", pavement: "unpaved" })).label).toBe("Gravel");
    expect(materialCategory(road({ pavement: "paved" })).label).toBe("Paved, material unspecified");
  });
});
