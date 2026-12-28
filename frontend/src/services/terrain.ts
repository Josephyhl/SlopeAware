import data from "../data/stowe_terrain.json";
import type { Route } from "../types";
import type { StructureSpan, TerrainFixture, TerrainProfile, TerrainSample } from "./types";

// Processed USGS 3DEP elevation: the Phase 9A route from scripts/routes/real_terrain.py, or any route
// from the backend.

export const stoweTerrainFixture = data as TerrainFixture;

/**
 * Profile in the route's direction of travel. Distances are rescaled to the route's own
 * along-track length so chart and map positions line up; a mirrored demo route flips the order,
 * the sign of every grade and the turn direction.
 */
export function terrainProfile(fixture: TerrainFixture, route: Route): TerrainProfile {
  const total = fixture.distanceM[fixture.distanceM.length - 1];
  const scale = route.distanceAlongM[route.distanceAlongM.length - 1] / total;
  const structures: StructureSpan[] = fixture.structures.map((s) => ({
    startM: s.start_m,
    endM: s.end_m,
    kind: s.kind,
    source: s.source,
    name: s.name,
  }));
  const inStructure = (d: number) => structures.some((s) => d >= s.startM && d <= s.endM);
  let samples: TerrainSample[] = fixture.distanceM.map((d, i) => ({
    distanceM: d,
    elevationM: fixture.elevationM[i],
    rawElevationM: fixture.rawElevationM[i],
    gradePct: fixture.gradePct[i],
    radiusM: fixture.radiusM[i],
    structure: inStructure(d),
  }));
  let spans = structures;
  if (route.reversed) {
    samples = samples.reverse().map((s) => ({
      ...s,
      distanceM: total - s.distanceM,
      gradePct: -s.gradePct,
      radiusM: s.radiusM === null ? null : -s.radiusM,
    }));
    spans = structures
      .map((s) => ({ ...s, startM: total - s.endM, endM: total - s.startM }))
      .reverse();
  }
  return {
    samples: samples.map((s) => ({ ...s, distanceM: s.distanceM * scale })),
    structures: spans.map((s) => ({ ...s, startM: s.startM * scale, endM: s.endM * scale })),
    provenance: fixture.provenance,
  };
}
