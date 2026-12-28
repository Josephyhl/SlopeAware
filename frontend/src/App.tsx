import { BarChart3, Navigation } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { coverageGaps, modelCoverage } from "./lib/coverage";
import { sliceLine } from "./lib/geo";
import { AnalysisBody, type AnalysisState, type ModelState, RouteHeader } from "./components/Analysis";
import Compare from "./components/Compare";
import PhysicsPanel from "./components/Physics";
import DataSources from "./components/DataSources";
import Planner from "./components/Planner";
import Profile, { type Metric, type SpeedState } from "./components/Profile";
import SegmentCard from "./components/SegmentCard";
import { Segmented, SimBadge } from "./components/ui";
import { formatLocal, utcToZonedInput, zonedToUtc } from "./lib/time";
import { useMediaQuery } from "./hooks/useMediaQuery";
import RouteMap from "./map/RouteMap";
import { analyzeRoute } from "./services/analysis";
import { DEFAULT_ASSUMPTIONS } from "./services/surface";
import type { CustomEventInput, ForecastProvider, MaintenanceAssumptions, ModeChoice, Services, SimVehicleResult, SpeedMode } from "./services/types";
import { DEFAULT_DEPARTURE, STOWE_TZ } from "./services/weather";
import type { LonLat, Place, Route, Vehicle } from "./types";
import { duration, km } from "./lib/format";

type Tab = "plan" | "compare";
const TABS: { id: Tab; label: string; icon: ReactNode }[] = [
  { id: "plan", label: "Plan", icon: <Navigation size={14} /> },
  { id: "compare", label: "Compare", icon: <BarChart3 size={14} /> },
];

export const DEFAULT_VEHICLE: Vehicle = { vehicleType: "suv", drivetrain: "awd", tireType: "all_season", tractionDevice: "none", transmission: "automatic", speedKmh: 30 };

function Logo() {
  return (
    <div className="flex items-center gap-2">
      <svg viewBox="0 0 32 32" className="h-7 w-7" aria-hidden>
        <rect width="32" height="32" rx="8" fill="#2563EB" />
        <path d="M5 24 L13 12 L18 18 L21 14 L27 24 Z" fill="#fff" />
      </svg>
      <span className="text-[15px] font-semibold tracking-tight text-navy">SlopeAware</span>
    </div>
  );
}

const HOUR = 3600_000;
const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

function ModeSwitch({ mode, onMode }: { mode: Services["mode"]; onMode?: (m: Services["mode"]) => void }) {
  if (!onMode) return mode === "demo" ? <SimBadge>Offline demo</SimBadge> : null;
  return (
    <Segmented
      label="Data mode"
      value={mode}
      onChange={onMode}
      activeClass={mode === "demo" ? "bg-amber-100 text-amber-800" : "bg-white text-primary shadow-sm"}
      options={[
        { value: "live", label: "Live", title: "Real data from the local backend" },
        { value: "demo", label: "Offline demo", title: "Saved Stowe study, no network" },
      ]}
    />
  );
}

function RouteChoices({ routes, index, onIndex }: { routes: Route[]; index: number; onIndex: (i: number) => void }) {
  if (routes.length < 2) return null;
  return (
    <div role="radiogroup" aria-label="Route alternatives" className="flex gap-1.5 overflow-x-auto">
      {routes.map((r, i) => (
        <button
          key={r.id}
          type="button"
          role="radio"
          aria-checked={i === index}
          onClick={() => onIndex(i)}
          className={`shrink-0 rounded-xl px-3 py-1.5 text-left text-xs ring-1 transition ${i === index ? "bg-ice text-primary ring-primary/40" : "bg-white text-slate-600 ring-slate-200 hover:bg-canvas"}`}
        >
          <span className="font-semibold">Route {i + 1}</span> · {km(r.osrmDistanceM)} · {duration(r.osrmDurationS)}
        </button>
      ))}
    </div>
  );
}

function Nav({ tab, onTab }: { tab: Tab; onTab: (t: Tab) => void }) {
  return (
    <nav aria-label="Sections" className="flex rounded-xl bg-canvas p-0.5 ring-1 ring-slate-200/70">
      {TABS.map((t) => (
        <button
          key={t.id}
          type="button"
          aria-current={tab === t.id ? "page" : undefined}
          onClick={() => onTab(t.id)}
          className={`flex flex-1 items-center justify-center gap-1.5 rounded-[10px] px-3 py-1.5 text-[13px] font-medium transition ${tab === t.id ? "bg-white text-navy shadow-sm" : "text-slate-500 hover:text-navy"}`}
        >
          {t.icon}
          {t.label}
        </button>
      ))}
    </nav>
  );
}

export default function App({ services, onMode }: { services: Services; onMode?: (m: Services["mode"]) => void }) {
  const places = services.routes.places();
  const live = services.mode === "live";
  const desktop = useMediaQuery("(min-width: 768px)");
  const [tab, setTab] = useState<Tab>("plan");
  const [origin, setOrigin] = useState<Place | null>(places[0] ?? null);
  const [destination, setDestination] = useState<Place | null>(places[1] ?? null);
  const [departureUtc, setDepartureUtc] = useState(() => (live ? Math.ceil(Date.now() / HOUR) * HOUR : zonedToUtc(DEFAULT_DEPARTURE, STOWE_TZ)));
  const [vehicle, setVehicle] = useState<Vehicle>(DEFAULT_VEHICLE);
  const [events, setEvents] = useState<CustomEventInput[]>([]);
  const [mode, setMode] = useState<ModeChoice>({ mode: "full", lastMileKm: 5 });
  const [assumptions, setAssumptions] = useState<MaintenanceAssumptions>(DEFAULT_ASSUMPTIONS);
  const [provider, setProvider] = useState<ForecastProvider>("open_meteo");
  const [routes, setRoutes] = useState<Route[]>([]);
  const [routeIndex, setRouteIndex] = useState(0);
  const [routeError, setRouteError] = useState<string | null>(null);
  const [routeLoading, setRouteLoading] = useState(false);
  const [state, setState] = useState<AnalysisState>({ status: "idle" });
  const [model, setModel] = useState<ModelState>({ status: "idle" });
  const [engine, setEngine] = useState<"ml" | "physics">("ml");
  const [physicsResult, setPhysicsResult] = useState<SimVehicleResult | null>(null);
  const [modelRetry, setModelRetry] = useState(0);
  const [analyzedKey, setAnalyzedKey] = useState("");
  const [hoverDistance, setHoverDistance] = useState<number | null>(null);
  const [selectedSegment, setSelectedSegment] = useState<number | null>(null);
  const [focus, setFocus] = useState<{ coordinates: LonLat[]; nonce: number } | null>(null);
  const [metric, setMetric] = useState<Metric>("elevation");
  const [speedMode, setSpeedMode] = useState<SpeedMode>("constant");
  const [speed, setSpeed] = useState<SpeedState>({ status: "idle" });
  const [profileOpen, setProfileOpen] = useState(true);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [mapCenter, setMapCenter] = useState<LonLat | null>(null);
  const request = useRef(0);
  const abort = useRef<AbortController | null>(null);

  const route = routes[routeIndex] ?? null;
  const zone = route?.timeZone ?? (live ? browserZone() : STOWE_TZ);
  const departure = utcToZonedInput(departureUtc, zone);
  const range = services.data.window(route);

  useEffect(() => {
    setRouteError(null);
    setRoutes([]);
    setRouteIndex(0);
    if (!origin || !destination || origin.id === destination.id) return;
    let cancelled = false;
    setRouteLoading(true);
    services.routes
      .getRoutes(origin, destination)
      .then((r) => !cancelled && setRoutes(r))
      .catch((e: Error) => !cancelled && setRouteError(e.message))
      .finally(() => !cancelled && setRouteLoading(false));
    return () => {
      cancelled = true;
    };
  }, [services, origin, destination]);

  useEffect(() => {
    abort.current?.abort();
    request.current++;
    setState({ status: "idle" });
    setSelectedSegment(null);
    setHoverDistance(null);
  }, [route?.id]);

  const inputKey = `${departure}|${JSON.stringify(events)}|${live ? `${mode.mode}${mode.lastMileKm}` : ""}`;
  const analysis = state.status === "ready" ? state.analysis : null;
  const stale = !!analysis && analyzedKey !== inputKey;
  const analysisId = analysis?.bundle.analysisId ?? null;
  const vehicleKey = JSON.stringify(vehicle);

  // Vehicle and forecast changes reuse the finished analysis; only the model runs again.
  useEffect(() => {
    if (!services.model || !analysisId) {
      setModel({ status: "idle" });
      return;
    }
    let cancelled = false;
    setModel({ status: "loading" });
    services.model
      .estimate(analysisId, [JSON.parse(vehicleKey) as Vehicle], provider)
      .then((data) => !cancelled && setModel({ status: "ready", data }))
      .catch((e: Error) => !cancelled && setModel({ status: "error", message: e.message }));
    return () => {
      cancelled = true;
    };
  }, [services, analysisId, vehicleKey, provider, modelRetry]);

  const cruiseKmh = vehicle.speedKmh;
  useEffect(() => {
    const fetchSpeed = services.model?.speedProfile;
    if (!fetchSpeed || !analysisId || speedMode !== "dynamic") {
      setSpeed({ status: "idle" });
      return;
    }
    let cancelled = false;
    setSpeed({ status: "loading" });
    fetchSpeed(analysisId, cruiseKmh)
      .then((data) => !cancelled && setSpeed({ status: "ready", data }))
      .catch((e: Error) => !cancelled && setSpeed({ status: "error", message: e.message }));
    return () => {
      cancelled = true;
    };
  }, [services, analysisId, cruiseKmh, speedMode]);
  const speedProps = { cruiseKmh, speed: services.model?.speedProfile ? speed : undefined, speedMode, onSpeedMode: setSpeedMode };

  const analyze = useCallback(async () => {
    if (!route) return;
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    const id = ++request.current;
    setState({ status: "loading", progress: live ? { status: "queued", stage: "queued", progress: 0 } : null });
    setSelectedSegment(null);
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

  const swap = () => {
    setOrigin(destination);
    setDestination(origin);
  };

  const blockedHint = !origin || !destination;
  const blockedReason = useMemo(() => {
    const pick = live ? "start typing an address and pick a suggestion" : "choose one from the list";
    if (!origin && !destination) return `Choose an origin and a destination: ${pick}.`;
    if (!origin) return `Choose an origin: ${pick}.`;
    if (!destination) return `Choose a destination: ${pick}.`;
    if (origin.id === destination.id) return "Origin and destination are the same place.";
    if (routeError) return routeError;
    if (route?.limitReason) return route.limitReason;
    if (departureUtc < range.minUtc || departureUtc > range.maxUtc)
      return `Departures from ${formatLocal(range.minUtc, zone)} to ${formatLocal(range.maxUtc, zone)} are available. ${range.note}`;
    return null;
  }, [live, origin, destination, routeError, route, departureUtc, range, zone]);

  const segments = analysis && !stale ? analysis.segments : null;
  const selected = segments?.find((s) => s.id === selectedSegment) ?? null;
  const selectFromList = (id: number) => {
    const seg = analysis?.segments.find((s) => s.id === id);
    setSelectedSegment(id);
    if (seg) setFocus({ coordinates: seg.coordinates, nonce: Date.now() });
    if (!desktop) setSheetOpen(false);
  };

  const focusRange = (startM: number, endM: number) => {
    if (!route) return;
    setFocus({ coordinates: sliceLine(route.coordinates, route.distanceAlongM, startM, endM), nonce: Date.now() });
    if (!desktop) setSheetOpen(false);
  };
  const physicsOn = engine === "physics" && !!services.physics;
  const mlGaps = useMemo(() => (analysis && !stale ? coverageGaps(analysis, modelCoverage(model.status === "ready" ? model.data : null)) : null), [analysis, stale, model]);
  const physicsGaps = useMemo(
    () => (physicsResult && !stale ? physicsResult.coverage.sections.filter((s) => s.status === "unsupported").map((s) => ({ startM: s.startM, endM: s.endM, label: s.reasons[0] ?? "Not simulated" })) : null),
    [physicsResult, stale],
  );
  const gaps = physicsOn ? physicsGaps : mlGaps;
  const hotspots = physicsOn && physicsResult && !stale ? physicsResult.critical : null;
  const engineSwitch =
    services.physics && analysisId ? (
      <Segmented
        label="Analysis model"
        stretch
        size="md"
        value={engine}
        onChange={setEngine}
        options={[
          { value: "ml", label: "ML model" },
          {
            value: "physics",
            label: (
              <>
                Physics simulator <span className="rounded-full bg-amber-50 px-1.5 text-[10px] font-medium text-amber-800 ring-1 ring-amber-200">Experimental</span>
              </>
            ),
          },
        ]}
      />
    ) : undefined;
  // Kept mounted while the ML model is shown, so its settings and results survive a switch.
  const physicsPanel =
    services.physics && analysisId && !stale ? (
      <div hidden={!physicsOn}>
        <PhysicsPanel key={analysisId} service={services.physics} analysisId={analysisId} vehicle={vehicle} provider={provider} customEvents={events.length > 0} onResult={setPhysicsResult} onFocusRange={focusRange} />
      </div>
    ) : undefined;

  const planContent = (
    <div className="space-y-5">
      <Planner
        places={places}
        search={services.routes.search}
        suggest={services.routes.suggest}
        mapCenter={mapCenter}
        origin={origin}
        destination={destination}
        departure={departure}
        departureMin={utcToZonedInput(range.minUtc, zone)}
        departureMax={utcToZonedInput(range.maxUtc, zone)}
        timeZone={zone}
        vehicle={vehicle}
        modelInputs={!!services.model}
        events={live ? events : null}
        mode={live ? mode : undefined}
        onMode={setMode}
        routeKm={route ? route.osrmDistanceM / 1000 : null}
        busy={state.status === "loading" || routeLoading}
        blockedReason={blockedReason}
        blockedHint={blockedHint}
        onOrigin={setOrigin}
        onDestination={setDestination}
        onSwap={swap}
        onDeparture={(v) => setDepartureUtc(zonedToUtc(v, zone))}
        onVehicle={changeVehicle}
        onEvents={setEvents}
        onAnalyze={() => void analyze()}
      />
      {routeLoading && <p className="text-xs text-slate-500">Finding driving routes…</p>}
      <RouteChoices routes={routes} index={routeIndex} onIndex={setRouteIndex} />
      {route && <RouteHeader route={route} />}
      {!desktop && analysis && (
        <div className={`${metric === "speed" ? "h-72" : "h-56"} rounded-2xl ring-1 ring-slate-200/80`}>
          <Profile profile={analysis.profile} segments={segments} structures={analysis.terrain.structures} selectedSegment={selectedSegment} metric={metric} hoverDistance={hoverDistance} onMetric={setMetric} onHoverDistance={setHoverDistance} {...speedProps} />
        </div>
      )}
      {route && <AnalysisBody state={state.status === "ready" ? { ...state, stale } : state} onSelectSegment={selectFromList} onRetry={() => void analyze()} onCancel={() => abort.current?.abort()} withEstimate={!!services.estimates || !!services.model} model={services.model && !physicsOn ? model : undefined} engineSwitch={engineSwitch} physics={physicsPanel} speedMode={speedMode} onRetryModel={() => setModelRetry((n) => n + 1)} onAssumptions={(a) => resurface(a, provider)} onProvider={(p) => resurface(assumptions, p)} onFocusRange={focusRange} sources={<DataSources route={route} analysis={analysis} mode={services.mode} />} />}
    </div>
  );
  const content =
    tab === "plan" ? planContent : <Compare services={services} analysis={stale ? null : analysis} vehicle={vehicle} provider={provider} onVehicle={changeVehicle} />;

  const padding = desktop
    ? { top: 60, right: 80, bottom: profileOpen ? 300 : 110, left: 440 }
    : { top: segments ? 250 : 80, right: 60, bottom: sheetOpen ? 120 : 310, left: 40 };
  const attributionBottom = desktop ? (profileOpen ? 248 : 62) : 0;

  return (
    <div className="relative h-full w-full overflow-hidden">
      <RouteMap
        route={route}
        segments={segments}
        road={segments && analysis ? analysis.road : null}
        profile={segments && analysis ? analysis.profile : null}
        legend={desktop ? { bottom: profileOpen ? 260 : 74, left: 428 } : { top: 96, left: 12 }}
        selectedSegment={selectedSegment}
        hoverDistance={hoverDistance}
        focus={focus}
        padding={padding}
        attributionBottom={attributionBottom}
        onHoverDistance={setHoverDistance}
        onSelectSegment={setSelectedSegment}
        demand={!!services.estimates}
        gaps={gaps}
        gapLabel={physicsOn ? "Not simulated" : undefined}
        hotspots={hotspots}
        onView={setMapCenter}
      />

      {desktop ? (
        <>
          <aside className="absolute z-10 bottom-4 left-4 top-4 flex w-[396px] flex-col overflow-hidden rounded-3xl bg-white shadow-panel">
            <div className="space-y-3 px-5 pb-3 pt-4">
              <div className="flex items-center justify-between">
                <Logo />
                <ModeSwitch mode={services.mode} onMode={onMode} />
              </div>
              <Nav tab={tab} onTab={setTab} />
            </div>
            <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-5 pb-5 pt-1">{content}</div>
          </aside>
          <div className={`absolute z-10 bottom-4 left-[428px] right-4 rounded-2xl bg-white shadow-panel transition-[height] duration-200 ${profileOpen ? "h-[232px]" : "h-[46px]"}`}>
            <Profile
              profile={analysis?.profile ?? null}
              segments={segments}
              structures={analysis?.terrain.structures}
              selectedSegment={selectedSegment}
              metric={metric}
              hoverDistance={hoverDistance}
              onMetric={setMetric}
              onHoverDistance={setHoverDistance}
              loading={state.status === "loading"}
              {...speedProps}
              collapsible={{ open: profileOpen, onToggle: () => setProfileOpen(!profileOpen) }}
            />
          </div>
          {selected && (
            <div className="absolute z-20 right-[72px] top-4">
              <SegmentCard segment={selected} onClose={() => setSelectedSegment(null)} />
            </div>
          )}
        </>
      ) : (
        <>
          <div className="absolute z-10 left-3 top-3 flex items-center gap-2 rounded-2xl bg-white/95 px-3 py-2 shadow-float backdrop-blur">
            <Logo />
            <ModeSwitch mode={services.mode} onMode={onMode} />
          </div>
          {selected && (
            <div className="absolute z-20 left-3 top-16">
              <SegmentCard segment={selected} onClose={() => setSelectedSegment(null)} />
            </div>
          )}
          <section
            aria-label="Route panel"
            className={`absolute z-20 inset-x-0 bottom-0 flex flex-col rounded-t-3xl bg-white shadow-panel transition-[height] duration-300 ${sheetOpen ? "h-[86%]" : "h-[300px]"}`}
          >
            <button type="button" onClick={() => setSheetOpen(!sheetOpen)} aria-expanded={sheetOpen} aria-label={sheetOpen ? "Collapse panel" : "Expand panel"} className="flex justify-center pb-1 pt-2.5">
              <span className="h-1.5 w-10 rounded-full bg-slate-300" />
            </button>
            <div className="px-4 pb-3">
              <Nav
                tab={tab}
                onTab={(t) => {
                  setTab(t);
                  setSheetOpen(true);
                }}
              />
            </div>
            <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-4 pb-[max(1rem,env(safe-area-inset-bottom))]">{content}</div>
          </section>
        </>
      )}
    </div>
  );
}
