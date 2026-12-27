import { Check } from "lucide-react";
import { useEffect, useState } from "react";
import { label, pct } from "../lib/format";
import { severityOf } from "../services/analysis";
import type { ForecastProvider, ModelEstimate, Services } from "../services/types";
import type { Drivetrain, RouteAnalysis, TireType, Vehicle } from "../types";
import { largest, overall, Reasons, scenarioLabel, STATUS_LABEL, StatusPill } from "./ModelCard";
import { VEHICLE_OPTIONS } from "./Planner";
import { Select, SEVERITY_CLASS, SimBadge, Skeleton } from "./ui";

const TIRES: TireType[] = ["all_season", "all_weather", "winter", "studded_winter"];

interface Props {
  services: Services;
  analysis: RouteAnalysis | null;
  vehicle: Vehicle;
  provider?: ForecastProvider;
  onVehicle: (v: Vehicle) => void;
}

type Grid = Record<string, number>;
const key = (d: Drivetrain, t: TireType) => `${d}:${t}`;

const EMPTY = "rounded-2xl border border-dashed border-slate-200 px-4 py-6 text-center text-xs leading-snug text-slate-500";

/** One batch request to the frozen model; terrain, weather and surface come from the finished analysis. */
function ModelCompare({ services, analysis, vehicle, provider = "open_meteo", onVehicle }: Props) {
  const [data, setData] = useState<ModelEstimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scenario, setScenario] = useState("none");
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
  if (error) return <p role="alert" className="text-xs text-red-700">{error}</p>;
  if (!data) return <Skeleton className="h-52" />;
  const options = data.results[0].scenarios.map((s) => s.scenario);
  const cell = (d: Drivetrain, t: TireType) => data.results.find((r) => r.vehicle.drivetrain === d && r.vehicle.tireType === t)!.scenarios.find((s) => s.scenario === scenario)!;
  const status = overall(data.results.flatMap((r) => r.scenarios.filter((s) => s.scenario === scenario)));
  const any = data.results.some((r) => r.scenarios.some((s) => s.scenario === scenario && s.lower !== null));
  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs leading-snug text-slate-500">
          {label(vehicle.vehicleType)}, {vehicle.tractionDevice === "none" ? "no traction devices" : label(vehicle.tractionDevice).toLowerCase()},{" "}
          {label(vehicle.transmission).toLowerCase()}, {vehicle.speedKmh} km/h on the same route, departure and surface. Each cell gives the
          largest window value. Select a cell to use that setup.
        </p>
        <SimBadge>Model v1.0</SimBadge>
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
          <Reasons reasons={data.results[0].scenarios.find((s) => s.scenario === scenario)!.reasons.filter((r) => r.status === "outside" || r.status === "insufficient").slice(0, 4)} />
        </div>
      ) : (
        <table className="w-full table-fixed border-separate border-spacing-1 text-center">
          <caption className="sr-only">Largest window value of simulated exceedance by drivetrain and tire type</caption>
          <thead>
            <tr>
              <th className="w-12" />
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
                <th scope="row" className="text-left text-xs font-medium text-navy">{label(d)}</th>
                {TIRES.map((t) => {
                  const s = cell(d, t);
                  const text = largest(s) ?? "—";
                  const current = vehicle.drivetrain === d && vehicle.tireType === t;
                  return (
                    <td key={t} className="p-0">
                      <button
                        type="button"
                        onClick={() => onVehicle({ ...vehicle, drivetrain: d, tireType: t })}
                        aria-label={`${label(d)} with ${label(t)} tires: ${text}`}
                        aria-pressed={current}
                        className={`relative w-full rounded-lg px-0.5 py-2 text-[11.5px] font-semibold leading-tight tabular-nums transition hover:ring-2 hover:ring-primary/40 ${current ? "bg-navy text-white" : "bg-canvas text-navy"}`}
                      >
                        {text}
                        {current && <Check size={10} className="absolute right-1 top-1" />}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="text-[11px] leading-snug text-slate-400">
        Diagnostic shares of synthetic simulator trials with an exceeded vehicle limit, for comparing setups under the same assumptions. On five
        real routes the model ordered setups as the simulator did in {pct(data.simulatorCheck.orderingAgreement)} of window pairs, but single
        values were off by {(data.simulatorCheck.windowMae * 100).toFixed(0)} points on average. They are not crash probabilities, guarantees that
        the road is passable, or recommendations.
      </p>
    </div>
  );
}

export default function Compare(props: Props) {
  if (props.services.model) return <ModelCompare {...props} />;
  return <DemoCompare {...props} />;
}

function DemoCompare({ services, analysis, vehicle, onVehicle }: Props) {
  const [grid, setGrid] = useState<Grid | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!analysis || !services.estimates) return;
    let cancelled = false;
    setGrid(null);
    setError(null);
    const jobs = VEHICLE_OPTIONS.drivetrain.flatMap((d) =>
      TIRES.map(async (t) => {
        const e = await services.estimates!.estimate(analysis.features, { ...vehicle, drivetrain: d, tireType: t });
        return [key(d, t), e.value] as const;
      }),
    );
    Promise.all(jobs)
      .then((rows) => !cancelled && setGrid(Object.fromEntries(rows)))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [services, analysis, vehicle]);

  if (!services.estimates) return <p className={EMPTY}>Vehicle comparison needs an exceedance estimate.</p>;
  if (!analysis) return <p className={EMPTY}>Analyze the route first. The comparison reuses its terrain and surface conditions.</p>;

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs leading-snug text-slate-500">
          Same route, departure and conditions for the {label(vehicle.vehicleType)} with{" "}
          {vehicle.tractionDevice === "none" ? "no traction devices" : label(vehicle.tractionDevice).toLowerCase()}. Select a cell to use that setup.
        </p>
        <SimBadge>Demo heuristic</SimBadge>
      </div>
      {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
      {!grid && !error && <Skeleton className="h-52" />}
      {grid && (
        <table className="w-full table-fixed border-separate border-spacing-1 text-center">
          <caption className="sr-only">Simulated exceedance by drivetrain and tire type</caption>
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
                <th scope="row" className="text-left text-xs font-medium text-navy">{label(d)}</th>
                {TIRES.map((t) => {
                  const v = grid[key(d, t)];
                  const current = vehicle.drivetrain === d && vehicle.tireType === t;
                  const sev = severityOf(v);
                  return (
                    <td key={t} className="p-0">
                      <button
                        type="button"
                        onClick={() => onVehicle({ ...vehicle, drivetrain: d, tireType: t })}
                        aria-label={`${label(d)} with ${label(t)} tires: ${pct(v)}`}
                        aria-pressed={current}
                        className={`relative w-full rounded-lg py-2 text-[13px] font-semibold tabular-nums transition hover:ring-2 hover:ring-primary/40 ${current ? "bg-navy text-white" : "bg-canvas text-navy"}`}
                      >
                        <span className={`absolute left-1.5 top-1.5 h-1.5 w-1.5 rounded-full ${SEVERITY_CLASS[sev]}`} />
                        {pct(v)}
                        {current && <Check size={11} className="absolute right-1.5 top-1.5" />}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {grid && (
        <div className="flex gap-4 text-xs text-slate-500">
          {(["low", "moderate", "high"] as const).map((sev) => (
            <span key={sev} className="inline-flex items-center gap-1.5">
              <span className={`h-2 w-2 rounded-full ${SEVERITY_CLASS[sev]}`} />
              {label(sev)}
            </span>
          ))}
        </div>
      )}
      <p className="text-[11px] leading-snug text-slate-400">
        Values are synthetic exceedance shares from a demo formula, useful only for relative
        comparison. They are not crash probabilities or recommendations.
      </p>
    </div>
  );
}
