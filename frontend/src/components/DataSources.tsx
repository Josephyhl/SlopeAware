import { km, label, pct } from "../lib/format";
import type { Bundle, RoadData, Services, SurfaceSnapshot, WeatherSnapshot } from "../services/types";
import type { Route, RouteAnalysis } from "../types";
import { formatLocal } from "../lib/time";
import { Bar, EstimateBadge, RealBadge, SimBadge } from "./ui";

type Kind = "real" | "estimate" | "assumed" | "simulated";
const DEMO_ROWS: { item: string; kind: Kind; source: string }[] = [
  { item: "Route geometry, distance, duration", kind: "real", source: "OSRM driving route (Phase 9A)" },
  { item: "Origin address", kind: "real", source: "Nominatim geocoding of 51 Main Street" },
  { item: "Destination", kind: "real", source: "OpenStreetMap parking lot, way 1241791965" },
  { item: "Elevation, grade and curvature", kind: "real", source: "USGS 3DEP 1 m lidar DEM, processed offline" },
  { item: "Bridges", kind: "real", source: "OpenStreetMap bridge ways, checked against DEM dips" },
  { item: "Road class, material, speed, access, controls", kind: "real", source: "OpenStreetMap ways matched to the route" },
  { item: "Jurisdiction and winter maintenance policy", kind: "real", source: "VTrans road centerlines; state Snow and Ice Plan" },
  { item: "Weather history, observations and forecast", kind: "real", source: "NWS, NOAA NCEI and Open-Meteo snapshot" },
  { item: "Snow, ice and water on the road surface", kind: "estimate", source: "Single-layer surface model run on the real weather" },
  { item: "Plowing and salting", kind: "assumed", source: "Scenario you choose; no public plowing records" },
  { item: "Exceedance estimate", kind: "simulated", source: "Hand-written demo formula, not model v1.0" },
];

const LIVE_ROWS: typeof DEMO_ROWS = [
  { item: "Addresses", kind: "real", source: "Backend geocoder (Nominatim or US Census), US only" },
  { item: "Route geometry, distance, duration", kind: "real", source: "OSRM driving routes on OpenStreetMap" },
  { item: "Elevation, grade and curvature", kind: "real", source: "USGS 3DEP lidar DEM sampled for this route" },
  { item: "Bridges, road class, material, speed, access, controls", kind: "real", source: "OpenStreetMap ways along the route (Overpass)" },
  { item: "Winter maintenance policy", kind: "real", source: "VTrans data, applied only inside Vermont; unknown elsewhere" },
  { item: "Weather history and forecast", kind: "real", source: "Open-Meteo and NWS, retrieved for this analysis" },
  { item: "Snow, ice and water on the road surface", kind: "estimate", source: "Single-layer surface model run on that weather" },
  { item: "Plowing and salting", kind: "assumed", source: "Scenario or events you enter; no public plowing records" },
];

const STATUS_STYLE = { available: "bg-teal-50 text-teal-700", partial: "bg-amber-50 text-amber-800", unavailable: "bg-red-50 text-red-700" };

function Availability({ bundle }: { bundle: Bundle }) {
  return (
    <section>
      <h3 className="mb-2 font-semibold">Data availability for this analysis</h3>
      <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-200/80">
        {bundle.status.map((row) => (
          <li key={row.id} className="px-3 py-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium text-navy">{row.label}</span>
              <span className={`rounded-md px-1.5 py-0.5 text-[11px] font-semibold ${STATUS_STYLE[row.status]}`}>{label(row.status)}</span>
            </div>
            {row.detail && <div className="mt-0.5 text-slate-600">{row.detail}</div>}
            <div className="text-slate-400">{row.retrievedUtc ? `Retrieved ${utc(row.retrievedUtc)}` : "No retrieval time"}</div>
          </li>
        ))}
      </ul>
      {bundle.timings && (
        <p className="mt-1.5 text-[11px] text-slate-400">
          Backend time: {Object.entries(bundle.timings).map(([k, v]) => `${k.replace("_", " ")} ${v.toFixed(1)} s`).join(", ")}
        </p>
      )}
    </section>
  );
}

export default function DataSources({ route, analysis, mode }: { route: Route | null; analysis: RouteAnalysis | null; mode: Services["mode"] }) {
  const ROWS = mode === "demo" ? DEMO_ROWS : LIVE_ROWS;
  const bundle = analysis?.bundle ?? null;
  return (
    <div className="space-y-5 text-[13px]">
      {bundle && <Availability bundle={bundle} />}
      <section>
        <h3 className="mb-2 font-semibold">What is real, estimated and simulated</h3>
        <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-200/80">
          {ROWS.map((r) => (
            <li key={r.item} className="flex items-start gap-3 px-3 py-2">
              <div className="min-w-0 flex-1">
                <div className="font-medium text-navy">{r.item}</div>
                <div className="text-xs text-slate-500">{r.source}</div>
              </div>
              {r.kind === "real" ? (
                <RealBadge>Real</RealBadge>
              ) : r.kind === "estimate" ? (
                <EstimateBadge />
              ) : r.kind === "assumed" ? (
                <SimBadge>Assumed</SimBadge>
              ) : (
                <SimBadge />
              )}
            </li>
          ))}
        </ul>
      </section>

      {route && (
        <section>
          <h3 className="mb-2 font-semibold">Route record</h3>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
            <dt className="text-slate-500">OSRM distance</dt>
            <dd className="tabular-nums">{route.osrmDistanceM.toFixed(1)} m ({km(route.osrmDistanceM)})</dd>
            <dt className="text-slate-500">Geodesic length</dt>
            <dd className="tabular-nums">{route.geodesicDistanceM.toFixed(1)} m</dd>
            <dt className="text-slate-500">OSRM duration</dt>
            <dd className="tabular-nums">{route.osrmDurationS.toFixed(1)} s</dd>
            <dt className="text-slate-500">Points</dt>
            <dd className="tabular-nums">{route.coordinates.length} (full OSRM geometry)</dd>
            <dt className="text-slate-500">Start snapped</dt>
            <dd className="tabular-nums">{route.origin.snapDistanceM.toFixed(1)} m from request</dd>
            <dt className="text-slate-500">End snapped</dt>
            <dd className="tabular-nums">{route.destination.snapDistanceM.toFixed(1)} m from request</dd>
            <dt className="text-slate-500">Router</dt>
            <dd>
              {route.source.router}
              {route.source.retrieved && `, retrieved ${utc(route.source.retrieved)}`}
            </dd>
            <dt className="text-slate-500">License</dt>
            <dd>{route.source.license}</dd>
          </dl>
        </section>
      )}

      <TerrainRecord terrain={analysis?.terrain ?? null} />
      <RoadRecord road={analysis?.road ?? null} />
      {bundle && <WeatherRecord w={bundle.weather} demo={bundle.source === "demo"} error={bundle.errors.weather} />}
      {bundle && <SurfaceRecord w={bundle.surface} demo={bundle.source === "demo"} />}

      <section className="space-y-2 text-xs leading-relaxed text-slate-600">
        <h3 className="text-[13px] font-semibold text-navy">About the model</h3>
        <p>
          SlopeAware's frozen research model v1.0 approximates a synthetic physical simulator. It
          estimates the share of 2,000 Monte Carlo trials in which a simulated vehicle exceeds a
          traction, braking, cornering, hill-start or clearance limit. It has not been validated
          against real driving outcomes.
        </p>
        <p>
          It is not an accident probability and not navigation or safety advice. Check current
          road reports and local advisories before winter travel.
        </p>
        <p className="text-slate-400">
          No analysis, live or demo, calls the model yet. Live analyses show no estimate; the demo shows a
          hand-written formula in its place.
        </p>
      </section>
    </div>
  );
}

function TerrainRecord({ terrain }: { terrain: RouteAnalysis["terrain"] | null }) {
  if (!terrain)
    return (
      <section>
        <h3 className="mb-1 font-semibold">Terrain record</h3>
        <p className="text-xs text-slate-500">Analyze the route to load the elevation provenance.</p>
      </section>
    );
  const p = terrain.provenance;
  const d = p.datasets[0];
  const points = p.datasets.reduce((a, x) => a + x.points, 0);
  return (
    <section>
      <h3 className="mb-2 font-semibold">Terrain record</h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
        <dt className="text-slate-500">Source</dt>
        <dd>{p.provider}</dd>
        <dt className="text-slate-500">Survey</dt>
        <dd>
          {d.title}, {d.acquisition_start} to {d.acquisition_end}
          {p.datasets.length > 1 && ` (and ${p.datasets.length - 1} more)`}
        </dd>
        <dt className="text-slate-500">Resolution</dt>
        <dd className="tabular-nums">{d.nominal_resolution_m} m grid, {d.crs}</dd>
        <dt className="text-slate-500">Vertical datum</dt>
        <dd>{d.vertical_datum}</dd>
        <dt className="text-slate-500">Retrieved</dt>
        <dd className="tabular-nums">{p.retrievedUtc ? utc(p.retrievedUtc) : "unknown"}</dd>
        <dt className="text-slate-500">Samples</dt>
        <dd className="tabular-nums">
          {points} every {p.sampleSpacingM} m, {p.interpolation}
        </dd>
        <dt className="text-slate-500">Processing</dt>
        <dd>
          {p.spikeSamples} spike removed, {terrain.structures.length} bridges interpolated, smoothed (σ {p.smoothingSigmaM} m),
          grade over {p.gradeWindowM} m
        </dd>
        {p.crossCheck2014P95M !== null && (
          <>
            <dt className="text-slate-500">Cross-check</dt>
            <dd>2014 lidar agrees within {p.crossCheck2014P95M.toFixed(2)} m (95th percentile)</dd>
          </>
        )}
      </dl>
      <p className="mt-2 text-xs leading-relaxed text-slate-500">
        The DEM is bare earth, so it is not the road deck on bridges and may differ near retaining
        walls or cuts. A 5 m sample spacing does not mean 5 m accuracy: the OpenStreetMap
        centreline can sit a few metres off the travelled lane, and grades are only reliable over
        tens of metres.
      </p>
    </section>
  );
}

const utc = (t: string) => t.replace("T", " ").replace(/(\+00:00|Z)$/, " UTC");

const COVERAGE: [string, string][] = [
  ["highway_class", "Classification"],
  ["material", "Material"],
  ["speed_limit", "Speed limit"],
  ["lanes", "Lanes"],
  ["smoothness", "Smoothness"],
  ["width", "Width"],
  ["access", "Access"],
  ["jurisdiction", "Jurisdiction"],
  ["winter_maintenance_policy", "Winter policy"],
  ["snow_priority", "Snow priority"],
  ["plowing_and_treatment_events", "Plowing and treatment"],
  ["seasonal_closure", "Seasonal closure"],
];

const UNAVAILABLE: Record<string, string> = {
  snow_priority: "Snow priority",
  plowing_and_treatment_events: "Plowing and treatment events",
  municipal: "Town maintenance",
  surface_condition: "Current surface condition",
};

function RoadRecord({ road }: { road: RoadData | null }) {
  if (!road)
    return (
      <section>
        <h3 className="mb-1 font-semibold">Road record</h3>
        <p className="text-xs text-slate-500">Analyze the route to load the road attribute provenance.</p>
      </section>
    );
  const p = road.provenance;
  const q = road.matchQuality;
  return (
    <section>
      <h3 className="mb-2 font-semibold">Road record</h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
        <dt className="text-slate-500">OpenStreetMap</dt>
        <dd>Overpass API, data as of {p.osm.data_timestamp ? utc(p.osm.data_timestamp) : "unknown"}</dd>
        <dt className="text-slate-500">VTrans</dt>
        <dd>{p.vtrans.retrieved_utc && p.vtrans.applied !== false ? `Road centerlines, retrieved ${utc(p.vtrans.retrieved_utc)}` : "Not applied: the route is outside Vermont"}</dd>
        {p.snow_priority && (
          <>
            <dt className="text-slate-500">Snow priority</dt>
            <dd>
              {p.snow_priority.document}, corridor map on page {p.snow_priority.page} ({p.snow_priority.scale}), read by hand.{" "}
              {p.snow_priority.note}
            </dd>
          </>
        )}
        <dt className="text-slate-500">Matched</dt>
        <dd className="tabular-nums">
          OSM {pct(q.osm.high, 1)} high confidence, VTrans {pct(q.vtrans.high, 1)}
        </dd>
      </dl>
      <h4 className="mb-1 mt-3 text-xs font-semibold text-navy">Coverage by distance</h4>
      <ul className="space-y-1">
        {COVERAGE.map(([key, name]) => {
          const known = 1 - (road.coverage[key]?.unknown ?? 0);
          const inferred = road.coverage[key]?.inferred ?? 0;
          return (
            <li key={key} className="grid grid-cols-[110px_1fr_64px] items-center gap-2 text-xs">
              <span className="text-slate-500">{name}</span>
              <Bar value={known} className={inferred > 0 ? "bg-sky-300" : "bg-primary"} />
              <span className={`text-right tabular-nums ${known === 0 ? "italic text-slate-400" : ""}`}>
                {known === 0 ? "none" : known === 1 ? "100%" : known > 0.999 ? ">99.9%" : pct(known, 1)}
                {inferred > 0 && "*"}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="mt-1 text-[11px] text-slate-400">* Inferred from the road class, not tagged.</p>
      <h4 className="mb-1 mt-3 text-xs font-semibold text-navy">Not available</h4>
      <ul className="list-disc space-y-1 pl-4 text-xs leading-relaxed text-slate-600">
        {Object.entries(p.unavailable).map(([k, v]) => (
          <li key={k}>
            <span className="font-medium text-navy">{UNAVAILABLE[k] ?? k}:</span> {v}
          </li>
        ))}
      </ul>
    </section>
  );
}

const KIND_LABEL: Record<string, string> = {
  gridded_forecast: "Gridded forecast",
  "model_history + gridded_forecast": "Model history and forecast",
  station_observation: "Station observation",
};

const WEATHER_GAPS = [
  "Freezing rain: not provided by Open-Meteo; NWS gives only 6 h ice accumulation.",
  "Snowfall and snow depth: no station on the route reports them hourly; the values shown are model-derived.",
  "Road-level weather: grid cells sit up to 256 m above the road. No lapse-rate correction is applied.",
];

const DAY = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

function num(v: string | number | null | undefined, digits = 1) {
  return typeof v === "number" ? v.toFixed(digits) : "–";
}

function WeatherRecord({ w, demo, error }: { w: WeatherSnapshot | null; demo: boolean; error?: string }) {
  if (!w)
    return (
      <section>
        <h3 className="mb-1 font-semibold">Weather record</h3>
        <p className="text-xs text-red-700">Weather unavailable for this analysis{error ? `: ${error}` : "."}</p>
      </section>
    );
  return (
    <section>
      <h3 className="mb-2 font-semibold">Weather record</h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
        <dt className="text-slate-500">{demo ? "Snapshot" : "Retrieved"}</dt>
        <dd>
          {demo
            ? `Valid ${formatLocal(Date.parse(w.validTimeUtc))}. Exported once by scripts/real_weather.py; this is not live data.`
            : `${formatLocal(Date.parse(w.retrievedUtc))} for this analysis; cached for up to an hour.`}
        </dd>
        <dt className="text-slate-500">Window</dt>
        <dd>
          {w.historyHours} h of history and {w.forecastHours} h of forecast, hourly, {w.locations.length} route
          locations
        </dd>
      </dl>
      <ul className="mt-3 space-y-2">
        {w.sources.map((s) => (
          <li key={s.name} className="rounded-xl bg-canvas px-3 py-2 text-xs">
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-medium text-navy">{s.name}</span>
              <span className="shrink-0 text-slate-500">{KIND_LABEL[s.kind] ?? s.kind}</span>
            </div>
            <div className="text-slate-500">
              {s.resolution}
              {s.issuedUtc && ` · issued ${formatLocal(Date.parse(s.issuedUtc))}`}
            </div>
            <div className="text-slate-600">{s.note}</div>
          </li>
        ))}
      </ul>
      <h4 className="mb-1 mt-3 text-xs font-semibold text-navy">Not available</h4>
      <ul className="list-disc space-y-0.5 pl-4 text-xs text-slate-600">
        {(demo ? WEATHER_GAPS : WEATHER_GAPS.slice(0, 1).concat("Road-level weather: model grid cells may sit well above or below the road. No lapse-rate correction is applied.")).map((g) => (
          <li key={g}>{g}</li>
        ))}
      </ul>
      {w.events.map((e) => (
        <div key={e.id} className="mt-3">
          <h4 className="mb-1 text-xs font-semibold text-navy">{e.title}: ERA5 vs stations</h4>
          <table className="w-full whitespace-nowrap text-xs tabular-nums">
            <thead className="text-left text-slate-500">
              <tr>
                <th className="font-normal">Day</th>
                <th className="font-normal">Station</th>
                <th className="pl-2 text-right font-normal">Snow</th>
                <th className="pl-2 text-right font-normal">Water</th>
                <th className="pl-2 text-right font-normal">ERA5</th>
              </tr>
            </thead>
            <tbody>
              {e.dailyComparison.map((r) => (
                <tr key={`${r.station}-${r.date}`}>
                  <td>{DAY.format(new Date(`${r.date}T12:00:00Z`))}</td>
                  <td className="pl-2">{String(r.station_name).replace(/ \(.*\)$/, "")}</td>
                  <td className="pl-2 text-right">{num(r.snowfall_cm)}</td>
                  <td className="pl-2 text-right">{num(r.precipitation_mm)}</td>
                  <td className="pl-2 text-right">
                    {num(r.era5_village_snowfall_cm)} / {num(r.era5_village_precipitation_mm)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
      {w.events.length > 0 && <p className="mt-2 text-[11px] leading-snug text-slate-500">
        Snow in cm, water (liquid precipitation) in mm; ERA5 is snowfall cm / water mm over the same window.
        CoCoRaHS days end at 07:00 local; ASOS days are calendar days in standard time. ERA5 is a 0.1° reanalysis
        cell at about 470 m. The airport gauge reported no precipitation during the February snowfall.
      </p>}
    </section>
  );
}

const EVENT_GROUPS = ["base", "history", "provider", "maintenance"];

function SurfaceRecord({ w, demo }: { w: SurfaceSnapshot | null; demo: boolean }) {
  if (!w)
    return (
      <section>
        <h3 className="mb-1 font-semibold">Surface record</h3>
        <p className="text-xs text-slate-500">No surface estimate: it needs the weather data.</p>
      </section>
    );
  const events = [...new Set(w.events.map((e) => e.experiment))];
  const r = w.readiness;
  return (
    <section>
      <h3 className="mb-2 font-semibold">Surface record</h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
        <dt className="text-slate-500">Model</dt>
        <dd>
          Single-layer surface model (docs/surface_model.md) with the v1.0 training settings: no compaction,
          10 min steps, a dry road at the start of the history.{" "}
          {demo ? "Run offline by scripts/real_surface.py." : "Run by the backend for this analysis; the first 24 hours are spin-up and not shown."}
        </dd>
        <dt className="text-slate-500">Spatial detail</dt>
        <dd>
          {w.units.length} weather units: Open-Meteo cell paired with NWS cell. Material, bridges and road
          geometry change nothing in this model; no lapse-rate correction is applied.
        </dd>
        <dt className="text-slate-500">Input audit</dt>
        <dd>
          {w.audit ? <>Snow water is counted once per hour. Open-Meteo and ERA5 snowfall is 0.7 cm per mm water (residual{" "}
          {w.audit.open_meteo?.max_abs_residual_mm ?? "–"} mm). NWS snow is capped at the liquid total in{" "}
          {w.audit.nws?.snow_capped_hours ?? 0} of {w.audit.nws?.hours ?? 0} hours. NWS ice accumulation is
          part of that total and never added again.</> : "Snow water is counted once per hour; NWS snow is capped at the liquid total and its ice accumulation is never added again."}
        </dd>
        <dt className="text-slate-500">Uncertainty</dt>
        <dd>Scenario ranges only. With no road observations, no interval is statistically calibrated.</dd>
        <dt className="text-slate-500">Maintenance</dt>
        <dd>
          No plowing or treatment records exist for this route; any policy is intent only. The custom
          scenario applies{" "}
          {w.customEvents.length
            ? `${w.customEvents.length} events${demo ? " from data/maintenance/stowe_custom_events.csv" : " you entered"} (${w.customEvents.filter((e) => e.source === "record").length} records, the rest assumed)`
            : "no events"}. It is not part of the unknown range.
        </dd>
      </dl>
      {events.map((ev) => {
        const rows = w.events.filter((e) => e.experiment === ev && e.location === "Stowe village" && EVENT_GROUPS.includes(e.group));
        return (
          <div key={ev} className="mt-3">
            <h4 className="mb-1 text-xs font-semibold text-navy">{ev}: Stowe village</h4>
            <table className="w-full text-xs tabular-nums">
              <thead className="text-left text-slate-500">
                <tr>
                  <th className="font-normal">Variant</th>
                  <th className="pl-2 text-right font-normal">Snow cm</th>
                  <th className="pl-2 text-right font-normal">Ice mm</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((e) => (
                  <tr key={e.variant}>
                    <td className="pr-2">{e.variant}</td>
                    <td className="pl-2 text-right">{e.snow_depth_cm === null ? "–" : e.snow_depth_cm.toFixed(1)}</td>
                    <td className="pl-2 text-right">{e.ice_thickness_mm === null ? "–" : e.ice_thickness_mm.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
      {events.length > 0 && <p className="mt-2 text-[11px] leading-snug text-slate-500">
        ERA5 has one cell for the whole route, so past events differ by location only through maintenance and
        the lapse-rate sensitivity. Ground snow depth from CoCoRaHS is never used as road snow.
      </p>}
      {r && <>
      <h4 className="mb-1 mt-3 text-xs font-semibold text-navy">Model v1.0 readiness (no inference run)</h4>
      <p className="text-xs text-slate-600">
        Of the model inputs, {r.counts.available ?? 0} are available within the training range,{" "}
        {r.counts.tail ?? 0} sit in its tails, {r.counts.out_of_distribution ?? 0} are outside it,{" "}
        {r.counts.missing ?? 0} are missing and {r.counts.user_input ?? 0} come from the vehicle you choose
        (training split: {r.trainRows.toLocaleString()} scenarios).
      </p>
      <p className="mt-1 text-[11px] leading-snug text-slate-500">
        Outside training: {r.outOfDistribution.map(label).join(", ")}. Missing: {r.missing.map(label).join(", ")}.
      </p>
      </>}
    </section>
  );
}
