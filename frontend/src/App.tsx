import { useMemo, useState } from "react";
import Assumptions, { NO_ASSUMPTIONS } from "./components/Assumptions";
import { AnalysisBody, RouteHeader } from "./components/Analysis";
import Compare from "./components/compare/Compare";
import DataSources from "./components/DataSources";
import EngineSwitch from "./components/EngineSwitch";
import type { Tab } from "./components/Header";
import { DesktopLayout, MobileLayout } from "./components/Layout";
import PhysicsPanel from "./components/Physics";
import Planner from "./components/Planner";
import Profile, { type Metric } from "./components/Profile";
import RouteChoices from "./components/RouteChoices";
import SegmentCard from "./components/SegmentCard";
import { useAnalysis } from "./hooks/useAnalysis";
import { useMediaQuery } from "./hooks/useMediaQuery";
import { useModelEstimate, useRouteCoverage, useSpeedProfile } from "./hooks/useModelRequests";
import { useRoutePlanning } from "./hooks/useRoutePlanning";
import { useRouteSelection } from "./hooks/useRouteSelection";
import { useSimulation } from "./hooks/useSimulation";
import { coverageGaps } from "./lib/coverage";
import { blockedReason } from "./lib/planning";
import { plowTrucks } from "./lib/road";
import { STOWE_TZ, utcToZonedInput, zonedToUtc } from "./lib/time";
import RouteMap from "./map/RouteMap";
import type { Assumption, CustomEventInput, Engine, ModeChoice, Services, SpeedMode } from "./services/types";
import type { LonLat } from "./types";

const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

export default function App({ services, onMode }: { services: Services; onMode?: (m: Services["mode"]) => void }) {
  const live = services.mode === "live";
  const desktop = useMediaQuery("(min-width: 768px)");
  const [tab, setTab] = useState<Tab>("plan");
  const [departureUtc, setDepartureUtc] = useState(() => services.data.window(null).minUtc);
  const [events, setEvents] = useState<CustomEventInput[]>([]);
  const [mode, setMode] = useState<ModeChoice>({ mode: "full", lastMileKm: 5 });
  const [engine, setEngine] = useState<Engine>("physics");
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
  // Assumptions name stretches of one analysed route, so they end with it.
  const [assumed, setAssumed] = useState<{ for: string | null; list: Assumption[] }>({ for: null, list: NO_ASSUMPTIONS });
  const assumptions = assumed.for === analysisId ? assumed.list : NO_ASSUMPTIONS;
  const { model, retryModel } = useModelEstimate(services.model, analysisId, vehicle, provider, assumptions);
  const estimate = model.status === "ready" && !stale ? model.data : null;
  const physicsOn = engine === "physics" && !!services.physics;
  const sim = useSimulation(services.physics, stale ? null : analysisId, vehicle, provider, assumptions, physicsOn);
  const byModel = useRouteCoverage(services.physics, analysisId, vehicle, provider, assumptions, physicsOn ? null : estimate);
  const judged = physicsOn ? sim.judged : byModel;
  const simulated = physicsOn && sim.state.status === "ready" ? sim.state.data.results[0] : null;
  const speed = useSpeedProfile(services.model, analysisId, vehicle.speedKmh, speedMode);
  const { hover, selectedSegment, selectSegment, range: stretch, clearRange, focus, selectFromList, focusRange } = useRouteSelection(route, analysis, () => {
    if (!desktop) setSheetOpen(false);
  });
  const analyze = () => {
    selectSegment(null);
    clearRange();
    void study.analyze();
  };

  const segments = analysis && !stale ? analysis.segments : null;
  const selected = segments?.find((s) => s.id === selectedSegment) ?? null;
  const gaps = useMemo(() => {
    if (simulated) return simulated.coverage.sections.filter((s) => s.status === "unsupported").map((s) => ({ ...s, label: s.reasons[0] ?? "Not simulated" }));
    return analysis && !stale ? coverageGaps(analysis, judged?.coverage ?? null) : null;
  }, [analysis, stale, judged?.coverage, simulated]);
  const engineSwitch = services.physics && analysisId ? <EngineSwitch engine={engine} onEngine={setEngine} /> : undefined;
  const profileProps = {
    profile: analysis?.profile ?? null,
    segments,
    structures: analysis?.terrain.structures,
    selectedSegment,
    range: stretch,
    onClearRange: clearRange,
    metric,
    hover,
    onMetric: setMetric,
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
          engineSwitch={engineSwitch}
          simulated={physicsOn ? sim.state : undefined}
          physics={physicsOn && analysisId && !stale && <PhysicsPanel sim={sim} assumed={!!estimate?.assumed.length} customEvents={events.length > 0} plowTrucks={analysis && plowTrucks(analysis.road)} onFocusRange={focusRange} />}
          assumed={!!estimate?.assumed.length}
          speedMode={speedMode}
          onRetryModel={retryModel}
          onAssumptions={study.changeAssumptions}
          onProvider={study.changeProvider}
          onFocusRange={focusRange}
          judged={judged}
          assumptions={
            services.model &&
            analysisId &&
            !stale && (
              <Assumptions
                stretch={stretch ?? selected}
                unspecified={estimate?.unspecifiedUnpaved ?? []}
                assumptions={assumptions}
                assumed={estimate?.assumed ?? null}
                onChange={(list) => setAssumed({ for: analysisId, list })}
                onFocusRange={focusRange}
              />
            )
          }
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
    card: selected && <SegmentCard segment={selected} sections={judged?.within(selected) ?? []} demand={!!services.estimates} onClose={() => selectSegment(null)} />,
    children: tab === "plan" ? planContent : <Compare services={services} engineSwitch={engineSwitch} sim={physicsOn ? sim : undefined} analysis={stale ? null : analysis} vehicle={vehicle} provider={provider} assumptions={assumptions} onVehicle={study.changeVehicle} />,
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
        hover={hover}
        range={stretch}
        sections={judged?.sections ?? null}
        focus={focus}
        padding={padding}
        attributionBottom={desktop ? (profileOpen ? 248 : 62) : 0}
        onSelectSegment={selectSegment}
        demand={!!services.estimates}
        gaps={gaps}
        gapLabel={simulated ? "Not simulated" : undefined}
        hotspots={simulated?.critical ?? null}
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
