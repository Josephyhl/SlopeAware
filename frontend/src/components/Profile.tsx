import { ChevronDown, ChevronUp } from "lucide-react";
import { useMemo, useSyncExternalStore } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, usePlotArea, XAxis, YAxis } from "recharts";
import type { RequestState } from "../hooks/useRequest";
import type { Span } from "../lib/coverage";
import { span } from "../lib/format";
import type { Hover } from "../lib/hover";
import type { SpeedMode, SpeedProfile, StructureSpan } from "../services/types";
import type { ProfileSample, Segment } from "../types";
import { EstimateBadge, RealBadge, SimBadge } from "./ui";

export type Metric = "elevation" | "grade" | "snow" | "ice" | "speed";

type Spec = {
  label: string;
  color: string;
  unit: string;
  real: boolean;
  value: (s: ProfileSample) => number | null;
  low?: (s: ProfileSample) => number | null;
};

const METRICS: Record<Metric, Spec> = {
  elevation: { label: "Elevation", color: "#2563EB", unit: "m", real: true, value: (s) => s.elevationM },
  grade: { label: "Grade", color: "#123B68", unit: "%", real: true, value: (s) => s.gradePct },
  snow: { label: "Snow", color: "#38BDF8", unit: "cm", real: false, value: (s) => s.surface.snowCm, low: (s) => s.surface.snowRange?.[0] ?? null },
  ice: { label: "Ice", color: "#6366F1", unit: "mm", real: false, value: (s) => s.surface.iceMm, low: (s) => s.surface.iceRange?.[0] ?? null },
  speed: { label: "Speed", color: "#0F766E", unit: "km/h", real: false, value: () => null },
};

export type SpeedState = RequestState<SpeedProfile>;

const surfaceMetric = (m: Metric) => m === "snow" || m === "ice";

function niceTicks(max: number) {
  const top = max <= 0 ? 1 : max;
  const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20].find((s) => top / s <= 5) ?? 50;
  const out = [];
  for (let v = 0; v <= top + step * 0.999; v += step) out.push(Math.round(v * 100) / 100);
  return out;
}

interface Props {
  profile: ProfileSample[] | null;
  segments: Segment[] | null;
  structures?: StructureSpan[];
  selectedSegment: number | null;
  /** The stretch chosen in a list; the profile zooms to it. */
  range?: Span | null;
  onClearRange?: () => void;
  metric: Metric;
  hover: Hover;
  onMetric: (m: Metric) => void;
  collapsible?: { open: boolean; onToggle: () => void };
  loading?: boolean;
  /** Requested cruising speed; the speed tab compares it with the simulated local speed. */
  cruiseKmh?: number;
  speed?: SpeedState;
  speedMode?: SpeedMode;
  onSpeedMode?: (m: SpeedMode) => void;
}

/** The line at the hovered distance. It follows the pointer without drawing the chart again. */
function HoverLine({ hover, startM = 0, endM }: { hover: Hover; startM?: number; endM: number }) {
  const d = useSyncExternalStore(hover.subscribe, hover.get);
  const area = usePlotArea();
  if (d === null || !area || d < startM || d > endM) return null;
  const x = area.x + (area.width * (d - startM)) / (endM - startM);
  return <line x1={x} x2={x} y1={area.y} y2={area.y + area.height} stroke="#123B68" strokeWidth={1.5} pointerEvents="none" />;
}

function SpeedModeSwitch({ mode, onMode, live }: { mode: SpeedMode; onMode: (m: SpeedMode) => void; live: boolean }) {
  const options: [SpeedMode, string][] = [
    ["constant", "Constant"],
    ["dynamic", "Geometry-adjusted"],
  ];
  return (
    <div role="radiogroup" aria-label="Simulation speed mode" className="inline-flex rounded-lg bg-canvas p-0.5 ring-1 ring-slate-200/70">
      {options.map(([m, text]) => (
        <button
          key={m}
          role="radio"
          type="button"
          aria-checked={mode === m}
          disabled={m === "dynamic" && !live}
          onClick={() => onMode(m)}
          className={`whitespace-nowrap rounded-md px-2 py-1 text-[11px] font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${mode === m ? "bg-white text-navy shadow-sm" : "text-slate-500 hover:text-navy"}`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

function SpeedChart(p: Props & { cruiseKmh: number }) {
  const mode = p.speedMode ?? "constant";
  const ready = p.speed?.status === "ready" ? p.speed.data : null;
  const end = p.profile?.[p.profile.length - 1]?.distanceM ?? 0;
  const data = useMemo(() => {
    if (mode === "dynamic" && ready) return ready.distanceM.map((d, i) => ({ km: d / 1000, value: ready.localKmh[i], cruise: ready.cruiseKmh }));
    return [0, end].map((d) => ({ km: d / 1000, value: p.cruiseKmh, cruise: p.cruiseKmh }));
  }, [mode, ready, end, p.cruiseKmh]);
  const top = Math.max(10, Math.ceil(p.cruiseKmh / 10) * 10);
  const ticks = Array.from({ length: top / 10 + 1 }, (_, i) => i * 10);
  if (mode === "dynamic" && !ready) {
    const text =
      p.speed?.status === "error"
        ? p.speed.message
        : p.speed?.status === "loading"
          ? "Computing the assumed speed profile…"
          : "Geometry-adjusted speeds come from a live analysis.";
    return <div className="grid h-full place-items-center rounded-xl border border-dashed border-slate-200 px-4 text-center text-xs text-slate-500">{text}</div>;
  }
  return (
    <div className="flex h-full flex-col">
      <p className="px-2 pb-1 text-[11px] leading-snug text-slate-500" data-testid="speed-note">
        {mode === "dynamic" && ready
          ? `Assumed driver slows for turns (0.3 g) and stops: min ${ready.minLocalKmh.toFixed(0)} km/h, below the requested ${ready.cruiseKmh} km/h on ${Math.round(ready.slowedShare * 100)}% of the route. A simulation input, not a recommended speed.`
          : `Constant mode holds the requested ${p.cruiseKmh} km/h everywhere, as model v1.0 was trained. Not a recommended speed.`}
      </p>
      <div className="min-h-0 flex-1">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={data}
            margin={{ top: 6, right: 12, bottom: 0, left: 0 }}
            onMouseMove={(state) => {
              const i = Number(state?.activeTooltipIndex);
              p.hover.set(Number.isFinite(i) && data[i] ? data[i].km * 1000 : null);
            }}
            onMouseLeave={() => p.hover.set(null)}
          >
            <CartesianGrid vertical={false} stroke="#E2E8F0" strokeDasharray="3 3" />
            <XAxis dataKey="km" type="number" domain={[0, "dataMax"]} tickFormatter={(v: number) => `${v.toFixed(0)} km`} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={{ stroke: "#E2E8F0" }} tickCount={8} />
            <YAxis width={44} interval={0} domain={[0, top]} ticks={ticks} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={false} />
            <HoverLine hover={p.hover} endM={data[data.length - 1].km * 1000} />
            <Tooltip
              cursor={false}
              formatter={(v, name) => [`${Number(v).toFixed(0)} km/h`, name === "cruise" ? "Requested cruising speed" : mode === "dynamic" ? "Simulated local speed (assumed)" : "Simulated speed (constant)"]}
              labelFormatter={(v) => `${Number(v).toFixed(2)} km`}
              contentStyle={{ borderRadius: 10, border: "none", boxShadow: "0 8px 24px rgb(18 59 104 / 0.12)", fontSize: 12 }}
            />
            <Line type="linear" dataKey="cruise" stroke="#94A3B8" strokeWidth={1.2} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
            <Area type="linear" dataKey="value" stroke={METRICS.speed.color} strokeWidth={1.8} fill={METRICS.speed.color} fillOpacity={0.1} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function MetricTabs({ metric, onMetric }: { metric: Metric; onMetric: (m: Metric) => void }) {
  return (
    <div role="tablist" aria-label="Profile metric" className="scrollbar-thin inline-flex max-w-full overflow-x-auto rounded-lg bg-canvas p-0.5 ring-1 ring-slate-200/70">
      {(Object.keys(METRICS) as Metric[]).map((m) => (
        <button
          key={m}
          role="tab"
          type="button"
          aria-selected={metric === m}
          onClick={() => onMetric(m)}
          className={`shrink-0 rounded-md px-2.5 py-1 text-xs font-medium transition ${metric === m ? "bg-white text-navy shadow-sm" : "text-slate-500 hover:text-navy"}`}
        >
          {METRICS[m].label}
        </button>
      ))}
    </div>
  );
}

export default function Profile(p: Props) {
  const spec = METRICS[p.metric];
  const end = p.profile?.[p.profile.length - 1]?.distanceM ?? 0;
  // A chosen stretch is shown with a little of the road around it.
  const margin = p.range ? Math.max(20, 0.1 * (p.range.endM - p.range.startM)) : 0;
  const from = p.range ? Math.max(0, p.range.startM - margin) : 0;
  const to = p.range ? Math.min(end, p.range.endM + margin) : end;
  const data = useMemo(
    () =>
      p.profile?.flatMap((s) => {
        if (s.distanceM < from || s.distanceM > to) return [];
        const low = spec.low?.(s) ?? null;
        const value = spec.value(s);
        return { km: s.distanceM / 1000, value, raw: s.rawElevationM, low: low !== null && low !== value ? low : null };
      }) ?? [],
    [p.profile, spec, from, to],
  );
  const digits = to - from > 8000 ? 0 : to - from > 1500 ? 1 : 2;
  const ticks = useMemo(() => {
    const values = data.map((d) => d.value).filter((v): v is number => v !== null);
    if (p.metric === "elevation") values.push(...data.map((d) => d.raw));
    if (surfaceMetric(p.metric)) return niceTicks(Math.max(0, ...values));
    if (values.length === 0) return [0, 1];
    const spread = Math.max(...values) - Math.min(...values);
    const step = p.metric === "elevation" ? (spread > 60 ? 50 : spread > 20 ? 10 : 5) : spread > 12 ? 4 : 2;
    let lo = Math.floor(Math.min(...values) / step) * step;
    let hi = Math.ceil(Math.max(...values) / step) * step;
    if (p.metric === "grade") [lo, hi] = [Math.min(lo, 0), Math.max(hi, 0)];
    const out = [];
    for (let v = lo; v <= hi; v += step) out.push(v);
    return out;
  }, [data, p.metric]);
  const selected = p.segments?.find((s) => s.id === p.selectedSegment);
  const open = p.collapsible?.open ?? true;

  return (
    <section aria-label="Elevation profile" className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 pt-3 pb-2">
        <h2 className="text-[13px] font-semibold text-navy">Route profile</h2>
        {p.profile && (spec.real ? <RealBadge>USGS 3DEP</RealBadge> : p.metric === "speed" ? <SimBadge>Assumed</SimBadge> : <EstimateBadge />)}
        {p.profile && p.range && p.metric !== "speed" && (
          <button type="button" onClick={p.onClearRange} className="rounded-full bg-ice px-2 py-0.5 text-[11px] font-medium text-primary ring-1 ring-blue-200 hover:bg-white">
            km {span(p.range.startM, p.range.endM)} · show whole route
          </button>
        )}
        <div className="ml-auto flex min-w-0 max-w-full flex-wrap items-center justify-end gap-2">
          {open && p.metric === "speed" && p.onSpeedMode && <SpeedModeSwitch mode={p.speedMode ?? "constant"} onMode={p.onSpeedMode} live={p.speed !== undefined} />}
          {open && <MetricTabs metric={p.metric} onMetric={p.onMetric} />}
          {p.collapsible && (
            <button
              type="button"
              onClick={p.collapsible.onToggle}
              aria-expanded={open}
              aria-label={open ? "Collapse profile" : "Expand profile"}
              className="grid h-7 w-7 place-items-center rounded-lg text-slate-500 hover:bg-canvas hover:text-navy"
            >
              {open ? <ChevronDown size={16} /> : <ChevronUp size={16} />}
            </button>
          )}
        </div>
      </header>
      {open && (
        <div className="min-h-0 flex-1 px-2 pb-2">
          {p.loading ? (
            <div className="h-full animate-pulse rounded-xl bg-slate-100" />
          ) : p.profile && p.metric === "speed" ? (
            <SpeedChart {...p} cruiseKmh={p.cruiseKmh ?? 30} />
          ) : !p.profile ? (
            <div className="grid h-full place-items-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-500">
              Analyze the route to see elevation, grade and the estimated snow and ice along it.
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart
                data={data}
                margin={{ top: 6, right: 12, bottom: 0, left: 0 }}
                onMouseMove={(state) => {
                  const i = Number(state?.activeTooltipIndex);
                  p.hover.set(Number.isFinite(i) && data[i] ? data[i].km * 1000 : null);
                }}
                onMouseLeave={() => p.hover.set(null)}
              >
                <CartesianGrid vertical={false} stroke="#E2E8F0" strokeDasharray="3 3" />
                <XAxis dataKey="km" type="number" allowDataOverflow domain={[from / 1000, to / 1000]} tickFormatter={(v: number) => `${v.toFixed(digits)} km`} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={{ stroke: "#E2E8F0" }} tickCount={8} />
                <YAxis width={44} interval={0} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={false} domain={[ticks[0], ticks[ticks.length - 1]]} ticks={ticks} tickFormatter={(v: number) => (surfaceMetric(p.metric) ? `${v}` : `${Math.round(v)}${spec.unit === "m" ? "" : "%"}`)} />
                {p.structures?.map((s) => (
                  <ReferenceArea key={s.startM} x1={s.startM / 1000} x2={s.endM / 1000} fill="#F59E0B" fillOpacity={0.18} ifOverflow="hidden" />
                ))}
                {p.range && <ReferenceArea x1={p.range.startM / 1000} x2={p.range.endM / 1000} fill="#123B68" fillOpacity={0.06} ifOverflow="hidden" />}
                {selected && <ReferenceArea x1={selected.startM / 1000} x2={selected.endM / 1000} fill="#123B68" fillOpacity={0.08} ifOverflow="hidden" />}
                {p.metric === "grade" && <ReferenceLine y={0} stroke="#94A3B8" />}
                <HoverLine hover={p.hover} startM={from} endM={to} />
                <Tooltip
                  cursor={false}
                  formatter={(v, name) => [
                    v === null || v === undefined ? "Unknown" : `${Number(v).toFixed(p.metric === "ice" ? 2 : 1)} ${spec.unit}`,
                    name === "raw" ? "Raw DEM" : name === "low" ? "Lowest maintenance scenario" : spec.real ? spec.label : `${spec.label} (estimate${data.some((d) => d.low !== null) ? ", upper end" : ""})`,
                  ]}
                  labelFormatter={(v) => `${Number(v).toFixed(2)} km`}
                  contentStyle={{ borderRadius: 10, border: "none", boxShadow: "0 8px 24px rgb(18 59 104 / 0.12)", fontSize: 12 }}
                />
                {p.metric === "grade" ? (
                  <Line type="monotone" dataKey="value" stroke={spec.color} strokeWidth={1.8} dot={false} isAnimationActive={false} />
                ) : (
                  <Area type="monotone" dataKey="value" stroke={spec.color} strokeWidth={1.8} fill={spec.color} fillOpacity={0.12} isAnimationActive={false} />
                )}
                {surfaceMetric(p.metric) && <Line type="monotone" dataKey="low" stroke={spec.color} strokeWidth={1.2} strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls={false} />}
                {p.metric === "elevation" && <Line type="linear" dataKey="raw" stroke="#94A3B8" strokeWidth={1} dot={false} isAnimationActive={false} />}
              </ComposedChart>
            </ResponsiveContainer>
          )}
        </div>
      )}
    </section>
  );
}
