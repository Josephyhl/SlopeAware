// Setup grid, alternatives and side-by-side table shared by the demo and the model comparison.
import { ArrowRight, Check, Info } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { label, meters, pct } from "../../lib/format";
import { severityOf } from "../../services/analysis";
import type { Assumption, ForecastProvider, Services } from "../../services/types";
import type { Drivetrain, RouteAnalysis, TireType, TractionDevice, Vehicle } from "../../types";
import type { Simulation } from "../../hooks/useSimulation";
import { scenarioLabel } from "../ModelCard";
import { VEHICLE_OPTIONS } from "../Planner";
import { SEVERITY_CLASS, Select } from "../ui";

export const TIRES: TireType[] = ["all_season", "all_weather", "winter", "studded_winter"];
export const DEVICES: TractionDevice[] = ["none", "snow_socks", "snow_chains"];

export interface CompareProps {
  services: Services;
  analysis: RouteAnalysis | null;
  vehicle: Vehicle;
  provider?: ForecastProvider;
  /** What the user assumes on chosen stretches; the same for every setup. */
  assumptions?: Assumption[];
  onVehicle: (v: Vehicle) => void;
  /** The ML model / physics simulator choice. */
  engineSwitch?: ReactNode;
  /** The simulation shown under Plan, whose surface the comparison shares. */
  sim?: Simulation;
}

export const EMPTY = "rounded-2xl border border-dashed border-slate-200 px-4 py-6 text-center text-xs leading-snug text-slate-500";
const CARD = "rounded-2xl border border-slate-200 bg-white p-3";

export const same = (a: Vehicle, b: Vehicle) => (Object.keys(a) as (keyof Vehicle)[]).every((k) => a[k] === b[k]);
export const points = (x: number) => Math.round(x * 100);

/** How a value is shown. Differences are taken from the rounded values, so the numbers add up on screen. */
interface Unit {
  round: (x: number) => number;
  text: (x: number) => string;
  change: (d: number) => string;
}
const SHARE: Unit = { round: points, text: pct, change: (d) => `${d} ${d === 1 ? "pt" : "pts"}` };
export const LENGTH: Unit = { round: Math.round, text: meters, change: meters };

function delta(to: number, from: number, { round, change }: Unit) {
  const d = round(to) - round(from);
  return d === 0 ? "same" : `${d > 0 ? "+" : "−"}${change(Math.abs(d))}`;
}
const deltaClass = (to: number, from: number, { round }: Unit) =>
  round(to) < round(from) ? "text-emerald-700" : round(to) > round(from) ? "text-red-700" : "text-slate-500";

/** What changed between two setups, in words. */
function change(from: Vehicle, to: Vehicle) {
  const parts: string[] = [];
  if (from.tireType !== to.tireType) parts.push(`${label(to.tireType)} tires`);
  if (from.drivetrain !== to.drivetrain) parts.push(label(to.drivetrain));
  if (from.tractionDevice !== to.tractionDevice) parts.push(to.tractionDevice === "none" ? "No traction devices" : label(to.tractionDevice));
  return parts.join(" + ") || "Your setup";
}

export function setupWords(v: Vehicle) {
  return `${label(v.drivetrain)}, ${label(v.tireType).toLowerCase()} tires, ${v.tractionDevice === "none" ? "no traction devices" : label(v.tractionDevice).toLowerCase()}`;
}

/** An info icon in the corner; the explanation shows on hover or keyboard focus. */
export function Meaning({ children }: { children: ReactNode }) {
  const id = useId();
  return (
    <span className="group relative inline-flex">
      <button
        type="button"
        aria-label="What the value means"
        aria-describedby={id}
        className="rounded-full p-0.5 text-slate-400 transition hover:text-primary focus-visible:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
      >
        <Info size={16} aria-hidden />
      </button>
      <span
        id={id}
        role="tooltip"
        className="pointer-events-none invisible absolute right-0 top-full z-20 mt-1.5 w-64 rounded-xl border border-slate-200 bg-white p-3 text-xs leading-snug text-slate-600 opacity-0 shadow-lg transition group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100"
      >
        <b className="mb-0.5 block font-semibold text-navy">What the value means</b>
        {children}
      </span>
    </span>
  );
}

interface Cell {
  value: number | null;
  /** Shown in place of the value when there is none. */
  missing?: string;
}

/** Drivetrain × tire grid. Each cell shows its value and the change from the user's setup; selecting a cell compares it. */
export function SetupGrid({
  cell,
  base,
  vehicle,
  picked,
  onPick,
  dots,
  unit = SHARE,
}: {
  cell: (d: Drivetrain, t: TireType) => Cell;
  base: number | null;
  vehicle: Vehicle;
  picked: Vehicle | null;
  onPick: (v: Vehicle) => void;
  dots?: boolean;
  unit?: Unit;
}) {
  return (
    <table className="w-full table-fixed border-separate border-spacing-1 text-center">
      <caption className="sr-only">Simulated exceedance by drivetrain and tire type, with the change from your setup</caption>
      <thead>
        <tr>
          <th className="w-14" />
          {TIRES.map((t) => (
            <th key={t} scope="col" className="pb-1 text-[11px] font-medium leading-tight text-slate-500">
              {label(t)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {VEHICLE_OPTIONS.drivetrain.map((d) => (
          <tr key={d}>
            <th scope="row" className="text-left text-xs font-medium leading-tight text-navy">
              {label(d)}
            </th>
            {TIRES.map((t) => {
              const { value, missing = "—" } = cell(d, t);
              const v = { ...vehicle, drivetrain: d, tireType: t };
              const mine = same(v, vehicle);
              const selected = picked !== null && same(v, picked);
              const text = value === null ? missing : unit.text(value);
              return (
                <td key={t} className="p-0">
                  <button
                    type="button"
                    onClick={() => onPick(v)}
                    aria-label={`${label(d)} with ${label(t)} tires: ${text}${mine ? " (your setup)" : ""}`}
                    aria-pressed={selected}
                    className={`relative w-full rounded-lg px-0.5 pb-1.5 pt-2 leading-tight tabular-nums transition hover:ring-2 hover:ring-primary/40 ${
                      selected ? "bg-primary text-white" : mine ? "bg-navy text-white" : "bg-canvas text-navy"
                    }`}
                  >
                    {dots && value !== null && (
                      <span className={`absolute left-1.5 top-1.5 h-1.5 w-1.5 rounded-full ${SEVERITY_CLASS[severityOf(value)]}`} />
                    )}
                    {mine && <Check size={10} className="absolute right-0.5 top-0.5" aria-hidden />}
                    <span className="block text-[13px] font-semibold">{text}</span>
                    <span
                      className={`block text-[10px] font-medium ${selected || mine ? "text-white/80" : value !== null && base !== null ? deltaClass(value, base, unit) : "text-slate-400"}`}
                    >
                      {mine ? "yours" : value !== null && base !== null ? delta(value, base, unit) : " "}
                    </span>
                  </button>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export interface Option {
  vehicle: Vehicle;
  value: number;
}

/** One-change alternatives that lower the value, best first. */
export function Helps({ base, options, picked, onPick, unit = SHARE }: { base: Option; options: Option[]; picked: Vehicle | null; onPick: (v: Vehicle) => void; unit?: Unit }) {
  const better = options
    .filter((o) => unit.round(o.value) < unit.round(base.value))
    .sort((a, b) => a.value - b.value)
    .slice(0, 4);
  return (
    <div>
      <h3 className="mb-1.5 text-xs font-semibold text-navy">What lowers it most (one change)</h3>
      {better.length === 0 ? (
        <p className="text-xs leading-snug text-slate-500">
          No single change to tires, drivetrain or traction devices lowers the value for your setup.
        </p>
      ) : (
        <ul className="space-y-1">
          {better.map((o) => {
            const selected = picked !== null && same(o.vehicle, picked);
            return (
              <li key={JSON.stringify(o.vehicle)}>
                <button
                  type="button"
                  onClick={() => onPick(o.vehicle)}
                  aria-pressed={selected}
                  className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition hover:bg-canvas ${selected ? "bg-ice ring-1 ring-primary/40" : ""}`}
                >
                  <span className="min-w-0 flex-1 text-navy">{change(base.vehicle, o.vehicle)}</span>
                  <span className="tabular-nums text-slate-500">{unit.text(o.value)}</span>
                  <span className={`w-16 whitespace-nowrap text-right font-semibold tabular-nums ${deltaClass(o.value, base.value, unit)}`}>
                    {delta(o.value, base.value, unit)}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export interface Row {
  name: string;
  mine: ReactNode;
  theirs: ReactNode;
}

/** Your setup next to the selected one, row by row, with the difference and a way to switch. */
export function SideBySide({ base, pick, rows, onUse, unit = SHARE }: { base: Option; pick: Option | null; rows: Row[]; onUse: (v: Vehicle) => void; unit?: Unit }) {
  if (!pick)
    return (
      <p className="rounded-xl border border-dashed border-slate-200 px-3 py-3 text-xs text-slate-500">
        Select a cell or an alternative to compare it with your setup.
      </p>
    );
  return (
    <div className={CARD}>
      <table className="w-full text-xs">
        <caption className="sr-only">Your setup compared with the selected setup</caption>
        <thead>
          <tr className="text-left text-[11px] text-slate-500">
            <th className="w-[34%] pb-1.5 font-medium" />
            <th scope="col" className="pb-1.5 font-medium">
              Your setup
            </th>
            <th scope="col" className="pb-1.5 font-medium text-primary">
              {change(base.vehicle, pick.vehicle)}
            </th>
          </tr>
        </thead>
        <tbody className="align-top">
          <tr className="border-b border-slate-100">
            <th scope="row" className="py-1.5 text-left font-medium text-slate-500">
              Estimate
            </th>
            <td className="py-1.5 text-[15px] font-semibold tabular-nums text-navy">{unit.text(base.value)}</td>
            <td className="py-1.5 tabular-nums">
              <span className="text-[15px] font-semibold text-navy">{unit.text(pick.value)}</span>{" "}
              <span className={`font-semibold ${deltaClass(pick.value, base.value, unit)}`}>{delta(pick.value, base.value, unit)}</span>
            </td>
          </tr>
          {rows.map((r) => (
            <tr key={r.name} className="border-b border-slate-100 last:border-0">
              <th scope="row" className="py-1.5 text-left font-medium text-slate-500">
                {r.name}
              </th>
              <td className="py-1.5 text-navy">{r.mine}</td>
              <td className="py-1.5 text-navy">{r.theirs}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!same(base.vehicle, pick.vehicle) && (
        <button
          type="button"
          onClick={() => onUse(pick.vehicle)}
          className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-navy px-3 py-1.5 text-xs font-medium text-white transition hover:bg-navy/90"
        >
          Use this setup <ArrowRight size={13} aria-hidden />
        </button>
      )}
    </div>
  );
}

/** Keeps the selection until the user's own setup changes. */
export function usePick(vehicle: Vehicle) {
  const [state, setState] = useState<{ for: string; pick: Vehicle | null }>({
    for: "",
    pick: null,
  });
  const now = JSON.stringify(vehicle);
  const pick = state.for === now ? state.pick : null;
  return [pick, (v: Vehicle | null) => setState({ for: now, pick: v })] as const;
}

/** Every drivetrain with every tire type; the rest is the user's vehicle. */
export const setups = (vehicle: Vehicle) => VEHICLE_OPTIONS.drivetrain.flatMap((drivetrain) => TIRES.map((tireType) => ({ ...vehicle, drivetrain, tireType })));

export function MaintenanceSelect({ value, options, onChange }: { value: string; options: string[]; onChange: (scenario: string) => void }) {
  return (
    <label className="text-xs text-slate-500">
      Maintenance{" "}
      <Select size="sm" className="ml-1" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o} value={o}>
            {scenarioLabel(o)}
          </option>
        ))}
      </Select>
    </label>
  );
}

/** The grid of setups, what helps most, and the user's setup next to a selected one. */
export function SetupComparison({
  vehicle,
  value,
  missing,
  unit = SHARE,
  rows,
  onVehicle,
}: {
  vehicle: Vehicle;
  value: (v: Vehicle) => number | null;
  /** What to show for a setup without a value. */
  missing?: (v: Vehicle) => string;
  unit?: Unit;
  rows: (picked: Vehicle | null) => Row[];
  onVehicle: (v: Vehicle) => void;
}) {
  const [picked, setPicked] = usePick(vehicle);
  const option = (v: Vehicle): Option | null => {
    const x = value(v);
    return x === null ? null : { vehicle: v, value: x };
  };
  const base = option(vehicle);
  const alternatives = [...TIRES.map((t) => ({ ...vehicle, tireType: t })), ...VEHICLE_OPTIONS.drivetrain.map((d) => ({ ...vehicle, drivetrain: d }))]
    .filter((v) => !same(v, vehicle))
    .flatMap((v) => option(v) ?? []);
  const best = base ? (alternatives.filter((o) => unit.round(o.value) < unit.round(base.value)).sort((a, b) => a.value - b.value)[0] ?? null) : null;
  const pick = picked ?? best?.vehicle ?? null;
  return (
    <>
      <SetupGrid
        cell={(drivetrain, tireType) => {
          const v = { ...vehicle, drivetrain, tireType };
          return { value: value(v), missing: missing?.(v) };
        }}
        base={base?.value ?? null}
        vehicle={vehicle}
        picked={pick}
        onPick={setPicked}
        unit={unit}
      />
      {base ? (
        <>
          <Helps base={base} options={alternatives} picked={pick} onPick={setPicked} unit={unit} />
          <SideBySide
            base={base}
            pick={pick && option(pick)}
            onUse={onVehicle}
            unit={unit}
            rows={[
              { name: "Tires", mine: label(vehicle.tireType), theirs: pick ? label(pick.tireType) : "—" },
              { name: "Drivetrain", mine: label(vehicle.drivetrain), theirs: pick ? label(pick.drivetrain) : "—" },
              ...rows(pick),
            ]}
          />
        </>
      ) : (
        <p className="text-[11px] text-slate-500">
          {TIRES.includes(vehicle.tireType) ? "Your setup has no exact value" : `Your tires (${label(vehicle.tireType)}) are not in this grid`}, so changes are not shown.
        </p>
      )}
    </>
  );
}
