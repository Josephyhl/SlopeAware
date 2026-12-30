import { AlertTriangle, Info, RotateCw, Snowflake, X } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import type { RouteCoverage } from "../hooks/useModelRequests";
import type { RequestState } from "../hooks/useRequest";
import { duration, grade, km, label, pct } from "../lib/format";
import { severityOf } from "../services/analysis";
import type { ForecastProvider, MaintenanceAssumptions, Progress, SimulationResult, SpeedMode } from "../services/types";
import type { CategoryShare, Route, RouteAnalysis } from "../types";
import ModelCard, { type ModelState } from "./ModelCard";
import ApproachSection from "./Approach";
import { CoverageSection, type OnFocusRange } from "./Coverage";
import { availabilitySummary } from "./DataSources";
import { DetailSection, TripSummary, weatherWords } from "./Summary";
import { SurfaceSection } from "./Surface";
import { WeatherSection } from "./Weather";
import { MAINTENANCE_LABEL } from "../lib/surface";
import { Bar, EstimateBadge, RealBadge, SectionTitle, SEVERITY_CLASS, SeverityDot, SimBadge, Skeleton, Stat } from "./ui";

export type { ModelState };

export type AnalysisState =
  | { status: "idle" }
  | { status: "loading"; progress: Progress | null }
  | { status: "error"; message: string }
  | { status: "ready"; analysis: RouteAnalysis; stale: boolean };

export function RouteHeader({ route }: { route: Route }) {
  return (
    <div className="rounded-2xl bg-ice/60 px-4 py-3 ring-1 ring-blue-100">
      <div className="flex items-start justify-between gap-3">
        <Stat label="Distance" value={km(route.osrmDistanceM)} />
        <Stat label="Est. duration" value={duration(route.osrmDurationS)} />
        <RealBadge>Real route</RealBadge>
      </div>
      <p className="mt-2 text-[11px] leading-snug text-slate-500">
        {route.source.router} driving route on OpenStreetMap data{route.source.retrieved && `, retrieved ${route.source.retrieved}`}.
        {route.reversed && " Shown in reverse; distance and duration are OSRM's values for the opposite direction."}
      </p>
    </div>
  );
}

const UNKNOWN_FILL = "repeating-linear-gradient(135deg, #CBD5E1 0 3px, #F1F5F9 3px 6px)";

/** Unknown shares are hatched, matching the dashed map style. */
export function ShareBar({ items }: { items: CategoryShare[] }) {
  const shown = items.filter((c) => c.share > 0.0005);
  const fill = (c: CategoryShare) => (c.unknown ? UNKNOWN_FILL : c.color);
  return (
    <div>
      <div className="flex h-2 overflow-hidden rounded-full bg-slate-100">
        {shown.map((c) => (
          <div key={c.key} style={{ width: `${c.share * 100}%`, background: fill(c) }} />
        ))}
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1">
        {shown.map((c) => (
          <span key={c.key} className={`inline-flex items-center gap-1.5 text-xs ${c.unknown ? "italic text-slate-400" : "text-slate-600"}`}>
            <span className="h-2 w-2 rounded-full" style={{ background: fill(c) }} />
            {c.label} {pct(c.share, c.share < 0.1 || (c.share > 0.99 && c.share < 0.9995) ? 1 : 0)}
          </span>
        ))}
      </div>
    </div>
  );
}

function RoadSection({ analysis }: { analysis: RouteAnalysis }) {
  const { road, summary } = analysis;
  const speeds = road.intervals.map((r) => r.speedLimitMph).filter((v): v is number => v !== null);
  const stops = road.controls.filter((c) => c.kind === "stop" && c.applies !== false);
  const signals = road.controls.filter((c) => c.kind === "traffic_signals");
  const crossings = road.controls.filter((c) => c.kind === "crossing").length;
  const restricted = road.intervals.filter((r) => r.hgv === "no" || r.maxlengthM !== null);
  const span = (rs: { startM: number; endM: number }[]) =>
    `km ${(Math.min(...rs.map((r) => r.startM)) / 1000).toFixed(2)}–${(Math.max(...rs.map((r) => r.endM)) / 1000).toFixed(2)}`;
  const rows: [string, CategoryShare[]][] = [
    ["Material", summary.roadShare.material],
    ["Classification", summary.roadShare.class],
    ["Winter maintenance policy", summary.roadShare.winter],
    ["Access", summary.roadShare.access],
  ];
  return (
    <section>
      <SectionTitle aside={<RealBadge>{road.provenance.vtrans?.applied === false ? "OSM" : "OSM · VTrans"}</RealBadge>}>Road</SectionTitle>
      <div className="space-y-3">
        {rows.map(([title, items]) => (
          <div key={title}>
            <div className="mb-1.5 text-xs text-slate-500">{title}</div>
            <ShareBar items={items} />
          </div>
        ))}
      </div>
      <ul className="mt-3 space-y-1 text-xs text-slate-600">
        {speeds.length > 0 && (
          <li>
            Posted speed {Math.min(...speeds)}–{Math.max(...speeds)} mph where tagged in OSM
          </li>
        )}
        {restricted.length > 0 && (
          <li>
            {restricted[0].hgv === "no" ? "No heavy goods vehicles" : "Vehicle limits"}
            {restricted[0].maxlengthM !== null && `, ${Math.round(restricted[0].maxlengthM / 0.3048)} ft length limit`}, {span(restricted)}
          </li>
        )}
        <li>
          {stops.length ? `${stops.length} stop sign${stops.length > 1 ? "s" : ""} (km ${stops.map((c) => (c.atM / 1000).toFixed(2)).join(", ")})` : "No stop signs"},{" "}
          {signals.length ? `${signals.length} signals` : "no signals"}, {crossings} pedestrian crossings mapped
        </li>
      </ul>
      <p className="mt-2 text-[11px] leading-snug text-slate-500">
        {road.provenance.vtrans?.applied === false
          ? "No winter maintenance policy dataset covers this route (VTrans data is used only in Vermont), so policy and priority are unknown."
          : "Policy and priority come from the VTrans Snow and Ice Plan and its corridor map. They describe intended service, not that the road was plowed or treated; no public plowing or treatment records exist for this route."}{" "}
        Hatched shares and dashed map lines are unknown.
      </p>
    </section>
  );
}

const kmSpan = (rs: { startM: number; endM: number }[]) =>
  `km ${(Math.min(...rs.map((r) => r.startM)) / 1000).toFixed(2)}–${(Math.max(...rs.map((r) => r.endM)) / 1000).toFixed(2)}`;

/** Shown above any estimate: a closed road matters more than any simulated value. */
export function AccessAlert({ analysis }: { analysis: RouteAnalysis }) {
  const closed = analysis.road.intervals.filter((r) => r.winter.seasonalClosure);
  const noAccess = analysis.road.intervals.filter((r) => r.access === "no" || r.access === "private");
  if (!closed.length && !noAccess.length) return null;
  const closure = closed.flatMap((r) => r.conditionalRestrictions).find((c) => c.seasonal);
  return (
    <div role="alert" className="space-y-1.5 rounded-2xl bg-red-50 px-4 py-3 text-xs leading-snug text-red-700 ring-1 ring-red-200">
      <div className="flex items-center gap-2 text-[13px] font-semibold">
        <AlertTriangle size={15} /> Access restriction on this route
      </div>
      {closed.length > 0 && (
        <p>
          OpenStreetMap marks a seasonal closure on {kmSpan(closed)}
          {closure && ` (${closure.key.replace(":conditional", "")} ${closure.value} @ ${closure.condition})`}. The router does not
          account for it, so this road may be closed in winter whatever the estimate below says. Check local road reports.
        </p>
      )}
      {noAccess.length > 0 && <p>Access is tagged {noAccess[0].access} on {kmSpan(noAccess)}.</p>}
    </div>
  );
}

export function EstimateCard({ analysis }: { analysis: RouteAnalysis }) {
  const { estimate } = analysis;
  if (!estimate)
    return (
      <section className="rounded-2xl bg-ice/50 p-4 ring-1 ring-blue-100">
        <h3 className="text-[13px] font-semibold text-navy">Route analysis from real data</h3>
        <p className="mt-1 text-[12px] leading-snug text-slate-600">
          Terrain, road attributes, weather and the estimated surface below come from live sources for this route. No
          exceedance estimate is shown: the frozen v1.0 model is not connected yet, and the demo formula is only used in
          the offline demo.
        </p>
      </section>
    );
  const severity = severityOf(estimate.value);
  return (
    <section aria-labelledby="estimate-title" className="rounded-2xl bg-white p-4 ring-1 ring-slate-200/80">
      <div className="flex items-center justify-between gap-2">
        <h3 id="estimate-title" className="text-[13px] font-semibold text-navy">
          Simulated exceedance
        </h3>
        <SimBadge>{estimate.source === "demo_heuristic" ? "Demo heuristic" : "Model v1.0 · synthetic"}</SimBadge>
      </div>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="text-[34px] font-semibold leading-none tabular-nums text-navy">{pct(estimate.value)}</span>
        <span className="inline-flex items-center gap-1.5 text-[13px] text-slate-600">
          <SeverityDot severity={severity} />
          {label(severity)}
        </span>
      </div>
      <div className="mt-3">
        <Bar value={estimate.value} className={SEVERITY_CLASS[severity]} />
      </div>
      <p className="mt-3 text-[12px] leading-snug text-slate-500">
        {estimate.source === "demo_heuristic"
          ? "A hand-written demo formula combining the real grades with the estimated snow and ice under your maintenance assumption. It does not come from simulator trials or the frozen v1.0 model; it only shows where that model's output would appear."
          : "Share of synthetic simulator trials in which this vehicle would exceed a traction, braking, cornering or hill-start limit somewhere on the route."}{" "}
        <strong className="font-medium text-slate-600">
          Not a crash probability and not safety advice.
        </strong>
      </p>
    </section>
  );
}

export function Factors({ analysis }: { analysis: RouteAnalysis }) {
  if (!analysis.estimate) return null;
  return (
    <section>
      <SectionTitle aside={<SimBadge>Demo formula</SimBadge>}>Key contributing factors</SectionTitle>
      <ul className="space-y-2.5">
        {analysis.estimate.factors.slice(0, 5).map((f) => (
          <li key={f.label}>
            <div className="flex items-baseline justify-between gap-2 text-[13px]">
              <span className="font-medium text-navy">{f.label}</span>
              <span className="tabular-nums text-xs text-slate-500">{pct(f.weight)}</span>
            </div>
            <div className="mt-1 mb-0.5">
              <Bar value={f.weight} />
            </div>
            <div className="text-xs text-slate-500">{f.detail}</div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function AnalysisBody({
  state,
  onSelectSegment,
  onRetry,
  onAssumptions,
  onProvider,
  onCancel,
  withEstimate = true,
  model,
  speedMode = "constant",
  onRetryModel = () => undefined,
  onFocusRange,
  sources,
  engineSwitch,
  physics,
  simulated,
  assumed,
  judged = null,
  assumptions,
}: {
  /** Live mode: how each section was judged, by the model or the simulator. */
  judged?: RouteCoverage | null;
  /** Live mode: the user's own assumptions about chosen stretches. */
  assumptions?: ReactNode;
  /** Live mode: the ML model / physics simulator choice, shown above the summary. */
  engineSwitch?: ReactNode;
  /** The physics simulator's settings and results; replaces the model section when given. */
  physics?: ReactNode;
  /** The simulation behind the summary, in place of the model's estimate. */
  simulated?: RequestState<SimulationResult>;
  /** Whether results rest on the user's assumptions. */
  assumed?: boolean;
  /** Show a stretch of the route on the map and the profile. */
  onFocusRange?: OnFocusRange;
  speedMode?: SpeedMode;
  /** Provenance for the finished analysis, shown as the last, collapsed section. */
  sources?: ReactNode;
  withEstimate?: boolean;
  /** Frozen-model state in live mode; undefined uses the demo estimate card. */
  model?: ModelState;
  onRetryModel?: () => void;
  state: AnalysisState;
  onCancel?: () => void;
  onSelectSegment: (id: number) => void;
  onRetry: () => void;
  onAssumptions: (a: MaintenanceAssumptions) => void;
  onProvider: (p: ForecastProvider) => void;
}) {
  const [approachOpen, setApproachOpen] = useState(false);
  const approachSection = useRef<HTMLDivElement>(null);
  if (state.status === "idle")
    return (
      <div className="rounded-2xl border border-dashed border-slate-200 px-4 py-6 text-center">
        <Snowflake className="mx-auto text-primary/60" size={22} aria-hidden />
        <p className="mt-2 text-[13px] font-medium text-navy">No analysis yet</p>
        <p className="mt-1 text-xs leading-snug text-slate-500">
          Choose a departure time and vehicle, then analyze the route to see grades, weather, the
          estimated road surface{withEstimate ? (model || simulated ? " and the simulated exceedance" : " and the demo exceedance estimate") : ""}.
        </p>
      </div>
    );
  if (state.status === "loading")
    return (
      <div className="space-y-3" aria-busy="true" aria-label="Loading analysis">
        {state.progress && <ProgressCard progress={state.progress} onCancel={onCancel} />}
        <Skeleton className="h-36" />
        <Skeleton className="h-20" />
        <Skeleton className="h-28" />
      </div>
    );
  if (state.status === "error")
    return (
      <div role="alert" className="rounded-2xl bg-red-50 p-4 ring-1 ring-red-100">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-red-700">
          <AlertTriangle size={15} /> Analysis failed
        </div>
        <p className="mt-1 text-xs text-red-700">{state.message}</p>
        <p className="mt-1 text-[11px] text-red-600/80">No substitute data is shown.</p>
        <button type="button" onClick={onRetry} className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50">
          <RotateCw size={13} /> Try again
        </button>
      </div>
    );

  const { analysis, stale } = state;
  const approach = analysis.bundle.approach;
  const showApproach = (last: { startM: number; endM: number }) => {
    setApproachOpen(true);
    onFocusRange?.(last.startM, last.endM, false);
    approachSection.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  };
  const s = analysis.summary;
  const worst = [...analysis.segments].sort((a, b) => b.score - a.score).slice(0, 3);
  const c = analysis.weather.conditions;
  const top = (items: CategoryShare[]) => items.find((x) => !x.unknown);
  const material = top(s.roadShare.material);
  const roadClass = top(s.roadShare.class);
  const maintenance = [...s.maintenanceShare].sort((a, b) => b.share - a.share)[0];
  const estimateSummary = model
    ? "Scenario values, how far to trust them and what they are not"
    : analysis.estimate
      ? `Driven by ${analysis.estimate.factors[0]?.label.toLowerCase() ?? "the route"}`
      : "No estimate for this analysis";

  return (
    <div className={`space-y-3 transition-opacity ${stale ? "opacity-60" : ""}`}>
      {stale && (
        <p className="flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-amber-200">
          <Info size={14} className="shrink-0" /> Route or departure changed. Analyze again to update.
        </p>
      )}
      <AccessAlert analysis={analysis} />
      {engineSwitch}
      <TripSummary analysis={analysis} simulated={simulated} assumed={assumed} model={model && speedMode === "dynamic" ? { status: "idle" } : model} coverage={judged?.coverage} onSelectSegment={onSelectSegment} onFocusRange={onFocusRange} onApproach={approach?.length ? () => showApproach(approach[0]) : undefined} />

      {!!approach?.length && (
        <div ref={approachSection}>
          <ApproachSection approach={approach} destination={analysis.route.destination} provider={analysis.provider} judged={judged} open={approachOpen} onOpen={setApproachOpen} onFocusRange={onFocusRange} />
        </div>
      )}

      <h3 className="px-1 pt-2 text-[11px] font-semibold uppercase tracking-wide text-slate-400">Details</h3>

      {physics && (
        <DetailSection title="Physics simulator" summary="Limits, critical sections, other surfaces and vehicles" badge={<SimBadge>Experimental</SimBadge>} defaultOpen>
          {physics}
        </DetailSection>
      )}
      {(model || analysis.estimate) && (
        <DetailSection title="Simulated exceedance" summary={estimateSummary} badge={<SimBadge>{model ? "Model v1.0" : "Demo heuristic"}</SimBadge>}>
          <div className="space-y-4">
            {model ? <ModelCard state={model} onRetry={onRetryModel} speedMode={speedMode} /> : <EstimateCard analysis={analysis} />}
            <Factors analysis={analysis} />
          </div>
        </DetailSection>
      )}

      <CoverageSection sections={analysis.bundle.sections} judged={judged} onFocusRange={onFocusRange} />
      {assumptions}

      {analysis.estimate && (
        <DetailSection title="Most demanding segments" summary={`${worst.length} stretches to watch, tap one to see it on the map`} badge={<SimBadge>Demo formula</SimBadge>}>
          <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-200/80">
            {worst.map((seg) => (
              <li key={seg.id}>
                <button type="button" onClick={() => onSelectSegment(seg.id)} className="flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-canvas">
                  <SeverityDot severity={seg.severity} />
                  <span className="flex-1 text-[13px] text-navy">
                    km {(seg.startM / 1000).toFixed(2)}–{(seg.endM / 1000).toFixed(2)}
                  </span>
                  <span className="text-xs tabular-nums text-slate-500">
                    {grade(seg.maxGradePct)} · ice on {pct(seg.iceCoverage)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </DetailSection>
      )}

      <DetailSection
        title="Road surface"
        badge={<EstimateBadge>Reconstructed</EstimateBadge>}
        summary={`Ice ${pct(s.iceCoverage)} · snow ${pct(s.snowCoverage)}${maintenance ? ` · ${MAINTENANCE_LABEL[maintenance.maintenance].toLowerCase()}` : ""}`}
      >
        <SurfaceSection analysis={analysis} onAssumptions={onAssumptions} onProvider={onProvider} />
      </DetailSection>

      <DetailSection
        title="Weather"
        badge={<RealBadge>{c.kind === "forecast" ? "Forecast" : "Model history"}</RealBadge>}
        summary={[c.airTemperatureC === null ? null : `${c.airTemperatureC.toFixed(0)} °C`, weatherWords(c), c.snowDepthCm ? `${c.snowDepthCm.toFixed(0)} cm snow depth` : null].filter(Boolean).join(" · ")}
      >
        <WeatherSection analysis={analysis} />
      </DetailSection>

      <DetailSection
        title="Terrain"
        badge={<RealBadge>USGS 3DEP 1 m</RealBadge>}
        summary={`Up to ${grade(s.maxUphillGradePct)} uphill, ${grade(s.maxDownhillGradePct)} downhill · +${Math.round(s.elevationGainM)} m`}
      >
        <div className="grid grid-cols-3 gap-x-3 gap-y-3">
          <Stat label="Max uphill" value={grade(s.maxUphillGradePct)} />
          <Stat label="Max downhill" value={grade(-s.maxDownhillGradePct)} />
          <Stat label="Net grade" value={grade(s.netGradePct)} />
          <Stat label="Gain" value={`${Math.round(s.elevationGainM)} m`} />
          <Stat label="Loss" value={`${Math.round(s.elevationLossM)} m`} />
          <Stat label="Elevation" value={`${Math.round(s.minElevationM)}–${Math.round(s.maxElevationM)}`} sub="metres" />
        </div>
        <p className="mt-2 text-[11px] leading-snug text-slate-500">
          Bare-earth lidar terrain, smoothed, with grades over {analysis.terrain.provenance.gradeWindowM} m.{" "}
          Across {analysis.terrain.structures.length} bridges the deck is interpolated between abutments.
          {s.sharpestCurve && ` Sharpest clearly mapped curve: ${Math.round(s.sharpestCurve.radiusM)} m radius at km ${(s.sharpestCurve.atM / 1000).toFixed(2)}.`}
        </p>
      </DetailSection>

      <DetailSection
        title="Road"
        badge={<RealBadge>{analysis.road.provenance.vtrans?.applied === false ? "OSM" : "OSM · VTrans"}</RealBadge>}
        summary={[material && `${material.label} ${pct(material.share)}`, roadClass && `${roadClass.label} ${pct(roadClass.share)}`].filter(Boolean).join(" · ") || "Road attributes"}
      >
        <RoadSection analysis={analysis} />
      </DetailSection>

      {sources && (
        <DetailSection title="Data sources" summary={availabilitySummary(analysis.bundle)}>
          {sources}
        </DetailSection>
      )}
    </div>
  );
}

const STAGES: Record<string, string> = {
  queued: "Waiting for a free worker",
  road_network: "Fetching the OpenStreetMap road corridor",
  terrain: "Sampling USGS 3DEP lidar elevation",
  roads: "Matching road attributes",
  weather: "Retrieving Open-Meteo and NWS weather",
  surface: "Reconstructing the road surface",
  model: "Preparing the frozen model's inputs",
  done: "Finishing",
};

export function ProgressCard({ progress, onCancel }: { progress: Progress; onCancel?: () => void }) {
  const stage = progress.stage ?? progress.status;
  return (
    <div role="status" className="rounded-2xl bg-white p-4 ring-1 ring-slate-200/80">
      <div className="flex items-center justify-between gap-2 text-[13px]">
        <span className="font-medium text-navy">{STAGES[stage] ?? label(stage)}</span>
        <span className="tabular-nums text-xs text-slate-500">{pct(progress.progress)}</span>
      </div>
      <div className="mt-2">
        <Bar value={progress.progress} />
      </div>
      {onCancel && (
        <button type="button" onClick={onCancel} className="mt-3 inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-slate-600 ring-1 ring-slate-200 hover:bg-canvas">
          <X size={13} /> Cancel
        </button>
      )}
    </div>
  );
}
