import { ChevronDown, ChevronRight, Loader2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { type RouteCoverage, SIMULATED_KMH } from "../hooks/useModelRequests";
import { type CauseGroup, COVERAGE_COLOR, COVERAGE_ORDER, type JudgedSection, METHOD } from "../lib/coverage";
import { km, label, rate, share, span } from "../lib/format";
import type { AnalysisMode, Coverage, CoverageClass, RouteSections, SimWindow } from "../services/types";
import { scenarioLabel } from "./ModelCard";
import { DetailSection } from "./Summary";
import { Segmented } from "./ui";

const MODE_LABEL: Record<AnalysisMode, string> = { full: "Full route", mountain: "Mountain sections", last_mile: "Last mile" };
const LIST = "scrollbar-thin max-h-96 divide-y divide-slate-100 overflow-y-auto rounded-xl ring-1 ring-slate-200/80";

export type OnFocusRange = (startM: number, endM: number, showMap?: boolean) => void;

export function CoverageBar({ coverage }: { coverage: Coverage }) {
  return (
    <div className="flex h-2.5 w-full gap-0.5 overflow-hidden rounded-full" role="img" aria-label="Share of the route in each coverage class">
      {COVERAGE_ORDER.filter((c) => coverage.classes[c]?.m > 0).map((c) => (
        <span key={c} style={{ width: `${coverage.classes[c].share * 100}%`, background: COVERAGE_COLOR[c] }} className="min-w-[3px] first:rounded-l-full last:rounded-r-full" />
      ))}
    </div>
  );
}

/** Distance and share of each coverage class; `all` keeps the classes that do not occur. */
export function CoverageClasses({ coverage, all = false }: { coverage: Coverage; all?: boolean }) {
  return (
    <ul className="space-y-1">
      {COVERAGE_ORDER.filter((c) => coverage.classes[c] && (all || coverage.classes[c].m > 0)).map((c) => (
        <li key={c} className={`flex items-center gap-2 ${coverage.classes[c].m > 0 ? "text-slate-600" : "text-slate-400"}`}>
          <CoverageDot cls={c} />
          <span className="flex-1">{coverage.classes[c].label}</span>
          <span className="tabular-nums">
            {km(coverage.classes[c].m)} · {share(coverage.classes[c].share)}
          </span>
        </li>
      ))}
    </ul>
  );
}

export const CoverageDot = ({ cls }: { cls: CoverageClass }) => <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: COVERAGE_COLOR[cls] }} aria-hidden />;

const simulated = (w: SimWindow) => `${rate(w.rate)} of trials${w.low !== null && w.high !== null ? ` (95% interval ${rate(w.low)}–${rate(w.high)})` : ""}`;

const withoutRate = (w: SimWindow | null) => (w?.reason === "unresolved" ? "No friction data" : "No result");

/** How a section was judged, its result by each method, and every reason that limits it. */
export function SectionFacts({ section: s }: { section: JudgedSection }) {
  const cases = s.conditional.flatMap((c) => c.scenarios);
  return (
    <div className="space-y-1 leading-snug text-slate-500">
      <p className="text-slate-600">
        {METHOD[s.cls]}.{s.model !== null && ` Largest window value ${rate(s.model)}.`}
      </p>
      {s.physics && s.cls === "physics" && <p className="text-slate-600">Simulated, hardest window: a vehicle limit exceeded in {simulated(s.physics)}. This is not a model value.</p>}
      {[...new Set(cases.flatMap((x) => (x.model.value === null ? x.model.reasons : [])))].map((r) => (
        <p key={r}>Model: {r}</p>
      ))}
      {s.conditional.map((c) => (
        <table key={c.startM} className="w-full text-left">
          <caption className="pb-0.5 text-left">
            km {span(c.startM, c.endM)} is unpaved ({c.status}). If it were of this material, all else unchanged:
          </caption>
          <thead>
            <tr className="text-[10.5px] uppercase tracking-wide text-slate-400">
              <th className="font-medium">Material</th>
              <th className="font-medium">Model</th>
              <th className="font-medium">Simulator</th>
            </tr>
          </thead>
          <tbody className="text-slate-600">
            {c.scenarios.map((x) => (
              <tr key={x.material} className="align-top">
                <th scope="row" className="pr-2 font-normal">{label(x.material)}</th>
                <td className="pr-2" title={x.model.reasons.join(" ")}>{x.model.value === null ? "Not supported" : rate(x.model.value)}</td>
                <td title={x.physics?.text ?? undefined}>{x.physics?.status === "simulated" ? rate(x.physics.rate) : withoutRate(x.physics)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
      {s.conditional.length > 0 && (
        <p>
          Each material is a case by itself: the results are not a range and are not averaged.
          {cases.some((x) => x.model.value !== null) &&
            " The model assumes a steady speed and the simulator a driver who slows for sharp curves and stops, so the two columns can differ."}
        </p>
      )}
      {s.reasons.map((r) => (
        <p key={r}>{r}</p>
      ))}
      {s.notSimulated.map((r) => (
        <p key={r}>Simulator: {r}</p>
      ))}
    </div>
  );
}

function RangeButton({ startM, endM, onFocusRange, children }: { startM: number; endM: number; onFocusRange?: OnFocusRange; children: ReactNode }) {
  return (
    <button type="button" onClick={() => onFocusRange?.(startM, endM)} className="flex w-full items-center gap-2 text-left font-medium text-navy hover:text-primary">
      {children}
      {onFocusRange && <ChevronRight size={14} className="ml-auto shrink-0 text-primary" aria-label="Show on map" />}
    </button>
  );
}

export function SectionList({ sections, onFocusRange }: { sections: JudgedSection[]; onFocusRange?: OnFocusRange }) {
  return (
    <ul className={LIST} aria-label="Sections and how each was judged">
      {sections.map((s) => (
        <li key={`${s.startM}-${s.cls}`} className="px-3 py-2">
          <RangeButton startM={s.startM} endM={s.endM} onFocusRange={onFocusRange}>
            <CoverageDot cls={s.cls} />
            <span>
              km {span(s.startM, s.endM)} · {s.label}
            </span>
          </RangeButton>
          <div className="mt-0.5 pl-4">
            <SectionFacts section={s} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function CauseList({ causes, onFocusRange }: { causes: CauseGroup[]; onFocusRange?: OnFocusRange }) {
  if (!causes.length) return <p className="text-slate-500">The model has an estimate everywhere.</p>;
  return (
    <>
      <ul className={LIST} aria-label="Reasons without a model estimate">
        {causes.map((c) => (
          <li key={c.cause}>
            <details className="group/cause px-3 py-2">
              <summary className="flex cursor-pointer list-none items-center gap-2 [&::-webkit-details-marker]:hidden">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium text-navy">{c.cause}</span>
                  <span className="block text-slate-500">
                    {c.unavailable ? "Data missing" : "Outside what the model supports"} · {c.windows.length} stretch{c.windows.length > 1 ? "es" : ""} · {km(c.distanceM)}
                  </span>
                </span>
                <ChevronDown size={14} className="shrink-0 text-slate-400 transition-transform group-open/cause:rotate-180" aria-hidden />
              </summary>
              <ul className="mt-1.5 space-y-1.5">
                {c.windows.map((w) => (
                  <li key={w.startM}>
                    <RangeButton startM={w.startM} endM={w.endM} onFocusRange={onFocusRange}>
                      km {span(w.startM, w.endM)}
                    </RangeButton>
                    <p className="leading-snug text-slate-500">{w.text}</p>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
      <p className="text-[11px] text-slate-500">One stretch can have several reasons, so the distances overlap.</p>
    </>
  );
}

function FallbackState({ judged }: { judged: RouteCoverage }) {
  const { fallback, notRun, tooFast, simulateAll } = judged;
  if (tooFast)
    return <p className="text-slate-500">The physics simulator covers {SIMULATED_KMH[0]}–{SIMULATED_KMH[1]} km/h, so it was not used for the stretches without a model estimate.</p>;
  if (fallback.status === "loading")
    return (
      <p role="status" className="flex items-center gap-2 text-slate-600">
        <Loader2 size={13} className="shrink-0 animate-spin text-primary" aria-hidden /> Simulating the stretches without a model estimate…
      </p>
    );
  if (fallback.status === "error") return <p role="alert" className="text-red-700">The stretches without a model estimate could not be simulated: {fallback.message}</p>;
  if (notRun?.windows)
    return (
      <p className="text-slate-600">
        {notRun.windows} stretches ({km(notRun.distanceM)}) farther from the destination were not simulated.{" "}
        <button type="button" onClick={simulateAll} className="font-medium text-primary hover:text-primary-dark">
          Simulate them too
        </button>
      </p>
    );
  return null;
}

/** How much of the route was analysed, by which method, and every reason for what is missing. */
export function CoverageSection({ sections, judged, onFocusRange }: { sections: RouteSections | null | undefined; judged: RouteCoverage | null; onFocusRange?: OnFocusRange }) {
  const [view, setView] = useState<"section" | "cause">("section");
  if (!sections && !judged) return null;
  const analysedShare = sections ? sections.analysedM / sections.distanceM : 1;
  const classes = judged?.coverage.classes;
  const modelShare = classes ? classes.supported.share + classes.limited.share : null;
  const physicsShare = classes?.physics?.share ?? 0;
  const conditionalShare = classes?.conditional?.share ?? 0;
  const summary = [sections && `Full analysis on ${share(analysedShare)}`, modelShare !== null && `model value on ${share(modelShare)}`, physicsShare > 0 && `simulated ${share(physicsShare)}`, conditionalShare > 0 && `${share(conditionalShare)} depends on the material`].filter(Boolean).join(" · ");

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
        {judged && (
          <>
            <CoverageBar coverage={judged.coverage} />
            <CoverageClasses coverage={judged.coverage} all />
            <p className="text-[11px] text-slate-500">For your vehicle with this maintenance: {scenarioLabel(judged.scenario).toLowerCase()}.</p>
            <FallbackState judged={judged} />
            <Segmented
              label="Group the coverage"
              stretch
              value={view}
              onChange={setView}
              options={[
                { value: "section", label: "By section" },
                { value: "cause", label: "By reason" },
              ]}
            />
            {view === "section" ? <SectionList sections={judged.sections} onFocusRange={onFocusRange} /> : <CauseList causes={judged.causes} onFocusRange={onFocusRange} />}
          </>
        )}
        <p className="leading-snug text-slate-500">
          Sections without a value are not low-risk; nothing here can judge them. Model values and simulated rates come from different methods and are never
          combined, and neither is a probability for the whole trip. Closures and access restrictions are shown wherever the road data has them.
        </p>
      </div>
    </DetailSection>
  );
}
