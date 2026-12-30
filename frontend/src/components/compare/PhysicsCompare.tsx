import { useMemo, useState } from "react";
import { settled } from "../../hooks/useModelRequests";
import type { Simulation } from "../../hooks/useSimulation";
import { useRequest } from "../../hooks/useRequest";
import { km, label, rateText, share } from "../../lib/format";
import type { Assumption, SimProgress, SimSurface } from "../../services/types";
import type { Vehicle } from "../../types";
import { NO_ASSUMPTIONS } from "../Assumptions";
import { ExcludedList, underLabel } from "../ModelCard";
import { Progress, SCENARIOS } from "../Physics";
import { Segmented, SimBadge } from "../ui";
import { type CompareProps, EMPTY, MaintenanceSelect, Meaning, SetupComparison, setups, setupWords } from "./setups";

/** Every setup in the physics simulator, on the surface chosen under Plan. */
export default function PhysicsCompare({ services, analysis, vehicle, assumptions = NO_ASSUMPTIONS, onVehicle, sim }: CompareProps & { sim: Simulation }) {
  const [metric, setMetric] = useState<"rate" | "length">("rate");
  const [progress, setProgress] = useState<SimProgress | null>(null);
  const id = analysis?.bundle.analysisId ?? null;
  const key = JSON.stringify([setups(sim.vehicles[0]), sim.surface, assumptions]);
  const service = services.physics;
  const start = useMemo(() => {
    if (!id || !service) return null;
    const [vehicles, surface, assumed] = JSON.parse(key) as [Vehicle[], SimSurface, Assumption[]];
    return async (signal: AbortSignal) => {
      setProgress(null);
      await settled(signal);
      return service.simulate(id, vehicles, surface, (p) => !signal.aborted && setProgress(p), signal, assumed);
    };
  }, [service, id, key]);
  const request = useRequest(start);

  if (!analysis || !id) return <p className={EMPTY}>Analyze the route first. The comparison reuses its terrain, weather and surface.</p>;
  const result = request.status === "ready" ? request.data : null;
  const find = (v: Vehicle | null) => (v && result?.results.find((r) => r.vehicle.drivetrain === v.drivetrain && r.vehicle.tireType === v.tireType)) || null;
  const length = (v: Vehicle | null) => {
    const l = find(v)?.length;
    return l ? km(l.exceededM) : "—";
  };
  const shared = result?.results[0].coverage;
  const { settings, set } = sim;

  return (
    <>
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs leading-snug text-slate-500">
          Same route, departure and surface. Your setup: {label(vehicle.vehicleType)}, {setupWords(vehicle)}, {vehicle.speedKmh} km/h.
        </p>
        <div className="flex shrink-0 items-center gap-1.5">
          <SimBadge>Physics simulator</SimBadge>
          <Meaning>
            Tire grip, snow drag and red lights are only known as ranges. The value is the share of these cases in which this setup exceeds a vehicle limit
            somewhere on the route. Lower is better. It compares setups under the same assumptions and is not a crash chance.
          </Meaning>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {settings.mode === "manual" ? (
          <p className="text-xs text-slate-500">Surface chosen under Plan: {underLabel(settings.condition)}</p>
        ) : (
          <MaintenanceSelect value={settings.scenario} options={[...new Set([...SCENARIOS, settings.scenario])]} onChange={(scenario) => set({ scenario })} />
        )}
        <Segmented
          label="Compared by"
          value={metric}
          onChange={setMetric}
          options={[
            { value: "rate", label: "Any limit", title: "Share of cases over a limit anywhere on the route" },
            { value: "length", label: "Length", title: "Expected share of the road over a limit" },
          ]}
        />
      </div>
      {request.status === "loading" && <Progress progress={progress} />}
      {request.status === "error" && (
        <p role="alert" className="text-xs text-red-700">
          {request.message}
        </p>
      )}
      {shared && shared.share === 0 && <p className={EMPTY}>No comparison: there is no stretch where every setup can be simulated.</p>}
      {shared && shared.share > 0 && (
        <>
          {shared.share < 0.999 && (
            <details className="rounded-xl bg-amber-50 px-3 py-2 text-xs leading-snug text-amber-900 ring-1 ring-amber-200">
              <summary className="cursor-pointer">Compared on {share(shared.share)} of the route, where every setup can be simulated.</summary>
              <ExcludedList excluded={shared.sections.filter((s) => s.status === "unsupported")} />
            </details>
          )}
          <SetupComparison
            vehicle={vehicle}
            value={(v) => (metric === "rate" ? find(v)?.route.route?.rate : find(v)?.length?.share) ?? null}
            onVehicle={onVehicle}
            rows={(picked) => [
              { name: "Traction", mine: rateText(find(vehicle)?.route.traction), theirs: rateText(find(picked)?.route.traction) },
              { name: "Braking", mine: rateText(find(vehicle)?.route.braking), theirs: rateText(find(picked)?.route.braking) },
              { name: "Length over a limit", mine: length(vehicle), theirs: length(picked) },
            ]}
          />
        </>
      )}
      <p className="text-[11px] leading-snug text-slate-400">Not crash probabilities, guarantees that the road is passable, or recommendations.</p>
    </>
  );
}
