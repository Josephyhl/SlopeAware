# Backend and live analysis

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
| `GET /api/analysis/{id}` | Status plus the result, including a summary of the last 1, 3 and 5 km (`approach`) |
| `DELETE /api/analysis/{id}` | Cancels a queued or running job |
| `POST /api/analysis/{id}/estimate` | Frozen v1.0 model for up to 24 vehicles on a finished analysis: applicability status, maintenance range, diagnostic window bounds, coverage by class with every reason, a comparison on the road all vehicles share, and the measured simulator disagreement (`simulator_check`). Optional `assumptions` state a material or maintenance for a stretch |
| `GET /api/suggest?q=` | Address suggestions while typing (Photon) |
| `GET /api/analysis/{id}/speed` | Assumed geometry-adjusted speed along the route; a simulation input, not advice |
| `POST /api/analysis/{id}/simulate` | Starts an experimental physics simulation for up to 12 vehicles (202); the web app's default result. The answer also has the route's coverage by class for the first vehicle, and results under each possible material where none is named. With `scope: "without_estimate"` it runs only where the frozen model has no estimate for one vehicle |
| `GET /api/simulation/{sid}` | Simulation status, progress and result |
| `DELETE /api/simulation/{sid}` | Cancels a simulation |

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

## Route experiments

These runs predate two later changes. Times are lower since Phase 12
([performance_optimization_12.md](performance_optimization_12.md)), and routes up to 500 km are now
analysed in sections, so the 50 km refusal in the last row no longer happens.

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
