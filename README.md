# SlopeAware

**Terrain- and weather-aware winter route analysis.** SlopeAware is a research project on winter driving in mountainous areas. It helps compare routes by showing where steep grades, sharp curves and stops coincide with snow, ice and freezing temperatures, and how likely a given vehicle is to hit a traction, braking, cornering or hill-start limit.

![SlopeAware route planner: a winter route near Stowe, Vermont, colored by simulated difficulty, with an elevation profile and the simulated exceedance estimate](frontend/screenshots/desktop-analysis.jpg)

### Highlights

- **Physics-based Monte Carlo simulator.** It covers synthetic road geometry and terrain, a weather time series, a mass- and energy-conserving road surface model (snow, ice, slush, plowing, salting), directional tire–road friction and simplified vehicle dynamics. It has been run for 20 million trials.
- **ML surrogate, research model v1.0.** An XGBoost model trained on the 30,000-configuration `large_v1` dataset predicts a route's exceedance rate in about 2 ms instead of the simulator's 140 ms. On a held-out test split grouped by road, it scores **R² 0.981 and MAE 0.024** ([model card](docs/model_card_v1.md)).
- **Real routes.** Geocoding with Nominatim, routing with OSRM and Folium maps, built on OpenStreetMap data.
- **Map-first web UI.** React, TypeScript and MapLibre, with a route profile, segment details and vehicle comparison ([frontend](frontend/README.md)).

**Python** · scikit-learn · XGBoost · pandas · GeoPandas · Shapely · rasterio · **TypeScript** · React · MapLibre GL · Vite

> The model approximates a synthetic simulator whose parameters come from published ranges. It has not been validated against real-world driving outcomes and is not safety advice. See [Limitations](#limitations).

## The last mile

Imagine booking a cabin near a ski resort. Two routes take about the same time. One follows a valley and ends with a short, steep climb. The other gains elevation gradually. If snow is forecast around check-in, where do the routes differ most?

SlopeAware will show those differences on a map and an elevation profile. Selecting a road segment will reveal its grade, length, direction of travel, and forecast conditions at the estimated arrival time.

If a listing only shows an approximate location, the analysis will cover nearby approach roads. The final driveway will remain unassessed until its location and road geometry are known.

## First milestone

Start with one route and make the terrain calculations easy to inspect.

1. Load an ordered sequence of coordinates along the road.
2. Sample elevation at regular intervals and record the source and resolution.
3. Calculate signed grade over a fixed distance along the route.
4. Plot elevation against distance and highlight the steepest sustained climb and descent.

Grade is the change in elevation divided by horizontal distance along the road, expressed as a percentage. A 10 m rise over 100 m gives a grade of +10%. Traveling the same segment in reverse gives −10%.

The first tests will cover flat roads, constant slopes, reversed routes, duplicate coordinates, and missing elevation samples.

## Research question

Does adding road grade and curvature to weather data improve predictions of winter travel disruption?

The planned evaluation will compare a weather-only baseline with a model that also uses terrain features. Both will be tested on the same roads and storms, with entire storms held out for evaluation. A prerequisite is finding independent records of disruptions with reliable locations and timestamps.

## Real routes

`slopeaware.maps` geocodes with Nominatim, routes with OSRM and draws the result with Folium. Routes keep OSRM's full geometry and snapped endpoints alongside an independent WGS84 geodesic length, and can be resampled (5 m by default) or converted to a local `RoadGeometry`.

```sh
python scripts/routes/demo_real_route.py
python scripts/routes/demo_real_route.py --origin "lat,lon or address" --destination "lat,lon or address" --name my_route
```

The defaults use the public servers, whose usage policies allow at most one request per second with an identifying User-Agent, require local caching and forbid bulk or autocomplete use: [Nominatim](https://operations.osmfoundation.org/policies/nominatim/), [OSRM (FOSSGIS)](https://routing.openstreetmap.de/about.html). The client enforces the rate limit and caches responses in `data/raw/api_cache`; use `--nominatim-url` and `--osrm-url` for your own instances. The map basemap is OpenFreeMap's vector Positron style with the standard OpenStreetMap layer as a toggle. Map and route data © OpenStreetMap contributors, ODbL.

## Real terrain

`slopeaware.elevation` samples USGS 3DEP elevation along a resampled route. It finds tiles through the 3DEP catalog, prefers 1 m lidar over the 1/3 arc-second seamless DEM, and within a product the newest survey. It reads only small windows of the Cloud-Optimized GeoTIFFs around each chunk of the route rather than requesting single points. Windows are cached as GeoTIFFs with their source, CRS, resolution and retrieval time in `data/raw/dem_cache`, so `--offline` reruns need no network.

```sh
python scripts/routes/real_terrain.py            # after scripts/routes/demo_real_route.py
python scripts/routes/real_terrain.py --offline
```

Processing keeps the raw bilinear values and builds the road profile in steps:

1. Bridge gaps of up to 25 m; longer gaps are an error.
2. Replace isolated spikes more than 1 m off a 25 m rolling median.
3. Interpolate across bridges between the abutments. Bridges come from OpenStreetMap ways and from DEM dips bounded by sample-to-sample grades above 25%.
4. Smooth with a Gaussian-weighted local linear fit (σ 5 m), which keeps constant grades exact.

Grade is measured over a centred 30 m window. On the Stowe route the 10–50 m windows give 11.3–11.8% for the steepest climb and 10.6–11.4% for the steepest descent; 100 m flattens them to 10.9% and 9.5%. 30 m spans several DEM pixels and a few metres of centreline error without hiding short pitches. Shorter windows overstate grade wherever the OpenStreetMap centreline drifts across a crowned or banked road.

Reliable curve radii come from the heading change over 20 m and 40 m windows and are kept only where the two agree within 25% for at least 10 m. Isolated polyline vertices fail that test.

The DEM is bare earth, not the road deck. Bridges, tunnels, retaining walls and deep cuts can all differ from the surface you drive on. Outputs are written to `data/processed/stowe_terrain.{csv,geojson}`, `data/processed/stowe_terrain_summary.json`, `outputs/stowe_elevation_diagnostics*.png` and the frontend fixture.

## Real road attributes

`slopeaware.roads` matches OpenStreetMap ways (one Overpass request for the route's bounding box) and VTrans road centerlines to the route. Matching is a Viterbi pass over every 5 m sample: candidates within 15 m are scored by offset and heading difference, switching ways costs more unless they share a node, and an explicit unmatched state absorbs gaps. Parallel roads, side streets at intersections, footways and ski pistes therefore do not capture the route. Route geometry and distance are left unchanged; attributes are assigned to intervals that keep the OSM way ID, original tags, matching confidence, source and retrieval time.

```sh
python scripts/routes/real_road_attributes.py            # after scripts/routes/real_terrain.py
python scripts/routes/real_road_attributes.py --offline
```

Material comes only from explicit OSM `surface` tags. A bare `surface=paved` stays material unknown, and nothing is inferred from road class. Public access and two-way traffic are inferred from the highway class and are marked `inferred`, separate from tagged values.

Winter maintenance keeps policy, snow priority, plowing events, treatment events, current surface condition and seasonal closures apart. VTrans jurisdiction places 88.8% of the distance on state highway under the [VTrans Snow and Ice Control Plan](https://vtrans.vermont.gov/operations/winter-maintenance) (version 9/25/2025, approved 10/30/2025). Corridor priorities exist only as the 1:1,000,000 map on page 10 of that plan; read by hand, VT 108 from Stowe village to the Smugglers' Notch winter closure is Priority 3 (medium traffic), so the state section carries priority 3 with medium confidence and the document, page and hash in its provenance. The village streets are Town Class 1 roads with no published priority, and stay unknown. A priority is intended level of service, not evidence that the road was plowed or salted. The [Plow Finder](https://plowtrucks.vtrans.vermont.gov) shows live positions without history and no Town of Stowe dataset was found, so plowing, treatment and surface condition stay unknown.

Results for the 12.34 km route: OSM matched 99.8% of samples with high confidence (median offset under 1 mm, since OSRM runs on the same ways) and VTrans 98.2% (median 0.5 m). The only unmatched stretches are a 5 m junction of two parking aisles and the service roads at both ends for VTrans. All tagged surface is asphalt (99.6%); the final parking aisle is untagged. Speed limits are tagged on 96% (OSM 25–40 mph; VTrans lists 50 mph on 11 km of VT 108). VT 108 above km 8.27 carries `hgv=no` and a 40 ft length limit. The resort access road (km 11.87–12.34) is a private service road with no speed, access or winter policy record, and contains an 8.4% pitch. Outputs are `data/processed/stowe_road_attributes.{csv,geojson}`, `data/processed/stowe_road_attributes_summary.json` and the frontend fixture.

## Real weather

`slopeaware.weather.sources` parses four free providers into one hourly table with SI units, a `kind` per row (`station_observation`, `model_history`, `gridded_forecast`, `reanalysis` or `missing`) and source metadata. Snowfall (cm), snow depth (cm) and liquid water (mm) are separate columns. Missing values stay missing: they are never zero-filled, and accumulation windows are reported only when every hour is present. `slopeaware.weather.timeline` builds the analysis window (72 h of history by default, up to 7 days, and up to 72 h of forecast), drops any row after the analysis time before computing indicators, and converts departures from Stowe local time to UTC across DST.

| Provider | Used for | Kind |
|---|---|---|
| [NWS API](https://www.weather.gov/documentation/services-web-api) gridpoints (NDFD, 2.5 km) | Forecast temperature, wind, sky, precipitation type, 6 h snow/rain/ice totals | gridded forecast |
| NWS station KMVL (Morrisville-Stowe airport) | Hourly temperature, dew point, wind, visibility, precipitation | station observation |
| [Open-Meteo](https://open-meteo.com) GFS/HRRR seamless | Hourly history and forecast at each route sample | model history / forecast |
| Open-Meteo ERA5 archive | Historical events | reanalysis |
| [NOAA NCEI](https://www.ncei.noaa.gov/access) GHCN-Daily and ISD | CoCoRaHS snowfall, snow depth and water; ASOS hourly | station observation |

Route points are the village, the 8.33–8.80 km climb, the 11.13–11.21 km descent and the base parking, plus samples every 1.25 km and every 50 m of elevation change. Points in the same grid cell share one request (17 samples, 7 NWS cells, 5 Open-Meteo cells). Each location keeps the USGS road elevation and the provider's grid elevation. Open-Meteo is called with `elevation=nan`, so no lapse-rate correction is applied; the cells sit up to 256 m above the road near the base lodge.

```sh
python scripts/routes/real_weather.py            # online, about 45 s, 34 requests (cached for 1 h)
python scripts/routes/real_weather.py --offline  # replays the cache, about 2 s
```

Indicators per location are snowfall, rain and precipitation over 1, 6, 12, 24, 48 and 72 h, hours since the last snowfall, freezing and thawing degree-hours, freeze-thaw cycles, rain followed by freezing, minimum and maximum temperature, and the completeness of every variable. They describe the weather, not the road surface.

Snapshot of 25 December 2026, 15:09 EST: the model history at the village shows 2.7 cm of snow and 34.5 mm of rain in 72 h, two freeze-thaw cycles and rain followed by freezing; KMVL observed −6.0 to 13.0 °C with 97% of hours present. Two past events check the reanalysis against stations. In the 15–17 February 2025 snowstorm the Stowe CoCoRaHS observer measured 13.0 and 21.6 cm (10.2 and 22.9 mm water) where ERA5 gives 4.0 and 16.5 cm, and the KMVL gauge recorded no precipitation at all. In the 11–13 December 2024 rain and flash freeze, ERA5 matches daily rain (34.1 vs 30.0 mm CoCoRaHS, 34.4 vs 33.5 mm ASOS) and the freeze that followed, but adds 5.7 cm of snow where 0.3 cm was observed. Outputs are `data/processed/stowe_weather_*.csv`, `stowe_weather_summary.json`, plots in `outputs/` and the frontend fixture.

## Real surface reconstruction

`scripts/routes/real_surface.py` runs the existing single-layer surface model (`docs/surface_model.md`) on the Phase 9E weather, with the v1.0 training settings: no compaction, 10 min steps and a dry road at the start of the history. No coefficient was added or changed. `slopeaware.surface.reconstruction` converts each weather row into model forcing after a precipitation audit: Open-Meteo and ERA5 report total precipitation equal to rain plus snowfall/0.7 (residual 0 mm), so snow water is taken from snowfall at 0.7 cm per mm and rain is the rest. NWS liquid totals already include snow and ice, so NWS snow water is capped at the liquid total (98 of 1,224 hours) and ice accumulation is never added again. Gaps longer than 3 h of temperature, or any missing precipitation, make every later state unknown; hours with less than 24 h of history are marked `insufficient_history`.

Spatially the route is split into 10 units, one per Open-Meteo cell and NWS cell pair. Material, bridges, jurisdiction and geometry change nothing in the model, so they are reported but not applied; the grid elevation mismatch is tested only as a sensitivity. Maintenance is an assumption chosen per jurisdiction (state highway, town, private, unknown): none, plowed 1, 3, 6 or 12 h before, plowed and salted, unknown, which reports the range across these scenarios without weighting them, or custom events read from `data/maintenance/stowe_custom_events.csv` (each row marked `record` or `assumed`; the shipped rows are assumed, since no plow log exists for this route). The custom run is not part of the unknown range. VTrans priority 3 is shown as policy and never turned into plowing events. Salt adds mass but has no effect on freezing in this model, so salted equals plowed.

Results (no maintenance, Open-Meteo):

| Time | Village | Climb 8.33–8.80 km | Descent 11.13–11.21 km | Resort road |
|---|---|---|---|---|
| 25 Dec 2026, 15:00 EST | wet | wet | 3.6 cm snow, 2.41 mm ice | 3.6 cm, 2.41 mm |
| 26 Dec 2026, 07:00 EST | 0.57 mm ice | 0.4 cm, 0.69 mm | 4.0 cm, 3.66 mm | 4.0 cm, 3.66 mm |
| 17 Feb 2025 (ERA5) | 29.7 cm, 0.33 mm | | | |
| 12 Dec 2024 flash freeze (ERA5) | 1.1 cm, 2.50 mm | | | |

The descent and resort road share an Open-Meteo cell at 694 m, about 240 m above the road. Plowing 1 h before cuts the snapshot snow to 0.6–0.8 cm and the February snow to 6.0 cm but leaves ice unchanged. Sensitivity at the snapshot: history length (24–168 h) and initial snow or ice barely matter because warm rain washed them out; temperature ±1.36 °C (KMVL vs grid RMSE) gives 1.3–5.4 cm on the resort road and snowfall ×0.41–×1.62 (CoCoRaHS vs ERA5) gives 0–8.3 cm. For February, a 168 h history gives 33.6 cm and 4.69 mm ice and CoCoRaHS-scaled snowfall 49.2 cm, so earlier snow matters and 72 h is not enough. For December 2024, ice is 2.50 mm with 48–168 h of history but only 0.44 mm with 24 h, and KMVL temperature gives 0.69 mm. Ground snow depth is never used as road snow.

The readiness report compares the snapshot route against the v1.0 config D training features (train split only, no labels, no inference): of 84 used inputs, 64 are within range, 3 in the tails, 9 out of distribution (route length 12.3 km vs ≤ 2 km, curvature and turn radius from polyline corners, turn counts, continuous snow/ice distance) and 2 missing (road width, hours since plowing); 6 are user inputs.

```sh
python scripts/routes/real_weather.py            # Phase 9E snapshot
python scripts/routes/real_surface.py            # about 37 s; 3 cached requests (Open-Meteo 8-day history, two ERA5 events)
python scripts/routes/real_surface.py --offline  # deterministic replay
```

Outputs are `data/processed/stowe_surface_{hourly,sensitivity}.csv`, `stowe_surface_segments.geojson`, `stowe_surface_summary.json`, `stowe_model_readiness.csv`, plots `outputs/stowe_surface_*.png` and `frontend/src/data/stowe_surface.json`.

## Backend and live analysis

`slopeaware.api` is a FastAPI backend that runs the Phase 9 pipeline for any US route instead of the
saved Stowe study. The reusable steps live in `slopeaware.pipeline`: an Overpass query along the
route corridor, USGS 3DEP elevation (windows read in parallel, tiles cached), curvature, OSM road
attributes, VTrans attributes only where the route is inside Vermont, Open-Meteo and NWS weather,
and the surface model run in a process pool. Terrain is required; any other stage may fail, and the
job then finishes as `partial` with the error recorded and that data marked unavailable.

```sh
pip install -e '.[api]'
uvicorn slopeaware.api.app:create_app --factory --port 8000   # OpenAPI docs at /docs
cd frontend && npm run dev                                      # Live mode at http://localhost:5173
```

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Status, limits and the configured providers |
| `GET /api/geocode?q=` | US candidates for an address, searched on submit only |
| `POST /api/routes` | OSRM routes (with alternatives) between two points; each has an id, its time zone and whether it can be analysed |
| `POST /api/analysis` | Starts a job for a route id, departure and optional custom maintenance events (202) |
| `GET /api/analysis/{id}/status` | Status, current stage and progress |
| `GET /api/analysis/{id}` | Status plus the result |
| `DELETE /api/analysis/{id}` | Cancels a queued or running job |
| `POST /api/analysis/{id}/estimate` | Frozen v1.0 model for up to 24 vehicles on a finished analysis: applicability status, maintenance range, diagnostic window bounds and the measured simulator disagreement (`simulator_check`) |

Errors are `{"error": {"code", "message", "details"}}`. Settings are environment variables:
`SLOPEAWARE_MAX_ROUTE_KM` (500), `SLOPEAWARE_JOB_TIMEOUT_S` (600), `SLOPEAWARE_REQUEST_TIMEOUT_S`
(30), `SLOPEAWARE_MAX_JOBS` (2), `SLOPEAWARE_WORKERS` (4), `SLOPEAWARE_WEATHER_MAX_AGE_S` (3600),
`SLOPEAWARE_GEOCODER` (`nominatim` or `census`), `SLOPEAWARE_NOMINATIM_URL`, `SLOPEAWARE_OSRM_URL`,
`SLOPEAWARE_CORS_ORIGINS`, `SLOPEAWARE_CACHE_DIR`, `SLOPEAWARE_DEM_CACHE` and `SLOPEAWARE_DATA_DIR`.
`SLOPEAWARE_WARM_START` (1) starts the workers and loads the model with the server.
`SLOPEAWARE_CACHE_MAX_MB` and `SLOPEAWARE_DEM_CACHE_MAX_MB` (0, no limit) delete the oldest
downloads above that size; the default folders are shared with the research scripts.
Routes and finished analyses are stored as JSON under `data/api/`.

Provider use follows their policies: one request per second to Nominatim with a descriptive
User-Agent and no autocomplete, spaced requests per host, responses cached on disk (OSM and NWS
points for 30 days, weather for an hour), identical requests in flight deduplicated, and outbound
requests limited to the configured provider hosts. The public OSRM and Nominatim servers are meant
for light use; point the URLs at your own instances for anything more. Input coordinates must lie in
the United States, bodies are limited to 64 KB, requests are rate limited per client, CORS allows
only the configured origins, and access logs drop query strings so searched addresses are not
logged. Routes up to 50 km are analysed in one pass. Longer ones, up to 500 km
(`SLOPEAWARE_MAX_ROUTE_KM`), are analysed in 40 km sections, each at its own arrival time.
The analysis can cover the full route, only mountain sections, or only the last 1–10 km
(Phase 10C.3C).

### Route experiments

`scripts/routes/api_experiments.py` runs the backend in-process on real routes, each pass in its own
process, first with empty caches and then again with the caches it filled (M1 Pro, 16 GB, home
network, departure 25 Dec 2026 22:00 UTC; results in `data/processed/api_experiments.json`).
Memory is the peak resident size of the API process; the four surface-model worker processes are
not included.

| Route | km | Cold s | Warm s | Peak MB | Requests (cold) | Result |
|---|---|---|---|---|---|---|
| Stowe village to Mansfield base, VT | 12.1 | 35.8 | 5.7 | 260 | 36 | complete; VTrans applied, 99.8% material known |
| Waitsfield to Appalachian Gap, VT 17 | 11.8 | 41.2 | 5.7 | 249 | 42 | complete; VTrans applied |
| Boston Common to Harvard Square, MA | 6.9 | 32.6 | 4.2 | 226 | 23 | complete; no maintenance data outside Vermont, 98% OSM high-confidence match |
| Lincoln to Kancamagus Pass, NH 112 | 19.4 | 46.9 | 7.7 | 272 | 48 | complete after a fix: 24 of 83 DEM windows pointed at 3DEP tiles that return HTTP 404 and were filled from coarser 3DEP data |
| Lincoln to Warren over Lincoln Gap, VT | 14.9 | 42.9 | 5.8 | 268 | 51 | complete; 26% compacted gravel, 22% under an OSM seasonal closure (Oct 15–May 15) that OSRM ignores |
| Boston to Worcester, MA | 69.6 | 1.5 | 0.1 | 131 | 2 | refused with the 50 km explanation |

A cold run spends most of its time downloading DEM windows (6–14 s) and weather (11–28 s, mostly
NWS grid and station requests spaced per host); warm runs make no network requests, and the 3–5 s
left is the surface model. The first Kancamagus run failed outright on the missing tiles, and it
also showed VTrans marked as applied because Vermont's bounding box reaches into New Hampshire; both
were fixed and the route rerun. Replaying Stowe, App Gap and Kancamagus from the same caches gave
identical terrain, road, weather and surface results, and rerunning the offline Stowe scripts
reproduced every frontend fixture and CSV byte for byte (the JSON summaries differ only in
generation time, runtime and a 4e-12 m change in one match-offset statistic).

## Frozen model on real routes

Live analyses now carry research model v1.0 as released: checksums and schema are verified at
load, the fitted preprocessing is reused, and nothing was retrained. Training roads were 0.2–2 km,
so a route is cut into equal windows of at most 1.95 km. Each window goes through the training
feature extractor. The app headlines the largest window value, marked diagnostic: it is not a
route probability or a validated interval (see below). Every window is evaluated
under five maintenance scenarios, and the app shows their unweighted range, separate from the
model's test error. Each estimate is labelled supported, limited confidence, insufficient data or
outside the training domain. The last two show no number and say why. `POST
/api/analysis/{id}/estimate` compares up to 24 vehicles in one batch without repeating the
analysis. The input mapping, status rules and full results are in
[docs/model_applicability.md](docs/model_applicability.md).

![Frozen model estimate for Waitsfield to Appalachian Gap, with its maintenance range](frontend/screenshots/desktop-model-estimate.jpg)

Against the simulator on the five routes above (`scripts/models/model_validation.py`; 7 vehicle
configurations, 5 scenarios, 2,000 trials per run, identical inputs):

| | Result |
|---|---|
| Coverage | 700 of 1,260 window runs in domain; App Gap and Kancamagus limited, Stowe, Boston and Lincoln Gap outside (junction radii under 15 m, 26 m-wide arterials, grades over 20%, compacted gravel) |
| Window agreement in domain | MAE 0.081, RMSE 0.144, bias −0.035, p95 0.34; 75 runs off by 0.25 or more, on icy windows of App Gap and Kancamagus |
| Vehicle ordering | 96.5% of window pairs, 92.5% of route lower bounds |
| Route bounds | Simulated route always within its simulated window bounds; within the model's bounds 46% of the time |
| Latency | 0.28 s cold; 0.11 s for one vehicle and 0.26 s for 16 warm |
| Memory | 431 MB API process, 1,605 MB with four workers |

These numbers measure agreement with the simulator, not with real driving. On real windows the
error is about three times the synthetic test MAE (0.024).

### Why the model generalises poorly (Phase 10C.1)

`scripts/models/model_diagnostics.py` audits the training distribution against the real windows, checks
feature parity, isolates the large errors with controlled experiments, and benchmarks direct
simulation. The findings are in [docs/model_diagnostics_10c1.md](docs/model_diagnostics_10c1.md):

- **No new implementation error.** The two errors found in 10B are fixed.
- **Distribution shift.** Thin ice near 0 °C on 4–8% climbs, often partial and on long stop-free
  windows, is rare in training. Ice with the surface at −1 °C or warmer covers 8.5% of training
  roads but 42% of real windows.
- **Missing worst-stretch information.** The simulator lets one short icy climb decide a road; the
  model averages over the window. With 5% of a road iced, the model gives 0.07 and the simulator
  1.00.
- **Route bounds.** The bounds miss because of window error, not the aggregation rule. The
  simulated route equals its largest simulated window (mean difference 0.004), but the largest
  model window overestimates it by 0.066. Live mode therefore shows the bounds only as a
  collapsed diagnostic and states the measured disagreement.
- **Direct simulation.** It is reproducible and takes 2 s per route and vehicle at 2,000 trials,
  but it resolves only 2 of the 5 routes because of unknown or unsupported surface material.

The proposed second dataset is in [docs/dataset_v2_design.md](docs/dataset_v2_design.md).

### Dataset V2 pilot (Phase 10C.2)

A 10,000-configuration pilot tests the 10C.1 remedies; the full report is
[docs/v2_pilot_10c2.md](docs/v2_pilot_10c2.md). It has two halves:
- 5,000 configurations on targeted synthetic roads;
- 5,000 on 853 real New England road windows, built from Geofabrik OSM extracts and USGS 3DEP,
  split by region and corridor, away from every development route.

It also adds 33 local surface features, such as the grade where the road is actually icy and the
length of icy climbs. Results:

- **Development routes.** Combined V1+V2 data with local features (model D) lowers MAE from
  0.0805 to 0.066 (five-seed mean) and large errors from 75 to 62.
  - Route bounds contain the simulated route in 84% of runs instead of 46%.
  - With 5% of a road iced, D gives 0.42 where the frozen model gives 0.07; the simulator gives
    1.00.
- **Independent validation roads.** The local features add nothing measurable there; only 12
  regions are available.
  - V2 data extends coverage on real roads from 52% to 96%.
- **Multi-scale features.** The 25/50/100/250 m window features are redundant.
- **Sampling yield.** Targeted surface sampling reached its aim only about a third of the time.
- **Unresolved.** 23% of configurations remain unresolved because unpaved materials lack friction
  parameters.
- **Cost.** Generation ran at 15.9 configurations per second on 6 workers, with a 1.4 GB peak.
  100,000 configurations would take about 2 h of labelling plus about 3.5 h of window building.

The frozen release is unchanged. The experimental models are saved separately and are not used by
the app.

### Refinement before scaling (Phase 10C.2.1)

The generator now screens each targeted configuration against its reconstructed surface before
any Monte Carlo trial. The full report is [docs/v2_refined_10c21.md](docs/v2_refined_10c21.md).

- **Rejection sampling.** It raised the targeted-condition yield from 21–48% to 79–95%. Weather
  and patches are redrawn at most six times; physical states and targets are never touched.
- **Validation geography.** Validation now covers 46 sub-regions instead of 12.
- **Cohorts.** Validation is split into a representative cohort (ordinary weather) and a
  targeted stress cohort.
- **Streaming output.** The final dataset is streamed to disk, halving parent memory.

A refined 10,000-configuration pilot, compared with the original on identical cohorts, shows:
- **Speed interactions.** The clearest gain comes from kinematic speed × curvature × grade
  features on icy sections. They lower MAE on every cohort: development routes 0.063 → 0.054,
  representative real roads 0.037 → 0.026. With them, the 5% ice controlled case reaches 0.79,
  against the simulator's 1.00 and the frozen model's 0.07.
- **Refined data alone.** It helps on stress cohorts and cuts large errors, but over all rows it
  is worse on ordinary weather. The next run should keep representative weather in training.

### Unpaved road friction evidence (Phase 10C.2.2)

Published unpaved friction measurements were reviewed and added as a separately versioned,
experimental registry. The full report and evidence table are in
[docs/unpaved_friction_10c22.md](docs/unpaved_friction_10c22.md).

- **Production is unchanged.** The app, the API, the frozen models and dataset generation still
  use the V1 registry by default.
- **Evidence tiers.** Each value is labelled measured, derived or extrapolated:
  - The only extrapolation-free row is dry compacted gravel braking for summer tyres (SATC 2019).
  - No traction or lateral measurement on an unpaved surface was found.
  - The 72-row `unpaved-v2` registry is therefore an explicit extrapolation policy: 1 derived
    row and 71 extrapolated rows.
- **Eligibility on the refined pilot**, matched seeds, V1 reproduced exactly:
  - The evidence-only policy recovers 0 of the 2,372 unresolved configurations.
  - The extrapolation policy recovers 256 (10.8%), lowering the unresolved share from 23.7% to
    21.2%.
  - Lincoln Gap resolution rises from 35.7% to 39.3% under extrapolation.
- **Mixed surfaces.** V1 rates on mixed-contact routes were conditional on drawing supported
  contacts. Supplying the missing ice and snow contacts raises them by about 0.3.

### Live routes outside the domain, and road width (before Phase 10C.3)

Two live routes were rejected by the frozen model and investigated offline. The full report is
[docs/route_domain_width.md](docs/route_domain_width.md).

- **Stowe.** The 24.8% grade and 6.7 m radius are real: a private driveway on 1 m lidar,
  entered through a tight junction turn.
  - Their exact values depend on the 5 m grade interval and the 10 m smoothing.
  - The steady-speed simulator would take that turn at more than 1 g.
- **Boston.** Every road width on the route is a MassGIS right-of-way width imported into OSM
  `width`, not the kerb-to-kerb carriageway width OSM defines.
  - No simulator limit reads width.
  - Its permutation importance is rank 41 of 84 (MAE +0.0002).
  - A refit without width is as accurate as one with it.
- **Applicability.** Width and observation coverage now warn instead of blocking, and
  right-of-way widths are treated as unknown. Physical inputs still block.
  - Routes with a blocked window now return partial diagnostics for the usable windows, with
    each unsupported section and its reasons.
  - Boston keeps 67% of its length; a 10.4 m turn still blocks the middle window.
- **V2.** The refined pilot has no row with a steep grade, a tight radius and a speed a driver
  could hold through that turn. 61% of its tight-turn rows run faster than 0.3 g allows.
  - The report proposes a 20 m grade base, junction radii down to 5 m, curve-feasible speeds and
    explicit urban, suburban, rural, mountain and private strata.

### Dynamic speed profiles (Phase 10C.2.3)

An optional, versioned speed profile (`dsp-1`) replaces the steady speed in experimental V2
generation. The full report and figures are in
[docs/dynamic_speed_10c23.md](docs/dynamic_speed_10c23.md).

- **Speed profile.**
  - A modelled driver slows for turns and stops and speeds up again afterwards.
  - Cautious, typical and assertive drivers are assumed and uncalibrated.
  - The profile never reads friction or simulated outcomes.
  - Constant speed remains the default, so V1 reproduces exactly.
- **Simulator.**
  - Lateral demand uses the local speed.
  - Traction and a new braking check include the profile's acceleration.
- **Experiments.**
  - The typical driver lowers the largest lateral demand from up to 2.1 g to 0.3 g, and junction
    exceedance from 0.80 to 0.45.
  - Restarts after an uphill stop rise from 0.16 to 0.47.
  - On the Stowe driveway the turn stops mattering. The 25% climb still gives 0.49 when dry and
    0.94 on packed snow, using extrapolated unpaved friction.
- **Pilot.** 2,000 configurations × 2,000 trials:
  - new driveway, urban junction and mountain strata;
  - 20 m and 30 m grade windows;
  - genuine and artifact turns counted separately;
  - road width removed from the dynamic inputs;
  - exact feature–simulator parity; reproducible;
  - 175 s on six workers, 1.1 GB peak memory.
- **Labels are not compatible.** Dynamic labels differ from constant-speed labels by 0.088 on
  average, and by −0.54 on junctions. Phase 10C.3 should regenerate every label with one profile
  version.
- **App.** The route profile has a Speed tab:
  - It switches between constant and geometry-adjusted speeds and shows requested and simulated
    speeds.
  - The frozen v1.0 estimate is withheld in geometry-adjusted mode.

### Dynamic-speed dataset and first models (Phase 10C.3A)

A 20,000-configuration dataset was labelled entirely with the dynamic-speed simulator, and seven
models were trained on it. The full report is
[docs/v2_dynamic_20k_10c3a.md](docs/v2_dynamic_20k_10c3a.md).

- **Specification.** `dsp-1`, the typical driver, 20 m grades, `unpaved-v2-evidence` friction,
  and no road width. No constant-speed label is reused.
- **Data.** 20,000 configurations × 2,000 trials, half real and half synthetic:
  - one third of training under ordinary weather;
  - new deep-snow and uphill-stop strata;
  - 14,496 eligible rows;
  - 24 min on six workers, 1.16 GB peak memory, 475 MiB on disk.
- **Expandable.** A larger plan keeps every existing row and the fixed validation cohorts, and
  computes only new rows.
- **Models.**
  - XGBoost `reg:logistic` with dynamic-speed interactions is best: validation MAE 0.029, R² 0.976.
  - On partial ice its MAE is 0.035, against 0.070 without the interactions.
  - LightGBM and XGBoost tie on representative real rows (0.023).
- **Development routes.** MAE 0.057 against matching dynamic simulations. The interactions do not
  help significantly there, and every model underestimates.
- **Controlled 5% ice.** The simulator gives 1.00 and the best model 0.90.
- **Next.** Expanding to 50,000 is justified for validation accuracy, but more real windows
  should be built first.

### Geographic expansion and 50,000 configurations (Phase 10C.3B)

The full report is [docs/v2_dynamic_50k_10c3b.md](docs/v2_dynamic_50k_10c3b.md).

- **Audit.** A coverage matrix of road categories, features and hard rules against the 1,194 km
  of development-route windows.
  - The frozen rule that rejects turn radii *above* 495 m blocks a third of long-route distance.
    It should become one-sided in a future versioned release; it was not changed.
- **Physics.** dsp-1 has no aerodynamic drag and no speed-dependent friction. Requested speeds
  stay ≤ 60 km/h, and highway speeds need a separately versioned simulator.
- **Real windows.** 4,468 new training windows across New England and New York, including
  motorways, ramps and bridges; 5,842 training windows in all.
- **Dataset.** 50,000 configurations, of which only the 30,006 new rows were simulated. All
  20,000 earlier labels are identical.
- **Models.**
  - XGBoost with dynamic interactions on 50k: MAE 0.023 against 0.029 on the fixed cohorts, and
    0.039 against 0.057 on the development routes.
  - The gain comes almost entirely from more rows; new geography helps only the new regions.
- **Long routes.** A development-only harness analysed 1,737 km (8 routes up to 338 km) in
  65 min with under 1 GB of memory.
  - The frozen model supports 51% of the distance.
  - The experimental model covers 4%, because 94% of the distance is posted above 60 km/h.

### Feature selection and long-route coverage (Phase 10C.3C)

The full report is [docs/feature_selection_10c3c.md](docs/feature_selection_10c3c.md).

- **Features.** Removing eight inputs from the experimental model (125 → 117) does not reduce
  accuracy on 50k with five seeds:
  - net grade, elevation gain and loss;
  - total turning angle;
  - three stop counts;
  - transmission.

  The frozen v1.0 schema (84 inputs) is unchanged. No weather variable was a direct model input.
- **Transmission** enters no constraint or label. It remains a vehicle choice with a qualitative
  note about uphill starts on snow and ice.
- **Long routes.** Routes up to 500 km are analysed in 40 km sections at their arrival times.
  - Modes: Full route, Mountain sections and Last mile (1, 3, 5 or 10 km).
  - Coverage is reported in five classes by distance: model supported, limited confidence,
    outside the model domain, insufficient data and basic analysis only.
  - Uncovered stretches are dashed on the map and never treated as zero risk.
- **Coverage.**
  - On three long development routes the frozen model has a value on 43–81% of the distance.
  - Most of the rest is blocked by its rule against curves gentler than 495 m.
  - A last-mile analysis takes 15–85 s cold and a few seconds warm.

### Independent physics verification (Phase 10C.4A)

The full report is [docs/physics_verification_10c4a.md](docs/physics_verification_10c4a.md).
Every quantity was recomputed from first principles in `scripts/physics/verify_physics_10c4a.py`, without
calling production physics helpers.

- **Equations.** They are exact rigid-body force balances with no small-angle simplification:
  - 2,065 analytic checks agree to 8 × 10⁻¹⁵;
  - Monte Carlo rates match closed-form probabilities;
  - DSP-1 and the surface water balance are exact to rounding.
- **Labels.** 52 stratified 50k rows reproduce bit-for-bit and recompute independently to
  10⁻¹⁵. Invariants hold on all 50,000 rows.
- **2,000 trials are enough.**
  - Route-rate RMSE is 0.0047, with 95.5% interval coverage.
  - The squared validation Monte Carlo error is 1.6% of model MSE.
  - Plausible alternative assumptions move labels 4–20 times more.
- **Bugs.**
  - The long-route slowed share was an unweighted mean over padded sections. It affected the
    app only and is fixed.
  - The configured 20 m stop-grade window is never used; 10 m is. It changes 1 in 120
    hill-start labels and no route labels. Recorded, not changed.
- **Largest limitations** for winter mountain roads:
  - air temperature stands in for pavement temperature, with no longwave cooling;
  - uncalibrated friction bands and driver presets;
  - no packed snow, evaporation or salt chemistry;
  - no grade load transfer.
- **The 50k dataset does not need regeneration.** It is ready for independent ML evaluation as a
  synthetic benchmark, not as a validated safety model.

### ML reliability and generalisation (Phase 10C.4B)

The full report is [docs/ml_reliability_10c4b.md](docs/ml_reliability_10c4b.md), produced by
`scripts/models/ml_reliability_10c4b.py`. The experimental V2 `xgb_dyn` model was refitted with frozen
parameters, five seeds and both schemas. Everything is measured against the simulator, on train
and validation rows only.

- **Integrity.**
  - No leakage across splits: no shared roads, geometries, weather histories, cells or windows
    within 15 m.
  - Preprocessing uses training data only.
  - Training and live features are identical on 500 rebuilt rows.
- **Accuracy on validation.**
  - MAE 0.023, RMSE 0.048, R² 0.985, 95th-percentile error 0.10.
  - 1.1% of rows are off by more than 0.20.
  - The 117-input model is equivalent: paired ΔMAE −0.0001 (−0.0003 to +0.0002).
- **Underestimation.**
  - 6.2% of rows the simulator puts at ≥ 0.5 are predicted below 0.5. The mean shortfall is
    0.07, and the rate is 2.3% beyond Monte Carlo noise.
  - No row has a simulated rate ≥ 0.75 and a prediction ≤ 0.25.
  - Errors concentrate in deep or prolonged snow, steep descents, traction devices and gravel.
- **Calibration against the simulator.** Slope 0.99 with ECE 0.008, but a 0.02–0.03 S-shape in
  mid-range.
- **Flagging unreliable predictions.**
  - The training-range check flags none of the 51 large errors.
  - An error model or seed spread works better. Withholding 10% of rows removes 44 of them.
  - Split-conformal intervals cover 92% at 90% overall, but only 87% in deep snow and at uphill
    stops.
- **Development routes.**
  - Window MAE is 0.038, with Kancamagus at 0.068 and biased low.
  - The route maximum depends on where windows are cut.
  - These routes were used in earlier phases, so they are not independent test data.

V2 is ready for a frozen test as a simulator surrogate once the schema, an eligibility and
uncertainty gate, and the metrics are fixed in advance.

### External validation against road sensors (Phase 10C.4C)

The full report is [docs/external_validation_10c4c.md](docs/external_validation_10c4c.md),
produced by `scripts/surface/external_validation_10c4c.py`. The unchanged surface reconstruction was run
hour by hour for two winters (2024–25 and 2025–26) at 15 public RWIS sensors in Vermont, New
Hampshire and Massachusetts, most on mountain or destination access roads. It was compared with
the sensors and with nearby airport and snow-depth stations. Nothing was tuned.

- **Weather inputs agree.**
  - Air temperature MAE is 1.3 °C for the GFS history the app uses and 1.8 °C for ERA5.
  - ERA5 detects ground snow cover at 98% recall and 92% precision.
  - Freezing rain arrives as snow in 31–34% of its hours (corrected in 10C.5D from 66–74%, which counted freezing fog).
- **Pavement temperature is reasonable, with clear biases.**
  - MAE is 2.6–2.9 °C, and 82% of observed 0 °C crossings are matched within 6 hours.
  - Daytime pavement is about 3 °C too warm.
  - Night-time cooling below air temperature is mostly missed.
- **Surface states do not agree.**
  - On these maintained highways the model reports snow or ice in 69% of hours against 19%
    observed, with precision 0.23 and recall 0.82.
  - Black ice detection is poor: precision 0.05, recall 0.11.
  - Salt, evaporation and snow albedo are missing, and the plowing scenarios do not fix this.
- **Accessibility cannot be validated.** No public data links road conditions to whether real
  vehicles got through. Closures and crashes were not used as labels.

Surface states are therefore untreated-road scenarios, not estimates of the observed road. Only
the weather inputs and the freezing and thawing timing are supported by observations.

### Observation audit and calibration design (Phase 10C.4D)

The full report is [docs/observation_audit_10c4d.md](docs/observation_audit_10c4d.md), produced
by `scripts/surface/observation_audit_10c4d.py`. It audits the 10C.4C sensors before any physics is
changed. Nothing was calibrated.

- **Pavement temperature is a usable calibration target** at 13 of the 15 stations. There are no
  stuck or out-of-range values and no drift across the winters archived since 2019–20.
- **Surface codes are only partly usable.**
  - Vermont's codes behave physically but never include Ice or Snow: frozen states arrive as
    Slush or Snow/Ice Warning.
  - New Hampshire's codes are inconsistent with physics: "Ice" appears in rain and at warm
    pavement, and "Dry" never appears. They are excluded.
  - The three Massachusetts stations report no code.
  - Ice and black-ice detection cannot be evaluated with these sensors.
- **Classification choices matter as much as physics.** Reading the ambiguous Vermont codes
  differently changes frozen precision from 0.06 to 0.32. Even the most generous reading leaves
  the model predicting snow or ice about three times too often.
- **Benchmarks on identical hours:**
  - The surface model does not beat raw air temperature for pavement temperature: 2.99 against
    2.98 °C with ERA5. It loses by day and wins at night.
  - A simple precipitation rule beats it for frozen states: balanced accuracy 0.69 against 0.66.
- **First physics target:** daytime solar heating. Pavement runs about 3 °C above air by day in
  observations, and about 6 °C above in the model.
- **Representativeness:** every station is on a maintained state highway, while about 70% of
  road miles in White Mountain destination towns are town, private, federal or unmaintained
  roads. Sensor results must not be carried over to driveways.
- **Protocol for future calibration:**
  - Calibrate on earlier winters at the same stations, cross-validated by winter and station.
  - Confirm once on winter 2026–27 at stations never downloaded.
  - The two inspected winters are development data, not a test set.

### Experimental pavement temperature model (Phase 10C.5A)

The full report is [docs/pavement_calibration_10c5a.md](docs/pavement_calibration_10c5a.md); the
protocol, frozen before calibration, is
[docs/pavement_calibration_protocol_10c5a.md](docs/pavement_calibration_protocol_10c5a.md). The
model is `src/slopeaware/surface/pavement_v2.py`, and the script is
`scripts/surface/pavement_calibration_10c5a.py`. The application still uses the production model;
nothing in it changed.

- **The model.** A surface energy balance with:
  - albedo;
  - parameterised longwave;
  - wind-dependent convection;
  - a 2 m conduction column, spun up from ERA5 since 1 September.

  With these processes switched off it reproduces the production model exactly.
- **Accuracy.** On development winters 2024-25 and 2025-26 (13 stations, 72,887 hours), pavement
  temperature MAE is 2.33 °C, against 2.95 for ERA5 air and 2.93 for the production model.
  - Daytime bias falls from +2.7 to −0.2 °C.
  - Night accuracy does not improve: the night bias is −1.8 °C.
  - About half of that night bias comes from ERA5 air being too cold at night.
- **Calibrated parameters.** Asphalt albedo and the convection coefficient settle at their
  physical upper bounds. They compensate for missing processes (likely shading and wet-surface
  cooling) rather than measuring them.
- **Status.** It is not ready to replace the production model. Labels in the 50k dataset that
  depend on simulated surface temperature (surface state, friction, constraint exceedance)
  would change if it did.

### Night bias and thermal initialisation (Phase 10C.5A.1)

The report is [docs/pavement_night_10c5a1.md](docs/pavement_night_10c5a1.md); the protocol
addendum is [docs/pavement_night_protocol_10c5a1.md](docs/pavement_night_protocol_10c5a1.md),
and the script is `scripts/surface/pavement_night_10c5a1.py`. The model, now `pavement-v2.1-experimental`,
gains optional sky-emissivity formulas, terrain sky view and shading, and a climatological
initial profile; its defaults still reproduce 10C.5A. Production is unchanged.

- **Night bias.** Of the −1.8 °C night bias:
  - about 0.8 °C is ERA5 air and dew point being too cold;
  - about 0.3 °C is the Brutsaert longwave formula;
  - terrain, initialisation and conduction each explain 0.2 °C or less;
  - about −0.7 °C remains with observed forcing, equivalent to roughly 15 W/m² of unmodelled
    heat. Traffic, trees or road structure may supply it, but none was measured or invented.
- **Parameters at their bounds.** Daytime errors favour a higher albedo and stronger convection
  than physically plausible; night errors favour the opposite.
- **Recommended candidate.** Prata longwave with DEM terrain, refitted, and a 30-day
  climatological start.
  - Development MAE 2.15 °C against 2.33 for 10C.5A and 2.93 for production.
  - Night bias −1.5 °C.
  - Freeze and thaw timing and false freezing remain worse than production.
  - The albedo is still at its bound, which points to missing wet-surface cooling.
- **Initialisation.** A full season of history is unnecessary. 30 days from a climatological
  ground profile matches it within 0.05 K. 72 hours is within 0.11 K and does not raise MAE.

### Surface water, evaporation and road drying (Phase 10C.5B)

The report is [docs/surface_water_10c5b.md](docs/surface_water_10c5b.md); the protocol is
[docs/surface_water_protocol_10c5b.md](docs/surface_water_protocol_10c5b.md), and the script
is `scripts/surface/surface_water_10c5b.py`. The experimental water model,
`src/slopeaware/surface/surface_water.py`, adds:
- evaporation, using the energy balance's own transfer coefficient, with its latent heat;
- overflow drainage, as in METRo, RoadSurf and NORTRIP;
- optional dew, frost and sublimation.

Production is unchanged.

- **Before.** The production and 10C.5A.1 models keep 0.5 mm of water on the road for ever. That water refreezes every night, so a modelled road never dries after rain.
- **After.** With evaporation and overflow drainage, 85% of Vermont rain episodes dry, and 65% within 3 h of the road sensor.
  - Wet/dry balanced accuracy rises from 0.52 to 0.68.
  - False frozen alarms fall from 0.68 to 0.60.
  - Temperature MAE is unchanged (2.14 °C).
- **Rejected.** Dew/frost (no surface gain) and sublimation (temperature 0.17 °C worse).
- **Regressions.**
  - Night bias and freeze/thaw timing get worse. The permanent film had been hiding the cold night bias with its latent heat.
  - Asphalt albedo stays at its calibration bound after refitting.
- **What remains.** About 80% of the remaining false alarms coincide with likely salt treatment or plowing (liquid reported below 0 °C, or snow lingering after storms). That is the next phase's subject. Lengthening the store window to 30 days without plowing makes results much worse.

### Winter maintenance and salt (Phase 10C.5C)

The report is [docs/winter_maintenance_10c5c.md](docs/winter_maintenance_10c5c.md); the
protocol is [docs/winter_maintenance_protocol_10c5c.md](docs/winter_maintenance_protocol_10c5c.md),
and the script is `scripts/surface/winter_maintenance_10c5c.py`. The experimental model,
`src/slopeaware/surface/winter_maintenance.py`, adds:
- plow passes that leave residual snow;
- NaCl brine with the CRC freezing-point table, solved as an ice–brine equilibrium;
- scatter, traffic and wash-off losses of salt.

Treatment schedules are assumptions built from ERA5 by one rule at every station. No treatment
record exists, nothing is inferred from road class, and nothing is fitted. Production is
unchanged.

- **Surface classes.** On maintained highways, plowing and salting (M3) improve the surface classes on both partitions:
  - false frozen alarms fall from 0.60 to 0.28;
  - frozen and wet/dry balanced accuracy each rise by about 0.06;
  - post-storm recovery within 3 h of the sensor rises from 0.10 to 0.39;
  - freeze/thaw timing within 3 h rises from 0.63 to 0.83.
- **Temperature.** It improves on calibration winters but is 0.03 °C worse on development winters. Salt keeps water liquid below 0 °C, and that brine evaporates while snow does not sublimate.
- **Store history.** Explicit maintenance removes almost all of the 30-day store penalty (+0.24 °C becomes +0.016 °C), but narrowly misses the pre-registered bound, so 72-hour stores stay.
- **Identifiability.** Frequency, delay and dose are not identifiable. Results depend most on the snow left after plowing, for which there is no published value.
- **Unmaintained roads.** Private and unmaintained roads (no maintenance, M0) cannot be tested with these stations.

### Surface model final audit (Phase 10C.5D)

The report is [docs/surface_audit_10c5d.md](docs/surface_audit_10c5d.md), and the script is
`scripts/surface/surface_audit_10c5d.py`. The precipitation-type audit that preceded it is
[docs/precipitation_type_audit.md](docs/precipitation_type_audit.md).

- **Precipitation evaluation fixed.** The 10C.4C rule matched freezing fog and counted shared airports per site. Freezing rain reaches the surface model as snow in 31–34 % of airport freezing-rain hours, not 66–74 %.
- **Conditions.** The classifier distinguishes dry, wet, fresh snow, packed snow, ice and slush as defined. Packed snow never occurs in the 50k data, because compaction is off, and fresh snow over packed snow would classify as "mixed" anyway. It can be evaluated directly as an explicit state through the label path.
- **Vehicle connections.**
  - Snow depth changes rolling resistance and clearance, but not friction.
  - Ice thickness changes nothing beyond 0.011 mm.
  - Plowing never restores friction, and salt and sand have no physical effect.
  - Under the 50k mixture policy, wet ice and slush draw wet-pavement friction in half of their trials. That is optimistic, and changing it needs a new label version.
- **Bug fixed.** Slush sections under the mixture policy were wrongly flagged as unsupported in the metadata. Labels are unchanged.

### Friction evidence and label sensitivity (Phase 10C.6A)

The report is [docs/label_sensitivity_10c6a.md](docs/label_sensitivity_10c6a.md), and the script is
`scripts/physics/label_sensitivity_10c6a.py`. Candidate label rules live only in
`src/slopeaware/experimental/`. No model, dataset or frozen label was changed.

- **Evidence.** Published tyre tests were compared with the friction registry, with braking, traction and lateral kept apart (34 measurements). The registry's dry and wet values sit at the level of car ABS braking averages. Packed snow is conservative. Ice for "winter" tyres matches Nordic studless tyres and is about twice the Central-European tyres measured, and studded lateral grip on ice is optimistic. No source gives wet-ice friction at road speed, but every source puts wet ice at or below dry ice.
- **Paired reruns.** 3,703 sampled 50k routes were rerun with the same seeds under 8 variants. The frozen variant reproduces the stored labels exactly.
- **Wet ice** is the material issue. Using the ice row instead of the half-wet-pavement draw raises the route rate on 13 % of eligible routes (+0.25 on routes with wet ice) and moves about 770 routes into the high band; no label goes down.
- **Slush** using its own row adds +0.15 where slush occurs, but only 288 eligible routes have it.
- **Compaction** (needed for packed snow, and for fresh over packed snow) moves labels both ways with little net effect. It makes 5.6 % of routes ineligible, because packed snow on unpaved roads has no friction row, and its rate has no evidence behind it.
- **Decision.** A new label version (wet ice to the ice row, slush to its row) and relabelling of the roughly 10,000 affected routes are justified. Compaction and registry recalibration are not part of it. Nothing was regenerated.

### Versioned v3 label rules, pilot (Phase 10C.6A.1)

The report is [docs/label_v3_pilot_10c6a1.md](docs/label_v3_pilot_10c6a1.md).

- **Rules and config.** The rules are in `src/slopeaware/experimental/label_rules.py`, with two versions: "v2" (frozen) and "v3-exp1". The config `configs/experimental/label_v3_exp1.json` names its base (the 50k config) and its label rules, and may override nothing else.
- **What v3-exp1 changes.** Wet ice uses the ice row, and slush uses its own row. Coefficients, compaction (off), plan and seeds are unchanged. Production code and defaults are untouched.
- **Pilot.** 300 routes, each run as production, "v2" and v3-exp1.
  - "v2" matches production exactly over the whole output, and reproduces all 15 stored targets.
  - v3 leaves features unchanged. It raises wet-ice routes by +0.31 on average and slush routes by +0.11; other routes do not change.
- **Not done.** No v3 dataset was generated and no model was retrained.

### Vehicle dynamics and accessibility validation (Phase 10C.6B)

The report is [docs/vehicle_validation_10c6b.md](docs/vehicle_validation_10c6b.md). Sources and test conditions are in [docs/vehicle_evidence_10c6b.md](docs/vehicle_evidence_10c6b.md).

- **Mathematical correctness.** Traction, steepest grade, braking, cornering and the friction ellipse match independent closed forms to machine precision. Monte Carlo 50 % grades match the closed form within 0.5 points.
- **Experiments.** 13,564 controlled runs through the unchanged simulator:
  - grades 0–30 %, seven surfaces, snow 0–45 cm;
  - seven tyre/device options, four drivetrains;
  - climbing, hill starts, descents and hairpins;
  - v2 and v3-exp1 rules.
- **Against published tests.**
  - Consistent: packed-snow climbing and braking, tyre ordering, snow socks, fresh-snow resistance.
  - Not consistent:
    - hill starts are labelled exactly like steady climbing;
    - RWD uses the FWD driven-axle share, with no weight transfer, and AWD is understated;
    - ice stops are 1.7–2.5× shorter than measured;
    - dense snow resistance is too low;
    - deep-snow immobilisation is missing from the route label.
- **Ranked corrections** are listed in the report. None was implemented. Labels, equations, datasets and models are unchanged.

### Drivetrain, weight transfer and hill starts (Phase 10C.6B.1)

The report is [docs/vehicle_dynamics_10c6b1.md](docs/vehicle_dynamics_10c6b1.md). Sources are in [docs/vehicle_dynamics_evidence_10c6b1.md](docs/vehicle_dynamics_evidence_10c6b1.md).

- **Experimental model "dyn-exp1".** It lives in `src/slopeaware/experimental/vehicle_dynamics.py`, with config `configs/experimental/vehicle_dynamics_exp1.json`.
  - Driven-axle load comes from a moment balance, with weight transfer from grade and acceleration. Geometry is the measured median for each class (NHTSA inertial database).
  - AWD is limited by its coupling's rear-torque range (manufacturer data).
  - A hill start must reach 0.3 m/s², the lowest successful instrumented hill start on snow (Michigan State Police 2015).
  - Labels only. Friction (including ice), snow, braking, cornering, features and production are unchanged.
- **Correctness.** Closed forms match an independent force balance to 2e−14 %. "v2" reproduces production and all stored targets in a 320-route paired pilot.
- **Against measurements.**
  - JAF 2017 test (original pages): 16 of 18 outcomes agree, 2 within the friction band. v2 gets two hill starts at 12 % wrong.
  - Michigan State Police RWD vs AWD Charger: measured AWD/RWD acceleration 2.04×; dyn-exp1 2.16×, v2 1.36×.
- **Effects.**
  - Packed snow, all-season tyres: RWD pickup climb 13.1 → 9.2 %, AWD 17.9 → 22.7 %. Restart limits fall by about 3 points.
  - Pilot route rates: RWD up (up to +0.46), AWD/4WD down, FWD hill starts up; 4 % of routes change category.
- **Not done.** No dataset regeneration, no retraining.

### Ice friction and braking (Phase 10C.6B.2)

The report is [docs/ice_friction_10c6b2.md](docs/ice_friction_10c6b2.md). Sources are in [docs/ice_friction_evidence_10c6b2.md](docs/ice_friction_evidence_10c6b2.md).

- **Why ice stops were too short.**
  - The simulator ignores the steep loss of grip near 0 °C. Paired vehicle tests lose 35–45 %; studded tyres lose 12 %.
  - The winter ice row (0.19) is above five of six temperature-stated vehicle tests (0.095–0.20 g; median 0.117).
  - Rig and peak friction overstate ABS vehicle performance.
  - JAF fitted chains and socks to summer tyres, not all-season.
- **Experimental model "ice-exp1".** It lives in `src/slopeaware/experimental/ice_friction.py`, with config `configs/experimental/ice_friction_exp1.json`. Only ice rows change:
  - Cold-ice braking is the median of temperature-stated whole-vehicle ABS tests, for summer, winter and studded tyres only. All-season and all-weather keep v2, for lack of tests.
  - One temperature curve applies to every ice row: factor 1 to −3 °C, then down to 0.60 at 0 °C (0.88 for studded tyres).
  - Direction ratios, device ratios, coverage and wet-ice handling stay as in v2.
- **Accuracy against 23 vehicle tests not used to build it.**
  - Typical error factor: 1.57 → 1.19. Points within ±25 %: 4 → 16. JAF 2017: 2.09 → 1.29.
  - Still off: all-season and socks on JAF ice (about 1.5×) and cold Nordic tyres (about 0.8×). Traction, lateral and downhill braking on ice lack direct tests.
- **Effects.**
  - Winter tyre at 0 °C: a 40 km/h level stop goes from 31 to 77 m (JAF: 79 m). The steepest stoppable downhill falls from 20 to 8 %. The FWD climb falls from 9.6 to 2.9 %.
  - In a 300-route icy pilot, route rates rise by +0.036 (v2 rules) and +0.045 (with v3-exp1 and dyn-exp1), mostly on warm ice and winter tyres.
  - v2 is identical to production and features are unchanged.
- **Not done.** No dataset regeneration, no retraining; deep snow, production and frozen artifacts are unchanged.

### Deep snow resistance and immobilisation (Phase 10C.6B.3)

The report is [docs/deep_snow_10c6b3.md](docs/deep_snow_10c6b3.md). Sources are in [docs/deep_snow_evidence_10c6b3.md](docs/deep_snow_evidence_10c6b3.md).

- **The 35 cm crossover case.** v2 drops every trial with an unknown interval, including trials already known to fail. It also sets the drag to NaN above 40 cm. The 0.01 rate covers only 89 % of trials, but no evidence supports a much higher central value: the immobilised CRREL light truck was 2WD, unchained, in denser snow, and no four-wheel-drive deep-snow test exists.
- **Experimental model "snow-exp1".** It lives in `src/slopeaware/experimental/snow_resistance.py`, with config `configs/experimental/snow_resistance_exp1.json`. Only snow drag and trial counting change:
  - Loose-snow drag scales with depth × density (0.018 per 10 cm at 100 kg/m³).
  - Sinkage uses a final density of 450–550 kg/m³, with the NRMM deep-snow multipliers.
  - Underbody drag adds 14–25 % of the snow drag once sinkage exceeds clearance (CRREL measured); this is not a failure in itself.
  - Packed snow is a constant 0.001–0.010.
  - Beyond the evidence (37 cm, 300 kg/m³, 14 cm excess sinkage), the drag at the edge is a lower bound. A trial counts as a physical failure only if it fails at that bound; otherwise it is unknown.
  - Confirmed exceedances count as known.
- **Accuracy against CRREL towing sets.** The median model-to-measured ratio is 1.10, against 1.27 for v2. Dense snow moves from 0.5× to 0.85×. The deep set reads 0.73× at central values.
- **Effects.**
  - Light snow drag at 30–35 cm falls to a third of v2.
  - Dense snow drag doubles at 10–20 cm.
  - Grid scenarios at 35–50 cm go from 0 % eligible to 23 % (light) or 48 % (dense).
  - In a 230-route snowy pilot, eligibility rises from 156 to 167 routes. Route rates change by −0.011 on average (−0.10 to −0.14 at 25 cm or more, about +0.01 in shallow snow).
  - v2 is identical to production and features are unchanged.
- **Main remaining error: traction.** Registry snow traction (all-season 0.30, chains 0.48) is above ASTM soft-pack values (0.17–0.22) and above the CRREL deep-snow value (about 0.22). As a result, deep-snow immobilisation is still under-predicted. *Revised in Phase 10C.6B.4:* the CRREL value is a net steady-speed lower bound, and measured loose-snow gross traction is 0.32–0.45, so traction is not shown to be the main error.
- **Not done.** No traction change, no dataset regeneration, no retraining; production and frozen artifacts are unchanged.

### Snow traction validation (Phase 10C.6B.4)

The report is [docs/snow_traction_10c6b4.md](docs/snow_traction_10c6b4.md). Sources are in [docs/snow_traction_evidence_10c6b4.md](docs/snow_traction_evidence_10c6b4.md).

- **Finding.** Fresh-snow traction is not shown to be optimistic. The registry reads it as gross tyre traction, with snow drag subtracted separately.
  - Loose snow on a firm base, all-season tyres: registry 0.30 (band 0.21–0.39); CRREL gross peak 0.32–0.45 at 2–31 cm; 0.29 on a thin loose layer.
  - Slope go/no-go tests in 10–15 cm of light snow imply 0.25–0.36.
  - Gross traction has no depth or density trend. Net traction falls through resistance, and snow-exp1 drag matches independent CRREL resistance data to within 0.025.
- **Where the uncertainty is.**
  - The traction metric, not the level: high-slip or spin-averaged values are 0.17–0.22, i.e. 0.58 of peak.
  - Fresh above packed is not general: groomed pack ≈ loose snow, while hard pack and soft new snow are lower.
  - Sock rows are above the measured sock / base-tyre ratio (1.37–1.46 against ≤ 1.26).
- **No corrected model.** No measurement supports one. The sensitivity variants in `src/slopeaware/experimental/snow_traction.py` change traction rows only (config `configs/experimental/snow_traction_sens.json`):
  - `trac-sens-low`: fresh × 0.58;
  - `trac-sens-high`: fresh × 1.17;
  - `trac-sens-socks`: socks = 1.26 × base.
- **Paired pilot.** 210 snowy 50k routes. v2 is identical to production and the stored labels, and features are unchanged. Weighted mean route exceedance changes by:
  - +0.19 (low) and −0.04 (high) under v2 physics;
  - +0.15 and −0.03 under v3 + dyn + ice + snow-exp1;
  - +0.02 on sock routes.
  - In controlled scenarios, density 100 → 250 kg/m³ moves restart grades by 1–6 points; the traction range moves them by 10–22.
- **Snow density.** Make it an explicit input for resistance and sinkage in the next dataset, not for traction.
- **Correction to 10C.6B.3.** Its "traction is the main error" claim is revised. The remaining deep-snow error is resistance near the clearance and multiplier thresholds, together with density.
- **Not done.** No coefficient change, no dataset regeneration, no retraining; production and frozen artifacts are unchanged.

### Integrated vehicle physics validation (Phase 10C.6C)

The report is [docs/integrated_physics_10c6c.md](docs/integrated_physics_10c6c.md). Experimental; production, frozen artifacts and datasets are unchanged.

- **Configuration.** `phys-exp1` (`configs/experimental/phys_exp1.json`, `src/slopeaware/experimental/integrated.py`) combines:
  - `v3-exp1` label rules;
  - `dyn-exp1` drivetrain and hill-start physics;
  - `ice-exp1` ice friction;
  - `snow-exp1` snow resistance and clearance.

  It keeps the v2 snow traction coefficients; `trac-sens-*` are sensitivity runs only. Pavement reconstruction stays separate (the loader rejects it).
- **Integration checks.**
  - Fixed module order; every patch is restored on exit; labels are deterministic.
  - No double counting: driven-axle share replaces η; snow drag is drawn once and reused at the start; wet ice is one ice contact.
  - Clearance stays outside the route rate.
- **Controlled grid.** 67,200 labels: 8 vehicle/drivetrain pairs × 7 tyres × 15 surfaces × 10 geometry cases × 8 variants.
  - Snow density now matters: at 30 cm, 100 kg/m³ gives 0.28 and 250 kg/m³ gives 0.44 (v2: 0.40 for both).
  - Hill starts on packed snow at 15 % order AWD/4WD 0 < FWD 0.40–0.50 < RWD pickup 0.83 (v2: 0.12 for all two-wheel drives).
  - Wet ice equals ice at 0 °C.
  - Modules are near-additive: mean |interaction| 0.027.
- **Published measurements.** 10 of 15 vehicle go/no-go outcomes for both v2 and phys; Brier score 0.21 → 0.15. Only 3 outcomes (Richmond 1993) are independent; JAF, MSP and CRREL rows are reused calibration evidence.
- **Paired pilot.** 4,358 stratified 50k routes (priority on mountain, driveway, private, unpaved and uphill-stop strata), identical seeds.
  - v2 equals production and the stored labels; features are identical in every run.
  - Weighted route exceedance: +0.062 (95 % CI 0.051–0.072). By module: rules +0.042, ice +0.021, dyn −0.005, snow −0.006, interaction +0.008.
  - Severity changes for 23 % of routes; eligibility rises from 74 % to 77 %.
  - Traction sensitivity: +0.12 / −0.01 on snow routes.
- **Unknowns.**
  - Reported rates always lie within the unknown bounds.
  - Eligible routes allow at most 10 % unknown trials; only 1 of 605 pilot decreases depends on unknowns.
  - The known-exceedance rule can only raise a rate.
- **Non-monotonic results.**
  - Downhill restarts in deep dense snow and drag before downhill bends are physical.
  - **All-weather tyres now beat studless winter tyres on ice**: ice-exp1 left the all-weather row at v2. Fix this before a new dataset.
- **Schema and live inputs.**
  - Snow density, clearance, wheel radius and axle geometry are label inputs. Clearance and geometry are already implied by the vehicle class; density is not observable live.
  - Fresh/packed depth is available live but not exported.
  - Train/serve mismatches matter more for priority strata: driveways and private roads are classified differently live, and traffic signals are not stops.
- **100k readiness.** Ready after three decisions:
  1. the all-weather ice row;
  2. unsupported unpaved materials: compacted, ground, fine gravel and sand are always unresolved, leaving 43–75 % of driveway, private and unpaved routes ineligible;
  3. whether snow density varies.

  Runtime: 0.22 s per configuration, about 65–80 min for 100k on 7 workers (1.5–2.5 h with last-mile oversampling).

### Final physics and dataset readiness (Phase 10C.6D)

The report is [docs/dataset_readiness_10c6d.md](docs/dataset_readiness_10c6d.md). Experimental: production defaults, the live default, frozen artifacts and existing datasets are unchanged. No model was retrained and the 100k dataset was not generated.

- **Configuration.** `phys-exp2` (`src/slopeaware/experimental/integrated.py`) is phys-exp1 plus four changes:
  - `ice-exp1.1`: all-season and all-weather ice levels from paired same-session ratios to winter tyres;
  - `snow-exp2`: fresh-snow density classes (light / typical / dense) at constant SWE;
  - `map-exp1`: material mappings, labelled `mapped_*` and kept apart from measured rows;
  - `sig-exp1`: traffic signals as stops with probability 0.5, in the label only.

  phys-exp1 is unchanged.
- **Tyres.** No ranking was imposed. All-weather no longer beats winter tyres on ice (54 → 0 controlled cells). All-season and all-weather now sit slightly below summer, inside overlapping bands; this is stated, not fixed.
- **Materials.**
  - Concrete, compacted, fine gravel, dirt, ground and gravel now have cover, tyre-transfer, equivalence or paved mappings, each flagged as an assumption.
  - Wet unpaved, sand and paving stones stay unsupported.
  - Pilot eligibility: driveway 54 → 94 %, private 45 → 96 %, unpaved 21 → 93 %; existing labels unchanged.
- **Snow density.** Enters drag, sinkage and the evidence domain. Labels move little because drag depends on SWE in the linear range. Live labels are marginal over the class prior.
- **Packed snow.** Never produced: compaction is off in both the training and the live reconstruction.
- **Consistency.**
  - One OSM ownership rule (`roads/access.py`). The live default stays VTrans; switch to `"osm"` with a new model.
  - Signal positions recovered from OSM.
  - Feature version `7D` adds fresh/packed depth and signal features through one extractor for training and live.
- **Generator.** `src/slopeaware/dataset/integrated_generation.py` (`igen-1`, `configs/experimental/dataset_phys_exp2_pilot.json`):
  - rebuilds the 50k rows exactly;
  - checkpointed, fingerprinted and resumable.
- **Pilot** (4,077 weighted configurations): eligibility 72.8 % (v2) → 75.9 % (phys-exp1) → 95.6 % (phys-exp2); phys-exp2 vs phys-exp1 +0.015 (CI 0.010–0.020), almost all from ice-exp1.1. 7C features equal the 50k in every row.
- **100k.** 26.6 configurations/s on 7 workers: about 1.1–1.5 h, 2.3 GiB peak, about 2 GiB on disk. Decided after review: compaction stays off and the ice-exp1.1 coefficients are kept with their documented uncertainty. Generation is paused.

### Interactive physics simulator demo (Phase 10C.6E)

The report is [docs/physics_simulator_demo_10c6e.md](docs/physics_simulator_demo_10c6e.md). Experimental and optional: the ML model stays the default, and production defaults, frozen artifacts and datasets are unchanged. No model was retrained, the 100k dataset was not generated, compaction stays off and the ice-exp1.1 coefficients are kept.

- **Selector.** After a live analysis, "ML model" or "Physics simulator (Experimental)". The simulator runs phys-exp2 Monte Carlo on the route's real windows (elevation, geometry, materials, signals, weather).
- **Surface.** The reconstructed surface with a maintenance scenario and snow density, or a chosen condition for the whole route: dry, wet, fresh snow (depth, density), packed snow, ice, wet ice or slush.
- **Vehicles.** The planner's vehicle plus up to three more, compared on the same road and random draws, and only where every vehicle could be simulated.
- **Results.** Any limit exceeded (95 % interval), expected length over a limit, traction, hill start, braking, cornering, combined grip, snow clearance, critical sections on the map, and the sections not simulated with the reason.
- **Long routes.** Uses the existing full / mountain / last-mile segmentation; parts not analysed in detail are marked "Not simulated".
- **Execution.** Background job, spawn process pool, progress, cancel, request and window caches. Quick 500 or detailed 2,000 trials (`POST /api/analysis/{id}/simulate`, `GET`/`DELETE /api/simulation/{sid}`).
- **Runtime** (simulation only, Apple M1 Pro, 4 workers):
  - Stowe access 0.3–0.7 s; the driveway approach 0.3–1.0 s.
  - Boston–Stowe mountain sections: 2.0 s quick, 5.8 s detailed or for three vehicles.
  - Boston–Stowe full: 4.2 s quick, 12–13 s detailed or for three vehicles.

  Repeats come from cache. The route analysis before it takes 3 s to 13 min.
- **Meaning.** Values are simulated constraint exceedance under assumed physics, not crash, accident or accessibility probabilities.

### Physics architecture (Phase 11D)

The label path takes one explicit, immutable `Physics` object instead of runtime patches. Dataset generation, the Monte Carlo and the live route simulator all pass it. Every experimental version is built with a pure `extend`, and the old `applied()` blocks remain as context-local forms for historical scripts. Numerical baselines for every physics version match bit for bit, and a concurrency test runs different physics in parallel threads. See [docs/physics_architecture_11d.md](docs/physics_architecture_11d.md).

## Limitations

In the offline demo the weather is a saved snapshot, not live data; live analyses retrieve it per request but are still model output, not road observations. Model history is not an observation, ERA5 is a coarse 0.1° cell at about 470 m, Open-Meteo has no freezing rain, NWS precipitation comes in 6 h blocks split evenly across hours, and the nearest station does not report snowfall. Forecasts alone cannot establish whether a road is icy, plowed, or passable, and a maintenance policy does not say when a road was last treated. Terrain data can also misrepresent the driving surface on bridges and in tunnels. The surface reconstruction is uncalibrated: it has been compared with public road sensors (Phase 10C.4C) but not tuned to them, so its ranges are scenario ranges, not confidence intervals, and on maintained roads it overstates snow and ice. The model has no longwave radiation, conduction, traffic or salt chemistry, so sunshine can melt snow below freezing and the 0.5 mm of water retained after rain refreezes into ice overnight. One ERA5 cell covers the whole route for past events, and the grid cells do not match the road elevation. The frozen model inherits all of this and adds its own error. Its window error on real routes is about three times its synthetic test error, it assumes one steady speed, and it is withheld on junctions, wide arterials, very steep or untrained surfaces. Any estimates should be used for trip planning alongside current road reports and local advisories.

## Development Setup

From the repository root with Python 3.12 installed, run the following commands on macOS or Linux.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --dry-run -e '.[api,dev]'
python -m pip install -e '.[api,dev]'
python -m pip check
python -m pytest
ruff check .
ruff format --check .
```

| Install | Adds |
|---|---|
| `.` | Route analysis, the simulator and the frozen v1.0 model |
| `.[api]` | The FastAPI backend |
| `.[training]` | Optuna, LightGBM and CatBoost for the model search |
| `.[research]` | Figures, Folium maps and the OSM extracts behind the real road windows |
| `.[dev]` | All of the above, with pytest and ruff |

The research scripts are indexed in [scripts/README.md](scripts/README.md); the layout and
conventions of the code are in [docs/codebase_organization_11e.md](docs/codebase_organization_11e.md).
What an analysis costs, and why, is in
[docs/performance_optimization_12.md](docs/performance_optimization_12.md).
