import { ChevronDown, ChevronUp } from "lucide-react";
import { useMemo } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { StructureSpan } from "../services/types";
import type { ProfileSample, Segment } from "../types";
import { EstimateBadge, RealBadge } from "./ui";

export type Metric = "elevation" | "grade" | "snow" | "ice";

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
};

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
  metric: Metric;
  hoverDistance: number | null;
  onMetric: (m: Metric) => void;
  onHoverDistance: (d: number | null) => void;
  collapsible?: { open: boolean; onToggle: () => void };
  loading?: boolean;
}

export function MetricTabs({ metric, onMetric }: { metric: Metric; onMetric: (m: Metric) => void }) {
  return (
    <div role="tablist" aria-label="Profile metric" className="inline-flex rounded-lg bg-canvas p-0.5 ring-1 ring-slate-200/70">
      {(Object.keys(METRICS) as Metric[]).map((m) => (
        <button
          key={m}
          role="tab"
          type="button"
          aria-selected={metric === m}
          onClick={() => onMetric(m)}
          className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${metric === m ? "bg-white text-navy shadow-sm" : "text-slate-500 hover:text-navy"}`}
        >
          {METRICS[m].label}
        </button>
      ))}
    </div>
  );
}

export default function Profile(p: Props) {
  const spec = METRICS[p.metric];
  const data = useMemo(
    () =>
      p.profile?.map((s) => {
        const low = spec.low?.(s) ?? null;
        const value = spec.value(s);
        return { km: s.distanceM / 1000, value, raw: s.rawElevationM, low: low !== null && low !== value ? low : null };
      }) ?? [],
    [p.profile, spec],
  );
  const ticks = useMemo(() => {
    const values = data.map((d) => d.value).filter((v): v is number => v !== null);
    if (p.metric === "elevation") values.push(...data.map((d) => d.raw));
    if (surfaceMetric(p.metric)) return niceTicks(Math.max(0, ...values));
    if (values.length === 0) return [0, 1];
    const spread = Math.max(...values) - Math.min(...values);
    const step = p.metric === "elevation" ? 50 : spread > 12 ? 4 : 2;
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
        {p.profile && (spec.real ? <RealBadge>USGS 3DEP</RealBadge> : <EstimateBadge />)}
        <div className="ml-auto flex items-center gap-2">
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
                  p.onHoverDistance(Number.isFinite(i) && p.profile?.[i] ? p.profile[i].distanceM : null);
                }}
                onMouseLeave={() => p.onHoverDistance(null)}
              >
                <CartesianGrid vertical={false} stroke="#E2E8F0" strokeDasharray="3 3" />
                <XAxis dataKey="km" type="number" domain={[0, "dataMax"]} tickFormatter={(v: number) => `${v.toFixed(0)} km`} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={{ stroke: "#E2E8F0" }} tickCount={8} />
                <YAxis width={44} interval={0} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={false} domain={[ticks[0], ticks[ticks.length - 1]]} ticks={ticks} tickFormatter={(v: number) => (surfaceMetric(p.metric) ? `${v}` : `${Math.round(v)}${spec.unit === "m" ? "" : "%"}`)} />
                {p.structures?.map((s) => (
                  <ReferenceArea key={s.startM} x1={s.startM / 1000} x2={s.endM / 1000} fill="#F59E0B" fillOpacity={0.18} ifOverflow="extendDomain" />
                ))}
                {selected && <ReferenceArea x1={selected.startM / 1000} x2={selected.endM / 1000} fill="#123B68" fillOpacity={0.08} />}
                {p.metric === "grade" && <ReferenceLine y={0} stroke="#94A3B8" />}
                {p.hoverDistance !== null && <ReferenceLine x={p.hoverDistance / 1000} stroke="#123B68" strokeWidth={1.5} />}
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
