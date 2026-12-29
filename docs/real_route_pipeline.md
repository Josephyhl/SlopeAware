# Real-route pipeline

How a real route gets its geometry, elevation, road attributes, weather and reconstructed surface.
The worked example is the 12.3 km route from Stowe village to the Mansfield base area in Vermont,
which is also the offline demo. The same steps run for any US route through the
[backend](backend_api.md).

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

1. Bridge gaps of up to 25 m. In a route analysis a longer gap stays unknown and costs only its own length; the scripts treat it as an error.
2. Replace isolated spikes more than 1 m off a 25 m rolling median.
3. Interpolate across bridges between the abutments. Bridges come from OpenStreetMap ways and from DEM dips bounded by sample-to-sample grades above 25%. Where the DEM's cut continues past the mapped end of a bridge, the interpolation reaches up to 20 m farther, to the end of the step. A dip is looked for before and after spikes are replaced, and a bridge the route passes only at two separate places is two bridges.
4. Smooth with a Gaussian-weighted local linear fit (σ 5 m), which keeps constant grades exact.

Grade is measured over a centred 30 m window. On the Stowe route the 10–50 m windows give 11.3–11.8% for the steepest climb and 10.6–11.4% for the steepest descent; 100 m flattens them to 10.9% and 9.5%. 30 m spans several DEM pixels and a few metres of centreline error without hiding short pitches. Shorter windows overstate grade wherever the OpenStreetMap centreline drifts across a crowned or banked road.

Reliable curve radii come from the heading change over 20 m and 40 m windows and are kept only where the two agree within 25% for at least 10 m. Isolated polyline vertices fail that test.

The rules for bridge ends, dips and separate passes were added in Phase 13. The research road library uses the same processing. Its stored roads are unchanged, but a library generated again would differ slightly near bridges.

The DEM is bare earth, not the road deck. Bridges, tunnels, retaining walls and deep cuts can all differ from the surface you drive on. Outputs are written to `data/processed/stowe_terrain.{csv,geojson}`, `data/processed/stowe_terrain_summary.json`, `outputs/stowe_elevation_diagnostics*.png` and the frontend fixture.

## Real road attributes

`slopeaware.roads` matches OpenStreetMap ways (one Overpass request for the route's bounding box) and VTrans road centerlines to the route. Matching is a Viterbi pass over every 5 m sample: candidates within 15 m are scored by offset and heading difference, switching ways costs more unless they share a node, and an explicit unmatched state absorbs gaps. A single unmatched sample at the junction of two connected roads goes to the nearer one with low confidence. Parallel roads, side streets at intersections, footways and ski pistes therefore do not capture the route. Route geometry and distance are left unchanged; attributes are assigned to intervals that keep the OSM way ID, original tags, matching confidence, source and retrieval time.

```sh
python scripts/routes/real_road_attributes.py            # after scripts/routes/real_terrain.py
python scripts/routes/real_road_attributes.py --offline
```

Material comes only from explicit sources: OSM `surface` tags, and in Vermont the VTrans surface type where OSM has none. Whether a road is paved is kept apart from its material. A bare `surface=paved` or `surface=unpaved` says the first and leaves the material unknown, and nothing is inferred from road class. Public access and two-way traffic are inferred from the highway class and are marked `inferred`, separate from tagged values.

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
