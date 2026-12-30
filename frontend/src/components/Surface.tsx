import { useMemo, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { label, pct } from "../lib/format";
import { categoryShare } from "../lib/road";
import { CONDITION, conditionCategory, fmtRange, MAINTENANCE_LABEL } from "../lib/surface";
import { formatLocal, utcToZonedInput } from "../lib/time";
import { coveringAt, estimateAt, intervalAt, jurisdictionOf, maintenanceOptions, onRoad, scenarios } from "../services/surface";
import type { ForecastProvider, Jurisdiction, Maintenance, MaintenanceAssumptions, SurfaceSnapshot } from "../services/types";
import type { RouteAnalysis } from "../types";
import { ShareBar } from "./Analysis";
import { Chips, EstimateBadge, SectionTitle, Segmented, Select } from "./ui";

function context(analysis: RouteAnalysis) {
  const snap = analysis.bundle.surface!;
  const hours = snap.hours.map((h) => Date.parse(h));
  const valid = Date.parse(snap.validTimeUtc);
  // Places in stretches without a surface analysis have nothing to show.
  const analysed = analysis.bundle.places.filter((p) => intervalAt(snap, p.forwardM).unit >= 0);
  return { snap, hours, now: hours.filter((h) => h <= valid).length - 1, tz: analysis.bundle.timeZone, places: analysed.length ? analysed : analysis.bundle.places };
}

const JURISDICTIONS: { id: Jurisdiction; label: string }[] = [
  { id: "state", label: "State highway" },
  { id: "municipal", label: "Town roads" },
  { id: "private", label: "Private road" },
  { id: "unknown", label: "Unknown owner" },
];

function placeInfo(analysis: RouteAnalysis, snap: SurfaceSnapshot, forwardM: number) {
  const total = analysis.profile[analysis.profile.length - 1].distanceM;
  const d = analysis.route.reversed ? total - forwardM : forwardM;
  const road = coveringAt(analysis.road.intervals, d);
  const jurisdiction = jurisdictionOf(road.winter.responsibility);
  const part = intervalAt(snap, forwardM);
  return { part, unit: part.unit, hour: part.hour ?? null, jurisdiction, maintenance: analysis.assumptions[jurisdiction], distanceM: d };
}

const fixed = (v: number | null, digits: number) => (v === null ? "–" : v.toFixed(digits));

export function SurfaceSection({
  analysis,
  onAssumptions,
  onProvider,
}: {
  analysis: RouteAnalysis;
  onAssumptions: (a: MaintenanceAssumptions) => void;
  onProvider: (p: ForecastProvider) => void;
}) {
  if (!analysis.bundle.surface)
    return (
      <section>
        <SectionTitle aside={<EstimateBadge>Reconstructed</EstimateBadge>}>Road surface</SectionTitle>
        <p className="rounded-xl bg-canvas px-3 py-2 text-xs text-slate-600">
          No surface estimate: {analysis.bundle.errors.surface ?? "it needs the weather data, which is unavailable for this analysis"}.
          The surface is treated as unknown everywhere.
        </p>
      </section>
    );
  return <SurfaceBody analysis={analysis} onAssumptions={onAssumptions} onProvider={onProvider} />;
}

function SurfaceBody({
  analysis,
  onAssumptions,
  onProvider,
}: {
  analysis: RouteAnalysis;
  onAssumptions: (a: MaintenanceAssumptions) => void;
  onProvider: (p: ForecastProvider) => void;
}) {
  const { snap } = context(analysis);
  const vtrans = analysis.road.provenance.vtrans?.applied !== false;
  const s = analysis.summary;
  const hour = analysis.weather.hourIndex;
  const present = new Set(analysis.profile.map((p) => p.surface.jurisdiction));
  const ranged = analysis.profile.some((p) => p.surface.maintenance === "unknown");
  const conditionShare = categoryShare(
    analysis.profile.slice(1).map((p, i) => ({ startM: analysis.profile[i].distanceM, endM: p.distanceM, surface: p.surface })),
    (x) => conditionCategory(x.surface),
  );
  const early = hour < snap.minHistoryHours;

  return (
    <section>
      <SectionTitle aside={<EstimateBadge>Reconstructed</EstimateBadge>}>Road surface</SectionTitle>
      <p className="mb-3 text-[11px] leading-snug text-slate-500">
        Reconstructed from the hourly weather above, starting from a dry road {snap.minHistoryHours}+ h
        earlier. Nothing on this road was measured, and maintenance is an assumption you choose.
      </p>

      <fieldset className="rounded-xl bg-canvas px-3 py-2.5">
        <legend className="sr-only">Maintenance assumption</legend>
        <div className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-500">Maintenance assumption</div>
        <div className="grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1.5">
          {JURISDICTIONS.filter((j) => present.has(j.id)).map((j) => (
            <label key={j.id} className="contents text-xs text-slate-600">
              <span>{j.label}</span>
              <Select
                size="sm"
                aria-label={`Maintenance on ${j.label.toLowerCase()}`}
                value={analysis.assumptions[j.id]}
                onChange={(e) => onAssumptions({ ...analysis.assumptions, [j.id]: e.target.value as Maintenance })}
              >
                {maintenanceOptions(snap).map((m) => (
                  <option key={m} value={m}>
                    {MAINTENANCE_LABEL[m]}
                  </option>
                ))}
              </Select>
            </label>
          ))}
        </div>
        <p className="mt-2 text-[11px] leading-snug text-slate-500">
          {vtrans ? "VTrans priority is a service target, not a plowing record." : "No maintenance policy data covers this route."} Unknown shows the range across
          one pass 1–12 h before and none, without weighting them. Under usual maintenance public roads are plowed while it
          snows, and salted too if paved; only there does salt have an effect.
        </p>
        {Object.values(analysis.assumptions).includes("custom") && <CustomEvents analysis={analysis} />}
      </fieldset>

      {analysis.weather.kind === "forecast" && (
        <div className="mt-3 flex items-center justify-between gap-2 text-xs text-slate-600">
          <span>Forecast weather</span>
          <Segmented
            label="Forecast weather source"
            value={analysis.provider}
            onChange={onProvider}
            options={[
              { value: "open_meteo" as ForecastProvider, label: "Open-Meteo" },
              { value: "nws" as ForecastProvider, label: "NWS" },
            ]}
          />
        </div>
      )}

      {early ? (
        <p role="status" className="mt-3 rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-amber-200">
          Too little weather history before this departure. The reconstruction needs {snap.minHistoryHours} h, so the surface is unknown.
        </p>
      ) : (
        <div className="mt-3 grid grid-cols-3 gap-3 text-xs">
          <Figure label="Road snow" value={s.maxSnowCm === null ? null : `${s.maxSnowCm.toFixed(1)} cm`} sub={ranged ? "max, upper end" : "max"} />
          <Figure label="Ice" value={s.maxIceMm === null ? null : `${s.maxIceMm.toFixed(2)} mm`} sub={ranged ? "max, upper end" : "max"} />
          <Figure label="Unknown" value={pct(s.unknownSurfaceShare, 1)} sub="of the route" />
        </div>
      )}
      <div className="mt-3">
        <div className="mb-1.5 text-xs text-slate-500">Condition at departure</div>
        <ShareBar items={conditionShare} />
      </div>

      <Timeline analysis={analysis} />
      <ScenarioTable analysis={analysis} />
      <Uncertainty analysis={analysis} />
    </section>
  );
}

function Figure({ label: name, value, sub }: { label: string; value: string | null; sub: string }) {
  return (
    <div>
      <div className="text-[11px] uppercase tracking-wide text-slate-500">{name}</div>
      <div className={`text-[15px] font-semibold tabular-nums ${value === null ? "italic text-slate-400" : "text-navy"}`}>{value ?? "Unknown"}</div>
      <div className="text-[11px] text-slate-400">{sub}</div>
    </div>
  );
}

function Timeline({ analysis }: { analysis: RouteAnalysis }) {
  const { snap, hours: HOURS, now, tz, places } = context(analysis);
  const [place, setPlace] = useState(0);
  const info = placeInfo(analysis, snap, places[place].forwardM);
  const data = useMemo(
    () =>
      HOURS.map((t, i) => {
        const e = estimateAt(snap, info.unit, i, onRoad(info.maintenance, info.part), analysis.provider);
        return {
          t,
          snow: e.snowCm,
          ice: e.iceMm,
          snowLow: e.snowRange && e.snowRange[0] !== e.snowRange[1] ? e.snowRange[0] : null,
          iceLow: e.iceRange && e.iceRange[0] !== e.iceRange[1] ? e.iceRange[0] : null,
        };
      }),
    [snap, HOURS, info.unit, info.part, info.maintenance, analysis.provider],
  );
  const departure = HOURS[analysis.weather.hourIndex];
  const ticks = HOURS.filter((t) => utcToZonedInput(t, tz).endsWith("T00:00"));
  return (
    <div className="mt-4">
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <span className="text-xs font-medium text-navy">Surface evolution</span>
        <span className="text-[11px] text-slate-500">{MAINTENANCE_LABEL[info.maintenance]}</span>
      </div>
      <div className="mb-1.5">
        <Chips label="Surface location" value={place} onChange={setPlace} options={places.map((p, k) => ({ value: k, label: p.short }))} />
      </div>
      <div className="h-40">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 6, right: 0, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="#E2E8F0" strokeDasharray="3 3" />
            <XAxis dataKey="t" type="number" scale="time" domain={[HOURS[0], HOURS[HOURS.length - 1]]} ticks={ticks} tickFormatter={(t: number) => formatLocal(t, tz, false).replace(/,.*/, "")} tick={{ fontSize: 10, fill: "#64748B" }} tickLine={false} axisLine={{ stroke: "#E2E8F0" }} />
            <YAxis yAxisId="snow" tick={{ fontSize: 10, fill: "#0284C7" }} tickLine={false} axisLine={false} width={30} tickFormatter={(v: number) => String(Math.round(v * 10) / 10)} />
            <YAxis yAxisId="ice" orientation="right" tick={{ fontSize: 10, fill: "#4F46E5" }} tickLine={false} axisLine={false} width={30} tickFormatter={(v: number) => String(Math.round(v * 100) / 100)} />
            <ReferenceArea yAxisId="snow" x1={HOURS[0]} x2={HOURS[snap.minHistoryHours]} fill="#F1F5F9" fillOpacity={0.9} />
            <ReferenceArea yAxisId="snow" x1={HOURS[now]} x2={HOURS[HOURS.length - 1]} fill="#EFF6FF" fillOpacity={0.6} />
            <ReferenceLine yAxisId="snow" x={HOURS[now]} stroke="#94A3B8" strokeDasharray="3 3" />
            <ReferenceLine yAxisId="snow" x={departure} stroke="#DC2626" />
            <Tooltip
              labelFormatter={(t) => formatLocal(Number(t), tz)}
              formatter={(v, name) => [v === null || v === undefined ? "Unknown" : Number(v).toFixed(String(name).startsWith("Ice") ? 2 : 1), name]}
              contentStyle={{ borderRadius: 10, border: "none", boxShadow: "0 8px 24px rgb(18 59 104 / 0.12)", fontSize: 12 }}
            />
            <Area yAxisId="snow" dataKey="snow" name="Snow cm" stroke="#0284C7" fill="#38BDF8" fillOpacity={0.25} strokeWidth={1.6} isAnimationActive={false} connectNulls={false} />
            <Line yAxisId="snow" dataKey="snowLow" name="Snow cm, lowest scenario" stroke="#0284C7" strokeDasharray="4 3" strokeWidth={1} dot={false} isAnimationActive={false} connectNulls={false} />
            <Line yAxisId="ice" dataKey="ice" name="Ice mm" stroke="#4F46E5" strokeWidth={1.6} dot={false} isAnimationActive={false} connectNulls={false} />
            <Line yAxisId="ice" dataKey="iceLow" name="Ice mm, lowest scenario" stroke="#4F46E5" strokeDasharray="4 3" strokeWidth={1} dot={false} isAnimationActive={false} connectNulls={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-[11px] leading-snug text-slate-500">
        Snow (cm, left) and ice (mm, right) at {places[place].label.toLowerCase()}. Grey: too little history. Blue: forecast. Red: departure.
        {info.maintenance === "unknown" && " Solid lines are the highest scenario, dashed the lowest."}
      </p>
    </div>
  );
}

function CustomEvents({ analysis }: { analysis: RouteAnalysis }) {
  const { snap, tz } = context(analysis);
  const events = snap.customEvents;
  const assumed = events.every((e) => e.source === "assumed");
  return (
    <div className="mt-2 rounded-lg bg-white px-2.5 py-2 text-[11px] text-slate-600 ring-1 ring-slate-200">
      <div className="mb-1 font-medium text-navy">Custom events{assumed ? " (assumed, not observed)" : ""}</div>
      <ul className="space-y-0.5">
        {events.map((e, i) => (
          <li key={i}>
            <span className="tabular-nums">{formatLocal(Date.parse(e.timeUtc), tz, false)}</span> {e.action}
            {e.source === "record" ? " (record)" : ""}
            {e.note ? <span className="text-slate-400"> · {e.note}</span> : null}
          </li>
        ))}
      </ul>
      {events.length === 0 && <p className="text-slate-500">No events, so this matches no maintenance.</p>}
      <p className="mt-1 text-slate-500">
        {analysis.bundle.source === "demo"
          ? "Edit data/maintenance/stowe_custom_events.csv and rerun scripts/routes/real_surface.py to change them."
          : "Edit them under Maintenance events in the planner and analyze again."}
      </p>
    </div>
  );
}

function ScenarioTable({ analysis }: { analysis: RouteAnalysis }) {
  const { snap, places } = context(analysis);
  const hour = analysis.weather.hourIndex;
  const infos = places.map((p) => placeInfo(analysis, snap, p.forwardM));
  return (
    <div className="mt-4">
      <div className="mb-1 text-xs font-medium text-navy">Scenario comparison at departure</div>
      <table className="w-full whitespace-nowrap text-[11px] tabular-nums" aria-label="Maintenance scenario comparison">
        <thead className="text-slate-500">
          <tr>
            <th className="py-1 text-left font-normal">Snow cm / ice mm</th>
            {places.map((p) => (
              <th key={p.short} className="pl-2 text-right font-normal">{p.short}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {scenarios(snap).filter((m) => m !== "plowed_salted_1h").map((m) => (
            <tr key={m} className={infos.some((i) => i.maintenance === m) ? "bg-ice/50" : ""}>
              <td className="py-1 text-slate-600">{MAINTENANCE_LABEL[m].replace(" before", "")}</td>
              {infos.map((i, k) => {
                const e = estimateAt(snap, i.unit, i.hour ?? hour, onRoad(m, i.part), analysis.provider);
                return (
                  <td key={k} className="pl-2 text-right text-navy">
                    {fixed(e.snowCm, 1)} / {fixed(e.iceMm, 2)}
                  </td>
                );
              })}
            </tr>
          ))}
          <tr>
            <td className="py-1 text-slate-600">Other forecast</td>
            {infos.map((i, k) => {
              const other = analysis.provider === "nws" ? "open_meteo" : "nws";
              const e = estimateAt(snap, i.unit, i.hour ?? hour, "none", other);
              return (
                <td key={k} className="pl-2 text-right text-slate-500">
                  {analysis.weather.kind === "forecast" ? `${fixed(e.snowCm, 1)} / ${fixed(e.iceMm, 2)}` : "–"}
                </td>
              );
            })}
          </tr>
        </tbody>
      </table>
      <p className="mt-1 text-[11px] leading-snug text-slate-500">
        Highlighted rows are in use. The last row repeats no maintenance with the{" "}
        {analysis.provider === "nws" ? "Open-Meteo" : "NWS"} forecast for hours after the snapshot.
      </p>
    </div>
  );
}

function Uncertainty({ analysis }: { analysis: RouteAnalysis }) {
  const { snap, places, tz } = context(analysis);
  const [place, setPlace] = useState(0);
  const withSensitivity = places.filter((p) => p.sensitivity);
  const rows = snap.sensitivity.filter((r) => r.location === withSensitivity[place]?.sensitivity);
  const times = [...new Set(rows.map((r) => r.time_utc))];
  const groups = [...new Set(rows.map((r) => r.group))].filter((g) => g !== "base");
  const span = (vals: (number | null)[], d: number) => {
    const v = vals.filter((x): x is number => x !== null);
    return v.length ? fmtRange([Math.min(...v), Math.max(...v)], (x) => x.toFixed(d)) : "–";
  };
  const counts = analysis.profile.reduce<Record<string, number>>((a, p) => ({ ...a, [p.surface.status]: (a[p.surface.status] ?? 0) + 1 }), {});
  const kind = analysis.weather.kind === "forecast" ? (analysis.provider === "nws" ? "NWS forecast" : "Open-Meteo forecast") : "Open-Meteo model history";
  return (
    <div className="mt-4">
      <div className="mb-1 flex items-baseline justify-between gap-2">
        <span className="text-xs font-medium text-navy">Sensitivity and data quality</span>
        {withSensitivity.length > 0 && <Select
          size="sm"
          aria-label="Sensitivity location"
          value={place}
          onChange={(e) => setPlace(Number(e.target.value))}
        >
          {withSensitivity.map((p, k) => (
            <option key={p.short} value={k}>{p.short}</option>
          ))}
        </Select>}
      </div>
      {rows.length > 0 && <table className="w-full text-[11px] tabular-nums" aria-label="Sensitivity of the surface estimate">
        <thead className="text-slate-500">
          <tr>
            <th className="py-1 text-left font-normal">Varying</th>
            {times.map((t) => (
              <th key={t} className="pl-2 text-right font-normal">{formatLocal(Date.parse(t), tz, false)}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {groups.map((g) => (
            <tr key={g}>
              <td className="py-1 text-slate-600">{label(g)}</td>
              {times.map((t) => {
                const sel = rows.filter((r) => r.group === g && r.time_utc === t);
                return (
                  <td key={t} className="pl-2 text-right text-navy">
                    {sel.length ? `${span(sel.map((r) => r.snow_depth_cm), 1)} cm · ${span(sel.map((r) => r.ice_thickness_mm), 2)} mm` : "–"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>}
      <ul className="mt-2 space-y-0.5 text-[11px] leading-snug text-slate-500">
        {rows.length > 0 && snap.snowfallFactors ? (
          <li>
            Each row changes one input at the snapshot ({formatLocal(Date.parse(snap.validTimeUtc), tz)}) and next morning. Temperature
            ±{snap.temperatureRmseC} °C is the station-versus-grid error; snowfall ×{snap.snowfallFactors[0]}–×{snap.snowfallFactors[1]} comes from two past events.
          </li>
        ) : (
          <li>No sensitivity runs for this analysis; they need station-versus-grid comparisons that exist only for the Stowe study.</li>
        )}
        <li>These are scenario ranges. No road observations exist to calibrate a confidence interval.</li>
        <li>
          Weather at departure: {kind}. {Object.entries(counts).map(([k, n]) => `${label(k)} ${pct(n / analysis.profile.length, 1)}`).join(", ")}.
        </li>
        <li>
          Conditions reachable at departure:{" "}
          {[...new Set(analysis.profile.flatMap((p) => p.surface.conditions))].map((c) => CONDITION[c][0]).join(", ")}.
        </li>
      </ul>
    </div>
  );
}
