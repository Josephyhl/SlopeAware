# Performance baseline (Phase 12A)

Measured on 2026-12-28 at `ad91968`, before any change of Phase 12, on an Apple M1 Pro (8 cores,
16 GB) with Python 3.12 and four worker processes. Other programs used about two cores, so single
numbers vary by 10 to 20 %.

## Method

`scripts/benchmarks/route_performance.py` records a real route once from the live providers: every
response, every elevation window and how long each host took. After that all runs are offline and
deterministic, because the answers, the clock and the departure come from the recording.

```bash
python scripts/benchmarks/route_performance.py record mountain_12
python scripts/benchmarks/route_performance.py run --label before --repeats 3 --conditions
python scripts/benchmarks/route_performance.py profile mountain_12
python scripts/benchmarks/route_performance.py compare before after
```

The recordings (`data/benchmarks`, git-ignored) contain provider data and stay on the machine.
`record` makes new ones; weather then differs, so before and after always have to be measured
with the same recording.

| Mode | Caches | Provider latency |
| --- | --- | --- |
| cold | empty | each request waits as long as the recorded host did, with the request spacing the application keeps |
| cold local | empty | none, so this is local work only |
| new hour | everything but the forecast | none |
| warm | full; the same request again | none |

Each measurement runs in new processes. Every run also hashes its outputs without rounding, which
is how later phases are compared with this one. `cold` runs once per route, because its waits are
fixed; its p95 is therefore the same number.

| Route | Terrain |
| --- | --- |
| flat_5, flat_20 | flat, Illinois, town and rural |
| mountain_12, mountain_32 | mountain roads, Vermont |
| hills_42, hills_49 | two alternatives between the same places, Vermont |
| long_107 | three 40 km sections, Vermont |

## Analysis, offline (seconds)

| Route | km | Mode | Median | p95 | CPU | Requests | Cache hits | DEM windows | road_network | terrain | roads | weather | surface | model |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| flat_5 | 5.3 | cold | 18.8 | 18.8 | 8.69 | 20 | 0 | 9 | 1.55 | 4.00 | 0.16 | 9.54 | 2.94 | 0.55 |
| flat_5 | 5.3 | cold local | 4.32 | 4.44 | 9.13 | 20 | 0 | 9 | 0.01 | 0.12 | 0.16 | 0.24 | 3.22 | 0.55 |
| flat_5 | 5.3 | new hour | 4.26 | 4.29 | 8.72 | 2 | 18 | 0 | 0.01 | 0.09 | 0.16 | 0.24 | 3.12 | 0.57 |
| flat_5 | 5.3 | warm | 3.88 | 4.64 | 8.31 | 0 | 20 | 0 | 0.01 | 0.08 | 0.16 | 0.21 | 2.86 | 0.55 |
| mountain_12 | 12.0 | cold | 30.2 | 30.2 | 18.4 | 34 | 0 | 21 | 0.97 | 8.84 | 1.60 | 10.8 | 6.93 | 1.01 |
| mountain_12 | 12.0 | cold local | 8.07 | 9.51 | 17.5 | 34 | 0 | 21 | 0.01 | 0.24 | 0.57 | 0.39 | 5.94 | 0.88 |
| mountain_12 | 12.0 | new hour | 6.46 | 6.97 | 16.4 | 2 | 32 | 0 | 0.01 | 0.21 | 0.51 | 0.31 | 4.54 | 0.85 |
| mountain_12 | 12.0 | warm | 6.95 | 8.38 | 17.7 | 0 | 34 | 0 | 0.01 | 0.20 | 0.52 | 0.29 | 4.93 | 0.92 |
| flat_20 | 19.0 | cold | 40.9 | 40.9 | 19.1 | 37 | 0 | 33 | 1.55 | 14.3 | 0.57 | 19.2 | 4.18 | 1.09 |
| flat_20 | 19.0 | cold local | 7.74 | 7.91 | 21.0 | 37 | 0 | 33 | 0.01 | 0.32 | 0.57 | 0.46 | 5.04 | 1.28 |
| flat_20 | 19.0 | new hour | 7.80 | 7.98 | 21.6 | 2 | 35 | 0 | 0.01 | 0.33 | 0.58 | 0.49 | 4.91 | 1.14 |
| flat_20 | 19.0 | warm | 6.90 | 7.47 | 19.7 | 0 | 37 | 0 | 0.01 | 0.29 | 0.56 | 0.43 | 4.43 | 1.11 |
| mountain_32 | 32.3 | cold | 54.4 | 54.4 | 34.3 | 68 | 0 | 55 | 1.00 | 6.53 | 3.81 | 33.1 | 7.74 | 2.13 |
| mountain_32 | 32.3 | cold local | 13.9 | 16.3 | 35.4 | 68 | 0 | 55 | 0.03 | 0.52 | 1.27 | 0.61 | 9.42 | 1.98 |
| mountain_32 | 32.3 | new hour | 11.4 | 11.8 | 31.9 | 3 | 65 | 0 | 0.02 | 0.45 | 1.19 | 0.54 | 7.18 | 1.98 |
| mountain_32 | 32.3 | warm | 13.4 | 18.0 | 34.0 | 0 | 68 | 0 | 0.02 | 0.46 | 1.16 | 0.57 | 8.06 | 2.23 |
| hills_42 | 42.3 | cold | 75.7 | 75.7 | 36.2 | 65 | 0 | 72 | 1.42 | 13.6 | 3.75 | 45.6 | 8.53 | 2.67 |
| hills_42 | 42.3 | cold local | 15.2 | 16.9 | 37.6 | 65 | 0 | 72 | 0.04 | 0.83 | 1.26 | 0.69 | 9.56 | 2.71 |
| hills_42 | 42.3 | new hour | 14.8 | 16.0 | 37.6 | 3 | 62 | 0 | 0.02 | 0.53 | 0.97 | 0.62 | 9.77 | 2.81 |
| hills_42 | 42.3 | warm | 14.7 | 16.3 | 37.8 | 0 | 65 | 0 | 0.03 | 0.57 | 0.99 | 0.67 | 9.14 | 3.10 |
| hills_49 | 49.2 | cold | 71.3 | 71.3 | 52.3 | 68 | 0 | 85 | 1.07 | 15.8 | 6.29 | 28.8 | 15.2 | 3.98 |
| hills_49 | 49.2 | cold local | 24.8 | 29.5 | 51.0 | 68 | 0 | 85 | 0.05 | 0.91 | 3.08 | 0.85 | 15.6 | 4.16 |
| hills_49 | 49.2 | new hour | 20.5 | 21.8 | 47.1 | 3 | 65 | 0 | 0.03 | 0.74 | 3.28 | 0.81 | 11.8 | 3.77 |
| hills_49 | 49.2 | warm | 19.5 | 24.7 | 47.0 | 0 | 68 | 0 | 0.03 | 0.81 | 3.04 | 0.80 | 10.6 | 3.98 |
| long_107 | 107.0 | cold | 189.6 | 189.6 | 117.7 | 176 | 6 | 193 | 4.44 | 56.6 | 13.6 | 78.1 | 27.6 | 8.93 |
| long_107 | 107.0 | cold local | 44.1 | 44.3 | 112.7 | 176 | 6 | 193 | 0.07 | 1.65 | 6.00 | 2.19 | 26.2 | 7.79 |
| long_107 | 107.0 | new hour | 43.2 | 45.0 | 110.8 | 7 | 175 | 0 | 0.04 | 1.54 | 5.91 | 2.00 | 25.5 | 8.00 |
| long_107 | 107.0 | warm | 43.2 | 47.6 | 111.8 | 0 | 182 | 0 | 0.05 | 1.57 | 5.80 | 2.04 | 26.0 | 7.78 |

Stage columns are medians of the stage timings. The dry, snow, ice and mixed cases replace the
temperature and precipitation of mountain_12:

| Route | Condition | Median | p95 | CPU |
| --- | --- | --- | --- | --- |
| mountain_12 | dry | 8.57 | 11.0 | 19.5 |
| mountain_12 | snow | 5.93 | 5.99 | 15.4 |
| mountain_12 | ice | 7.91 | 10.4 | 18.8 |
| mountain_12 | mixed | 6.88 | 7.33 | 17.6 |

## Analysis, live providers (seconds)

One run each while recording. These depend on the providers at that moment.

| Route | Cold | Requests | New hour | Requests |
| --- | --- | --- | --- | --- |
| flat_5 | 22.3 | 20 | 6.7 | 2 |
| mountain_12 | 29.0 | 34 | 8.4 | 2 |
| flat_20 | 44.4 | 37 | 8.2 | 2 |
| mountain_32 | 63.0 | 68 | 16.9 | 3 |
| hills_42 | 157.3 | 65 | 22.4 | 3 |
| hills_49 | 68.0 | 68 | 19.0 | 3 |
| long_107 | 247.7 | 179 | 59.9 | 7 |

hills_42 waited for a weather request that timed out and was repeated; long_107 for an elevation
catalog request that failed with 504 and was repeated.

Typical answer times: elevation catalog 2 to 12 s, address lookup 0.8 to 1.2 s (0.4 ms from the
cache), Overpass 0.9 to 1.5 s, OSRM 0.5 to 0.8 s, one elevation window 0.3 to 0.7 s, Open-Meteo
0.2 s, VTrans 0.1 to 0.2 s, National Weather Service 0.1 to 0.6 s.

## Peak memory (MB)

| Route | Cold | Warm | With the API and simulations | Each worker |
| --- | --- | --- | --- | --- |
| flat_5 | 145 | 190 | 378 | 122 |
| mountain_12 | 164 | 234 | 391 | 121 |
| flat_20 | 232 | 246 | 432 | 122 |
| mountain_32 | 306 | 326 | 365 | 121 |
| hills_42 | 221 | 306 | 444 | 121 |
| hills_49 | 343 | 407 | 619 | 121 |
| long_107 | 467 | 528 | 694 | 121 |

## HTTP API (milliseconds)

Medians over the HTTP interface with a finished analysis. The first estimate also loads the model.

| Route | Payload (kB) | First estimate | Result | Repeated submission | Status | 1 vehicle | 12 vehicles | Speed profile | 500 trials | 2,000 trials |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| flat_5 | 245 | 1263 | 2.0 | 1.5 | 1.1 | 49 | 117 | 5 | 1543 | 1549 |
| mountain_12 | 358 | 1316 | 3.1 | 1.8 | 1.2 | 121 | 253 | 8 | 853 | 743 |
| flat_20 | 420 | 1300 | 3.3 | 2.1 | 1.3 | 137 | 329 | 9 | 873 | 823 |
| mountain_32 | 715 | 2711 | 24.1 | 12.3 | 4.7 | 410 | 820 | 18 | 2490 | 2838 |
| hills_42 | 866 | 1509 | 6.6 | 3.0 | 2.3 | 271 | 685 | 18 | 1185 | 1933 |
| hills_49 | 1045 | 1543 | 6.3 | 2.4 | 1.3 | 326 | 821 | 21 | 1407 | 2526 |
| long_107 | 2024 | 1979 | 11.7 | 4.1 | 1.8 | 1077 | 1907 | 57 | 2525 | 5933 |

## Page (mountain_12, headless Chromium)

`scripts/benchmarks/page_performance.mjs`, median of three loads.

| Measure | Value |
| --- | --- |
| Transferred on first load | 740 kB |
| First contentful paint | 180 ms |
| Script time while loading | 103 ms |
| Click on Analyze to finished chart, warm caches | 8338 ms, 10 status requests |
| Same request again | 102 ms |
| Switch of the chart's metric | 54 ms |
| Main-thread time per pointer move over the map | 3.87 ms |
| Main-thread time per pointer move over the chart | 1.12 ms |
| JavaScript heap | 95 MB |

## Bottlenecks

A request with empty caches mostly waits; a repeated one mostly computes. Ranked by their part of
the total:

| | Cold (all routes) | Warm (all routes) | Kind |
| --- | --- | --- | --- |
| Weather | 36 to 61 % | 4 to 6 % | waiting: one request after another, at the spacing each provider asks for |
| Terrain | 12 to 35 % | 2 to 4 % | waiting: catalog, then windows one after another |
| Road surface | 10 to 23 % | 55 to 74 % | CPU, in the workers |
| Model inputs | 3 to 6 % | 13 to 21 % | CPU, in one process |
| Roads | 1 to 9 % | 4 to 16 % | CPU, and Vermont's service when cold |
| Road network | 2 to 8 % | under 1 % | waiting for one request |

1. **Weather, terrain and road requests run one after another**, although none needs another's
   answer. The waits add 14 s to the 5 km route and 146 s to the 107 km route.
2. **The road-surface reconstruction** steps through pandas rows, hour by hour, for every weather
   cell. In one process without workers it takes 38 of 42 s on mountain_12 and 109 of 127 s on
   hills_49. It is repeated in full for a repeated request.
3. **Model inputs** build one pandas row per window in a single process.
4. **Sections of a long route run one after another.**
5. **Road matching** compares each position with every candidate in Python.
6. **The first request after a start** waits about 1.2 s for the model, and for the workers.
7. **Estimates** take 0.1 to 2 s, most of it the range check, which looks up one value at a time.
8. The page loads the saved demonstration data (0.6 MB) in live mode too, sends results
   uncompressed (0.2 to 2 MB), and renders the whole page again for each pointer move over the map.

HTTP handling, serialization and polling take milliseconds and are not worth changing for speed.

One finding is not about speed: the original simulation reports a different window for tied
"largest" values depending on which worker finishes first (10 distinct results over 40 finish orders
of the same simulation). The values themselves are the same. The comparison therefore ignores the
place of ties.
