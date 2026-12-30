import { ChevronDown, ChevronRight, Flag, Mountain, Snowflake, Spline, Thermometer, TrendingUp } from "lucide-react";
import type { ReactNode } from "react";
import { routeHighlights, SHARP_RADIUS_M, STEEP_PCT } from "../lib/coverage";
import type { RequestState } from "../hooks/useRequest";
import { grade, km, known, label, lengthText, pct, rate, rateText, share, span } from "../lib/format";
import type { Coverage, SimulationResult } from "../services/types";
import { severityOf } from "../services/analysis";
import type { Conditions, RouteAnalysis, Severity } from "../types";
import { modelHeadline, StatusPill, type ModelState } from "./ModelCard";
import type { OnFocusRange } from "./Coverage";
import { around, KIND } from "./Physics";
import { EstimateBadge, InDetailSection, SEVERITY_CLASS, SeverityDot, SimBadge, Skeleton } from "./ui";

/** A section of detail that starts closed; its header says enough to skip it. */
export function DetailSection({ title, summary, badge, defaultOpen = false, open = defaultOpen, onOpen, children }: { title: string; summary?: ReactNode; badge?: ReactNode; defaultOpen?: boolean; open?: boolean; onOpen?: (open: boolean) => void; children: ReactNode }) {
  return (
    <details open={open} onToggle={onOpen && ((e) => onOpen(e.currentTarget.open))} className="group rounded-2xl bg-white ring-1 ring-slate-200/80 [&[open]]:ring-slate-300/80">
      <summary className="flex cursor-pointer list-none items-center gap-3 rounded-2xl px-4 py-3 hover:bg-canvas/60 [&::-webkit-details-marker]:hidden">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h3 className="text-[13px] font-semibold text-navy">{title}</h3>
            {badge}
          </div>
          {summary && <div className="mt-0.5 truncate text-xs text-slate-500 group-open:hidden">{summary}</div>}
        </div>
        <ChevronDown size={16} className="shrink-0 text-slate-400 transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <div className="px-4 pb-4 pt-1">
        <InDetailSection.Provider value={true}>{children}</InDetailSection.Provider>
      </div>
    </details>
  );
}

/** The weather description without its temperature, for places that show the temperature already. */
export const weatherWords = (c: Conditions) => c.description.replace(/ at -?\d+ °C$/, "");

const AMBER = "rounded-xl bg-amber-50 px-3 py-2 text-[11.5px] leading-snug text-amber-900 ring-1 ring-amber-200";
const TONE: Record<Severity, string> = {
  low: "bg-teal-50 text-teal-900 ring-teal-200",
  moderate: "bg-amber-50 text-amber-900 ring-amber-200",
  high: "bg-red-50 text-red-900 ring-red-200",
};

/** One sentence on the road at departure, from the reconstructed surface. */
export function verdict(a: RouteAnalysis): { text: string; severity: Severity } {
  const { iceCoverage: ice, snowCoverage: snow, unknownSurfaceShare: unknown } = a.summary;
  if (unknown > 0.5)
    return a.bundle.sections?.basic.length
      ? { text: `Road surface estimated on ${pct(1 - unknown)} of the route only`, severity: "moderate" }
      : { text: "Road surface mostly unknown at departure", severity: "moderate" };
  if (ice >= 0.15) return { text: `Ice expected on ${pct(ice)} of the route`, severity: "high" };
  if (ice >= 0.02) return { text: `Icy patches expected on ${pct(ice)} of the route`, severity: "moderate" };
  if (snow >= 0.3) return { text: `Snow on the road for ${pct(snow)} of the route`, severity: "moderate" };
  if (snow >= 0.02) return { text: `Mostly clear, snow on ${pct(snow)} of the route`, severity: "low" };
  return { text: "Clear road expected along the route", severity: "low" };
}

function Fact({ icon, label: name, value, sub }: { icon: ReactNode; label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl bg-canvas px-3 py-2">
      <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500">
        <span className="text-slate-400" aria-hidden>
          {icon}
        </span>
        {name}
      </div>
      <div className="mt-0.5 truncate text-[15px] font-semibold tabular-nums text-navy">{value}</div>
      {sub && <div className="truncate text-[11px] text-slate-500">{sub}</div>}
    </div>
  );
}

/** The first vehicle's length over a limit on the part of the route the simulator can judge. */
function SimulatedHeadline({ simulated }: { simulated: RequestState<SimulationResult> }) {
  if (simulated.status === "loading") return <Skeleton className="h-9 w-24" />;
  const first = simulated.status === "ready" ? simulated.data.results[0] : null;
  const text = lengthText(first);
  return (
    <div className="text-right">
      {text === "—" ? <div className="text-[13px] font-semibold leading-tight text-slate-500">No result</div> : <div className="whitespace-nowrap text-[22px] font-semibold leading-none tabular-nums text-navy">{text}</div>}
      {first && <div className="mt-1 whitespace-nowrap text-[11px] text-slate-500">of {km(first.coverage.simulatedM)}</div>}
    </div>
  );
}

function Headline({ analysis, model }: { analysis: RouteAnalysis; model?: ModelState }) {
  if (model) {
    if (model.status === "loading") return <Skeleton className="h-9 w-24" />;
    if (model.status !== "ready") return null;
    const h = modelHeadline(model.data);
    return (
      <div className="text-right">
        {h.range ? (
          <div className="text-[22px] font-semibold leading-none tabular-nums text-navy">{h.range}</div>
        ) : (
          <div className="text-[13px] font-semibold leading-tight text-slate-500">No estimate</div>
        )}
        <div className="mt-1 flex justify-end gap-1">
          {h.coveredShare === null ? <StatusPill status={h.status} /> : <span className="whitespace-nowrap text-[11px] text-slate-500">on {share(h.coveredShare)} of the route</span>}
        </div>
      </div>
    );
  }
  const e = analysis.estimate;
  if (!e) return null;
  const sev = severityOf(e.value);
  return (
    <div className="text-right">
      <div className="text-[26px] font-semibold leading-none tabular-nums text-navy">{pct(e.value)}</div>
      <div className="mt-1 inline-flex items-center gap-1 text-[11px] text-slate-600">
        <SeverityDot severity={sev} />
        {label(sev)}
      </div>
    </div>
  );
}

/** The few things to know before driving, with everything else in the sections below. */
export function TripSummary({ analysis, model, simulated, assumed, coverage, onSelectSegment, onFocusRange, onApproach }: { analysis: RouteAnalysis; model?: ModelState; simulated?: RequestState<SimulationResult>; assumed?: boolean; coverage?: Coverage | null; onSelectSegment: (id: number) => void; onFocusRange?: OnFocusRange; onApproach?: () => void }) {
  const s = analysis.summary;
  const v = verdict(analysis);
  const c = analysis.weather.conditions;
  const h = routeHighlights(analysis);
  const approach = [
    h.approach.maxGradePct === null ? "grade unknown" : `up to ${grade(h.approach.maxGradePct)} grade`,
    h.approach.unpaved && "unpaved",
    h.approach.privateRoad && "private road, plowing unknown",
    !h.approach.privateRoad && h.approach.unknownMaintenance && "winter maintenance unknown",
  ].filter(Boolean);
  const approachText = (
    <>
      <Flag size={13} className="mt-0.5 shrink-0 text-slate-400" aria-hidden />
      <span className="text-slate-600">
        <span className="font-medium text-navy">Final {+(h.approach.lengthM / 1000).toFixed(1)} km to the destination:</span> {approach.join(" · ")}
      </span>
    </>
  );
  const sections = analysis.bundle.sections;
  const analysed = sections ? sections.analysedM / sections.distanceM : 1;
  const byModel = coverage ? (coverage.classes.supported?.share ?? 0) + (coverage.classes.limited?.share ?? 0) : null;
  const judged = simulated && coverage ? coverage.classes.physics.share : byModel;
  const hotspot = analysis.estimate ? [...analysis.segments].sort((a, b) => b.score - a.score)[0] : null;
  const first = simulated?.status === "ready" ? simulated.data.results[0] : null;
  const critical = first?.critical[0];
  const deep = first?.route.clearance;
  const hardest = critical
    ? { ...critical, severity: critical.rate >= 0.5 ? ("high" as const) : ("moderate" as const), text: `${KIND[critical.kind]} · over the limit in ${rate(critical.rate)} of cases`, show: () => onFocusRange?.(...around(critical)) }
    : hotspot && { ...hotspot, text: `${grade(hotspot.maxGradePct)} grade · ice on ${pct(hotspot.iceCoverage)}`, show: () => onSelectSegment(hotspot.id) };
  const headline = simulated ? simulated.status !== "idle" : model ? model.status !== "idle" : !!analysis.estimate;
  const estimateBadge = simulated ? <SimBadge>Physics simulator</SimBadge> : model ? <SimBadge>Model v1.0</SimBadge> : analysis.estimate ? <SimBadge>Demo heuristic</SimBadge> : null;

  return (
    <section aria-labelledby="summary-title" className="overflow-hidden rounded-2xl bg-white ring-1 ring-slate-200/80">
      <div className={`flex items-start gap-3 px-4 py-3 ring-1 ring-inset ${TONE[v.severity]}`}>
        <span className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${SEVERITY_CLASS[v.severity]}`} aria-hidden />
        <div className="min-w-0 flex-1">
          <h3 id="summary-title" className="text-[14px] font-semibold leading-snug">
            {v.text}
          </h3>
          <p className="mt-0.5 text-[11px] opacity-80">
            Estimated surface at departure{s.maxIceMm ? ` · up to ${s.maxIceMm.toFixed(1)} mm ice` : ""}
            {s.maxSnowCm ? ` · up to ${s.maxSnowCm.toFixed(0)} cm snow` : ""}
          </p>
        </div>
      </div>

      <div className="space-y-3 p-4">
        {headline && (
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-[13px] font-semibold text-navy">
                Simulated exceedance {estimateBadge}
              </div>
              <p className="mt-0.5 text-[11px] leading-snug text-slate-500">{simulated ? "Expected distance over a vehicle limit" : "Share of simulated trials over a vehicle limit"}. Not a crash probability.</p>
            </div>
            {simulated ? <SimulatedHeadline simulated={simulated} /> : <Headline analysis={analysis} model={model} />}
          </div>
        )}

        <div className="grid grid-cols-2 gap-2">
          <Fact icon={<Snowflake size={12} />} label="Road surface" value={`${pct(s.iceCoverage)} ice`} sub={`${pct(s.snowCoverage)} snow${s.unknownSurfaceShare > 0.005 ? ` · ${pct(s.unknownSurfaceShare)} unknown` : ""}`} />
          <Fact
            icon={<Thermometer size={12} />}
            label={c.kind === "forecast" ? "Forecast" : "Weather"}
            value={c.airTemperatureC === null ? "—" : `${c.airTemperatureC.toFixed(0)} °C`}
            sub={weatherWords(c) || (c.snowfallLast6hCm ? `${c.snowfallLast6hCm.toFixed(1)} cm snow in 6 h` : undefined)}
          />
          <Fact icon={<TrendingUp size={12} />} label="Steepest grades" value={`↑ ${grade(s.maxUphillGradePct)}`} sub={`↓ ${grade(s.maxDownhillGradePct)} downhill`} />
          <Fact icon={<Mountain size={12} />} label="Climb" value={`+${Math.round(s.elevationGainM)} m`} sub={`−${Math.round(s.elevationLossM)} m · ${Math.round(s.minElevationM)}–${Math.round(s.maxElevationM)} m`} />
          <Fact
            icon={<TrendingUp size={12} />}
            label={`Longest stretch ≥ ${STEEP_PCT}%`}
            value={h.longestSteep ? `${Math.max(10, Math.round((h.longestSteep.endM - h.longestSteep.startM) / 10) * 10)} m` : "None"}
            sub={h.longestSteep ? `at km ${(h.longestSteep.startM / 1000).toFixed(1)}` : undefined}
          />
          <Fact icon={<Spline size={12} />} label="Sharp curves" value={String(h.sharpCurves)} sub={`radius under ${SHARP_RADIUS_M} m`} />
        </div>

        {onApproach ? (
          <button type="button" onClick={onApproach} className="flex w-full items-start gap-2 rounded-xl bg-canvas px-3 py-2 text-left text-[12px] leading-snug transition hover:bg-ice/60">
            {approachText}
            <span className="ml-auto inline-flex shrink-0 items-center gap-1 font-medium text-primary">
              Final approach <ChevronRight size={14} aria-hidden />
            </span>
          </button>
        ) : (
          <div className="flex items-start gap-2 rounded-xl bg-canvas px-3 py-2 text-[12px] leading-snug">{approachText}</div>
        )}

        {(analysed < 0.999 || (judged !== null && judged < 0.999)) && (
          <p className={AMBER}>
            {analysed < 0.999 && `Full analysis on ${share(analysed)} of the route. `}
            {judged !== null && judged < 0.999 && `The ${simulated ? "simulator" : "model"} has a value on ${share(judged)} of the route. `}
            {!simulated && !!coverage?.classes.physics?.m && `Another ${share(coverage.classes.physics.share)} was simulated instead. `}
            {!!coverage?.classes.conditional?.m && `On ${share(coverage.classes.conditional.share)} the result depends on a road material that no source names. `}
            Uncovered stretches are not assumed to be safe; see Data coverage.
          </p>
        )}

        {(known(deep) ?? 0) >= 0.05 && (
          <p className={AMBER}>The snow is deeper than the car's ground clearance somewhere in {rateText(deep)} of cases. The distance above does not count this.</p>
        )}

        {hardest && (
          <button
            type="button"
            onClick={hardest.show}
            className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left ring-1 ring-slate-200 transition hover:bg-canvas"
          >
            <SeverityDot severity={hardest.severity} />
            <span className="min-w-0 flex-1">
              <span className="block text-[12px] font-medium text-navy">Hardest stretch: km {span(hardest.startM, hardest.endM)}</span>
              <span className="block text-[11px] text-slate-500">{hardest.text}</span>
            </span>
            <span className="text-[11px] font-medium text-primary">Show</span>
            <ChevronRight size={14} className="text-primary" aria-hidden />
          </button>
        )}

        {assumed && (
          <p className="rounded-xl bg-canvas px-3 py-2 text-[11.5px] leading-snug text-slate-600">This result rests on what you assumed about the road; see Your assumptions.</p>
        )}

        <p className="flex items-center gap-1.5 text-[11px] text-slate-400">
          <EstimateBadge>Estimates</EstimateBadge> Surface is reconstructed from weather, not observed. Not safety advice.
        </p>
      </div>
    </section>
  );
}
