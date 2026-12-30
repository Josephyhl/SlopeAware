import { AlertTriangle, Loader2, Plus, X } from "lucide-react";
import type { Simulation } from "../hooks/useSimulation";
import { known, label, lengthText, rate, rateText, share, span } from "../lib/format";
import type { SimCategory, SimCondition, SimDensity, SimProgress, SimSection, SimulationResult, SimVehicleResult } from "../services/types";
import { scenarioLabel } from "./ModelCard";
import { VEHICLE_OPTIONS, VehicleSelect, vehicleSummary } from "./Planner";
import { Bar, Chips, Segmented, Select } from "./ui";

const CONDITIONS: { value: SimCondition; label: string }[] = [
  { value: "dry", label: "Dry" },
  { value: "wet", label: "Wet" },
  { value: "fresh_snow", label: "Fresh snow" },
  { value: "packed_snow", label: "Packed snow" },
  { value: "ice", label: "Ice" },
  { value: "wet_ice", label: "Wet ice" },
  { value: "slush", label: "Slush" },
];
const CONDITION_NOTE: Record<SimCondition, string> = {
  dry: "Dry pavement at −2 °C",
  wet: "1 mm water at +3 °C",
  fresh_snow: "Loose snow at −5 °C",
  packed_snow: "2 cm packed snow at −8 °C",
  ice: "1 mm ice at −5 °C",
  wet_ice: "1 mm ice under water at 0 °C",
  slush: "Snow and water at 0 °C",
};
export const SCENARIOS = ["typical", "none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"];
const DENSITY_LABEL: Record<SimDensity, string> = { light: "Light (80 kg/m³)", typical: "Typical (125 kg/m³)", dense: "Dense (200 kg/m³)" };

const ROWS: { key: SimCategory; label: string }[] = [
  { key: "traction", label: "Traction" },
  { key: "hill_start", label: "Hill start" },
  { key: "braking", label: "Braking" },
  { key: "cornering", label: "Cornering" },
  { key: "combined", label: "Combined grip" },
  { key: "clearance", label: "Snow clearance" },
  { key: "no_finite_stop", label: "Cannot stop on grade" },
];
const KIND: Record<string, string> = { traction: "Traction", braking: "Braking", cornering: "Cornering", combined: "Combined grip", hill_start: "Hill start" };

const range = (a: number, b: number) => `km ${span(a, b)}`;
const barColor = (r: number) => (r >= 0.5 ? "bg-red-500" : r >= 0.1 ? "bg-amber-500" : "bg-primary");

/** The simulator's settings and its result by limit and section. */
export default function PhysicsPanel({ sim, assumed, customEvents, onFocusRange }: { sim: Simulation; assumed: boolean; customEvents: boolean; onFocusRange?: (startM: number, endM: number) => void }) {
  const { settings, set, vehicles, state } = sim;
  const { mode, scenario, density, condition, depth, rho, others } = settings;
  return (
    <div className="space-y-3" data-testid="physics-panel">
      <p className="text-[11.5px] leading-snug text-slate-500">
        Vehicle physics on this route's real roads. Tire grip, snow drag and red lights are only known as ranges: a result is the share of these cases in which a vehicle limit is exceeded, not a crash or accessibility probability.
      </p>

      <div className="space-y-2">
        <div className="text-[11px] font-medium text-slate-500">Road surface</div>
        <Segmented
          label="Road surface source"
          stretch
          value={mode}
          onChange={(v) => set({ mode: v })}
          options={[
            { value: "reconstructed", label: "From weather" },
            { value: "manual", label: "Choose a condition" },
          ]}
        />
        {mode === "reconstructed" ? (
          <div className="grid grid-cols-2 gap-2">
            <label className="min-w-0">
              <span className="mb-1 block text-[11px] font-medium text-slate-500">Maintenance</span>
              <Select className="w-full" value={scenario} onChange={(e) => set({ scenario: e.target.value })}>
                {[...SCENARIOS, ...(customEvents ? ["custom"] : [])].map((s) => (
                  <option key={s} value={s}>
                    {scenarioLabel(s)}
                  </option>
                ))}
              </Select>
            </label>
            <label className="min-w-0">
              <span className="mb-1 block text-[11px] font-medium text-slate-500">Fresh snow density</span>
              <Select className="w-full" value={density} onChange={(e) => set({ density: e.target.value as SimDensity })}>
                {(Object.keys(DENSITY_LABEL) as SimDensity[]).map((d) => (
                  <option key={d} value={d}>
                    {DENSITY_LABEL[d]}
                  </option>
                ))}
              </Select>
            </label>
            {scenario === "typical" && (
              <p className="col-span-2 text-[11px] leading-snug text-slate-500">
                Assumed: public roads are plowed every 2 h while it snows, and salted too if paved. Private roads are left as they are. Compared with road sensors on Vermont
                state highways only.
              </p>
            )}
          </div>
        ) : (
          <div className="space-y-2">
            <Chips label="Surface condition" value={condition} onChange={(v) => set({ condition: v })} options={CONDITIONS} />
            {condition === "fresh_snow" ? (
              <div className="grid grid-cols-2 gap-3">
                <Slider label="Depth" unit="cm" min={1} max={40} step={1} value={depth} onChange={(v) => set({ depth: v })} />
                <Slider label="Density" unit="kg/m³" min={60} max={300} step={10} value={rho} onChange={(v) => set({ rho: v })} />
              </div>
            ) : null}
            <p className="text-[11px] text-slate-500">{condition === "fresh_snow" ? `${depth} cm of ${rho} kg/m³ snow at −5 °C` : CONDITION_NOTE[condition]}, on the whole route.</p>
          </div>
        )}
      </div>

      <div className="space-y-2">
        <div className="text-[11px] font-medium text-slate-500">Vehicles · same road and weather</div>
        <ul className="space-y-1.5">
          <li className="rounded-lg bg-canvas px-2.5 py-1.5 text-[12px] text-navy ring-1 ring-slate-200/70">
            <span className="font-medium">1</span> · {vehicleSummary(vehicles[0], true)}
          </li>
          {others.map((o, i) => (
            <li key={i} className="rounded-lg bg-canvas p-2 ring-1 ring-slate-200/70">
              <div className="mb-1.5 flex items-center justify-between text-[12px] font-medium text-navy">
                Vehicle {i + 2}
                <button type="button" aria-label={`Remove vehicle ${i + 2}`} onClick={() => set({ others: others.filter((_, j) => j !== i) })} className="rounded p-0.5 text-slate-400 hover:text-navy">
                  <X size={14} />
                </button>
              </div>
              <div className="grid grid-cols-2 gap-2">
                {(Object.keys(VEHICLE_OPTIONS) as (keyof typeof VEHICLE_OPTIONS)[]).map((f) => (
                  <VehicleSelect key={f} field={f} vehicle={o} options={VEHICLE_OPTIONS[f]} onVehicle={(v) => set({ others: others.map((x, j) => (j === i ? v : x)) })} />
                ))}
              </div>
            </li>
          ))}
        </ul>
        {others.length < 3 && (
          <button type="button" onClick={() => set({ others: [...others, { ...vehicles[0], tireType: vehicles[0].tireType === "winter" ? "all_season" : "winter" }] })} className="inline-flex items-center gap-1 text-[12px] font-medium text-primary hover:text-primary-dark">
            <Plus size={13} /> Compare another vehicle
          </button>
        )}
      </div>

      {state.status === "loading" && <Progress progress={sim.progress} />}
      {state.status === "error" && (
        <p role="alert" className="flex items-start gap-2 text-xs text-red-700">
          <AlertTriangle size={14} className="mt-px shrink-0" /> {state.message}
          <button type="button" onClick={sim.retry} className="ml-auto shrink-0 font-medium text-primary hover:text-primary-dark">
            Try again
          </button>
        </p>
      )}
      {state.status === "ready" && <Results result={state.data} assumed={assumed} onFocusRange={onFocusRange} />}
    </div>
  );
}

function Slider({ label: name, unit, min, max, step, value, onChange }: { label: string; unit: string; min: number; max: number; step: number; value: number; onChange: (v: number) => void }) {
  return (
    <label className="block min-w-0">
      <span className="flex justify-between text-[11px] font-medium text-slate-500">
        {name}
        <span className="tabular-nums text-navy">
          {value} {unit}
        </span>
      </span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="mt-1 w-full accent-[#2563EB]" aria-label={`${name} (${unit})`} />
    </label>
  );
}

export function Progress({ progress }: { progress: SimProgress | null }) {
  const p = progress?.progress ?? 0;
  const done = progress ? Math.round(p * progress.windows) : 0;
  const text = !progress || progress.stage === "queued" ? "Waiting to start…" : progress.stage === "preparing" ? "Preparing road windows…" : `Simulating ${Math.min(done, progress.windows)} of ${progress.windows} window runs`;
  return (
    <div aria-live="polite" className="space-y-1.5">
      <div className="flex items-center gap-2 text-xs text-slate-600">
        <Loader2 size={13} className="animate-spin text-primary" /> {text}
      </div>
      <Bar value={p} />
    </div>
  );
}

/** Every reason on an unsupported stretch, as its windows name them where they do. */
function whyNot(r: SimVehicleResult, s: SimSection) {
  const own = r.windows.flatMap((w) => (w.status !== "simulated" && w.text && w.startM < s.endM && w.endM > s.startM ? [w.text] : []));
  return [...new Set(own.length ? own : s.reasons)].join(". ") || "Not simulated";
}

function Results({ result, assumed, onFocusRange }: { result: SimulationResult; assumed: boolean; onFocusRange?: (a: number, b: number) => void }) {
  const first = result.results[0];
  const route = first.route.route;
  const unsupported = first.coverage.sections.filter((s) => s.status === "unsupported");
  return (
    <div className="space-y-3 border-t border-slate-100 pt-3" data-testid="physics-results">
      {assumed && <p className="text-[11px] text-slate-600">Rests on what you assumed about the road.</p>}
      <div className="flex items-end justify-between gap-3">
        <div>
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Any limit exceeded</div>
          <div className="text-[30px] font-semibold leading-none tabular-nums text-navy">{rateText(route)}</div>
          <div className="mt-1 text-[11px] text-slate-500">of cases</div>
        </div>
        <div className="text-right">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Simulated</div>
          <div className="text-[17px] font-semibold tabular-nums text-navy">{share(first.coverage.share)}</div>
          <div className="text-[11px] text-slate-500">of the route</div>
        </div>
      </div>

      {first.length && (
        <p className="rounded-lg bg-canvas px-2.5 py-1.5 text-[12px] text-slate-600 ring-1 ring-slate-200/70">
          Expected length over a limit: <span className="font-semibold tabular-nums text-navy">{lengthText(first)}</span>
          {` (${rate(first.length.share)} of simulated road)`}
        </p>
      )}

      {result.results.length > 1 ? <Comparison result={result} /> : <Categories r={first} />}

      <div>
        <div className="mb-1 text-[12px] font-semibold text-navy">Critical sections{result.results.length > 1 ? " · vehicle 1" : ""}</div>
        {first.critical.length ? (
          <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-200/80">
            {first.critical.map((c) => (
              <li key={`${c.kind}${c.startM}`}>
                <button type="button" onClick={() => onFocusRange?.(Math.max(0, c.startM - 150), c.endM + 150)} className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-canvas">
                  <span className={`h-2 w-2 shrink-0 rounded-full ${c.rate >= 0.5 ? "bg-red-500" : "bg-amber-500"}`} aria-hidden />
                  <span className="flex-1 text-slate-600">
                    <span className="font-medium text-navy">{range(c.startM, c.endM)}</span> · {KIND[c.kind]}
                  </span>
                  <span className="tabular-nums font-medium text-navy">{rate(c.rate)}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-slate-500">No stretch exceeded a limit in 5% or more of cases.</p>
        )}
      </div>

      {unsupported.length > 0 && (
        <div>
          <div className="mb-1 text-[12px] font-semibold text-navy">Not simulated · dashed on the map</div>
          <ul className="scrollbar-thin max-h-72 space-y-1 overflow-y-auto">
            {unsupported.map((s) => (
              <li key={s.startM}>
                <button type="button" onClick={() => onFocusRange?.(s.startM, s.endM)} className="text-left text-xs text-slate-600 hover:text-navy">
                  <span className="font-medium text-navy">{range(s.startM, s.endM)}</span> · {whyNot(first, s)}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <details className="text-xs">
        <summary className="cursor-pointer font-medium text-navy">What this is not</summary>
        <ul className="mt-2 list-disc space-y-1 pl-4 text-slate-600">
          {result.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </details>
      <p className="text-[10.5px] leading-snug text-slate-400">
        {result.physics} · {result.windows} window runs · {result.runtimeS.toFixed(1)} s
        {first.lights ? ` · ${first.lights} traffic lights, each red half of the time` : ""}
      </p>
    </div>
  );
}

function Categories({ r }: { r: SimVehicleResult }) {
  return (
    <ul className="space-y-1.5" aria-label="Exceedance by limit">
      {ROWS.map(({ key, label: name }) => {
        const x = r.route[key];
        const value = known(x);
        const top = r.largest[key];
        return (
          <li key={key} className="grid grid-cols-[110px_1fr_64px] items-center gap-2 text-xs">
            <span className="text-slate-600" title={top ? `Highest on ${range(top.startM, top.endM)}` : undefined}>
              {name}
            </span>
            {value === null ? (
              <span className="text-[11px] text-slate-400">{x && !x.applicable ? "No stop or not applicable" : "Could not be evaluated"}</span>
            ) : (
              <Bar value={value} className={barColor(value)} />
            )}
            <span className="text-right font-medium tabular-nums text-navy" title={value !== null && x?.rate === null ? "The other cases could not be evaluated" : undefined}>
              {rateText(x)}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function Comparison({ result }: { result: SimulationResult }) {
  const cols: SimCategory[] = ["route", "traction", "braking"];
  const head: Record<string, string> = { route: "Any", traction: "Traction", braking: "Braking" };
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <caption className="sr-only">Simulated exceedance per vehicle</caption>
        <thead>
          <tr className="text-[10.5px] uppercase tracking-wide text-slate-400">
            <th className="py-1 text-left font-medium">Vehicle</th>
            {cols.map((c) => (
              <th key={c} className="py-1 pl-1.5 text-right font-medium">
                {head[c]}
              </th>
            ))}
            <th className="py-1 pl-1.5 text-right font-medium" title="Expected length over any limit">
              Length
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {result.results.map((r, i) => (
            <tr key={i}>
              <th scope="row" className="min-w-[96px] py-1.5 pr-1 text-left font-normal" title={vehicleSummary(r.vehicle)}>
                <span className="block font-medium leading-tight text-navy">
                  {i + 1} · {label(r.vehicle.tireType)}
                  {r.vehicle.tractionDevice !== "none" && ` + ${r.vehicle.tractionDevice === "snow_chains" ? "chains" : "socks"}`}
                </span>
                <span className="block text-[10.5px] leading-tight text-slate-500">
                  {label(r.vehicle.vehicleType)} · {label(r.vehicle.drivetrain)}
                </span>
              </th>
              {cols.map((c) => (
                <td key={c} className="py-1.5 pl-1.5 text-right font-medium tabular-nums text-navy">
                  {rateText(r.route[c])}
                </td>
              ))}
              <td className="whitespace-nowrap py-1.5 pl-1.5 text-right tabular-nums font-medium text-navy">{lengthText(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-[11px] text-slate-500">Compared only where every vehicle could be simulated. Length: expected distance over any limit.</p>
    </div>
  );
}
