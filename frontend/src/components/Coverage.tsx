import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { COVERAGE_COLOR, COVERAGE_ORDER } from "../lib/coverage";
import { km, pct } from "../lib/format";
import type { AnalysisMode, Coverage, RouteSections } from "../services/types";
import { DetailSection } from "./Summary";

const MODE_LABEL: Record<AnalysisMode, string> = { full: "Full route", mountain: "Mountain sections", last_mile: "Last mile" };
const SHOWN = 8;

export function CoverageBar({ coverage }: { coverage: Coverage }) {
  return (
    <div className="flex h-2.5 w-full gap-0.5 overflow-hidden rounded-full" role="img" aria-label="Share of the route in each coverage class">
      {COVERAGE_ORDER.filter((c) => coverage.classes[c]?.m > 0).map((c) => (
        <span key={c} style={{ width: `${coverage.classes[c].share * 100}%`, background: COVERAGE_COLOR[c] }} className="min-w-[3px] first:rounded-l-full last:rounded-r-full" />
      ))}
    </div>
  );
}

/** How much of the route had a full analysis, and where the model has a value. */
export function CoverageSection({ sections, coverage, onFocusRange }: { sections: RouteSections | null | undefined; coverage: Coverage | null; onFocusRange?: (startM: number, endM: number) => void }) {
  const [all, setAll] = useState(false);
  if (!sections && !coverage) return null;
  const gaps = coverage?.sections.filter((s) => s.cls !== "supported") ?? [];
  const shown = all ? gaps : gaps.slice(0, SHOWN);
  const analysedShare = sections ? sections.analysedM / sections.distanceM : 1;
  const modelShare = coverage ? (coverage.classes.supported?.share ?? 0) + (coverage.classes.limited?.share ?? 0) : null;
  const summary = [sections && `Full analysis on ${pct(analysedShare)}`, modelShare !== null && `model value on ${pct(modelShare)}`].filter(Boolean).join(" · ");

  return (
    <DetailSection title="Data coverage" summary={summary} defaultOpen={analysedShare < 1 || (modelShare !== null && modelShare < 0.999)}>
      <div className="space-y-3 text-xs">
        {sections && (
          <p className="leading-snug text-slate-600">
            <span className="font-medium text-navy">{MODE_LABEL[sections.mode]}</span>: full terrain, road, weather and surface analysis on {km(sections.analysedM)} of{" "}
            {km(sections.distanceM)}
            {sections.analysed.length > 1 && `, in ${sections.analysed.length} sections`}.
            {sections.basic.some((b) => !b.failed) && " The rest has basic terrain only (elevation and grade from USGS 3DEP); its road surface and road attributes were not analysed."}
            {sections.basic.some((b) => b.failed) && (
              <span className="mt-1 block text-amber-800">
                {sections.analysed.filter((a) => !a.ok).length} section(s) could not be analysed because a data service did not respond. Nothing is known about
                them; analyse again later.
              </span>
            )}
          </p>
        )}
        {coverage && (
          <>
            <CoverageBar coverage={coverage} />
            <ul className="space-y-1">
              {COVERAGE_ORDER.filter((c) => coverage.classes[c]).map((c) => (
                <li key={c} className={`flex items-center gap-2 ${coverage.classes[c].m > 0 ? "text-slate-600" : "text-slate-400"}`}>
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: COVERAGE_COLOR[c] }} aria-hidden />
                  <span className="flex-1">{coverage.classes[c].label}</span>
                  <span className="tabular-nums">
                    {km(coverage.classes[c].m)} · {pct(coverage.classes[c].share)}
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
        {gaps.length > 0 && (
          <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-200/80" aria-label="Sections without a supported model value">
            {shown.map((g) => (
              <li key={`${g.startM}-${g.cls}`}>
                <button type="button" onClick={() => onFocusRange?.(g.startM, g.endM)} className="flex w-full items-start gap-2.5 px-3 py-2 text-left hover:bg-canvas">
                  <span className="mt-1 h-2 w-2 shrink-0 rounded-full" style={{ background: COVERAGE_COLOR[g.cls] }} aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium text-navy">
                      km {(g.startM / 1000).toFixed(1)}–{(g.endM / 1000).toFixed(1)} · {g.label}
                    </span>
                    {g.reasons.map((r) => (
                      <span key={r} className="block leading-snug text-slate-500">
                        {r}
                      </span>
                    ))}
                  </span>
                  {onFocusRange && <ChevronRight size={14} className="mt-0.5 shrink-0 text-primary" aria-label="Show on map" />}
                </button>
              </li>
            ))}
          </ul>
        )}
        {gaps.length > SHOWN && (
          <button type="button" onClick={() => setAll(!all)} className="font-medium text-primary hover:text-primary-dark">
            {all ? "Show fewer" : `Show all ${gaps.length} sections`}
          </button>
        )}
        <p className="leading-snug text-slate-500">
          Sections without a model value are not low-risk; the model simply has nothing to say about them. Values from part of the route are not a probability for the
          whole trip. Closures and access restrictions are shown wherever the road data has them, with or without a model value.
        </p>
      </div>
    </DetailSection>
  );
}
