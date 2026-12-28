import { useMemo, useState } from "react";
import type { ForecastProvider, ModelService, SpeedMode } from "../services/types";
import type { Vehicle } from "../types";
import { useRequest } from "./useRequest";

/** The model estimate of a finished analysis. Vehicle and forecast changes reuse the analysis; only the model runs again. */
export function useModelEstimate(service: ModelService | null | undefined, analysisId: string | null, vehicle: Vehicle, provider: ForecastProvider) {
  const [attempt, setAttempt] = useState(0);
  const vehicleKey = JSON.stringify(vehicle);
  const start = useMemo(
    () => (service && analysisId ? () => service.estimate(analysisId, [JSON.parse(vehicleKey) as Vehicle], provider) : null),
    // `attempt` repeats the same request after an error.
    [service, analysisId, vehicleKey, provider, attempt],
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
