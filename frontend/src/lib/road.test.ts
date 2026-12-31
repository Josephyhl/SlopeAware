import { describe, expect, it } from "vitest";
import { roadData, unknownRoad } from "../services/road";
import type { Route } from "../types";
import { materialCategory, plowTrucks, surfaceEvidence } from "./road";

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

describe("plow trucks", () => {
  it("says where and when they drove, and that no record proves nothing", () => {
    const { intervals: [r], provenance } = roadData(unknownRoad(1000, ""), { distanceAlongM: [0, 1000], reversed: false } as unknown as Route);
    const read = { ...provenance, plow_trucks: { source: "VTrans Plow Finder", url: "", retrieved_utc: null } };
    const at = (startM: number, endM: number, plowTruckAt: string | null) => ({ ...r, startM, endM, winter: { ...r.winter, plowTruckAt } });
    expect(plowTrucks({ intervals: [r], provenance })).toBeNull();
    expect(plowTrucks({ intervals: [r], provenance: read })).toMatch(/No VTrans plow truck was recorded.*not every plow/);
    const seen = [at(0, 400, "2026-12-31T02:10:00+00:00"), at(400, 700, null), at(700, 1000, "2026-12-31T02:20:00+00:00")];
    expect(plowTrucks({ intervals: seen, provenance: read })).toContain("drove 700 m of this route at about 9:10 PM to 9:20 PM");
  });
});
