import { AlertTriangle, RotateCw } from "lucide-react";
import type { RequestState } from "../hooks/useRequest";
import { label, pct, rate, share, span as routeSpan } from "../lib/format";
import type { Applicability, ModelEstimate, ModelPartial, ModelReason, ModelScenario, SpeedMode } from "../services/types";
import { SimBadge, Skeleton } from "./ui";

export type ModelState = RequestState<ModelEstimate>;

export const STATUS_LABEL: Record<Applicability, string> = {
  supported: "Supported",
  limited: "Limited confidence",
  insufficient: "Insufficient data",
  outside: "Outside training domain",
};

const STATUS_CLASS: Record<Applicability, string> = {
  supported: "bg-ice text-primary ring-blue-200",
  limited: "bg-amber-50 text-amber-800 ring-amber-200",
  insufficient: "bg-slate-100 text-slate-700 ring-slate-200",
  outside: "bg-red-50 text-red-700 ring-red-200",
};

const SCENARIO_LABEL: Record<string, string> = {
  typical: "Usual maintenance",
  none: "No maintenance",
  plowed_1h: "Plowed 1 h before",
  plowed_3h: "Plowed 3 h before",
  plowed_6h: "Plowed 6 h before",
  plowed_12h: "Plowed 12 h before",
  custom: "Your events",
};
export const scenarioLabel = (s: string) => SCENARIO_LABEL[s] ?? s;
/** The same for a chosen surface condition, inside a sentence. */
export const underLabel = (s: string) => (SCENARIO_LABEL[s] ?? label(s)).toLowerCase();
const ORDER: Applicability[] = ["supported", "limited", "insufficient", "outside"];
export const worst = (xs: Applicability[]) => xs.reduce<Applicability>((a, b) => (ORDER.indexOf(b) > ORDER.indexOf(a) ? b : a), "supported");

const span = (lower: number, upper: number) => (rate(lower) === rate(upper) ? rate(lower) : `${rate(lower)}–${rate(upper)}`);
export const bounds = (s: ModelScenario) => (s.lower === null || s.upper === null ? null : span(s.lower, s.upper));
/** The largest single-window value: shown instead of route bounds until those are validated. */
export const largest = (s: ModelScenario) => (s.lower === null ? null : rate(s.lower));

const km = (m: number) => (m / 1000).toFixed(1);

/** The road a value leaves out, with every reason. */
export function ExcludedList({ excluded }: { excluded: ModelPartial["excluded"] }) {
  return (
    <ul className="scrollbar-thin mt-2 max-h-72 space-y-1.5 overflow-y-auto text-left text-xs leading-snug text-slate-600">
      {excluded.map((x) => (
        <li key={x.startM}>
          <span className="font-medium text-navy">Not estimated: km {routeSpan(x.startM, x.endM)}</span>
          {x.reasons.map((r) => (
            <span key={r} className="block">
              {r}
            </span>
          ))}
        </li>
      ))}
    </ul>
  );
}

/** Supported sections of a route whose other sections stop the estimate. */
export function PartialResult({ partials }: { partials: ModelPartial[] }) {
  const lows = partials.map((p) => p.lower);
  const first = partials.reduce((a, b) => (b.coveredShare < a.coveredShare ? b : a));
  return (
    <div className="mt-3 rounded-lg bg-slate-50 p-2.5 ring-1 ring-slate-200" data-testid="model-partial">
      <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Partial diagnostic · supported sections only</p>
      <div className="mt-1 text-[22px] font-semibold leading-none tabular-nums text-navy">{span(Math.min(...lows), Math.max(...lows))}</div>
      <p className="mt-1 text-[11.5px] leading-snug text-slate-600">
        Largest window value over maintenance scenarios, on at least {share(first.coveredShare)} of the route ({km(first.coveredM)} km). The excluded sections can only add exceedances, so this
        is not a value for the whole route.
      </p>
      <details className="mt-1 text-xs">
        <summary className="cursor-pointer font-medium text-navy">Excluded sections ({first.excluded.length})</summary>
        <ExcludedList excluded={first.excluded} />
      </details>
    </div>
  );
}

export function StatusPill({ status }: { status: Applicability }) {
  return <span className={`inline-flex shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${STATUS_CLASS[status]}`}>{STATUS_LABEL[status]}</span>;
}

export function Reasons({ reasons }: { reasons: ModelReason[] }) {
  if (!reasons.length) return <p className="text-xs text-slate-500">All inputs lie within the eligible training data.</p>;
  return (
    <ul className="space-y-1.5">
      {reasons.map((r) => (
        <li key={`${r.status}${r.message}`} className="flex gap-2 text-xs leading-snug">
          <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ring-1 ${STATUS_CLASS[r.status]}`} aria-label={STATUS_LABEL[r.status]} />
          <span className="text-slate-600">
            {r.text ?? r.message} <span className="text-slate-400">({r.where})</span>
            {r.text && r.text !== r.message && <span className="block font-mono text-[10.5px] text-slate-400">{r.message}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Overall status: the worst among scenarios with an estimate, or among all when none has one. */
export function overall(scenarios: ModelScenario[]) {
  const usable = scenarios.filter((s) => s.lower !== null);
  return worst((usable.length ? usable : scenarios).map((s) => s.status));
}

/** The card's headline, for the trip summary: range of largest window values and overall status. */
export function modelHeadline(data: ModelEstimate) {
  const presets = data.results[0].scenarios.filter((s) => s.scenario !== "custom");
  const whole = presets.flatMap((s) => (s.lower === null ? [] : [s.lower]));
  const partials = whole.length ? [] : presets.flatMap((s) => (s.partial ? [{ ...s.partial, share: s.coverage ? s.partial.coveredM / s.coverage.distanceM : s.partial.coveredShare }] : []));
  const lows = whole.length ? whole : partials.map((p) => p.lower);
  return {
    range: lows.length ? span(Math.min(...lows), Math.max(...lows)) : null,
    /** Set when the range holds for a part of the route only. */
    coveredShare: partials.length ? Math.min(...partials.map((p) => p.share)) : null,
    status: overall(presets),
  };
}

export default function ModelCard({ state, onRetry, speedMode = "constant" }: { state: ModelState; onRetry: () => void; speedMode?: SpeedMode }) {
  const head = (
    <div className="flex items-center justify-between gap-2">
      <h3 id="model-title" className="text-[13px] font-semibold text-navy">
        Simulated exceedance
      </h3>
      <SimBadge>Model v1.0 · synthetic</SimBadge>
    </div>
  );
  if (state.status === "idle") return null;
  if (state.status === "loading")
    return (
      <section aria-labelledby="model-title" aria-busy="true" className="rounded-2xl bg-white p-4 ring-1 ring-slate-200/80">
        {head}
        <Skeleton className="mt-3 h-16" />
      </section>
    );
  if (state.status === "error")
    return (
      <section aria-labelledby="model-title" className="rounded-2xl bg-white p-4 ring-1 ring-slate-200/80">
        {head}
        <p role="alert" className="mt-2 flex items-start gap-2 text-xs text-red-700">
          <AlertTriangle size={14} className="mt-px shrink-0" /> {state.message}
        </p>
        <button type="button" onClick={onRetry} className="mt-2 inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-slate-600 ring-1 ring-slate-200 hover:bg-canvas">
          <RotateCw size={13} /> Retry
        </button>
      </section>
    );

  if (speedMode === "dynamic")
    return (
      <section aria-labelledby="model-title" className="rounded-2xl bg-white p-4 ring-1 ring-slate-200/80">
        {head}
        <p className="mt-2 text-[15px] font-semibold text-navy">No v1.0 estimate for geometry-adjusted speeds</p>
        <p className="mt-1 text-[12px] leading-snug text-slate-600">
          Model v1.0 learned from simulations at one constant speed. Its labels have not been shown to match a driver who slows for turns and stops, so it
          is not applied here. Switch the speed profile to Constant to see the v1.0 estimate.
        </p>
      </section>
    );

  const { data } = state;
  const result = data.results[0];
  const presets = result.scenarios.filter((s) => s.scenario !== "custom");
  const custom = result.scenarios.find((s) => s.scenario === "custom");
  const range = result.maintenanceRange;
  const check = data.simulatorCheck;
  const lows = presets.flatMap((s) => (s.lower === null ? [] : [s.lower]));
  const status = overall(presets);
  const reasons = presets.find((s) => s.status === status)?.reasons ?? [];
  const blocking = reasons.filter((r) => r.status === "outside" || r.status === "insufficient");
  const n = data.windows.length;
  const windowKm = n ? (data.windows[n - 1].endM - data.windows[0].startM) / n / 1000 : 0;
  const completeness = Math.min(...result.scenarios.map((s) => s.completeness));
  const rows = [...presets, ...(custom ? [custom] : [])];
  const partials = presets.flatMap((s) => (s.partial ? [s.partial] : []));

  return (
    <section aria-labelledby="model-title" className="rounded-2xl bg-white p-4 ring-1 ring-slate-200/80">
      {head}
      <div className="mt-2 flex flex-wrap gap-1.5">
        <StatusPill status={status} />
        {!check.routeBoundsValidated && <span className="inline-flex rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600 ring-1 ring-slate-200">Diagnostic</span>}
      </div>
      {lows.length ? (
        <>
          <div className="mt-2 text-[30px] font-semibold leading-none tabular-nums text-navy">{span(Math.min(...lows), Math.max(...lows))}</div>
          <p className="mt-1.5 text-[12px] leading-snug text-slate-600">
            Largest single-window value over {range.included.length} maintenance scenario{range.included.length > 1 ? "s" : ""}, unweighted, because
            actual plowing is unknown.{range.excluded.length > 0 && ` ${range.excluded.map(scenarioLabel).join(", ")}: no estimate.`}
          </p>
          {!check.routeBoundsValidated && (
            <p className="mt-2 flex gap-2 rounded-lg bg-amber-50 p-2 text-[11.5px] leading-snug text-amber-900 ring-1 ring-amber-200">
              <AlertTriangle size={14} className="mt-px shrink-0" />
              <span>
                Not a route probability or interval. On five real routes the model's window values differed from the simulator by{" "}
                {(check.windowMae * 100).toFixed(0)} points on average and up to {(check.windowMaxAbsError * 100).toFixed(0)} on thin ice near
                freezing, and its route bounds contained the simulated route value in {pct(check.routeBoundsCoverage)} of {check.routeRuns} cases.
              </span>
            </p>
          )}
        </>
      ) : (
        <div className="mt-2">
          <p className="text-[15px] font-semibold text-navy">{partials.length ? "No model estimate for the whole route" : "No model estimate for this route"}</p>
          <p className="mt-1 text-[12px] leading-snug text-slate-600">
            {status === "outside"
              ? "Part of the route lies outside the roads the model was trained on, so any number would be an extrapolation."
              : "Inputs the model needs are missing."}{" "}
            {blocking.length > 0 && !partials.length && `${blocking[0].text ?? blocking[0].message} (${blocking[0].where}).`}
          </p>
          {partials.length > 0 && <PartialResult partials={partials} />}
        </div>
      )}

      <table className="mt-3 w-full text-xs">
        <caption className="sr-only">Largest window value per maintenance scenario</caption>
        <tbody className="divide-y divide-slate-100">
          {rows.map((s) => (
            <tr key={s.scenario}>
              <th scope="row" className="py-1 text-left font-normal text-slate-600">
                {scenarioLabel(s.scenario)}
                {s.scenario === "custom" && <span className="text-slate-400"> · not in the range</span>}
              </th>
              <td className="py-1 text-right tabular-nums font-medium text-navy">{largest(s) ?? <span className="font-normal text-slate-400">{STATUS_LABEL[s.status]}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <p className="mt-3 text-[11px] leading-snug text-slate-500">
        The model was trained on roads of 0.2–2 km, so the route is split into {n} window{n > 1 ? "s" : ""} of about {windowKm.toFixed(1)} km and
        no window values are shown on the map. On held-out synthetic test roads its mean absolute error was {(data.model.testMae * 100).toFixed(1)}{" "}
        points; on real roads it is larger, as above.
      </p>

      {lows.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer font-medium text-navy">Window bounds (diagnostic, not validated)</summary>
          <p className="mt-2 text-[11px] leading-snug text-slate-500">
            If window values were exact, the route value would lie between the largest window value and the sum of all windows, capped at 100%.
            Model errors are not included, so these are not intervals.
          </p>
          <table className="mt-1 w-full text-xs">
            <caption className="sr-only">Window bounds per maintenance scenario</caption>
            <tbody className="divide-y divide-slate-100">
              {rows.map((s) => (
                <tr key={s.scenario}>
                  <th scope="row" className="py-1 text-left font-normal text-slate-600">{scenarioLabel(s.scenario)}</th>
                  <td className="py-1 text-right tabular-nums text-slate-600">{bounds(s) ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}

      <details className="mt-3 text-xs">
        <summary className="cursor-pointer font-medium text-navy">Applicability and data quality</summary>
        <div className="mt-2 space-y-2">
          <Reasons reasons={reasons} />
          <p className="text-[11px] text-slate-500">
            Input completeness at least {pct(completeness)} · {data.provider === "nws" ? "NWS" : "Open-Meteo"} surface states ·{" "}
            {result.vehicle.speedKmh} km/h assumed steady speed, {label(result.vehicle.transmission).toLowerCase()} transmission
          </p>
        </div>
      </details>
      <details className="mt-2 text-xs">
        <summary className="cursor-pointer font-medium text-navy">What this is not</summary>
        <ul className="mt-2 list-disc space-y-1 pl-4 text-slate-600">
          {data.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </details>
      <p className="mt-3 text-[10.5px] leading-snug text-slate-400">
        {data.model.name} v{data.model.version} · sha256 {data.model.sha256.slice(0, 8)}… · {data.model.trainingRows.toLocaleString()} training rows ·{" "}
        {Math.round(data.inferenceS * 1000)} ms
      </p>
    </section>
  );
}
