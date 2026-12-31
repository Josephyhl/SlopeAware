import { X } from "lucide-react";
import type { ReactNode } from "react";
import type { JudgedSection } from "../lib/coverage";
import { grade, label, pct, span } from "../lib/format";
import { accessCategory, classCategory, materialCategory, roadClass, surfaceEvidence, winterCategory } from "../lib/road";
import { clock } from "../lib/time";
import type { Segment } from "../types";
import { CONDITION, fmtCm, fmtMm, fmtRange, MAINTENANCE_LABEL } from "../lib/surface";
import { CoverageDot, SectionFacts } from "./Coverage";
import { EstimateBadge, RealBadge, SeverityDot } from "./ui";

type Value = ReactNode | null;

const JURISDICTION: Record<string, string> = {
  state: "State (VTrans)",
  town_class_1: "Town, class 1",
  town_class_2: "Town, class 2",
  town_class_3: "Town, class 3",
  town_class_4: "Town, class 4",
  private: "Private",
};

/** Everything known about one stretch: the measurements, and in live analyses how each part of it was judged. */
export default function SegmentCard({ segment, sections, demand, onClose }: { segment: Segment; sections: JudgedSection[]; demand: boolean; onClose: () => void }) {
  const r = segment.road;
  const terrain: [string, Value][] = [
    ["Max grade", grade(segment.maxGradePct)],
    ["Net grade", grade(segment.meanGradePct)],
    ["Elevation", `${Math.round(segment.startElevationM)} → ${Math.round(segment.endElevationM)} m`],
    ["Tightest curve", segment.minRadiusM === null ? "None clear" : `${Math.round(segment.minRadiusM)} m radius`],
  ];
  const known = <T,>(c: { label: string; unknown: boolean }, value: T) => (c.unknown ? null : value);
  const material = materialCategory(r);
  const winter = winterCategory(r);
  const access = accessCategory(r);
  const stops = segment.controls.filter((c) => c.kind !== "crossing");
  const road: [string, Value][] = [
    ["Road", r.name || r.ref ? [r.name, r.ref].filter(Boolean).join(" · ") : null],
    ["Class", known(classCategory(r), roadClass(r))],
    ["Material", segment.materials.length > 1 ? segment.materials.map(label).join(" → ") : material.key === "unknown" ? null : material.label],
    ["Speed limit", r.speedLimitMph === null ? null : `${r.speedLimitMph} mph`],
    ["Lanes", r.lanes],
    ["Jurisdiction", JURISDICTION[r.jurisdiction] ?? null],
    ["Winter policy", known(winter, winter.label)],
    ["Snow priority", r.winter.snowPriority === null ? null : `${r.winter.snowPriority} of 4`],
    ...(r.winter.plowTruckAt ? [["Plow truck", `Passed about ${clock(r.winter.plowTruckAt)}`] as [string, Value]] : []),
    ["Access", access.key === "vehicle" ? [r.hgv === "no" && "No HGV", r.maxlengthM !== null && `${Math.round(r.maxlengthM / 0.3048)} ft max`].filter(Boolean).join(", ") : known(access, access.label)],
  ];
  const notes = [
    surfaceEvidence(r),
    r.vtransSpeedLimitMph !== null && r.speedLimitMph !== null && r.vtransSpeedLimitMph !== r.speedLimitMph && `VTrans lists ${r.vtransSpeedLimitMph} mph.`,
    r.winter.snowPriorityLabel && `${r.winter.snowPriorityLabel} on the VTrans corridor map (${r.winter.snowPriorityConfidence} confidence); a service target, not a plowing record.`,
    r.accessSource === "inferred" && "Public access inferred from the road class.",
    stops.length > 0 && stops.map((c) => `${label(c.kind)} at km ${(c.atM / 1000).toFixed(2)}${c.applies === false ? " (other direction)" : ""}`).join(", ") + ".",
    `Match: OSM ${r.osmConfidence}, VTrans ${r.vtransConfidence}.`,
  ].filter(Boolean);
  const ranged = segment.maintenance === "unknown";
  const surface: [string, Value][] = [
    ["Road snow", ranged ? fmtRange(segment.snowRange, (v) => v.toFixed(1)) && `${fmtRange(segment.snowRange, (v) => v.toFixed(1))} cm` : fmtCm(segment.snowCm)],
    ["Ice", ranged ? fmtRange(segment.iceRange, (v) => v.toFixed(2)) && `${fmtRange(segment.iceRange, (v) => v.toFixed(2))} mm` : fmtMm(segment.iceMm)],
    ["Condition", segment.conditions.includes("unknown") ? null : segment.conditions.map((c) => CONDITION[c][0]).join(" or ")],
    ["Snow-covered", pct(segment.snowCoverage)],
  ];
  const surfaceNotes = [
    `Maintenance assumed: ${MAINTENANCE_LABEL[segment.maintenance].toLowerCase()} (${label(segment.jurisdiction)} road).`,
    ranged && "Ranges span no maintenance and plowing 1–12 h before; no scenario is weighted.",
    segment.unknownSurfaceShare > 0 && `${pct(segment.unknownSurfaceShare)} of this segment has no estimate.`,
    segment.bridge && "Bridge decks cool faster than roads on ground; the model does not include that.",
  ].filter(Boolean);
  return (
    <div role="dialog" aria-label="Segment details" className="scrollbar-thin max-h-[calc(100vh-24rem)] w-72 animate-fade-up overflow-y-auto rounded-2xl bg-white p-4 shadow-panel md:max-h-[calc(100vh-2rem)]">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 text-[13px] font-semibold text-navy">
            {demand ? (
              <>
                <SeverityDot severity={segment.severity} />
                {label(segment.severity)} demand <span className="font-normal text-slate-400">(demo)</span>
              </>
            ) : (
              "Selected stretch"
            )}
          </div>
          <div className="text-xs tabular-nums text-slate-500">
            km {(segment.startM / 1000).toFixed(2)} – {(segment.endM / 1000).toFixed(2)}
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Close segment details" className="grid h-7 w-7 place-items-center rounded-lg text-slate-400 hover:bg-canvas hover:text-navy">
          <X size={15} />
        </button>
      </div>
      {sections.map((s) => (
        <div key={s.startM} className="mt-3 rounded-xl bg-canvas px-3 py-2 text-[11.5px]">
          <div className="mb-0.5 flex items-center gap-1.5 text-[12px] font-semibold text-navy">
            <CoverageDot cls={s.cls} />
            {s.label}
            {sections.length > 1 && <span className="font-normal text-slate-500">km {span(s.startM, s.endM)}</span>}
          </div>
          <SectionFacts section={s} />
        </div>
      ))}
      <Rows title="Terrain" badge={<RealBadge>USGS 3DEP</RealBadge>} rows={terrain} />
      {segment.bridge && <Note>Includes a bridge; its elevation is interpolated, not measured.</Note>}
      <Rows title="Road" badge={<RealBadge>OSM · VTrans</RealBadge>} rows={road} />
      <Note>{notes.join(" ")}</Note>
      <Rows title="Surface" badge={<EstimateBadge />} rows={surface} />
      <Note>{surfaceNotes.join(" ")}</Note>
    </div>
  );
}

function Note({ children }: { children: ReactNode }) {
  return <p className="mt-1.5 text-[11px] leading-snug text-slate-500">{children}</p>;
}

function Rows({ title, badge, rows }: { title: string; badge: ReactNode; rows: [string, Value][] }) {
  return (
    <div className="mt-3">
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{title}</span>
        {badge}
      </div>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-2">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt className="text-[11px] text-slate-500">{k}</dt>
            {v === null || v === undefined ? (
              <dd className="text-[13px] italic text-slate-400">Unknown</dd>
            ) : (
              <dd className="text-[13px] font-medium tabular-nums text-navy">{v}</dd>
            )}
          </div>
        ))}
      </dl>
    </div>
  );
}
