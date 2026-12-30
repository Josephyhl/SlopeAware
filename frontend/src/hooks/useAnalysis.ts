import { useCallback, useEffect, useRef, useState } from "react";
import type { AnalysisState } from "../components/Analysis";
import { analyzeRoute } from "../services/analysis";
import { defaultAssumptions } from "../services/surface";
import type { CustomEventInput, ForecastProvider, MaintenanceAssumptions, ModeChoice, Services } from "../services/types";
import type { Route, Vehicle } from "../types";

export const DEFAULT_VEHICLE: Vehicle = { vehicleType: "suv", drivetrain: "awd", tireType: "all_season", tractionDevice: "none", transmission: "automatic", speedKmh: 30 };

interface Trip {
  route: Route | null;
  departureUtc: number;
  /** The same departure as local time in the route's zone. */
  departure: string;
  events: CustomEventInput[];
  mode: ModeChoice;
}

/**
 * The analysis of one trip and the assumptions that only re-evaluate it: vehicle, maintenance and forecast.
 * Every request takes a number, and only the latest one may change the state.
 */
export function useAnalysis(services: Services, { route, departureUtc, departure, events, mode }: Trip) {
  const live = services.mode === "live";
  const [vehicle, setVehicle] = useState<Vehicle>(DEFAULT_VEHICLE);
  const [assumptions, setAssumptions] = useState<MaintenanceAssumptions>(defaultAssumptions(live));
  const [provider, setProvider] = useState<ForecastProvider>("open_meteo");
  const [state, setState] = useState<AnalysisState>({ status: "idle" });
  const [analyzedKey, setAnalyzedKey] = useState("");
  const request = useRef(0);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => {
    abort.current?.abort();
    request.current++;
    setState({ status: "idle" });
  }, [route?.id]);

  const inputKey = `${departure}|${JSON.stringify(events)}|${live ? `${mode.mode}${mode.lastMileKm}` : ""}`;
  const analysis = state.status === "ready" ? state.analysis : null;
  const stale = !!analysis && analyzedKey !== inputKey;

  const analyze = useCallback(async () => {
    if (!route) return;
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    const id = ++request.current;
    setState({ status: "loading", progress: live ? { status: "queued", stage: "queued", progress: 0 } : null });
    try {
      const bundle = await services.data.prepare(
        route,
        new Date(departureUtc).toISOString(),
        live ? events : [],
        (p) => id === request.current && setState({ status: "loading", progress: p }),
        controller.signal,
        live ? mode : undefined,
      );
      const next = await analyzeRoute(bundle, route, departure, vehicle, assumptions, provider, services.estimates);
      if (id !== request.current) return;
      setAnalyzedKey(inputKey);
      setState({ status: "ready", analysis: next, stale: false });
    } catch (e) {
      if (id !== request.current) return;
      const error = e as Error;
      setState({ status: "error", message: error.name === "AbortError" ? "Analysis cancelled." : error.message });
    }
  }, [services, live, route, departureUtc, departure, events, mode, inputKey, vehicle, assumptions, provider]);

  // Surface assumptions only change the estimate, so recompute from the same bundle without a loading state.
  const resurface = useCallback(
    (a: MaintenanceAssumptions, p: ForecastProvider) => {
      setAssumptions(a);
      setProvider(p);
      if (!analysis) return;
      const id = ++request.current;
      analyzeRoute(analysis.bundle, analysis.route, analysis.departure, analysis.vehicle, a, p, services.estimates)
        .then((next) => id === request.current && setState({ status: "ready", analysis: next, stale: false }))
        .catch((e: Error) => id === request.current && setState({ status: "error", message: e.message }));
    },
    [services, analysis],
  );

  const changeVehicle = useCallback(
    (v: Vehicle) => {
      setVehicle(v);
      if (!analysis) return;
      if (!services.estimates) {
        setState({ status: "ready", analysis: { ...analysis, vehicle: v }, stale: false });
        return;
      }
      const id = ++request.current;
      services.estimates
        .estimate(analysis.features, v)
        .then((estimate) => id === request.current && setState({ status: "ready", analysis: { ...analysis, vehicle: v, estimate }, stale: false }))
        .catch((e: Error) => id === request.current && setState({ status: "error", message: e.message }));
    },
    [services, analysis],
  );

  return {
    state: state.status === "ready" ? { ...state, stale } : state,
    analysis,
    stale,
    vehicle,
    changeVehicle,
    provider,
    changeProvider: (p: ForecastProvider) => resurface(assumptions, p),
    changeAssumptions: (a: MaintenanceAssumptions) => resurface(a, provider),
    analyze,
    cancel: () => abort.current?.abort(),
  };
}
