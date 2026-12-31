# Phase 10C.6E: interactive physics simulator demo

An optional, experimental analysis mode in the web app: the phys-exp2 simulator runs on the real road windows of an analysed route.

**Since [Phase 13.6](direct_calculation_13_6.md)** the results are calculated instead of drawn in random trials. Since Phase 13.7 they are the app's default. Sections 1, 2, 6 and 7 describe the app as it is now. The measurements, runtimes and screenshots in sections 3 to 5 are those of Phase 10C.6E, with 500 or 2,000 trials.

**What the numbers are.** Every value is the share of the assumed range of tire grip, snow and red lights in which a vehicle limit is exceeded, under assumed physics. It is not a crash, accident or accessibility probability, and it is not a validated safety recommendation.

**Unchanged in Phase 10C.6E.** Production defaults, the live ownership default (`vtrans`), the frozen v1.0 model and its artifacts, and existing datasets are all unchanged:
- the ML model stays the default mode (until Phase 13.7);
- no model was retrained;
- the 100k dataset was not generated (paused);
- automatic snow compaction stays off;
- the ice-exp1.1 tyre coefficients are kept with their documented uncertainty.

## 1. What the user sees

After an analysis in live mode the simulator runs by itself, and again after every change. Its result is the headline of the trip summary, and the final approach, the segment details, the data coverage and the Compare tab use it too. A selector switches all of them to **ML model v1.0**.

**Why it is the default (Phase 13.7).** v1.0 learned from an older simulator and is about 22 points away from this one ([comparison](model_v2_13_5.md#results)). It gives nothing on bare ice and needs roads like its training roads, while the simulator only needs friction data. Neither is validated against real driving.

The simulator's section offers the following.

| Control | Options |
|---|---|
| Road surface | **From weather**: the reconstructed surface, with a maintenance scenario ([usual maintenance](treated_roads_13_9.md) by default since Phase 13.9, none, plowed 1/3/6/12 h before, or the user's own events) and a fresh-snow density class. **Choose a condition**: dry, wet, fresh snow (depth 1–40 cm, density 60–300 kg/m³), packed snow, ice, wet ice or slush, on the whole route |
| Vehicles | The planner's vehicle (type, drivetrain, tyres, traction device, transmission, speed), plus up to three more for comparison. The Compare tab runs every drivetrain with four tire types on the same surface |

**Results:**
- **Headline (Phase 13.10).** The expected distance per trip on which any limit is exceeded, and its share of the simulated road. Where a window cannot be decided along its whole length, only what is certainly over a limit counts ("≥"). The trip summary adds the hardest stretch and warns where the snow is deeper than the ground clearance, which the distance does not count. The Compare tab shows this distance for every setup.
- **Limits.** The share of cases over any limit somewhere on the route, and over each: traction, hill start, braking, cornering, combined grip, snow clearance and "cannot stop on grade". Where less than 90 % of the range can be decided, only the part certainly over the limit is shown ("≥ 51 %").
- **Comparison table** (two or more vehicles). Vehicles share the same road, weather and assumed ranges, and are compared only on windows every vehicle could simulate.
- **Critical sections.** Stretches and stops exceeded in at least 5 % of cases, the worst and longest first, with route kilometres. Clicking one zooms the map to it. On the map they are drawn amber (≥ 5 %) or red (≥ 50 %).
- **Not simulated.** Unsupported stretches and why, dashed on the map: not analysed in this mode, material or surface outside the friction data, no surface state for the scenario, or not simulated for every compared vehicle.
- **What this is not.** The limitations, and the model version, window runs and runtime.

The demo (offline) mode has no backend, so the selector does not appear there.

## 2. How it works

`src/slopeaware/experimental/route_simulation.py`:
- **Windows.** The ML model's windows of each analysed section (about 2 km, clipped to the section's core) are rebuilt with the chosen provider, maintenance scenario and 10 m smoothing (`pipeline.model.physical`).
- **Simulation.** Each window and vehicle runs `direct.window` with phys-exp2 (v3-exp1 label rules, dyn-exp1, ice-exp1.1, snow-exp2, map-exp1, sig-exp1). The live window is its road.
- **Manual conditions.** These replace every interval's surface state:

  | Condition | State |
  |---|---|
  | dry | −2 °C |
  | wet | 1 mm water, +3 °C |
  | fresh snow | chosen depth and density, −5 °C (snow-exp2 receives that density) |
  | packed | 2 cm at 300 kg/m³, −8 °C |
  | ice | 1 mm, −5 °C |
  | wet ice | 1 mm ice under 0.5 mm water, 0 °C |
  | slush | 5 mm fresh SWE and 3 mm water, 0 °C |

  Compaction stays off.
- **Reconstructed snow density.** It is a scenario: light 80, typical 125 or dense 200 kg/m³ (the snow-exp2 class midpoints), at constant SWE.
- **Route values combine windows case by case.** One case is a level of grip and a snow scenario, the same along the whole route, and one pattern of its red lights. A case exceeds a limit if any simulated window does. It is undecided only if some window is in doubt and none exceeds.
- **Left out of route values.** Windows that are not eligible (unresolved material or surface, less than 90 % of the cases decided, or failed) are excluded and marked unsupported. So are sections not analysed in the chosen mode (full / mountain / last mile).
- **Critical sections.** These come from each window's reporting intervals (`Result.segments`) and stops, mapped to route kilometres. Each is named by its specific limit unless combined grip is more than 5 points higher; unknown interval rates are ignored.

`src/slopeaware/api/simulation.py`:
- One simulation job runs at a time in a background thread. A window takes about 3 ms, so there is no process pool.
- Progress is reported per window run. Jobs can be cancelled; the timeout is `SLOPEAWARE_SIM_TIMEOUT_S`, default 900 s.
- An identical request on the same analysis returns the same job.

**Endpoints:**
- `POST /api/analysis/{id}/simulate`: up to twelve vehicles at 5–60 km/h and a surface; returns 202 with a job. Limited to 12 per minute per client.
- `GET /api/simulation/{sid}`: status, progress, and the result once complete.
- `DELETE /api/simulation/{sid}`: cancels a running job.

## 3. Verification on real routes

Script: `scripts/physics/physics_demo_10c6e.py` against a local API (departure 2026-12-28 15:00 UTC, seed 61050, 30 km/h unless stated). Raw output: `data/experiments/physics_demo_10c6e/runs.json`. The driveway's address is left out.

| Route | Length | Analysed | Simulated (from weather) | Not simulated |
|---|---|---|---|---|
| Stowe mountain access | 12.3 km | 12.3 km (full) | 71 % | 2 stretches: road material or surface outside the simulator's friction data |
| Steep private driveway approach | 19.1 km | 19.1 km (full) | 80 % | 1 stretch: road material or surface outside the simulator's friction data |
| Boston → driveway, last mile | 337.1 km | 5.0 km (last mile) | 1 % | 2 stretches: not analysed in detail in this analysis mode; road material or surface outside the simulator's friction data |
| Boston → Stowe, mountain sections | 332.5 km | 102.5 km (mountain) | 29 % | 8 stretches: not analysed in detail in this analysis mode |
| Boston → Stowe, full route | 332.5 km | 332.5 km (full) | 95 % | 8 stretches: road material or surface outside the simulator's friction data |

Coverage is the share of the whole route. Under manual conditions the friction data covers more materials, so coverage rises (Stowe access 71 → 100 %).

**Stowe mountain access**

| Surface | Vehicle | Any limit (95 % interval) | Length over a limit | Top critical section |
|---|---|---|---|---|
| From weather | Sedan FWD all-season | 0 % (0–1 %) | 0.00 km (0 %) | none |
| Fresh snow 15 cm, 120 kg/m³ | Sedan FWD all-season | 100 % (99–100 %) | 0.11 km (1 %) | km 12.0, combined, 100 % |
| Ice | Sedan FWD all-season | 100 % (99–100 %) | 2.97 km (34 %) | km 2.1, cornering, 100 % |
| Ice | SUV AWD winter | 100 % (99–100 %) | 0.27 km (3 %) | km 0.1, cornering, 100 % |
| Ice | Sedan FWD all-season + chains | 100 % (99–100 %) | 0.89 km (10 %) | km 0.1, cornering, 100 % |
| Packed snow | Sedan FWD all-season | 45 % (41–50 %) | 0.12 km (1 %) | km 8.5, traction, 45 % |
| Packed snow | SUV AWD winter | 0 % (0–1 %) | 0.00 km (0 %) | none |
| Packed snow | Sedan FWD all-season, 15 km/h | 42 % (38–47 %) | 0.11 km (1 %) | km 8.5, traction, 42 % |
| From weather, 2,000 trials | Sedan FWD all-season | 0 % (0–0 %) | 0.00 km (0 %) | none |

**Steep private driveway approach**

| Surface | Vehicle | Any limit (95 % interval) | Length over a limit | Top critical section |
|---|---|---|---|---|
| From weather | Sedan FWD all-season | 0 % (0–1 %) | 0.00 km (0 %) | none |
| Fresh snow 15 cm, 120 kg/m³ | Sedan FWD all-season | 100 % (99–100 %) | 0.02 km (0 %) | km 18.4, combined, 100 % |
| Ice | Sedan FWD all-season | 100 % (99–100 %) | 1.80 km (12 %) | km 1.6, combined, 100 % |
| Ice | SUV AWD winter | 100 % (99–100 %) | 0.17 km (1 %) | km 10.3, cornering, 100 % |
| Ice | Sedan FWD all-season + chains | 100 % (99–100 %) | 0.30 km (2 %) | km 10.1, cornering, 100 % |
| Packed snow | Sedan FWD all-season | 90 % (87–93 %) | 0.03 km (0 %) | km 10.3, combined, 90 % |
| Packed snow | SUV AWD winter | 31 % (27–35 %) | 0.00 km (0 %) | km 10.3, combined, 31 % |
| Packed snow | Sedan FWD all-season, 15 km/h | 73 % (69–76 %) | 0.00 km (0 %) | km 10.3, traction, 73 % |
| From weather, 2,000 trials | Sedan FWD all-season | 0 % (0–0 %) | 0.00 km (0 %) | none |

**Boston → driveway, last mile**

| Surface | Vehicle | Any limit (95 % interval) | Length over a limit | Top critical section |
|---|---|---|---|---|
| From weather | Sedan FWD all-season | 17 % (14–21 %) | 0.00 km (0 %) | km 333.8, combined, 17 % |
| Fresh snow 15 cm, 120 kg/m³ | Sedan FWD all-season | 100 % (99–100 %) | 0.06 km (1 %) | km 336.4, combined, 100 % |
| Ice | Sedan FWD all-season | 100 % (99–100 %) | 0.74 km (16 %) | km 333.4, traction, 100 % |
| Ice | SUV AWD winter | 100 % (99–100 %) | 0.16 km (4 %) | km 333.8, cornering, 100 % |
| Ice | Sedan FWD all-season + chains | 100 % (99–100 %) | 0.42 km (9 %) | km 333.5, cornering, 100 % |
| Packed snow | Sedan FWD all-season | 100 % (99–100 %) | 0.05 km (1 %) | km 333.8, combined, 100 % |
| Packed snow | SUV AWD winter | 52 % (47–56 %) | 0.01 km (0 %) | km 333.8, cornering, 52 % |
| Packed snow | Sedan FWD all-season, 15 km/h | 17 % (14–21 %) | 0.02 km (0 %) | km 333.6, traction, 17 % |
| From weather, 2,000 trials | Sedan FWD all-season | 18 % (16–20 %) | 0.00 km (0 %) | km 333.8, combined, 18 % |

**Boston → Stowe, mountain sections**

| Surface | Vehicle | Any limit (95 % interval) | Length over a limit | Top critical section |
|---|---|---|---|---|
| From weather | Sedan FWD all-season | 0 % (0–1 %) | 0.00 km (0 %) | none |
| Fresh snow 15 cm, 120 kg/m³ | Sedan FWD all-season | 100 % (99–100 %) | 0.22 km (0 %) | km 332.2, combined, 100 % |
| Ice | Sedan FWD all-season | 100 % (99–100 %) | 19.64 km (14 %) | km 17.0, traction, 100 % |
| Ice | SUV AWD winter | 100 % (99–100 %) | 0.69 km (0 %) | km 306.2, cornering, 100 % |
| Ice | Sedan FWD all-season + chains | 100 % (99–100 %) | 1.74 km (1 %) | km 105.3, cornering, 100 % |
| Packed snow | Sedan FWD all-season | 100 % (99–100 %) | 0.27 km (0 %) | km 317.6, combined, 100 % |
| Packed snow | SUV AWD winter | 55 % (50–59 %) | 0.04 km (0 %) | km 317.6, combined, 55 % |
| Packed snow | Sedan FWD all-season, 15 km/h | 64 % (59–68 %) | 0.12 km (0 %) | km 323.7, traction, 64 % |
| From weather, 2,000 trials | Sedan FWD all-season | 0 % (0–0 %) | 0.00 km (0 %) | none |

**Boston → Stowe, full route**

| Surface | Vehicle | Any limit (95 % interval) | Length over a limit | Top critical section |
|---|---|---|---|---|
| From weather | Sedan FWD all-season | 0 % (0–1 %) | 0.00 km (0 %) | none |
| Fresh snow 15 cm, 120 kg/m³ | Sedan FWD all-season | 100 % (99–100 %) | 0.20 km (0 %) | km 319.9, combined, 100 % |
| Ice | Sedan FWD all-season | 100 % (99–100 %) | 41.61 km (13 %) | km 0.1, braking, 100 % |
| Ice | SUV AWD winter | 100 % (99–100 %) | 0.69 km (0 %) | km 0.1, braking, 100 % |
| Ice | Sedan FWD all-season + chains | 100 % (99–100 %) | 1.86 km (1 %) | km 0.1, braking, 100 % |
| Packed snow | Sedan FWD all-season | 100 % (99–100 %) | 0.24 km (0 %) | km 319.9, combined, 100 % |
| Packed snow | SUV AWD winter | 56 % (51–60 %) | 0.03 km (0 %) | km 319.9, combined, 56 % |
| Packed snow | Sedan FWD all-season, 15 km/h | 60 % (55–64 %) | 0.12 km (0 %) | km 323.7, traction, 60 % |
| From weather, 2,000 trials | Sedan FWD all-season | 0 % (0–0 %) | 0.00 km (0 %) | none |


## 4. Runtime

| Route | Analysis | From weather, 500 | Fresh snow, 500 | Ice, 3 vehicles | Packed, 3 vehicles | From weather, 2,000 | Repeat |
|---|---|---|---|---|---|---|---|
| Stowe mountain access | 7 s | 0.6 s (7) | 0.2 s (7) | 0.6 s (21) | 0.6 s (21) | 0.7 s (7) | 0.00 s |
| Steep private driveway approach | 8 s | 0.3 s (10) | 0.3 s (10) | 0.9 s (30) | 0.9 s (30) | 1.0 s (10) | 0.00 s |
| Boston → driveway, last mile | 3 s | 0.1 s (4) | 0.1 s (4) | 0.2 s (12) | 0.2 s (12) | 0.2 s (4) | 0.00 s |
| Boston → Stowe, mountain sections | 79 s | 2.0 s (88) | 2.0 s (88) | 5.8 s (264) | 5.8 s (264) | 5.8 s (88) | 0.00 s |
| Boston → Stowe, full route | 777 s | 4.2 s (180) | 4.1 s (180) | 12.6 s (540) | 12.1 s (540) | 13.2 s (180) | 0.01 s |

Server runtime, with window runs in brackets. Measured on an Apple M1 Pro with 4 spawn workers, on cold window caches, in the order shown. "Repeat" is the client wall time for the same request again, returned from the request cache.
- **Analysis dominates.** It is the existing pipeline, not the simulator. Boston–Stowe full took 777 s while a second long analysis ran in the browser; the mountain sections took 79 s with elevation cached (about 15 min on the first, uncached run).
- **Simulation scales with window runs**: about 23 ms per window and vehicle at 500 trials once the pool is warm, about 75 ms at 2,000 (Boston–Stowe full 4.2 → 13.2 s).
- **Process pool.** The first request after the API starts also pays for spawning the process pool (Stowe access 0.6 s, against 0.25 s for the next request of the same size).
- **Rate limit.** The last-mile route's first request took 60 s of wall time because the client hit the 12-per-minute limit and waited; its server runtime was 0.1 s.
- **In the browser:**
  - Stowe access on ice, 2 vehicles: 1.0 s (14 window runs). Adding a third: 0.3 s (21 runs, 14 cached).
  - Stowe access, fresh snow, 2 vehicles on mobile: 0.5 s.
  - Boston → Stowe mountain sections, packed snow, 2 vehicles: 4.5 s (202 runs).


## 5. Screenshots

Taken from the live app (Vite dev server on a local API) at 1024 × 768 (desktop) and 375 × 812 (mobile). The driveway route is not shown, to keep its address out.

| Screenshot | What it shows |
|---|---|
| ![](figures/physics_demo_10c6e/desktop_boston_stowe_mountain_packed.jpg) | **Boston → Stowe, mountain sections, packed snow**, SUV all-season against SUV winter (2 vehicles, 202 window runs, 4.5 s). 37 % simulated; the rest is dashed as "Not simulated", with the stretches listed under the critical sections. Critical sections at km 305–332 near Stowe |
| ![](figures/physics_demo_10c6e/desktop_stowe_ice_compare.jpg) | **Stowe access, ice**, SUV all-season, winter, and all-season with chains. All three exceed somewhere; the expected length over a limit separates them (2.5, 0.41 and 0.35 km). Critical sections are red on the map. The third vehicle was added afterwards: 14 of 21 window runs came from cache, 0.3 s |
| ![](figures/physics_demo_10c6e/desktop_controls.jpg) | Controls: model selector, surface choice, vehicles to compare |
| ![](figures/physics_demo_10c6e/mobile_controls.jpg) | Mobile controls in the bottom sheet |
| ![](figures/physics_demo_10c6e/mobile_results.jpg) | **Mobile results, Stowe access, fresh snow**, SUV all-season against SUV winter (80 % against 28 %, 0.5 s) |
| ![](figures/physics_demo_10c6e/mobile_map.jpg) | Mobile map for the same fresh-snow run, with its critical sections |


## 6. Limitations

- **Simulated, not observed.** Values are simulated constraint exceedance from assumed physics and documented coefficient bands. They are not crash, accident or accessibility probabilities. Nothing was validated against observed incidents on these roads.
- **One level of grip for the whole route.** The vehicle, its tires and the snow are the same everywhere in one case, so the route value is never below the largest window value.
- **Overlapping sections.** At section boundaries, a window that reaches into two analysed sections is simulated in both, so up to about 2 km of road can count twice. This is conservative.
- **Coverage.** Coverage is limited by the friction data: materials or surface and tyre pairs outside it (for example some unpaved driveways under reconstructed conditions, or chains on wet pavement) are not simulated and are marked.
- **Manual conditions are uniform** along the whole route, at fixed temperatures. Maintenance and snow density are scenarios, not observations. Automatic compaction is off, so reconstructed packed snow is always 0.
- **Speed.** The simulator covers 5–60 km/h with the dsp-1 typical driver profile.
- **Default, but still experimental.** Being the default says that it fits this app's physics better than v1.0, not that its results are right.
- **Long comparisons.** The twelve setups of the Compare tab take up to 13 s on a route of 485 km; one vehicle takes 1.7 s.

## 7. Where the model has no estimate

Since Phase 13 the app also runs the simulator by itself on the stretches the frozen model cannot
judge, for the planned vehicle and no maintenance or the chosen scenario
(`experimental/fallback.py`). The full simulation above is unchanged.

- **Own limits.** The simulator decides by its own friction data. That the model cannot judge a
  stretch is no argument that the simulator can. A window is cut where the material changes, so
  5 m of unknown material no longer hides 2 km. Since Phase 13.8 this also holds where the rest of
  the window alone exceeds a limit in every case: before, the stretch without data then counted as
  simulated, and the window was missing from the expected length.
- **Apart from the model.** The two kinds of result are never added, averaged or ranked together.
- **Unpaved without a named material.** The stretch is run as gravel, dirt, compacted and fine
  gravel, by both methods, with everything else unchanged. Each result names its material. They are
  neither averaged nor used as bounds, and the stretch counts as "Depends on the assumed material".
- **Driveways without a surface.** Since Phase 13.8 a driveway for which no source says whether it is
  paved gets the same list, with asphalt as a fifth case. Other roads of unknown material get no
  such list: they stay without a result.
