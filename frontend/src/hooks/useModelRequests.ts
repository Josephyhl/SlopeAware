import { useMemo, useRef, useState } from "react";
import { coverageScenario, judgedSections, judgedWithin, rejectionCauses, type Span } from "../lib/coverage";
import type { Assumption, Fallback, ForecastProvider, ModelEstimate, ModelService, PhysicsService, SpeedMode } from "../services/types";
import type { Vehicle } from "../types";
import { useRequest } from "./useRequest";

/** The model estimate of a finished analysis. Vehicle and forecast changes reuse the analysis; only the model runs again. */
export function useModelEstimate(service: ModelService | null | undefined, analysisId: string | null, vehicle: Vehicle, provider: ForecastProvider, assumptions: Assumption[]) {
  const [attempt, setAttempt] = useState(0);
  const vehicleKey = JSON.stringify(vehicle);
  const start = useMemo(
    () => (service && analysisId ? () => service.estimate(analysisId, [JSON.parse(vehicleKey) as Vehicle], provider, assumptions) : null),
    // `attempt` repeats the same request after an error.
    [service, analysisId, vehicleKey, provider, assumptions, attempt],
  );
  return { model: useRequest(start), retryModel: () => setAttempt((n) => n + 1) };
}

/** The geometry-adjusted speed along the route, requested only while that mode is shown. */
export function useSpeedProfile(service: ModelService | null | undefined, analysisId: string | null, cruiseKmh: number, mode: SpeedMode) {
  const start = useMemo(() => {
    const fetchSpeed = service?.speedProfile;
    return fetchSpeed && analysisId && mode === "dynamic" ? () => fetchSpeed(analysisId, cruiseKmh) : null;
  }, [service, analysisId, cruiseKmh, mode]);
  return useRequest(start);
}

/** The simulator's speed range in km/h; it omits air drag above it. */
export const SIMULATED_KMH = [5, 60] as const;
/** Settings that change quickly, such as a dragged slider, start one simulation and not many. */
const SETTLE_MS = 600;

const settled = (signal: AbortSignal) => new Promise<void>((resolve) => {
  const timer = setTimeout(resolve, SETTLE_MS);
  signal.addEventListener("abort", () => clearTimeout(timer));
});

/**
 * How each section of the analysed route is judged: by the model where it applies, elsewhere by
 * the physics simulator, which starts by itself once the model has answered.
 */
export function useRouteCoverage(service: PhysicsService | null | undefined, analysisId: string | null, vehicle: Vehicle, provider: ForecastProvider, assumptions: Assumption[], estimate: ModelEstimate | null) {
  const known = useRef(new Map<string, Fallback>());
  const [completeKey, setCompleteKey] = useState("");
  const scenario = useMemo(() => coverageScenario(estimate), [estimate]);
  const key = JSON.stringify([analysisId, vehicle, scenario?.scenario, provider, assumptions]);
  const complete = completeKey === key;
  const missing = !!scenario?.windowValues.some((w) => w.value === null);
  const tooFast = vehicle.speedKmh < SIMULATED_KMH[0] || vehicle.speedKmh > SIMULATED_KMH[1];
  const start = useMemo(() => {
    const run = service?.withoutEstimate;
    if (!run || !missing || tooFast) return null;
    const [id, v, name, source, assumed] = JSON.parse(key) as [string, Vehicle, string, ForecastProvider, Assumption[]];
    return async (signal: AbortSignal) => {
      const before = known.current.get(`${key}${complete}`);
      if (before) return before;
      await settled(signal);
      const result = await run(id, v, name, source, assumed, complete, signal);
      known.current.set(`${key}${complete}`, result);
      return result;
    };
  }, [service, key, missing, tooFast, complete]);
  const fallback = useRequest(start);
  const found = fallback.status === "ready" ? fallback.data : null;
  return useMemo(() => {
    const coverage = found?.coverage ?? scenario?.coverage ?? null;
    if (!scenario || !coverage) return null;
    return {
      coverage,
      scenario: scenario.scenario,
      sections: judgedSections(coverage, scenario.windowValues, found),
      within: (at: Span) => judgedWithin(coverage, scenario.windowValues, found, at),
      causes: rejectionCauses(coverage, scenario.windowValues),
      fallback,
      notRun: found?.notRun ?? null,
      tooFast: missing && tooFast,
      simulateAll: () => setCompleteKey(key),
    };
  }, [scenario, found, fallback, missing, tooFast, key]);
}
export type RouteCoverage = NonNullable<ReturnType<typeof useRouteCoverage>>;
