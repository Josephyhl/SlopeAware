import type { Route } from "../types";
import type { RoadAttributes, RoadControl, RoadData, RoadFixture } from "./types";

// OpenStreetMap (and, in Vermont, VTrans) attributes matched to a route by
// scripts/routes/real_road_attributes.py or the backend. Null means the source had no value.

type Raw = RoadFixture["intervals"][number];

/** Results from before surface types were kept only know the material and whether it is paved. */
const surfaceOf = (r: Raw) => {
  const type = (r.surface_type as string | undefined) ?? (r.material !== "unknown" ? (r.material as string) : ((r.pavement as string | null) ?? "unknown"));
  return {
    surfaceType: type,
    surfaceStatus: (r.surface_status as RoadAttributes["surfaceStatus"] | undefined) ?? (type === "unknown" ? "unknown" : r.osm_confidence === "low" ? "inferred" : "confirmed"),
    surfaceTag: (r.surface_tag as string | null | undefined) ?? null,
    vtransSurface: (r.vtrans_surface as string | null | undefined) ?? null,
    tracktype: (r.tracktype as string | null | undefined) ?? null,
  };
};

const interval = (r: Raw): RoadAttributes => ({
  startM: r.start_m as number,
  endM: r.end_m as number,
  osmWay: r.osm_way as string | null,
  osmConfidence: r.osm_confidence as RoadAttributes["osmConfidence"],
  vtransConfidence: r.vtrans_confidence as RoadAttributes["vtransConfidence"],
  highway: r.highway as string | null,
  name: r.name as string | null,
  ref: r.ref as string | null,
  material: r.material as RoadAttributes["material"],
  materialSource: r.material_source as string,
  pavement: r.pavement as RoadAttributes["pavement"],
  ...surfaceOf(r),
  smoothness: r.smoothness as string | null,
  lanes: r.lanes as number | null,
  speedLimitMph: r.speed_limit_mph as number | null,
  speedLimitSource: r.speed_limit_source as string,
  vtransSpeedLimitMph: r.vtrans_speed_limit_mph as number | null,
  access: r.access as string | null,
  accessSource: r.access_source as string,
  hgv: r.hgv as string | null,
  maxlengthM: r.maxlength_m as number | null,
  oneway: r.oneway as string | null,
  service: (r.service as string | null | undefined) ?? null,
  bridge: r.bridge as boolean,
  conditionalRestrictions: r.conditional_restrictions as RoadAttributes["conditionalRestrictions"],
  jurisdiction: r.jurisdiction as string,
  winter: {
    responsibility: r.winter.responsibility as string,
    policy: r.winter.winter_maintenance_policy as boolean | null,
    policySource: r.winter.policy_source as string,
    policyBasis: r.winter.policy_basis as string,
    snowPriority: r.winter.snow_priority as number | null,
    snowPriorityLabel: r.winter.snow_priority_label as string | null,
    snowPriorityConfidence: r.winter.snow_priority_confidence as string | null,
    seasonalClosure: r.winter.seasonal_closure as boolean | null,
    plowTruckAt: (r.winter.plow_truck_at as string | undefined) ?? null,
  },
});

/** A stop tagged for one direction of its way applies to the other direction when reversed. */
export const reverseControls = (controls: RoadControl[], total: number): RoadControl[] =>
  [...controls].reverse().map((c) => ({
    ...c,
    atM: total - c.atM,
    applies: (c.direction === "forward" || c.direction === "backward") && c.applies !== null ? !c.applies : c.applies,
  }));

/** Road attributes in the route's direction of travel, on the route's own distance scale. */
export function roadData(fixture: RoadFixture, route: Route): RoadData {
  const all = fixture.intervals.map(interval);
  const total = all[all.length - 1].endM;
  const scale = route.distanceAlongM[route.distanceAlongM.length - 1] / total;
  let intervals = all;
  let controls: RoadControl[] = fixture.controls.map((c) => ({
    node: c.osm_node,
    kind: c.kind,
    atM: c.at_m,
    direction: c.direction,
    applies: c.applies_to_travel_direction,
  }));
  if (route.reversed) {
    intervals = [...intervals].reverse().map((r) => ({ ...r, startM: total - r.endM, endM: total - r.startM }));
    controls = reverseControls(controls, total);
  }
  return {
    intervals: intervals.map((r) => ({ ...r, startM: r.startM * scale, endM: r.endM * scale })),
    controls: controls.map((c) => ({ ...c, atM: c.atM * scale })),
    provenance: fixture.provenance,
    coverage: fixture.coverage,
    matchQuality: fixture.matchQuality,
  };
}

/** Stand-in when the road stage failed: one interval with every attribute unknown. */
export function unknownRoad(lengthM: number, reason: string): RoadFixture {
  return {
    intervals: [
      {
        start_m: 0, end_m: lengthM, osm_way: null, osm_confidence: "none", vtrans_confidence: "none",
        highway: null, name: null, ref: null, material: "unknown", material_source: "unknown",
        pavement: "unknown", smoothness: null, lanes: null, speed_limit_mph: null, speed_limit_source: "unknown",
        vtrans_speed_limit_mph: null, access: null, access_source: "unknown", hgv: null, maxlength_m: null,
        oneway: null, bridge: false, conditional_restrictions: [], jurisdiction: "unknown",
        winter: { responsibility: "unknown", winter_maintenance_policy: null, policy_source: "unknown", policy_basis: "", snow_priority: null, snow_priority_label: null, snow_priority_confidence: null, seasonal_closure: null },
      },
    ],
    controls: [],
    provenance: {
      osm: { source: "OpenStreetMap", data_timestamp: null, retrieved_utc: null },
      vtrans: { source: "VTrans", url: "", retrieved_utc: null, applied: false },
      winter_policy: null,
      snow_priority: null,
      unavailable: { road_attributes: reason },
    },
    coverage: {},
    matchQuality: { osm: { high: 0, medium: 0, low: 0, none: 1 }, vtrans: { high: 0, medium: 0, low: 0, none: 1 } },
  };
}
