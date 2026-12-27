import type { RoadAttributes } from "../services/types";

export type RoadOverlayId = "material" | "class" | "winter" | "access";
export type Overlay = "demand" | RoadOverlayId | "snow" | "ice" | "surface";

export const OVERLAYS: { id: Overlay; label: string }[] = [
  { id: "demand", label: "Demand (demo heuristic)" },
  { id: "surface", label: "Surface condition (estimate)" },
  { id: "snow", label: "Road snow depth (estimate)" },
  { id: "ice", label: "Ice thickness (estimate)" },
  { id: "material", label: "Road material" },
  { id: "class", label: "Road classification" },
  { id: "winter", label: "Winter maintenance" },
  { id: "access", label: "Access restrictions" },
];

export interface Category {
  key: string;
  label: string;
  color: string;
  /** Drawn dashed: the sources did not say. */
  unknown: boolean;
}

const UNKNOWN = "#94A3B8";
const cat = (key: string, label: string, color: string, unknown = false): Category => ({ key, label, color, unknown });

const MATERIAL: Record<string, [string, string]> = {
  asphalt: ["Asphalt", "#123B68"],
  concrete: ["Concrete", "#64748B"],
  paving_stones: ["Paving stones", "#475569"],
  gravel: ["Gravel", "#B45309"],
  compacted: ["Compacted gravel", "#C2410C"],
  fine_gravel: ["Fine gravel", "#D97706"],
  dirt: ["Dirt", "#92400E"],
  ground: ["Ground", "#78350F"],
  sand: ["Sand", "#CA8A04"],
};

export function materialCategory(r: RoadAttributes): Category {
  if (r.material !== "unknown") return cat(r.material, ...MATERIAL[r.material]);
  if (r.pavement === "paved") return cat("paved", "Paved, material untagged", "#60A5FA", true);
  if (r.pavement === "unpaved") return cat("unpaved", "Unpaved, material untagged", "#F59E0B", true);
  return cat("unknown", "Material unknown", UNKNOWN, true);
}

const CLASS: Record<string, [string, string]> = {
  motorway: ["Motorway", "#0B2545"],
  trunk: ["Trunk", "#0B2545"],
  primary: ["Primary", "#123B68"],
  secondary: ["Secondary", "#2563EB"],
  tertiary: ["Tertiary", "#60A5FA"],
  unclassified: ["Unclassified", "#93C5FD"],
  residential: ["Residential", "#93C5FD"],
  service: ["Service", "#8B5CF6"],
  track: ["Track", "#B45309"],
};

export function classCategory(r: RoadAttributes): Category {
  if (!r.highway) return cat("unknown", "Unmatched", UNKNOWN, true);
  const [label, color] = CLASS[r.highway] ?? [r.highway, "#A5B4FC"];
  return cat(r.highway, label, color);
}

export function winterCategory(r: RoadAttributes): Category {
  const w = r.winter;
  if (w.seasonalClosure) return cat("closure", "Seasonal closure", "#DC2626");
  if (w.policy === true)
    return w.policySource !== "vtrans"
      ? cat("tagged", "Maintenance tagged in OSM", "#0D9488")
      : w.snowPriority !== null
        ? cat(`state-${w.snowPriority}`, `State plan, priority ${w.snowPriority}`, ["#0B2545", "#123B68", "#2563EB", "#60A5FA"][w.snowPriority - 1] ?? "#2563EB")
        : cat("state", "State plan, priority unknown", "#2563EB");
  if (w.policy === false) return cat("none", "Tagged as not maintained", "#F59E0B");
  if (w.responsibility === "municipal") return cat("municipal", "Town road, policy unknown", "#93C5FD", true);
  if (w.responsibility === "private") return cat("private", "Private road, policy unknown", "#A78BFA", true);
  return cat("unknown", "No maintenance record", UNKNOWN, true);
}

export function accessCategory(r: RoadAttributes): Category {
  if (r.access === "private" || r.access === "no") return cat("private", "Private or no access", "#DC2626");
  if (r.hgv === "no" || r.maxlengthM !== null) return cat("vehicle", "Vehicle limits", "#F59E0B");
  if (r.access && r.access !== "yes") return cat("restricted", `Access ${r.access}`, "#8B5CF6");
  if (r.access === "yes") return cat("public", r.accessSource === "inferred" ? "Public, inferred from class" : "Public", "#2563EB");
  return cat("unknown", "Access untagged", UNKNOWN, true);
}

export const CATEGORY: Record<RoadOverlayId, (r: RoadAttributes) => Category> = {
  material: materialCategory,
  class: classCategory,
  winter: winterCategory,
  access: accessCategory,
};

/** Length share of each category, keyed by category label, with its color. */
export function categoryShare<T extends { startM: number; endM: number }>(intervals: T[], of: (r: T) => Category) {
  const total = intervals.reduce((a, r) => a + r.endM - r.startM, 0) || 1;
  const out = new Map<string, Category & { share: number }>();
  for (const r of intervals) {
    const c = of(r);
    const prev = out.get(c.key);
    out.set(c.key, { ...c, share: (prev?.share ?? 0) + (r.endM - r.startM) / total });
  }
  return [...out.values()].sort((a, b) => b.share - a.share);
}
