# Performance optimization (Phase 12)

An analysis gives the same result as before, to the last bit, and takes a fraction of the time.
The starting point and the method are in [performance_baseline_12a.md](performance_baseline_12a.md).

| Route | km | Cold before | Cold after | | Warm before | Warm after | |
| --- | --- | --- | --- | --- | --- | --- | --- |
| flat_5 | 5.3 | 18.8 s | 9.69 s | 1.9× | 3.88 s | 0.47 s | 8.3× |
| mountain_12 | 12.0 | 30.2 s | 12.9 s | 2.3× | 6.95 s | 0.69 s | 10.0× |
| flat_20 | 19.0 | 40.9 s | 19.7 s | 2.1× | 6.90 s | 0.92 s | 7.5× |
| mountain_32 | 32.3 | 54.4 s | 34.0 s | 1.6× | 13.4 s | 1.38 s | 9.7× |
| hills_42 | 42.3 | 75.7 s | 46.7 s | 1.6× | 14.7 s | 1.69 s | 8.7× |
| hills_49 | 49.2 | 71.3 s | 30.5 s | 2.3× | 19.5 s | 1.99 s | 9.8× |
| long_107 | 107.0 | 189.6 s | 79.5 s | 2.4× | 43.2 s | 4.25 s | 10.2× |

Cold: empty caches and the recorded provider latency. Warm: the same request again. On average
(geometric mean) a cold analysis is 2.0 times and a warm one 9.1 times as fast.

## What changed

| Step | Change | Why it helps |
| --- | --- | --- |
| 12B | Cache entries are written under their own name and moved into place; a damaged entry is requested again; analyses of the same road download an elevation window once; optional size limits | Safe sharing between analyses and processes. A damaged entry used to fail the analysis until it was deleted by hand |
| 12C | Road network, elevation, Vermont roads and the weather grid are requested at the same time; forecasts of known grid cells are fetched during the wait for elevation; elevation tiles stay open between neighbouring windows; two sections of a long route at once | A cold analysis mostly waited for one answer after another |
| 12D | The hourly surface model runs on plain numbers instead of pandas rows; road matching and the range check compare arrays; inputs shared by windows are computed once; snow resistance draws all trials together | The reconstruction was 55 to 74 % of a repeated analysis |
| 12E | Model inputs are shared out over the workers; a pool that lost a worker is replaced; simulated windows are summarized in route order | Second largest computation, and no restart after a crash |
| 12F | The server starts warm; large results are compressed; the page renders only what the pointer changes; demonstration data loads in demo mode only; status requests follow the elapsed time | First request, slow connections and a responsive page |
| 12G | Only the newest 20 results stay in memory, older ones are read from disk | Up to 200 results were kept, 8.6 MB each for a 107 km route |

## What did not change

- Equations, constants, resolution, the number of trials, random seeds and the frozen v1.0 model.
- The HTTP interface: the OpenAPI description is identical.
- How providers are asked: the same requests, one at a time per service, with a pause that begins when
  the last answer has arrived, and the same retries.
- Expiry: weather for an hour, road data and weather grid points for 30 days.

## Provider limits

An earlier version sent the National Weather Service up to 4 and VTrans up to 3 requests at once.
Their official pages do not show that this is acceptable, so it was taken back.

| Service | Published (read 2026-12-28) | Setting |
| --- | --- | --- |
| [National Weather Service](https://www.weather.gov/documentation/services-web-api) | There is a rate limit, but its value is not public. Nothing about parallel requests. A limited request can be repeated, typically within 5 s. The User-Agent should name the application and a contact | 1 at a time, 0.3 s pause, repeated after 2 and 4 s |
| [VTrans road data](https://maps.vtrans.vermont.gov/arcgis/rest/services/Master/General/FeatureServer?f=pjson) | 4,000 records per query. No request limit or terms found | 1 at a time, 0.2 s pause |

What this costs in a cold analysis, in seconds:

| Route | Before Phase 12 | One at a time (now) | 4 and 3 at once |
| --- | --- | --- | --- |
| flat_5 | 18.8 | 9.69 | 6.61 |
| mountain_12 | 30.2 | 12.9 | 12.0 |
| flat_20 | 40.9 | 19.7 | 16.7 |
| mountain_32 | 54.4 | 34.0 | 18.2 |
| hills_42 | 75.7 | 46.7 | 19.5 |
| hills_49 | 71.3 | 30.5 | 18.7 |
| long_107 | 189.6 | 79.5 | 49.9 |

`host_overlap` in `api/providers.py` holds the setting, should a provider confirm that more is
welcome. The first request to a service still runs before the others are handed over, so one that is
down gets as many attempts as before. The User-Agent names the application but has no contact yet.

## Correctness

Every benchmark hashes the complete, unrounded output: terrain, road attributes, weather, surface,
model inputs, estimates, speed profiles and simulations. All hashes of
the seven routes and the four weather conditions are identical before and after, in every mode.

Two differences remain, both on purpose:

- **Order of tied values.** The simulator names the window with the largest rate. When several
  were equal, the original named whichever a worker finished first: 10 different answers over 40
  finish orders. Now the first along the route is named. The value was always the same, and the
  comparison leaves only this place out.
- **Damaged cache files.** The original analysis failed; it now repairs the file.

Estimates keep the model's 32-bit precision while they are added up. An early version widened the
numbers first and differed in the last digit, so it was corrected.

| Check | Result |
| --- | --- |
| Backend tests | 1,208 passed, 1 expected failure |
| 165 bit-exact physics baselines | passed, not regenerated |
| Frontend tests, type check, production build | 70 passed, clean |
| Release v1.0 checksums | 9 of 9 files unchanged |
| OpenAPI description | identical |
| Install of `.[api]` in an empty environment | works |
| Cached against uncached results | identical |
| Provider outages (each of four services, and parts of the weather service) | same output as the original code |
| Snow resistance, 76,800 random cases against the original function | identical |
| Browser: demo, live, route switching, cancel, retry, mobile | passed |

Existing tests kept their assertions. One mock in `test_segmented.py` told the two sections apart
by the order of calls and now uses their arrival time, because they run at once.

## Offline benchmark (seconds)

| Route | Mode | Before, median / p95 | After, median / p95 | Speedup | CPU before | CPU after |
| --- | --- | --- | --- | --- | --- | --- |
| flat_5 | cold | 18.8 / 18.8 | 9.69 / 9.69 | 1.9× | 8.69 | 1.07 |
| flat_5 | cold local | 4.32 / 4.44 | 0.51 / 0.55 | 8.5× | 9.13 | 0.85 |
| flat_5 | new hour | 4.26 / 4.29 | 0.48 / 0.48 | 8.9× | 8.72 | 0.79 |
| flat_5 | warm | 3.88 / 4.64 | 0.47 / 0.64 | 8.3× | 8.31 | 0.80 |
| mountain_12 | cold | 30.2 / 30.2 | 12.9 / 12.9 | 2.3× | 18.4 | 1.86 |
| mountain_12 | cold local | 8.07 / 9.51 | 0.91 / 0.94 | 8.9× | 17.5 | 1.69 |
| mountain_12 | new hour | 6.46 / 6.97 | 0.69 / 0.70 | 9.3× | 16.4 | 1.48 |
| mountain_12 | warm | 6.95 / 8.38 | 0.69 / 0.71 | 10.0× | 17.7 | 1.45 |
| mountain_12 | warm, dry | 8.57 / 11.0 | 0.65 / 0.72 | 13.2× | 19.5 | 1.48 |
| mountain_12 | warm, snow | 5.93 / 5.99 | 0.61 / 0.68 | 9.7× | 15.4 | 1.38 |
| mountain_12 | warm, ice | 7.91 / 10.4 | 0.62 / 0.69 | 12.8× | 18.8 | 1.44 |
| mountain_12 | warm, mixed | 6.88 / 7.33 | 0.63 / 0.67 | 11.0× | 17.6 | 1.42 |
| flat_20 | cold | 40.9 / 40.9 | 19.7 / 19.7 | 2.1× | 19.1 | 2.41 |
| flat_20 | cold local | 7.74 / 7.91 | 1.01 / 1.08 | 7.6× | 21.0 | 2.08 |
| flat_20 | new hour | 7.80 / 7.98 | 0.90 / 0.91 | 8.7× | 21.6 | 1.96 |
| flat_20 | warm | 6.90 / 7.47 | 0.92 / 0.95 | 7.5× | 19.7 | 2.01 |
| mountain_32 | cold | 54.4 / 54.4 | 34.0 / 34.0 | 1.6× | 34.3 | 3.82 |
| mountain_32 | cold local | 13.9 / 16.3 | 1.57 / 1.65 | 8.9× | 35.4 | 3.53 |
| mountain_32 | new hour | 11.4 / 11.8 | 1.34 / 1.35 | 8.5× | 31.9 | 3.16 |
| mountain_32 | warm | 13.4 / 18.0 | 1.38 / 1.47 | 9.7× | 34.0 | 3.17 |
| hills_42 | cold | 75.7 / 75.7 | 46.7 / 46.7 | 1.6× | 36.2 | 4.57 |
| hills_42 | cold local | 15.2 / 16.9 | 1.74 / 1.75 | 8.7× | 37.6 | 4.00 |
| hills_42 | new hour | 14.8 / 16.0 | 1.66 / 1.67 | 8.9× | 37.6 | 3.91 |
| hills_42 | warm | 14.7 / 16.3 | 1.69 / 1.73 | 8.7× | 37.8 | 3.83 |
| hills_49 | cold | 71.3 / 71.3 | 30.5 / 30.5 | 2.3× | 52.3 | 5.72 |
| hills_49 | cold local | 24.8 / 29.5 | 2.31 / 2.33 | 10.7× | 51.0 | 4.86 |
| hills_49 | new hour | 20.5 / 21.8 | 2.00 / 2.02 | 10.3× | 47.1 | 4.60 |
| hills_49 | warm | 19.5 / 24.7 | 1.99 / 2.04 | 9.8× | 47.0 | 4.55 |
| long_107 | cold | 189.6 / 189.6 | 79.5 / 79.5 | 2.4× | 117.7 | 11.8 |
| long_107 | cold local | 44.1 / 44.3 | 4.78 / 4.86 | 9.2× | 112.7 | 12.3 |
| long_107 | new hour | 43.2 / 45.0 | 4.55 / 4.82 | 9.5× | 110.8 | 12.0 |
| long_107 | warm | 43.2 / 47.6 | 4.25 / 4.29 | 10.2× | 111.8 | 11.4 |

Both sides used the same recordings, machine, worker count and modes. The baseline ran first; four
alternating runs of old and new code afterwards gave the same picture (flat_5 3.8 and 3.9 s against
0.44 and 0.48 s, mountain_32 12.0 and 10.6 s against 1.17 and 1.15 s).

### Targets

| Distance | Cold target | Cold | Warm target | Warm |
| --- | --- | --- | --- | --- |
| 5 km | 3 s | 9.69 s, missed | 0.5 s | 0.47 s, met (p95 0.64 s, missed) |
| 20 km | 5 s | 19.7 s, missed | 1 s | 0.92 s, met |
| 50 km | 10 s | 30.5 s, missed | 2 s | 1.99 s, met (p95 2.04 s, missed) |
| 100 km | 20 s | 79.5 s, missed | 3 s | 4.25 s, missed |

No cold target is met. Local work with empty caches takes 0.51, 1.01, 2.31 and 4.78 s;
the rest is waiting for providers, which are asked for one thing at a time.

### By stage, warm (seconds)

| Route | Road network | Terrain | Roads | Weather | Surface | Model |
| --- | --- | --- | --- | --- | --- | --- |
| flat_5 | 0.01 → 0.01 | 0.08 → 0.07 | 0.16 → 0.06 | 0.21 → 0.10 | 2.86 → 0.12 | 0.55 → 0.08 |
| mountain_12 | 0.01 → 0.07 | 0.20 → 0.06 | 0.52 → 0.07 | 0.29 → 0.14 | 4.93 → 0.17 | 0.92 → 0.15 |
| flat_20 | 0.01 → 0.08 | 0.29 → 0.10 | 0.56 → 0.12 | 0.43 → 0.14 | 4.43 → 0.20 | 1.11 → 0.23 |
| mountain_32 | 0.02 → 0.14 | 0.46 → 0.12 | 1.16 → 0.17 | 0.57 → 0.18 | 8.06 → 0.33 | 2.23 → 0.36 |
| hills_42 | 0.03 → 0.20 | 0.57 → 0.17 | 0.99 → 0.26 | 0.67 → 0.20 | 9.14 → 0.35 | 3.10 → 0.42 |
| hills_49 | 0.03 → 0.20 | 0.81 → 0.22 | 3.04 → 0.37 | 0.80 → 0.23 | 10.6 → 0.37 | 3.98 → 0.50 |
| long_107 | 0.05 → 0.66 | 1.57 → 1.01 | 5.80 → 1.52 | 2.04 → 0.74 | 26.0 → 1.16 | 7.78 → 1.77 |

Stages overlap now. A stage's time is what it still took after the stages before it, and the sections
of long_107 run at the same time, so its columns add up to more than the total.

### Memory (MB)

| Route | Server before | Server after | With four workers before | after |
| --- | --- | --- | --- | --- |
| flat_5 | 190 | 173 | 678 | 644 |
| mountain_12 | 234 | 235 | 720 | 722 |
| flat_20 | 246 | 247 | 732 | 741 |
| mountain_32 | 326 | 305 | 811 | 777 |
| hills_42 | 306 | 314 | 789 | 795 |
| hills_49 | 407 | 440 | 890 | 917 |
| long_107 | 528 | 554 | 1012 | 1035 |

Peak memory of one analysis did not fall: the differences, −5 to +3 %, are within the variation between
runs. The gain is in a server that keeps running, see below.

### HTTP API (milliseconds)

| Route | Result | 1 vehicle | 12 vehicles | 500 trials | 2,000 trials |
| --- | --- | --- | --- | --- | --- |
| flat_5 | 2 → 24 | 49 → 25 | 117 → 43 | 1543 → 657 | 1549 → 186 |
| mountain_12 | 3 → 5 | 121 → 25 | 253 → 53 | 853 → 768 | 743 → 322 |
| flat_20 | 3 → 5 | 137 → 28 | 329 → 72 | 873 → 791 | 823 → 445 |
| mountain_32 | 24 → 8 | 410 → 30 | 820 → 86 | 2490 → 864 | 2838 → 746 |
| hills_42 | 7 → 10 | 271 → 40 | 685 → 123 | 1185 → 1021 | 1933 → 792 |
| hills_49 | 6 → 11 | 326 → 42 | 821 → 163 | 1407 → 1030 | 2526 → 1148 |
| long_107 | 12 → 17 | 1077 → 134 | 1907 → 317 | 2525 → 1654 | 5933 → 2556 |

The first estimate after a start is left out; it took 1.3 to 2.7 s and now takes 0.05 to 0.3 s, because
the model is loaded with the server. A result takes a few milliseconds more on a local
connection, for the compression that shrinks 244 kB to 63 kB and 4.9 MB to 408 kB.

### Caches

| Route | Requests, cold | Requests, new hour | Requests, warm | Elevation windows, cold | warm |
| --- | --- | --- | --- | --- | --- |
| flat_5 | 20 | 2 | 0 | 9 | 0 |
| mountain_12 | 34 | 2 | 0 | 21 | 0 |
| flat_20 | 37 | 2 | 0 | 33 | 0 |
| mountain_32 | 68 | 3 | 0 | 55 | 0 |
| hills_42 | 65 | 3 | 0 | 72 | 0 |
| hills_49 | 68 | 3 | 0 | 85 | 0 |
| long_107 | 176 | 7 | 0 | 193 | 0 |

The numbers of requests and windows are the same as before. A repeated analysis makes none (100 % hits), and one for
another hour renews only the forecast. The same analysis sent again within an hour returns the
finished job at once, also when 40 requests arrive together.

## Live providers

One run each with empty caches, on 2026-12-28. Providers vary by the minute, so these are examples
and not a comparison under equal conditions.

| Route | Before, cold | After, cold | After, warm |
| --- | --- | --- | --- |
| flat_5 | 22.3 s | 23.7 s | 0.44 s |
| mountain_12 | 29.0 s | 16.7 s | 0.63 s |
| flat_20 | 44.4 s | 20.3 s | 0.88 s |
| hills_42 | 157.3 s | 31.8 s | 1.45 s |

flat_5 was not faster live: this time the elevation catalog alone took most of 14.7 s. hills_42 had
waited for a weather timeout before. In other live runs the catalog answered with HTTP 502, which the
analysis reports as before, and one weather request timed out, so mountain_12 took 33 s.

## Page (headless Chromium)

| Measure | mountain_12 | hills_42 |
| --- | --- | --- |
| Click on Analyze to finished chart, warm service data | 8.3 s → 0.9 s | 14.9 s → 2.1 s |
| Status requests meanwhile | 10 → 6 | 18 → 11 |
| Main thread per pointer move over the profile | 63.1 ms → 7.0 ms | 103.8 ms → 9.1 ms |
| Main thread per pointer move over the map | 3.4 ms → 2.6 ms | 4.2 ms → 3.3 ms |
| Switch of the metric | 53 ms → 56 ms | 71 ms → 77 ms |
| JavaScript heap | 115 MB → 104 MB | 171 MB → 88 MB |
| Transferred on first load | 740 kB → 690 kB | 740 kB → 690 kB |

## Load, cancellation and failures

`stress_api.py`, recorded routes, two analyses at a time.

| Submitted together | Median before | after | p95 before | after | Per minute before | after |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 3.63 s | 0.43 s | 3.63 s | 0.43 s | 16 | 135 |
| 2 | 9.36 s | 0.83 s | 11.4 s | 0.92 s | 10 | 121 |
| 4 | 13.5 s | 1.16 s | 17.8 s | 1.74 s | 13 | 124 |
| 8 | 23.5 s | 2.84 s | 38.5 s | 4.57 s | 12 | 97 |
| 12 | 32.9 s | 3.10 s | 61.0 s | 5.65 s | 11 | 112 |

- Cancelling takes 63 ms (median) and at most 0.24 s, before 116 ms and up to 2.0 s. All 30 retries gave the
  undisturbed result.
- With 15 % of requests timing out, after each outage, after expiry and with every third cache entry
  damaged, the result is the undisturbed one.
- 80 analyses in a row: the server stays at 652 MB from the 30th on, with constant threads and open
  files. No partial file remains after shutdown.
- No worker process outlives the server, whether it ends by Ctrl-C, `kill`, `kill -9` or a crash. This was
  corrected after Phase 12: the first version of this report said so too, but it held for Ctrl-C only. `kill`
  left the analysis workers running, as it did before Phase 12, with about 125 MB each.
- A killed worker is replaced, and the next analysis is correct.

## Number of workers

Warm analysis, seconds, with CPU seconds in brackets:

| Workers | mountain_12 | hills_49 | long_107 |
| --- | --- | --- | --- |
| 1 | 1.19 (1.2) | 3.76 (3.8) | 7.29 (9.5) |
| 2 | 0.80 (1.3) | 2.39 (3.9) | 4.86 (9.5) |
| 3 | 0.71 (1.3) | 1.93 (3.9) | 4.15 (9.9) |
| **4** | 0.62 (1.3) | 1.75 (4.0) | 3.67 (9.9) |
| 6 | 0.58 (1.3) | 1.64 (4.3) | 3.49 (10.8) |
| 8 | 0.57 (1.5) | 1.68 (4.5) | 4.78 (11.8) |

Four stays the default. Each worker takes about 125 MB, so two are reasonable on a small server.

## What is left

1. **The elevation catalog** answers in 2 to 12 s, once per section, and is the longest single wait of
   a cold analysis. A local index of the tile outlines would remove it. It would need its own updates
   and a decision about provenance, so it is not part of this phase.
2. **The weather service** gets one request at a time, and most of the 20 to 68 requests of a new
   route up to 50 km go there. Asking the provider what it accepts is the way to more speed.
3. **Long routes** (over 50 km): the model inputs are the largest local part.
4. **Queue length.** Requests are limited per client but the queue is not, so a public server needs a
   limit in front of it.

## Tried and not kept

| Idea | Evidence |
| --- | --- |
| Derive weather grid cells from their outlines instead of asking for each point | 21 of 3,070 points got another cell |
| Keep reconstructed surfaces or parsed responses in memory | The faster model leaves too little to save for a second set of keys that could go stale |
| More than four workers | See the worker table; more CPU and memory for little time |
| Start the simulation processes early | 4 × 120 MB for a feature that is used on request |
| Reuse elevation windows between overlapping routes | Windows belong to exact positions, and the two alternatives between the same places share none. Cutting them on a fixed grid would change what is stored for every route |
| Memoize the profile chart further | Unnecessary once the pointer position left the React state |
| Compiled kernels (Numba) | A new dependency with its own start-up time, for a step that is no longer the largest |

## Commands

```bash
python scripts/benchmarks/route_performance.py record                      # needs the providers
python scripts/benchmarks/route_performance.py run --label after --repeats 3
python scripts/benchmarks/route_performance.py compare before after        # fails if an output differs
python scripts/benchmarks/stress_api.py --label after --long
python scripts/benchmarks/route_performance.py serve mountain_12 --port 8933 &
CHROME=/path/to/chrome node scripts/benchmarks/page_performance.mjs mountain_12 after.json
```

`before` was measured with the same script and `PYTHONPATH` set to the `src` folder of `ad91968`.

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `SLOPEAWARE_WORKERS` | 4 | Analysis processes |
| `SLOPEAWARE_MAX_JOBS` | 2 | Analyses at the same time |
| `SLOPEAWARE_WARM_START` | 1 | Start the workers and load the model with the server |
| `SLOPEAWARE_KEEP_INPUTS` | 20 | Newest analyses whose result and model inputs stay in memory |
| `SLOPEAWARE_CACHE_MAX_MB`, `SLOPEAWARE_DEM_CACHE_MAX_MB` | 0 (no limit) | Size of the two download caches |
