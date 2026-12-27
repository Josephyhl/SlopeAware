import { ArrowRight, Calculator, Check, Info } from "lucide-react";
import { useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { label, pct } from "../lib/format";
import { severityOf } from "../services/analysis";
import { DEMO_RATE, demoBreakdown } from "../services/demo";
import type { ForecastProvider, ModelEstimate, ModelScenario, Services } from "../services/types";
import type { Drivetrain, RouteAnalysis, TireType, TractionDevice, Vehicle } from "../types";
import { overall, Reasons, scenarioLabel, STATUS_LABEL, StatusPill } from "./ModelCard";
import { VEHICLE_OPTIONS } from "./Planner";
import { Disclosure, Select, SEVERITY_CLASS, SimBadge, Skeleton } from "./ui";

const TIRES: TireType[] = ["all_season", "all_weather", "winter", "studded_winter"];
const DEVICES: TractionDevice[] = ["none", "snow_socks", "snow_chains"];

interface Props {
  services: Services;
  analysis: RouteAnalysis | null;
  vehicle: Vehicle;
  provider?: ForecastProvider;
  onVehicle: (v: Vehicle) => void;
}

const EMPTY = "rounded-2xl border border-dashed border-slate-200 px-4 py-6 text-center text-xs leading-snug text-slate-500";
const CARD = "rounded-2xl border border-slate-200 bg-white p-3";

const same = (a: Vehicle, b: Vehicle) => (Object.keys(a) as (keyof Vehicle)[]).every((k) => a[k] === b[k]);
const points = (x: number) => Math.round(x * 100);
/** Difference in whole percentage points, from the rounded values shown, so the numbers add up on screen. */
function delta(to: number, from: number) {
  const d = points(to) - points(from);
  if (d === 0) return "same";
  return `${d > 0 ? "+" : "−"}${Math.abs(d)} ${Math.abs(d) === 1 ? "pt" : "pts"}`;
}
const deltaClass = (to: number, from: number) =>
  points(to) < points(from) ? "text-emerald-700" : points(to) > points(from) ? "text-red-700" : "text-slate-500";

/** What changed between two setups, in words. */
function change(from: Vehicle, to: Vehicle) {
  const parts: string[] = [];
  if (from.tireType !== to.tireType) parts.push(`${label(to.tireType)} tires`);
  if (from.drivetrain !== to.drivetrain) parts.push(label(to.drivetrain));
  if (from.tractionDevice !== to.tractionDevice) parts.push(to.tractionDevice === "none" ? "No traction devices" : label(to.tractionDevice));
  return parts.join(" + ") || "Your setup";
}

function setupWords(v: Vehicle) {
  return `${label(v.drivetrain)}, ${label(v.tireType).toLowerCase()} tires, ${v.tractionDevice === "none" ? "no traction devices" : label(v.tractionDevice).toLowerCase()}`;
}

/** An info icon in the corner; the explanation shows on hover or keyboard focus. */
function Meaning({ children }: { children: ReactNode }) {
  const id = useId();
  return (
    <span className="group relative inline-flex">
      <button
        type="button"
        aria-label="What the % means"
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
        <b className="mb-0.5 block font-semibold text-navy">What the % means</b>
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
function SetupGrid({
  cell,
  base,
  vehicle,
  picked,
  onPick,
  dots,
}: {
  cell: (d: Drivetrain, t: TireType) => Cell;
  base: number | null;
  vehicle: Vehicle;
  picked: Vehicle | null;
  onPick: (v: Vehicle) => void;
  dots?: boolean;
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
              const text = value === null ? missing : pct(value);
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
                    {mine && <Check size={10} className="absolute right-1 top-1" aria-hidden />}
                    <span className="block text-[13px] font-semibold">{text}</span>
                    <span
                      className={`block text-[10px] font-medium ${selected || mine ? "text-white/80" : value !== null && base !== null ? deltaClass(value, base) : "text-slate-400"}`}
                    >
                      {mine ? "yours" : value !== null && base !== null ? delta(value, base) : " "}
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

interface Option {
  vehicle: Vehicle;
  value: number;
}

/** One-change alternatives that lower the value, best first. */
function Helps({ base, options, picked, onPick }: { base: Option; options: Option[]; picked: Vehicle | null; onPick: (v: Vehicle) => void }) {
  const better = options
    .filter((o) => points(o.value) < points(base.value))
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
                  <span className="tabular-nums text-slate-500">{pct(o.value)}</span>
                  <span className={`w-14 text-right font-semibold tabular-nums ${deltaClass(o.value, base.value)}`}>
                    {delta(o.value, base.value)}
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

interface Row {
  name: string;
  mine: ReactNode;
  theirs: ReactNode;
}

/** Your setup next to the selected one, row by row, with the difference and a way to switch. */
function SideBySide({ base, pick, rows, onUse }: { base: Option; pick: Option | null; rows: Row[]; onUse: (v: Vehicle) => void }) {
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
            <td className="py-1.5 text-[15px] font-semibold tabular-nums text-navy">{pct(base.value)}</td>
            <td className="py-1.5 tabular-nums">
              <span className="text-[15px] font-semibold text-navy">{pct(pick.value)}</span>{" "}
              <span className={`font-semibold ${deltaClass(pick.value, base.value)}`}>{delta(pick.value, base.value)}</span>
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
function usePick(vehicle: Vehicle) {
  const [state, setState] = useState<{ for: string; pick: Vehicle | null }>({
    for: "",
    pick: null,
  });
  const now = JSON.stringify(vehicle);
  const pick = state.for === now ? state.pick : null;
  return [pick, (v: Vehicle | null) => setState({ for: now, pick: v })] as const;
}

export default function Compare(props: Props) {
  if (props.services.model) return <ModelCompare {...props} />;
  return <DemoCompare {...props} />;
}

const x2 = (n: number) => `×${n.toFixed(2)}`;

/** The demo formula is local and cheap, so every step is computed here and shown. */
function DemoCompare({ services, analysis, vehicle, onVehicle }: Props) {
  const [picked, setPicked] = usePick(vehicle);
  const f = analysis?.features ?? null;
  const calc = useMemo(() => {
    if (!f) return null;
    const run = (v: Vehicle): Option => ({
      vehicle: v,
      value: demoBreakdown(f, v).value,
    });
    const alternatives = [
      ...TIRES.map((t) => ({ ...vehicle, tireType: t })),
      ...VEHICLE_OPTIONS.drivetrain.map((d) => ({ ...vehicle, drivetrain: d })),
      ...DEVICES.map((d) => ({ ...vehicle, tractionDevice: d })),
    ].filter((v) => !same(v, vehicle));
    return {
      run,
      base: run(vehicle),
      options: alternatives.map(run),
      mine: demoBreakdown(f, vehicle),
    };
  }, [f, vehicle]);

  if (!services.estimates) return <p className={EMPTY}>Vehicle comparison needs an exceedance estimate.</p>;
  if (!analysis || !f || !calc) return <p className={EMPTY}>Analyze the route first. The comparison reuses its terrain and surface conditions.</p>;

  const { run, base, options, mine } = calc;
  const best = options.filter((o) => points(o.value) < points(base.value)).sort((a, b) => a.value - b.value)[0] ?? null;
  const pickV = picked ?? best?.vehicle ?? null;
  const pick = pickV ? run(pickV) : null;
  const theirs = pickV ? demoBreakdown(f, pickV) : null;
  const multiplierRow = (name: string, key: keyof typeof mine.parts, text: (v: Vehicle) => string): Row => ({
    name,
    mine: `${text(vehicle)} ${x2(mine.parts[key])}`,
    theirs: theirs && pickV ? `${text(pickV)} ${x2(theirs.parts[key])}` : "—",
  });

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs leading-snug text-slate-500">
          Same route, departure and conditions. Your setup: {label(vehicle.vehicleType)}, {setupWords(vehicle)}.
        </p>
        <div className="flex shrink-0 items-center gap-1.5">
          <SimBadge>Demo heuristic</SimBadge>
          <Meaning>
            A synthetic score for how likely a simulated vehicle is to exceed its traction limit somewhere on this route. Lower is better. It comes
            from a hand-written demo formula, not the trained model, so use it to compare setups with each other, not as a real-world chance.
          </Meaning>
        </div>
      </div>

      <SetupGrid
        cell={(d, t) => ({
          value: run({ ...vehicle, drivetrain: d, tireType: t }).value,
        })}
        base={base.value}
        vehicle={vehicle}
        picked={pickV}
        onPick={setPicked}
        dots
      />
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500">
        {(["low", "moderate", "high"] as const).map((sev) => (
          <span key={sev} className="inline-flex items-center gap-1.5">
            <span className={`h-2 w-2 rounded-full ${SEVERITY_CLASS[sev]}`} />
            {label(sev)} {sev === "low" ? "(under 25%)" : sev === "moderate" ? "(25–45%)" : "(over 45%)"}
          </span>
        ))}
        <span>Small text: change from your setup</span>
      </div>

      <Helps base={base} options={options} picked={pickV} onPick={setPicked} />
      <SideBySide
        base={base}
        pick={pick}
        onUse={onVehicle}
        rows={[
          multiplierRow("Tires", "tire", (v) => label(v.tireType)),
          multiplierRow("Drivetrain", "drive", (v) => label(v.drivetrain)),
          multiplierRow("Traction devices", "device", (v) => (v.tractionDevice === "none" ? "None" : label(v.tractionDevice))),
          multiplierRow("Body", "body", (v) => label(v.vehicleType)),
          {
            name: "Vehicle multiplier m",
            mine: <b>{x2(mine.multiplier)}</b>,
            theirs: theirs ? <b>{x2(theirs.multiplier)}</b> : "—",
          },
        ]}
      />

      <Disclosure
        icon={<Calculator size={16} />}
        summary={
          <>
            How is this % calculated?
            <span className="block text-[11px] font-normal text-slate-500">
              1 − e<sup>−{DEMO_RATE} × H × m</sup>: route hazard H times vehicle multiplier m
            </span>
          </>
        }
      >
        <div className="space-y-3 text-xs leading-snug text-slate-600">
          <div>
            <h4 className="mb-1 font-semibold text-navy">1. Route hazard H (the same for every setup)</h4>
            <table className="w-full">
              <caption className="sr-only">Route hazard terms</caption>
              <thead>
                <tr className="text-left text-[11px] text-slate-400">
                  <th className="pb-1 font-medium">Term</th>
                  <th className="pb-1 font-medium">On this route</th>
                  <th className="pb-1 pr-3 text-right font-medium">Weight</th>
                  <th className="pb-1 text-right font-medium">Adds</th>
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {mine.hazard.terms.map((t) => (
                  <tr key={t.key} className={t.value === 0 ? "text-slate-400" : ""}>
                    <td className="py-0.5 pr-2">{t.label}</td>
                    <td className="py-0.5 pr-2">{t.input}</td>
                    <td className="py-0.5 pr-3 text-right">{t.weight}</td>
                    <td className="py-0.5 text-right font-medium text-navy">{t.value.toFixed(3)}</td>
                  </tr>
                ))}
                <tr className="border-t border-slate-200">
                  <td colSpan={3} className="pt-1 font-semibold text-navy">
                    H
                  </td>
                  <td className="pt-1 text-right font-semibold text-navy">{mine.hazard.total.toFixed(3)}</td>
                </tr>
              </tbody>
            </table>
            <p className="mt-1 text-[11px] text-slate-400">Ratios are shares of the route length, using the surface expected at departure.</p>
          </div>
          <div>
            <h4 className="mb-1 font-semibold text-navy">2. Vehicle multiplier m</h4>
            <p>
              Tires × drivetrain × traction devices × body type, from fixed tables. A smaller m means more grip, so the same route hazard counts for
              less. Yours: {x2(mine.parts.tire)} × {x2(mine.parts.drive)} × {x2(mine.parts.device)} × {x2(mine.parts.body)} ={" "}
              <b className="text-navy">{x2(mine.multiplier)}</b>.
            </p>
          </div>
          <div>
            <h4 className="mb-1 font-semibold text-navy">3. Result</h4>
            <p className="rounded-lg bg-canvas px-2.5 py-1.5 font-mono text-[11.5px] text-navy">
              1 − e^(−{DEMO_RATE} × {mine.hazard.total.toFixed(3)} × {mine.multiplier.toFixed(2)}) = {pct(mine.value)}
            </p>
            {theirs && pickV && (
              <p className="mt-1 rounded-lg bg-canvas px-2.5 py-1.5 font-mono text-[11.5px] text-primary">
                1 − e^(−{DEMO_RATE} × {theirs.hazard.total.toFixed(3)} × {theirs.multiplier.toFixed(2)}) = {pct(theirs.value)}
              </p>
            )}
            <p className="mt-1">
              The curve keeps the value between 0% and 100% and flattens as hazard grows, so the same change helps most on mid-risk routes.
            </p>
          </div>
        </div>
      </Disclosure>

      <p className="text-[11px] leading-snug text-slate-400">
        Values are synthetic exceedance shares from a demo formula, useful only for relative comparison. They are not crash probabilities or
        recommendations.
      </p>
    </div>
  );
}

/** One batch request to the frozen model; terrain, weather and surface come from the finished analysis. */
function ModelCompare({ services, analysis, vehicle, provider = "open_meteo", onVehicle }: Props) {
  const [data, setData] = useState<ModelEstimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scenario, setScenario] = useState("none");
  const [picked, setPicked] = usePick(vehicle);
  const id = analysis?.bundle.analysisId ?? null;
  const base = JSON.stringify({ ...vehicle, drivetrain: null, tireType: null });

  useEffect(() => {
    if (!id || !services.model) return;
    let cancelled = false;
    setData(null);
    setError(null);
    const v = JSON.parse(base) as Vehicle;
    const vehicles = VEHICLE_OPTIONS.drivetrain.flatMap((d) => TIRES.map((t) => ({ ...v, drivetrain: d, tireType: t })));
    services.model
      .estimate(id, vehicles, provider)
      .then((d) => !cancelled && setData(d))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [services, id, base, provider]);

  if (!analysis || !id) return <p className={EMPTY}>Analyze the route first. The comparison reuses its terrain, weather and surface.</p>;
  if (error)
    return (
      <p role="alert" className="text-xs text-red-700">
        {error}
      </p>
    );
  if (!data) return <Skeleton className="h-52" />;

  const options = data.results[0].scenarios.map((s) => s.scenario);
  const find = (v: Vehicle): ModelScenario | null => {
    const r = data.results.find((r) => r.vehicle.drivetrain === v.drivetrain && r.vehicle.tireType === v.tireType);
    return r?.scenarios.find((s) => s.scenario === scenario) ?? null;
  };
  const status = overall(data.results.flatMap((r) => r.scenarios.filter((s) => s.scenario === scenario)));
  const any = data.results.some((r) => r.scenarios.some((s) => s.scenario === scenario && s.lower !== null));
  const option = (v: Vehicle): Option | null => {
    const s = find(v);
    return s && s.lower !== null ? { vehicle: v, value: s.lower } : null;
  };
  const mine = find(vehicle);
  const baseOpt = option(vehicle);
  const alternatives = [...TIRES.map((t) => ({ ...vehicle, tireType: t })), ...VEHICLE_OPTIONS.drivetrain.map((d) => ({ ...vehicle, drivetrain: d }))]
    .filter((v) => !same(v, vehicle))
    .flatMap((v) => option(v) ?? []);
  const best = baseOpt ? (alternatives.filter((o) => points(o.value) < points(baseOpt.value)).sort((a, b) => a.value - b.value)[0] ?? null) : null;
  const pickV = picked ?? best?.vehicle ?? null;
  const pick = pickV ? option(pickV) : null;
  const theirs = pickV ? find(pickV) : null;
  const windowKm = data.windows.length ? data.windows.reduce((a, w) => a + (w.endM - w.startM), 0) / data.windows.length / 1000 : 0;
  const sum = (s: ModelScenario | null) => (s?.upper == null ? "—" : pct(s.upper));

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs leading-snug text-slate-500">
          Same route, departure and surface. Your setup: {label(vehicle.vehicleType)}, {setupWords(vehicle)},{" "}
          {label(vehicle.transmission).toLowerCase()}, {vehicle.speedKmh} km/h.
        </p>
        <div className="flex shrink-0 items-center gap-1.5">
          <SimBadge>Model v{data.model.version}</SimBadge>
          <Meaning>
            In the vehicle simulator, the share of trials in which this setup exceeded a traction or braking limit on the hardest stretch of the
            route. Lower is better. It is a diagnostic for comparing setups under the same assumptions, not a real-world crash chance.
          </Meaning>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-xs text-slate-500">
          Maintenance{" "}
          <Select size="sm" className="ml-1" value={scenario} onChange={(e) => setScenario(e.target.value)}>
            {options.map((o) => (
              <option key={o} value={o}>
                {scenarioLabel(o)}
              </option>
            ))}
          </Select>
        </label>
        <StatusPill status={status} />
      </div>
      {!any ? (
        <div className={`${EMPTY} space-y-2 text-left`}>
          <p className="text-[13px] font-medium text-navy">No comparison: {STATUS_LABEL[status].toLowerCase()}</p>
          <Reasons
            reasons={data.results[0].scenarios
              .find((s) => s.scenario === scenario)!
              .reasons.filter((r) => r.status === "outside" || r.status === "insufficient")
              .slice(0, 4)}
          />
        </div>
      ) : (
        <>
          <SetupGrid
            cell={(d, t) => {
              const s = find({ ...vehicle, drivetrain: d, tireType: t });
              return { value: s?.lower ?? null };
            }}
            base={baseOpt?.value ?? null}
            vehicle={vehicle}
            picked={pickV}
            onPick={setPicked}
          />
          {!mine && (
            <p className="text-[11px] text-slate-500">Your tires ({label(vehicle.tireType)}) are not in this grid, so changes are not shown.</p>
          )}
          {baseOpt && (
            <>
              <Helps base={baseOpt} options={alternatives} picked={pickV} onPick={setPicked} />
              <SideBySide
                base={baseOpt}
                pick={pick}
                onUse={onVehicle}
                rows={[
                  {
                    name: "Tires",
                    mine: label(vehicle.tireType),
                    theirs: pickV ? label(pickV.tireType) : "—",
                  },
                  {
                    name: "Drivetrain",
                    mine: label(vehicle.drivetrain),
                    theirs: pickV ? label(pickV.drivetrain) : "—",
                  },
                  {
                    name: "Summed over stretches",
                    mine: sum(mine),
                    theirs: sum(theirs),
                  },
                  {
                    name: "Confidence",
                    mine: mine ? STATUS_LABEL[mine.status] : "—",
                    theirs: theirs ? STATUS_LABEL[theirs.status] : "—",
                  },
                ]}
              />
            </>
          )}
        </>
      )}
      <Disclosure
        icon={<Calculator size={16} />}
        summary={
          <>
            How is this % calculated?
            <span className="block text-[11px] font-normal text-slate-500">Frozen model, per stretch of road; the hardest stretch sets the cell</span>
          </>
        }
      >
        <ol className="list-decimal space-y-2 pl-4 text-xs leading-snug text-slate-600">
          <li>
            The route is cut into {data.windows.length} stretches of about {windowKm.toFixed(1)} km. Each stretch carries its own grade, curvature,
            road surface and forecast weather from this analysis ({provider === "nws" ? "NWS" : "Open-Meteo"}, departure{" "}
            {new Date(data.departureUtc).toLocaleString("en-US", {
              month: "short",
              day: "numeric",
              hour: "numeric",
              minute: "2-digit",
            })}
            ).
          </li>
          <li>
            For each stretch and setup, the frozen v{data.model.version} model (gradient-boosted trees) predicts the share of simulator trials that
            exceed a vehicle limit. It was trained on {data.model.trainingRows.toLocaleString("en-US")} simulated stretches and reads{" "}
            {data.model.usedInputs} inputs describing the stretch, the weather and the vehicle setup.
          </li>
          <li>
            Each cell shows the <b className="text-navy">largest stretch value</b>: the hardest stretch decides. “Summed over stretches” adds the
            stretch values, capped at 100%, as an upper bound if trouble on one stretch does not rule out trouble on another.
          </li>
          <li>The maintenance setting changes the surface the model sees: how much snow and ice plowing and treatment would leave.</li>
          <li>
            How far to trust it: on held-out simulator stretches the model is off by {(data.model.testMae * 100).toFixed(1)} points on average. On
            five real routes it ordered setups as the simulator did in {pct(data.simulatorCheck.orderingAgreement)} of stretch pairs, but single
            values were off by {(data.simulatorCheck.windowMae * 100).toFixed(0)} points on average. Differences of a few points are within that
            error.
          </li>
          <li>
            Confidence drops to limited, insufficient or outside when a stretch is unlike the simulated training data; outside stretches get no
            number.
          </li>
        </ol>
      </Disclosure>
      <p className="text-[11px] leading-snug text-slate-400">Not crash probabilities, guarantees that the road is passable, or recommendations.</p>
    </div>
  );
}
