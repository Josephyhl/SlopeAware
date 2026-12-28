# SlopeAware frontend

A map-first winter route planner built with React, TypeScript, Vite, Tailwind CSS, MapLibre GL JS,
Recharts and Lucide. It has two modes, switched in the header or with `?mode=demo`:

- **Live** (default) talks to the FastAPI backend through the Vite proxy (`/api` →
  `http://127.0.0.1:8000`; set `VITE_API_BASE` for another origin). Address search, routes and
  every analysis come from real providers for the chosen route and departure. If the backend or a
  provider fails, the error is shown with a retry button; demo data is never substituted.
- **Offline demo** replays the saved Stowe study with no network calls except map tiles.

```sh
# terminal 1, repository root
source .venv/bin/activate
uvicorn slopeaware.api.app:create_app --factory --port 8000

# terminal 2
cd frontend
npm ci
npm run dev        # http://localhost:5173
npm test           # Vitest
npm run typecheck
npm run build      # production bundle in dist/
npm run preview    # serve the production bundle
```

Node 24 and npm 11 were used. The map loads OpenFreeMap tiles and fonts from the network.

## What is real

`src/data/stowe_route.json` is the Phase 9A export (`data/raw/stowe_route.geojson`): the OSRM
driving route from the Stowe Visitor Information Center to the Mansfield Base Area parking, with
its requested and snapped endpoints, OSRM distance (12,337.5 m) and duration (1,056.9 s). Route
and map data © OpenStreetMap contributors, ODbL.

`src/data/stowe_terrain.json` is the processed USGS 3DEP 1 m elevation written by
`scripts/routes/real_terrain.py`: raw and processed elevation, 30 m-window grade and reliable curve
radius every 5 m, the bridge spans and the provenance shown under Data sources in the analysis. `src/services/terrain.ts`
serves it in the direction of travel, so a reversed route flips grade signs and swaps gain and loss.

`src/data/stowe_road.json` holds the OpenStreetMap and VTrans attributes matched by
`scripts/routes/real_road_attributes.py`. `src/services/road.ts` serves them in the direction of travel;
reversing also flips stop signs tagged for one direction. The map's overlay button switches the
route colouring between surface condition, road snow and ice estimates, demo demand, road material, classification, winter maintenance policy
and access restrictions. Unknown values are dashed on the map and hatched in the summaries.

`src/data/stowe_weather.json` is the weather snapshot written by `scripts/routes/real_weather.py`: 145
hourly values (72 h before and 72 h after the retrieval time) for four route locations from
Open-Meteo GFS/HRRR and the NWS gridded forecast, KMVL station observations, the indicators and the
two historical event comparisons. `src/services/weather.ts` serves the hour of the chosen departure,
in Stowe local time, and refuses departures outside the snapshot. The UI shows the snapshot time
and never presents it as live; observations, model history, forecasts and missing values are drawn
differently.

## What is estimated or simulated

`src/data/stowe_surface.json` is the road surface reconstruction written by
`scripts/routes/real_surface.py`: snow, ice and water on the road for every hour of the weather snapshot,
for 10 weather units, both forecast providers and each maintenance scenario, plus sensitivity, the
two past events and the model readiness report. `src/services/surface.ts` serves it in the
direction of travel. Maintenance is an assumption chosen per jurisdiction; "unknown" shows the range
across scenarios, and "custom events" replays the events in `data/maintenance/stowe_custom_events.csv`. The UI labels these values as estimates, never as observations.

Route colouring by demand and the exceedance estimate in `src/services/demo.ts` are a hand-written
demo formula, not the frozen v1.0 model; even that model only approximates the share of synthetic
simulator trials exceeding a vehicle limit, and is not a crash probability or safety advice.

## Live mode

`src/services/live.ts` implements the same `Services` interface as `src/services/demo.ts`.
Typing three or more characters in an address field lists suggestions after a 300 ms pause
(`RouteService.suggest` → `GET /api/suggest`, Photon by komoot on OpenStreetMap data, US only,
nearest the other endpoint or the map view first); arrow keys and Enter pick one. Pressing Enter
with nothing highlighted, or the search button, runs the full backend geocoder
(`RouteService.search`, Nominatim by default), whose public server forbids autocomplete. `getRoutes` returns OSRM alternatives;
swapping the endpoints requests the real return route instead of mirroring the outbound one.
`DataService.prepare` starts a backend job, polls its stage and progress, cancels it on Cancel and
returns a `Bundle`: terrain, road, weather and surface in the same layout as the Stowe fixtures, plus
per-source availability with retrieval times. Road, weather and surface may be missing in a partial
result; the UI then marks them unavailable instead of guessing. Departures run from the next full hour to
72 h ahead, in the route's time zone; past departures cannot be chosen. The date and the time are
picked separately, and times are always shown with AM/PM whatever the browser locale.

Live mode shows the frozen v1.0 model through `ModelService` (`POST /api/analysis/{id}/estimate`):
the planner card gives the status, the largest single-window value across five maintenance
scenarios, marked diagnostic and shown with the measured simulator disagreement, a table per
scenario, the window bounds in a collapsed "not validated" section, the reasons for limited
confidence or for withholding the estimate, and the model's
version and hash. Changing only the vehicle, tire, device, transmission or speed reuses the
finished analysis and sends one batch request; Compare sends all 16 drivetrain and tire pairs at
once. Outside the training domain or with insufficient data the card says why and shows no
number. Seasonal closures and private or `access=no` roads are shown above the estimate. No model
values are drawn on the map, and the demo formula is never used in Live mode. See
[docs/model_applicability.md](../docs/model_applicability.md). Custom maintenance events entered
in the planner are sent to the backend, marked assumed, and evaluated as their own model scenario.

![Live App Gap analysis with the frozen model's diagnostic value](screenshots/desktop-model-estimate.jpg)
![Window bounds and applicability details, both marked not validated](screenshots/desktop-model-applicability.jpg)
![Vehicle comparison from one batch request](screenshots/desktop-model-compare.jpg)
![App Gap at a warm afternoon departure, withheld as outside the training domain](screenshots/desktop-model-outside.jpg)
![The model card in the mobile sheet](screenshots/mobile-model.jpg)

In demo mode the location fields only offer the two Phase 9A places and refuse other text instead
of pretending to geocode it.

## Layout

- `src/App.tsx`: puts the panels and the map together
- `src/hooks/`: route, analysis, model and selection state
- `src/map/`: MapLibre map, Golfler-style Positron recolouring, OSM raster fallback
- `src/components/`: planner, analysis, profile chart, vehicle comparison, data sources
- `src/services/`: service interfaces, the live API client (`http.ts`, `wire.ts`, `live.ts`), demo fixtures and route analysis
- `screenshots/`: desktop and mobile captures of the finished UI
