import { useMemo, useRef, useState } from "react";
import { causesOf, judgedSections, judgedWithin, type Span } from "../lib/coverage";
import type { Assumption, ForecastProvider, PhysicsService, SimCondition, SimDensity, SimProgress, SimSurface, SimulationResult } from "../services/types";
import type { Vehicle } from "../types";
import { type RouteCoverage, settled, SIMULATED_KMH } from "./useModelRequests";
import { type RequestState, useRequest } from "./useRequest";

/** What the user can change about a simulation, besides the trip's own vehicle and forecast. */
export interface SimSettings {
  mode: SimSurface["mode"];
  scenario: string;
  density: SimDensity;
  condition: SimCondition;
  depth: number;
  rho: number;
  others: Vehicle[];
}
const DEFAULTS: SimSettings = { mode: "reconstructed", scenario: "typical", density: "typical", condition: "ice", depth: 10, rho: 120, others: [] };

export interface Simulation {
  settings: SimSettings;
  set: (patch: Partial<SimSettings>) => void;
  vehicles: Vehicle[];
  surface: SimSurface;
  state: RequestState<SimulationResult>;
  progress: SimProgress | null;
  retry: () => void;
  /** Every section of the route by the first vehicle's result. */
  judged: RouteCoverage | null;
}

/** The physics simulator's result for the analysed route, which follows every change while `on`. */
export function useSimulation(service: PhysicsService | null | undefined, analysisId: string | null, vehicle: Vehicle, provider: ForecastProvider, assumptions: Assumption[], on: boolean): Simulation {
  // Settings end with the analysis they were made for.
  const [own, setOwn] = useState({ for: analysisId, settings: DEFAULTS });
  const settings = own.for === analysisId ? own.settings : DEFAULTS;
  const [progress, setProgress] = useState<SimProgress | null>(null);
  const [attempt, setAttempt] = useState(0);
  const known = useRef(new Map<string, SimulationResult>());

  const { mode, scenario, density, condition, depth, rho, others } = settings;
  const speedKmh = Math.min(SIMULATED_KMH[1], Math.max(SIMULATED_KMH[0], vehicle.speedKmh));
  const vehicles = [vehicle, ...others].map((v) => ({ ...v, speedKmh, transmission: vehicle.transmission }));
  const surface: SimSurface = mode === "reconstructed" ? { mode, scenario, provider, density } : { mode, condition, depthCm: depth, densityKgM3: rho };
  const key = JSON.stringify([analysisId, vehicles, surface, assumptions]);
  const start = useMemo(() => {
    if (!service || !analysisId || !on) return null;
    const [id, vs, s, assumed] = JSON.parse(key) as [string, Vehicle[], SimSurface, Assumption[]];
    return async (signal: AbortSignal) => {
      const before = known.current.get(key);
      if (before) return before;
      setProgress(null);
      await settled(signal);
      const result = await service.simulate(id, vs, s, (p) => !signal.aborted && setProgress(p), signal, assumed);
      known.current.set(key, result);
      return result;
    };
    // `attempt` repeats the same request after an error.
  }, [service, analysisId, on, key, attempt]);
  const state = useRequest(start);
  const found = state.status === "ready" ? state.data.stretches : null;
  const under = mode === "manual" ? condition : scenario;
  const judged = useMemo(
    () =>
      found && {
        engine: "physics" as const,
        coverage: found.coverage,
        under,
        sections: judgedSections(found.coverage, [], found),
        within: (at: Span) => judgedWithin(found.coverage, [], found, at),
        causes: causesOf(found),
        fallback: { status: "idle" as const },
        tooFast: false,
      },
    [found, under],
  );
  return { settings, set: (patch) => setOwn({ for: analysisId, settings: { ...settings, ...patch } }), vehicles, surface, state, progress, retry: () => setAttempt((n) => n + 1), judged };
}
