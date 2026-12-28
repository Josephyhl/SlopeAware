import type { JudgedSection } from "../lib/coverage";
import { label } from "../lib/format";
import { classCategory, materialCategory } from "../lib/road";
import { CONDITION, MAINTENANCE_LABEL } from "../lib/surface";
import { coveringAt } from "../services/surface";
import type { RoadData } from "../services/types";
import type { ProfileSample, Segment, Severity } from "../types";

/** 0: context only, 1: worth noting, 2: the main concern here. */
export type Concern = 0 | 1 | 2;

export interface Reason {
  label: string;
  value: string;
  concern: Concern;
}

export interface HoverInfo {
  distanceM: number;
  /** The segment's demand level; null where no demand estimate exists (live analyses). */
  level: Severity | null;
  segment: Segment | null;
  condition: { label: string; color: string };
  reasons: Reason[];
  /** How this spot was judged; null without a model or simulator. */
  judged: string | null;
  /** Road name, material, class and maintenance, in one line. */
  context: string;
}

function nearestSample(profile: ProfileSample[], d: number): ProfileSample | null {
  if (!profile.length) return null;
  let lo = 0;
  let hi = profile.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (profile[mid].distanceM <= d) lo = mid;
    else hi = mid;
  }
  return Math.abs(profile[hi].distanceM - d) < Math.abs(profile[lo].distanceM - d) ? profile[hi] : profile[lo];
}

const num = (v: number, unit: "cm" | "mm") => (unit === "mm" ? v.toFixed(v < 1 ? 2 : 1) : v.toFixed(1));
/** "0.54–3.0 mm": one unit for a range. */
const amount = (r: [number, number] | null, v: number | null, unit: "cm" | "mm") =>
  r && r[0] !== r[1] ? `${num(r[0], unit)}–${num(r[1], unit)} ${unit}` : `${num(r ? r[1] : (v ?? 0), unit)} ${unit}`;
const upper = (r: [number, number] | null, v: number | null) => (r ? r[1] : (v ?? 0));

/**
 * What is at distance `d` along the route and why it may be demanding, from the same 5 m samples,
 * segments and road attributes the map colours use. Values are estimates where the surface is involved.
 */
export function hoverInfo(d: number, profile: ProfileSample[], segments: Segment[] | null, road: RoadData | null, demand: boolean, sections: JudgedSection[] | null = null): HoverInfo | null {
  const s = nearestSample(profile, d);
  if (!s) return null;
  const segment = segments?.find((x) => d >= x.startM && d <= x.endM) ?? null;
  const e = s.surface;
  const reasons: Reason[] = [];

  const ice = upper(e.iceRange, e.iceMm);
  const snow = upper(e.snowRange, e.snowCm);
  const slippery = ice > 0 || snow > 1;
  const known = e.status === "estimated";

  if (!known) reasons.push({ label: "Road surface", value: "Unknown here", concern: 1 });
  else {
    if (ice > 0) reasons.push({ label: "Ice on road", value: amount(e.iceRange, e.iceMm, "mm"), concern: ice >= 0.5 ? 2 : 1 });
    if (snow > 0.1) reasons.push({ label: "Snow on road", value: amount(e.snowRange, e.snowCm, "cm"), concern: snow >= 5 ? 2 : snow > 1 ? 1 : 0 });
  }

  const g = Math.abs(s.gradePct);
  const steep: Concern = g >= 8 || (g >= 5 && slippery) ? 2 : g >= 5 ? 1 : 0;
  reasons.push({ label: g < 1 ? "Grade" : s.gradePct >= 0 ? "Uphill grade" : "Downhill grade", value: `${g.toFixed(1)}%`, concern: steep });
  if (s.radiusM !== null && s.radiusM < 150) {
    reasons.push({ label: "Curve", value: `${Math.round(s.radiusM)} m radius`, concern: s.radiusM < 60 ? (slippery ? 2 : 1) : slippery ? 1 : 0 });
  }

  const interval = road?.intervals.length ? coveringAt(road.intervals, d) : null;
  if (interval?.pavement === "unpaved") reasons.push({ label: "Unpaved road", value: materialCategory(interval).label, concern: 1 });

  const ahead = road?.controls
    .filter((c) => c.applies !== false && (c.kind === "stop" || c.kind === "traffic_signals") && c.atM >= d && c.atM - d <= 100)
    .sort((a, b) => a.atM - b.atM)[0];
  if (ahead) {
    // Stopping or starting again on a slippery grade is where traction runs out.
    const hillStart = slippery && g >= 3;
    reasons.push({ label: `${label(ahead.kind)} ahead`, value: `${Math.round(ahead.atM - d)} m`, concern: hillStart ? 2 : slippery ? 1 : 0 });
  }
  if (s.structure) reasons.push({ label: "Bridge", value: "On the deck", concern: slippery ? 1 : 0 });

  reasons.sort((a, b) => b.concern - a.concern);

  const condition =
    e.conditions.length > 1 ? { label: "Depends on maintenance", color: "#F59E0B" } : { label: CONDITION[e.condition][0], color: CONDITION[e.condition][1] };

  const name = interval ? interval.ref || interval.name : null;
  const context = [
    name,
    interval && !materialCategory(interval).unknown ? materialCategory(interval).label : null,
    interval?.highway ? classCategory(interval).label : null,
    `maintenance ${MAINTENANCE_LABEL[e.maintenance].toLowerCase()}`,
  ]
    .filter(Boolean)
    .join(" · ");

  return { distanceM: s.distanceM, level: demand && segment ? segment.severity : null, segment, condition, reasons: reasons.slice(0, 4), judged: sections?.length ? coveringAt(sections, d).label : null, context };
}
