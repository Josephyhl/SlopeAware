import { useMemo, useState } from "react";
import { AnalysisBody, RouteHeader } from "./components/Analysis";
import Compare from "./components/compare/Compare";
import DataSources from "./components/DataSources";
import EngineSwitch, { type Engine } from "./components/EngineSwitch";
import type { Tab } from "./components/Header";
import { DesktopLayout, MobileLayout } from "./components/Layout";
import PhysicsPanel from "./components/Physics";
import Planner from "./components/Planner";
import Profile, { type Metric } from "./components/Profile";
import RouteChoices from "./components/RouteChoices";
import SegmentCard from "./components/SegmentCard";
import { useAnalysis } from "./hooks/useAnalysis";
import { useMediaQuery } from "./hooks/useMediaQuery";
import { useModelEstimate, useSpeedProfile } from "./hooks/useModelRequests";
import { useRoutePlanning } from "./hooks/useRoutePlanning";
import { useRouteSelection } from "./hooks/useRouteSelection";
import { coverageGaps, modelCoverage } from "./lib/coverage";
import { blockedReason } from "./lib/planning";
import { utcToZonedInput, zonedToUtc } from "./lib/time";
import RouteMap from "./map/RouteMap";
import type { CustomEventInput, ModeChoice, Services, SimVehicleResult, SpeedMode } from "./services/types";
import { DEFAULT_DEPARTURE, STOWE_TZ } from "./services/weather";
import type { LonLat } from "./types";

const HOUR = 3600_000;
const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

export default function App({ services, onMode }: { services: Services; onMode?: (m: Services["mode"]) => void }) {
  const live = services.mode === "live";
  const desktop = useMediaQuery("(min-width: 768px)");
  const [tab, setTab] = useState<Tab>("plan");
  const [departureUtc, setDepartureUtc] = useState(() => (live ? Math.ceil(Date.now() / HOUR) * HOUR : zonedToUtc(DEFAULT_DEPARTURE, STOWE_TZ)));
  const [events, setEvents] = useState<CustomEventInput[]>([]);
  const [mode, setMode] = useState<ModeChoice>({ mode: "full", lastMileKm: 5 });
  const [engine, setEngine] = useState<Engine>("ml");
  const [physicsResult, setPhysicsResult] = useState<SimVehicleResult | null>(null);
  const [metric, setMetric] = useState<Metric>("elevation");
  const [speedMode, setSpeedMode] = useState<SpeedMode>("constant");
  const [profileOpen, setProfileOpen] = useState(true);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [mapCenter, setMapCenter] = useState<LonLat | null>(null);

  const plan = useRoutePlanning(services);
  const { origin, destination, route } = plan;
  const zone = route?.timeZone ?? (live ? browserZone() : STOWE_TZ);
  const departure = utcToZonedInput(departureUtc, zone);
  const range = services.data.window(route);

  const study = useAnalysis(services, { route, departureUtc, departure, events, mode });
  const { state, analysis, stale, vehicle, provider } = study;
  const analysisId = analysis?.bundle.analysisId ?? null;
  const { model, retryModel } = useModelEstimate(services.model, analysisId, vehicle, provider);
  const speed = useSpeedProfile(services.model, analysisId, vehicle.speedKmh, speedMode);
  const { hoverDistance, setHoverDistance, selectedSegment, setSelectedSegment, focus, selectFromList, focusRange } = useRouteSelection(route, analysis, () => {
    if (!desktop) setSheetOpen(false);
  });
  const analyze = () => {
    setSelectedSegment(null);
    void study.analyze();
  };

  const segments = analysis && !stale ? analysis.segments : null;
  const selected = segments?.find((s) => s.id === selectedSegment) ?? null;
  const physicsOn = engine === "physics" && !!services.physics;
  const mlGaps = useMemo(() => (analysis && !stale ? coverageGaps(analysis, modelCoverage(model.status === "ready" ? model.data : null)) : null), [analysis, stale, model]);
  const physicsGaps = useMemo(
    () => (physicsResult && !stale ? physicsResult.coverage.sections.filter((s) => s.status === "unsupported").map((s) => ({ startM: s.startM, endM: s.endM, label: s.reasons[0] ?? "Not simulated" })) : null),
    [physicsResult, stale],
  );
  // Kept mounted while the ML model is shown, so its settings and results survive a switch.
  const physicsPanel =
    services.physics && analysisId && !stale ? (
      <div hidden={!physicsOn}>
        <PhysicsPanel key={analysisId} service={services.physics} analysisId={analysisId} vehicle={vehicle} provider={provider} customEvents={events.length > 0} onResult={setPhysicsResult} onFocusRange={focusRange} />
      </div>
    ) : undefined;
  const profileProps = {
    profile: analysis?.profile ?? null,
    segments,
    structures: analysis?.terrain.structures,
    selectedSegment,
    metric,
    hoverDistance,
    onMetric: setMetric,
    onHoverDistance: setHoverDistance,
    cruiseKmh: vehicle.speedKmh,
    speed: services.model?.speedProfile ? speed : undefined,
    speedMode,
    onSpeedMode: setSpeedMode,
  };

  const planContent = (
    <div className="space-y-5">
      <Planner
        places={plan.places}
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
        busy={state.status === "loading" || plan.routeLoading}
        blockedReason={blockedReason({ live, origin, destination, routeError: plan.routeError, route, departureUtc, range, zone })}
        blockedHint={!origin || !destination}
        onOrigin={plan.setOrigin}
        onDestination={plan.setDestination}
        onSwap={plan.swap}
        onDeparture={(v) => setDepartureUtc(zonedToUtc(v, zone))}
        onVehicle={study.changeVehicle}
        onEvents={setEvents}
        onAnalyze={analyze}
      />
      {plan.routeLoading && <p className="text-xs text-slate-500">Finding driving routes…</p>}
      <RouteChoices routes={plan.routes} index={plan.routeIndex} onIndex={plan.setRouteIndex} />
      {route && <RouteHeader route={route} />}
      {!desktop && analysis && (
        <div className={`${metric === "speed" ? "h-72" : "h-56"} rounded-2xl ring-1 ring-slate-200/80`}>
          <Profile {...profileProps} />
        </div>
      )}
      {route && (
        <AnalysisBody
          state={state}
          onSelectSegment={selectFromList}
          onRetry={analyze}
          onCancel={study.cancel}
          withEstimate={!!services.estimates || !!services.model}
          model={services.model && !physicsOn ? model : undefined}
          engineSwitch={services.physics && analysisId ? <EngineSwitch engine={engine} onEngine={setEngine} /> : undefined}
          physics={physicsPanel}
          speedMode={speedMode}
          onRetryModel={retryModel}
          onAssumptions={study.changeAssumptions}
          onProvider={study.changeProvider}
          onFocusRange={focusRange}
          sources={<DataSources route={route} analysis={analysis} mode={services.mode} />}
        />
      )}
    </div>
  );
  const layout = {
    mode: services.mode,
    onMode,
    tab,
    onTab: setTab,
    card: selected && <SegmentCard segment={selected} onClose={() => setSelectedSegment(null)} />,
    children: tab === "plan" ? planContent : <Compare services={services} analysis={stale ? null : analysis} vehicle={vehicle} provider={provider} onVehicle={study.changeVehicle} />,
  };

  const padding = desktop
    ? { top: 60, right: 80, bottom: profileOpen ? 300 : 110, left: 440 }
    : { top: segments ? 250 : 80, right: 60, bottom: sheetOpen ? 120 : 310, left: 40 };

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
        attributionBottom={desktop ? (profileOpen ? 248 : 62) : 0}
        onHoverDistance={setHoverDistance}
        onSelectSegment={setSelectedSegment}
        demand={!!services.estimates}
        gaps={physicsOn ? physicsGaps : mlGaps}
        gapLabel={physicsOn ? "Not simulated" : undefined}
        hotspots={physicsOn && physicsResult && !stale ? physicsResult.critical : null}
        onView={setMapCenter}
      />

      {desktop ? (
        <DesktopLayout
          {...layout}
          profileOpen={profileOpen}
          profile={<Profile {...profileProps} loading={state.status === "loading"} collapsible={{ open: profileOpen, onToggle: () => setProfileOpen(!profileOpen) }} />}
        />
      ) : (
        <MobileLayout {...layout} open={sheetOpen} onOpen={setSheetOpen} />
      )}
    </div>
  );
}
