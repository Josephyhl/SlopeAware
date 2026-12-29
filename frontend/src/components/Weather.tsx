import { Clock } from "lucide-react";
import { useMemo, useState } from "react";
import { Bar, CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatLocal, utcToZonedInput } from "../lib/time";
import { nowIndex } from "../services/weather";
import type { Bundle, WeatherIndicators, WeatherSnapshot } from "../services/types";
import type { RouteAnalysis } from "../types";
import { Chips, RealBadge, SectionTitle } from "./ui";

const short = (name: string) => name.split(" (")[0].replace("Mansfield ", "");
const num = (v: number | null | undefined, digits = 0, unit = "") => (v === null || v === undefined ? null : `${v.toFixed(digits)}${unit}`);

function Value({ v }: { v: string | null }) {
  return v === null ? <span className="italic text-slate-400">n/a</span> : <>{v}</>;
}

export function SnapshotNote({ bundle }: { bundle: Bundle }) {
  const w = bundle.weather!;
  return (
    <p className="flex items-start gap-1.5 rounded-lg bg-ice/70 px-2.5 py-1.5 text-[11px] leading-snug text-slate-600 ring-1 ring-blue-100">
      <Clock size={12} className="mt-0.5 shrink-0 text-primary" aria-hidden />
      <span>
        {bundle.source === "demo" ? "Saved snapshot" : "Retrieved"} {formatLocal(Date.parse(w.validTimeUtc), bundle.timeZone)}
        {bundle.source === "demo" ? ", not live" : " for this analysis"}. Hours before it are model history
        {w.station && " and station observations"}; later hours are forecasts issued by then.
      </span>
    </p>
  );
}

export function WeatherSection({ analysis }: { analysis: RouteAnalysis }) {
  const snapshot = analysis.bundle.weather;
  if (!snapshot)
    return (
      <section>
        <SectionTitle>Weather</SectionTitle>
        <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-xs text-red-700 ring-1 ring-red-100">
          Weather unavailable{analysis.bundle.errors.weather ? `: ${analysis.bundle.errors.weather}` : "."} The surface
          estimate below is unknown as a result.
        </p>
      </section>
    );
  return <WeatherBody analysis={analysis} snapshot={snapshot} />;
}

function WeatherBody({ analysis, snapshot }: { analysis: RouteAnalysis; snapshot: WeatherSnapshot }) {
  const w = analysis.weather;
  const tz = analysis.bundle.timeZone;
  const demo = analysis.bundle.source === "demo";
  const station = snapshot.station;
  const obs = station?.latest ?? null;
  const now = nowIndex(snapshot);
  const [loc, setLoc] = useState(0);
  const location = snapshot.locations[Math.min(loc, snapshot.locations.length - 1)];
  const departureIndex = w.hourIndex;

  const data = useMemo(
    () =>
      snapshot.hours.map((h, i) => ({
        i,
        t: Date.parse(h),
        om: location.openMeteo.temperatureC[i],
        nws: location.nws.temperatureC[i],
        obs: station?.temperatureC[i] ?? null,
        snow: i > now ? (location.nws.snowfallCm[i] ?? location.openMeteo.snowfallCm[i]) : location.openMeteo.snowfallCm[i],
        rain: location.openMeteo.rainMm[i],
      })),
    [snapshot, location, station, now],
  );
  const ind = location.indicators;

  return (
    <section>
      <SectionTitle aside={<RealBadge>{snapshot.sources.map((x) => x.name.split(/[\s,(]/)[0]).filter((x, i, a) => a.indexOf(x) === i).join(" · ")}</RealBadge>}>Weather</SectionTitle>
      <SnapshotNote bundle={analysis.bundle} />

      {station && obs && <div className="mt-3 rounded-xl bg-canvas px-3 py-2 text-xs text-slate-600">
        <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
          Observed at {station.id}, {formatLocal(Date.parse(obs.timeUtc), tz)}
        </div>
        <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 tabular-nums">
          <span className="text-[15px] font-semibold text-navy"><Value v={num(obs.temperatureC, 0, " °C")} /></span>
          <span>dew point <Value v={num(obs.dewPointC, 0, " °C")} /></span>
          <span>wind <Value v={num(obs.windSpeedMps, 0, " m/s")} />{obs.windGustMps !== null && `, gusts ${obs.windGustMps.toFixed(0)}`}</span>
          <span>visibility <Value v={num(obs.visibilityM === null ? null : obs.visibilityM / 1000, 0, " km")} /></span>
        </div>
        <div className="mt-0.5 text-[11px] text-slate-500">
          {demo ? "Morrisville-Stowe airport" : station.name}
          {station.elevation_m !== null && `, ${station.elevation_m.toFixed(0)} m`}
          {demo ? ", about 8 km from the village" : ", the nearest NWS station to the route start"}. Observes no snowfall.
        </div>
      </div>}

      <div className="mt-3">
        <div className="mb-1 flex items-baseline justify-between gap-2 text-xs">
          <span className="font-medium text-navy">At departure, {formatLocal(Date.parse(w.departureUtc), tz)}</span>
          <span className={`rounded-full px-1.5 text-[11px] ${w.kind === "forecast" ? "bg-ice text-primary" : "bg-slate-100 text-slate-600"}`}>
            {w.kind === "forecast" ? "Forecast" : "Model history"}
          </span>
        </div>
        <table className="w-full text-xs tabular-nums" aria-label="Weather along the route at departure">
          <thead>
            <tr className="text-left text-[11px] text-slate-500">
              <th className="py-1 font-normal">Along route</th>
              <th className="whitespace-nowrap font-normal">Road / grid m</th>
              <th className="pl-2 text-right font-normal">NWS</th>
              <th className="pl-2 text-right font-normal">Model</th>
              <th className="whitespace-nowrap pl-2 text-right font-normal">Snow 6h</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {w.locations.map((l) => (
              <tr key={l.distanceM}>
                <td className="py-1 leading-tight text-navy">
                  {short(l.label)}
                  <span className="block text-[11px] text-slate-400">km {(l.distanceM / 1000).toFixed(1)}</span>
                </td>
                <td className="whitespace-nowrap text-slate-500">
                  {Math.round(l.roadElevationM)} / {l.nwsElevationM === null ? "–" : Math.round(l.nwsElevationM)}, {Math.round(l.openMeteoElevationM)}
                </td>
                <td className="whitespace-nowrap pl-2 text-right"><Value v={num(l.nwsTemperatureC, 1, "°")} /></td>
                <td className="whitespace-nowrap pl-2 text-right"><Value v={num(l.openMeteoTemperatureC, 1, "°")} /></td>
                <td className="whitespace-nowrap pl-2 text-right"><Value v={num(l.snowfall6hCm, 1, " cm")} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-1 text-[11px] leading-snug text-slate-500">
          Grid cells are 2.5 km (NWS) and 3–13 km (model), so a cell's elevation can differ from the
          road's by up to {Math.round(Math.max(...w.locations.map((l) => Math.abs(l.openMeteoElevationM - l.roadElevationM))))} m.
          No lapse-rate correction is applied. NWS values exist only for forecast hours.
        </p>
      </div>

      <div className="mt-4">
        <div className="mb-1.5">
          <Chips label="Weather location" value={loc} onChange={setLoc} options={snapshot.locations.map((l, k) => ({ value: k, label: short(l.label) }))} />
        </div>
        <div className="h-40" aria-label="Hourly temperature and precipitation">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={data} margin={{ top: 6, right: 0, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="#F1F5F9" vertical={false} />
              <ReferenceArea x1={now} x2={data.length - 1} yAxisId="t" fill="#EFF6FF" fillOpacity={0.7} />
              <XAxis dataKey="i" type="number" domain={[0, data.length - 1]} ticks={data.filter((d) => utcToZonedInput(d.t, tz).endsWith("T00:00")).map((d) => d.i)} tickFormatter={(i: number) => formatLocal(data[i].t, tz, false).split(",")[0]} tick={{ fontSize: 10, fill: "#64748B" }} tickLine={false} axisLine={{ stroke: "#E2E8F0" }} />
              <YAxis yAxisId="t" tick={{ fontSize: 10, fill: "#64748B" }} tickLine={false} axisLine={false} unit="°" />
              <YAxis yAxisId="p" orientation="right" hide domain={[0, (max: number) => Math.max(2, max * 3)]} />
              <Bar yAxisId="p" dataKey="snow" fill="#93C5FD" isAnimationActive={false} />
              <Bar yAxisId="p" dataKey="rain" fill="#5EEAD4" isAnimationActive={false} />
              <ReferenceLine yAxisId="t" y={0} stroke="#CBD5E1" />
              <Line yAxisId="t" dataKey="om" stroke="#2563EB" dot={false} strokeWidth={1.5} isAnimationActive={false} connectNulls={false} />
              <Line yAxisId="t" dataKey="nws" stroke="#123B68" strokeDasharray="4 3" dot={false} strokeWidth={1.5} isAnimationActive={false} />
              <Line yAxisId="t" dataKey="obs" stroke="none" dot={{ r: 1.4, fill: "#0D9488" }} isAnimationActive={false} />
              <ReferenceLine yAxisId="t" x={now} stroke="#94A3B8" strokeDasharray="2 2" />
              <ReferenceLine yAxisId="t" x={departureIndex} stroke="#DC2626" />
              <Tooltip
                labelFormatter={(i) => formatLocal(data[Number(i)].t, tz)}
                formatter={(v, name) => [v === null || v === undefined ? "n/a" : `${Number(v).toFixed(1)} ${name === "snow" ? "cm" : name === "rain" ? "mm" : "°C"}`, { om: "Model", nws: "NWS forecast", obs: `${station?.id ?? "Station"} observed`, snow: "Snowfall", rain: "Rain" }[String(name)] ?? String(name)]}
                contentStyle={{ fontSize: 11, borderRadius: 8 }}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-1 flex flex-wrap gap-x-3 text-[11px] text-slate-500">
          <Key color="#2563EB">Model (GFS/HRRR)</Key>
          <Key color="#123B68" dashed>NWS forecast</Key>
          {station && <Key color="#0D9488" dot>{`${station.id} observed`}</Key>}
          <Key color="#93C5FD" bar>Snowfall</Key>
          <Key color="#5EEAD4" bar>Rain</Key>
          <Key color="#DC2626">Departure</Key>
        </div>
      </div>

      <Totals ind={ind} where={short(location.label)} />
    </section>
  );
}

function Key({ color, dashed, dot, bar, children }: { color: string; dashed?: boolean; dot?: boolean; bar?: boolean; children: string }) {
  return (
    <span className="inline-flex items-center gap-1">
      <svg width="14" height="8" aria-hidden>
        {dot ? <circle cx="7" cy="4" r="2" fill={color} /> : bar ? <rect x="3" y="0" width="8" height="8" fill={color} /> : <line x1="0" y1="4" x2="14" y2="4" stroke={color} strokeWidth="2" strokeDasharray={dashed ? "3 2" : undefined} />}
      </svg>
      {children}
    </span>
  );
}

const WINDOWS = [1, 6, 12, 24, 48, 72];

export function Totals({ ind, where }: { ind: WeatherIndicators; where: string }) {
  const at = (key: string) => ind[key] as number | null | undefined;
  return (
    <div className="mt-4">
      <div className="mb-1 text-xs font-medium text-navy">Past {ind.history_hours} h at {where}, before the snapshot</div>
      <table className="w-full text-xs tabular-nums" aria-label="Historical precipitation totals">
        <thead>
          <tr className="text-[11px] text-slate-500">
            <th className="py-0.5 text-left font-normal">Last</th>
            {WINDOWS.map((h) => (
              <th key={h} className="text-right font-normal">{h} h</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[["snowfall", "cm", "Snow cm"], ["rain", "mm", "Rain mm"]].map(([k, unit, name]) => (
            <tr key={k}>
              <td className="py-0.5 text-slate-500">{name}</td>
              {WINDOWS.map((h) => (
                <td key={h} className="text-right"><Value v={num(at(`${k}_${h}h_${unit}`), 1)} /></td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs text-slate-600">
        <li>Last snowfall: {ind.hours_since_snowfall === null ? `none in ${ind.history_hours} h` : `${ind.hours_since_snowfall} h ago`}</li>
        <li>Range: <Value v={ind.min_temperature_c === null ? null : `${ind.min_temperature_c.toFixed(0)} to ${ind.max_temperature_c?.toFixed(0)} °C`} /></li>
        <li>Freezing: <Value v={num(ind.freezing_degree_hours, 0, " °C·h")} /></li>
        <li>Thawing: <Value v={num(ind.thawing_degree_hours, 0, " °C·h")} /></li>
        <li>Freeze-thaw cycles: <Value v={num(ind.freeze_thaw_cycle_count)} /></li>
        <li>Rain then freeze: {ind.rain_then_freeze === null ? <Value v={null} /> : ind.rain_then_freeze ? `yes, ${ind.rainfall_before_freezing_mm?.toFixed(1)} mm` : "no"}</li>
        <li className="col-span-2">Snow depth (model): <Value v={num(ind.snow_depth_cm, 0, " cm")} /></li>
      </ul>
      <p className="mt-1.5 text-[11px] leading-snug text-slate-500">
        Model history, not gauge observations. These are weather indicators, not road conditions.
      </p>
    </div>
  );
}
