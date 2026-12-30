import type { Maintenance, SurfaceCondition, SurfaceEstimate } from "../services/types";
import type { Category } from "./road";

export type SurfaceOverlay = "snow" | "ice" | "surface";

const UNKNOWN = "#94A3B8";
const cat = (key: string, label: string, color: string, unknown = false): Category => ({ key, label, color, unknown });
const unknown = (e: SurfaceEstimate) =>
  cat("unknown", e.status === "unknown_material" ? "Material unknown" : e.status === "insufficient_history" ? "Too little history" : e.status === "not_analysed" ? "Not analysed" : "Unknown", UNKNOWN, true);

/** Bins for the map; under unknown maintenance the upper end of the scenario range is drawn. */
export function snowCategory(e: SurfaceEstimate): Category {
  const v = e.snowCm;
  if (v === null) return unknown(e);
  if (v < 0.05) return cat("0", "No snow", "#E0F2FE");
  if (v < 1) return cat("1", "Under 1 cm", "#7DD3FC");
  if (v < 3) return cat("3", "1–3 cm", "#38BDF8");
  if (v < 10) return cat("10", "3–10 cm", "#0284C7");
  return cat("deep", "10 cm or more", "#0B2545");
}

export function iceCategory(e: SurfaceEstimate): Category {
  const v = e.iceMm;
  if (v === null) return unknown(e);
  if (v < 0.01) return cat("0", "No ice", "#E0E7FF");
  if (v < 0.5) return cat("thin", "Under 0.5 mm", "#A5B4FC");
  if (v < 2) return cat("mid", "0.5–2 mm", "#6366F1");
  return cat("thick", "2 mm or more", "#312E81");
}

export const CONDITION: Record<SurfaceCondition, [string, string]> = {
  dry: ["Dry", "#CBD5E1"],
  wet: ["Wet", "#60A5FA"],
  fresh_snow: ["Fresh snow", "#38BDF8"],
  packed_snow: ["Packed snow", "#0EA5E9"],
  ice: ["Ice", "#4F46E5"],
  slush: ["Slush", "#2DD4BF"],
  mixed: ["Mixed snow, ice or water", "#C026D3"],
  unknown: ["Unknown", UNKNOWN],
};

export function conditionCategory(e: SurfaceEstimate): Category {
  if (e.condition === "unknown") return unknown(e);
  if (e.conditions.length > 1) return cat("varies", "Depends on maintenance", "#F59E0B");
  return cat(e.condition, ...CONDITION[e.condition]);
}

export const SURFACE_CATEGORY: Record<SurfaceOverlay, (e: SurfaceEstimate) => Category> = {
  snow: snowCategory,
  ice: iceCategory,
  surface: conditionCategory,
};

export const MAINTENANCE_LABEL: Record<Maintenance, string> = {
  unknown: "Unknown (range of scenarios)",
  typical: "Usual maintenance",
  none: "No maintenance",
  plowed_1h: "Plowed 1 h before",
  plowed_3h: "Plowed 3 h before",
  plowed_6h: "Plowed 6 h before",
  plowed_12h: "Plowed 12 h before",
  plowed_salted_1h: "Plowed and salted 1 h before",
  custom: "Custom events",
};

export const fmtCm = (v: number | null) => (v === null ? null : `${v.toFixed(1)} cm`);
export const fmtMm = (v: number | null) => (v === null ? null : `${v.toFixed(v < 1 ? 2 : 1)} mm`);
export const fmtRange = (r: [number, number] | null, f: (v: number) => string) =>
  r === null ? null : r[0] === r[1] ? f(r[0]) : `${f(r[0])}–${f(r[1])}`;
