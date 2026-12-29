import { Calculator } from "lucide-react";
import { useMemo, useState } from "react";
import { useRequest } from "../../hooks/useRequest";
import { km, label, pct, share } from "../../lib/format";
import type { Assumption } from "../../services/types";
import type { Vehicle } from "../../types";
import { ExcludedList, overall, scenarioLabel, STATUS_LABEL, StatusPill, worst } from "../ModelCard";
import { VEHICLE_OPTIONS } from "../Planner";
import { Disclosure, Select, SimBadge, Skeleton } from "../ui";
import { type CompareProps, EMPTY, Helps, Meaning, type Option, points, same, SetupGrid, setupWords, SideBySide, TIRES, usePick } from "./setups";

const NONE: Assumption[] = [];

/** One batch request to the frozen model; terrain, weather and surface come from the finished analysis. */
export default function ModelCompare({ services, analysis, vehicle, provider = "open_meteo", assumptions = NONE, onVehicle }: CompareProps) {
  const [scenario, setScenario] = useState("none");
  const [picked, setPicked] = usePick(vehicle);
  const id = analysis?.bundle.analysisId ?? null;
  const base = JSON.stringify({ ...vehicle, drivetrain: null, tireType: null });

  const service = services.model;
  const start = useMemo(() => {
    if (!id || !service) return null;
    const v = JSON.parse(base) as Vehicle;
    const vehicles = VEHICLE_OPTIONS.drivetrain.flatMap((d) => TIRES.map((t) => ({ ...v, drivetrain: d, tireType: t })));
    return () => service.estimate(id, vehicles, provider, assumptions);
  }, [service, id, base, provider, assumptions]);
  const request = useRequest(start);

  if (!analysis || !id) return <p className={EMPTY}>Analyze the route first. The comparison reuses its terrain, weather and surface.</p>;
  if (request.status === "error")
    return (
      <p role="alert" className="text-xs text-red-700">
        {request.message}
      </p>
    );
  if (request.status !== "ready") return <Skeleton className="h-52" />;
  const { data } = request;

  const options = data.results[0].scenarios.map((s) => s.scenario);
  // Every value covers the same road: the windows where all setups have one.
  const common = data.comparison.find((c) => c.scenario === scenario);
  const find = (v: Vehicle) => common?.values[data.results.findIndex((r) => r.vehicle.drivetrain === v.drivetrain && r.vehicle.tireType === v.tireType)] ?? null;
  const any = !!common?.values.length;
  const status = any ? worst(common.values.map((s) => s.status)) : overall(data.results.flatMap((r) => r.scenarios.filter((s) => s.scenario === scenario)));
  const option = (v: Vehicle): Option | null => {
    const s = find(v);
    return s && { vehicle: v, value: s.lower };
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
  const sum = (s: { upper: number } | null) => (s ? pct(s.upper) : "—");

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs leading-snug text-slate-500">
          Same route, departure and surface. Your setup: {label(vehicle.vehicleType)}, {setupWords(vehicle)},{" "}
          {label(vehicle.transmission).toLowerCase()}, {vehicle.speedKmh} km/h.
          {assumptions.length > 0 && ` Your ${assumptions.length} assumption${assumptions.length > 1 ? "s" : ""} about the road apply to every setup.`}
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
          <p>
            There is no stretch where the model has a value for every setup. The physics simulator under Plan can compare up to four vehicles where it has
            friction data.
          </p>
          {common && <ExcludedList excluded={common.excluded} />}
        </div>
      ) : (
        <>
          {common.excluded.length > 0 && (
            <details className="rounded-xl bg-amber-50 px-3 py-2 text-xs leading-snug text-amber-900 ring-1 ring-amber-200">
              <summary className="cursor-pointer">
                Compared on {share(common.comparedShare)} of the route ({km(common.comparedM)}), where every setup has a value. The other{" "}
                {km(common.excluded.reduce((m, x) => m + x.endM - x.startM, 0))} are left out; setups can differ there too.
              </summary>
              <ExcludedList excluded={common.excluded} />
            </details>
          )}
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
