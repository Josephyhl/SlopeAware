# Route coverage and last-mile analysis (Phase 13)

A route used to lose the model's estimate over up to 2 km because of one junction turn, one steep
driveway or 5 m of unknown surface. Every stretch is now judged by itself. Where the frozen model
cannot judge it, the experimental simulator is asked. Where that has no data either, the app says
why. Over 16 recorded routes (1,382 km) the model covers 717 km instead of 676 km. The simulator
adds 381 km, reported apart from the model. 107 km of fully analysed road have no result, 100 of
them on one route through a snowstorm. In the last kilometre before the destination the model covers
9.5 of 15.8 km instead of 6.0. Phase 13.1 then gave 14.2 km of gravel without snow from the model to
the simulator ([below](#gravel-and-dirt-without-snow-131)); all other figures here are from Phase 13.

No model was retrained, no training limit or physics parameter was changed, and no measured value
was clamped. Simulated values are shares of simulated trials over a vehicle limit, not the
probability of an accident.

## Changes

| Part | What it does now | Where |
| --- | --- | --- |
| Independent stretches (13B) | Windows are cut at bends, grades and materials the model was not trained on. Missing elevation, roads or weather cost only their own length. Every metre is in one coverage class and every reason is kept | `pipeline/model.py`, `pipeline/section_estimates.py` |
| Unpaved roads (13C) | Paved or unpaved, the source's surface type and the simulator's material are separate, each with its status (confirmed, inferred, unknown). VTrans names the material where OSM does not | `roads/route_attributes.py` |
| Assumptions (13D) | A user may state a material where no source confirms one, or a maintenance state, for a stretch. The result names it and is never better than limited | `pipeline/model.py` |
| Simulator where the model stops (13E) | See [the simulator's report](physics_simulator_demo_10c6e.md#7-where-the-model-has-no-estimate) | `experimental/fallback.py` |
| Final approach (13F) | Grades, bends, surface, access, closures, stops, demanding stretches and missing data for the last 1, 3 and 5 km | `pipeline/approach.py` |
| App (13G) | Coverage by section and by cause, the final approach, assumptions, a result or a reason for any clicked place, and a comparison on the road all vehicles share | `frontend/src/components` |
| Terrain and matching (13H) | Corrections below | `elevation/`, `roads/matching.py` |

## After: coverage

Same vehicle and weather as in the baseline. Kilometres; "None" is fully analysed road without any
result, "Basic" was left out by the chosen mode. The simulator could be run by hand before, but the
app never used it for a gap.

| Route | km | Model before | Model after | Simulator only | Depends on material | None | Basic |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Boston → driveway | 337.1 | 173.9 | 177.4 | 159.5 | 0 | 0.2 | 0 |
| Same driveway, short approach | 19.1 | 15.3 | 18.8 | 0.15 | 0 | 0.15 | 0 |
| Resort approach | 12.3 | 10.5 | 12.1 | 0.2 | 0 | 0 | 0 |
| Hotel approach | 12.3 | 12.3 | 12.3 | 0 | 0 | 0 | 0 |
| Lincoln Gap | 14.9 | 5.6 | 10.1 | 4.2 | 0 | 0.5 | 0 |
| flat_5 | 5.3 | 0 | 1.7 | 0.8 | 0 | 2.7 | 0 |
| flat_20 | 19.0 | 5.7 | 7.5 | 9.6 | 0 | 1.9 | 0 |
| mountain_12 | 12.0 | 12.0 | 12.0 | 0 | 0 | 0 | 0 |
| mountain_32 | 32.3 | 30.4 | 32.2 | 0.1 | 0 | 0 | 0 |
| hills_42 | 42.3 | 40.4 | 42.1 | 0.2 | 0 | 0 | 0 |
| hills_49 | 49.2 | 41.6 | 47.0 | 2.2 | 0 | 0 | 0 |
| long_107 | 107.0 | 87.9 | 91.5 | 15.3 | 0 | 0.2 | 0 |
| Mount Snow, mountain mode | 224.0 | 51.9 | 53.6 | 3.7 | 0 | 1.7 | 165.0 |
| Unspecified unpaved (New Hampshire) | 10.9 | 0 | 0 | 0 | 10.9 | 0 | 0 |
| Under 1 km, unspecified unpaved | 0.8 | 0 | 0 | 0 | 0.8 | 0 | 0 |
| Providence → Adirondacks | 483.6 | 188.1 | 198.4 | 184.7 | 0.5 | 100.0 | 0 |
| **All** | **1,382.1** | **675.6** | **716.8** | **380.8** | **12.2** | **107.3** | **165.0** |

All model values have limited confidence. Only the "Model" columns are model coverage. "Depends on
material" holds results under each material the road could have, not a result for the road.

The app simulated 100 windows by itself, those nearest the destination first; since
[Phase 13.6](direct_calculation_13_6.md) it simulates all of them. Only Providence →
Adirondacks has more (179), and the table shows it after the rest was requested. Its 100 km without
a result are 91 km of road without any surface tag, half of it under up to 107 cm of forecast snow,
and 9 km of deep snow where too few trials could be evaluated. The forecast is real: 72 cm in 14
hours from Open-Meteo, about half of that from NWS. If a user states that the untagged roads are
asphalt, 434 of the 484 km get a result, marked as resting on that assumption.

| Part of the route | km | Model before | Model after | Simulator only | Depends on material | None |
| --- | --- | --- | --- | --- | --- | --- |
| Last 5 km | 75.8 | 39.0 | 54.0 | 4.8 | 6.3 | 10.8 |
| Last 1 km | 15.8 | 6.0 | 9.5 | 0.2 | 2.0 | 4.1 |

Of 1,926 values the model gave before, none was lost and 1,896 are identical. The other 30 lie next
to a corrected bridge or junction and moved by at most 0.00014.

### Gravel and dirt without snow (13.1)

No training road was mostly gravel or dirt without snow, so the model no longer judges such windows
([rule and evidence](model_applicability.md#snow-free-gravel-and-dirt)). All of them have friction
data, so the simulator took over every kilometre and no gap was added.

| km | Model, 13 → 13.1 | Simulator only | Depends on material | None |
| --- | --- | --- | --- | --- |
| Boston → driveway | 177.4 → 174.4 | 159.5 → 162.5 | 0 | 0.2 |
| Same driveway, short approach | 18.8 → 15.8 | 0.15 → 3.2 | 0 | 0.15 |
| Mount Snow, mountain mode | 53.6 → 45.5 | 3.7 → 11.8 | 0 | 1.7 |
| Other 13 routes | 466.9 | 217.4 | 12.2 | 105.3 |
| **All** | **716.8 → 702.6** | **380.8 → 395.0** | **12.2** | **107.3** |
| Last 5 km of each | 54.0 → 44.6 | 4.8 → 14.2 | 6.3 | 10.8 |
| Last 1 km of each | 9.5 → 7.9 | 0.2 → 1.8 | 2.0 | 4.1 |

The 8.1 km near Mount Snow are gravel under ice without snow. Of 8,600 window values (two vehicles,
every maintenance scenario, both weather sources), 180 are withheld and the other 8,420 are identical.
Where the material is only assumed to be gravel or dirt, the model gives no value either: on the New
Hampshire route the results per material now come from the simulator alone, and assumed dirt has none
where it is wet.

### Snow chains on ice without snow (13.2)

The model no longer judges snow chains there either
([evidence](model_applicability.md#snow-chains-and-socks-on-ice)). Only Mount Snow has such road. The
table is for the same vehicle with chains, no maintenance:

| km, all 16 routes | Model, 13.1 → 13.2 | Simulator only | Depends on material | None |
| --- | --- | --- | --- | --- |
| NWS weather | 20.8 → 0 | 74.2 → 95.0 | 1.3 | 1,120.8 |
| Open-Meteo weather | 2.5 → 0 | 60.3 → 62.8 | 0 | 1,154.3 |

The road without a result is almost all without snow or ice, where neither method has data for chains.
It did not change. The 100 values withheld were every model value with chains on these routes; the
4,310 without a device or with socks are identical, and so is their coverage.

### Ice without snow on it, or near freezing (13.4)

The model gives no value there any more ([evidence](ice_discrepancy_13_3.md)). Two of the 16 routes had
such ice in their recorded weather, Mount Snow and the 15 km gravel route. For the same vehicle without a
device, all 16 routes:

| km | Model, before → after | Simulator only | None |
| --- | --- | --- | --- |
| Open-Meteo weather | 702.6 → 685.3 | 395.0 → 412.3 | 107.3 |
| NWS weather | 706.1 → 660.2 | 382.5 → 426.6 | 115.4 → 117.3 |

One stretch of 1.9 km on Mount Snow now has no result under NWS weather, because the simulator has no
friction data for the way this vehicle's tires meet the snow and ice there. Chains are unchanged. With
socks the model had 2.5 km (Open-Meteo) and 20.8 km (NWS), all now simulated.

## The final approach

The last kilometre of Boston → driveway: 853 m of confirmed gravel and 147 m of driveway without a
surface tag, up to 23.5 % uphill over 30 m (net 4.7 %, 53 m of climb), a right turn of 14 m radius,
no stop, winter policy unknown, and a route that ends 16 m from the requested point. It had no
estimate at all. Now the model judges 0.81 km and the simulator 0.06 km. The 0.14 km of unknown
driveway stays without a result.

The New Hampshire route is tagged `surface=unpaved` all the way. The app shows the weather's effect
on its surface, and results for each material the road could have. On its hardest stretch (km
3.6–5.3) gravel exceeded a limit in 9 % of simulated trials and 0.9 % by the model. That gap was an
error of the model on snow-free gravel, not of the coverage, and led to Phase 13.1.

## Corrected defects (13H)

| Defect | Effect before | Correction |
| --- | --- | --- |
| The DEM removes a bridge farther than the map says | A false 47.7 % climb and 70 % simulated exceedance on a flat road | The deck reaches to the end of the step, at most 20 m past the mapped end |
| Spike repair hid the rest of a dip | False steps of more than 25 % | Dips are looked for before and after the repair |
| A ramp loop passes under and over one bridge | A 75 m bridge drawn 500 m long, 3.9 m wrong | Separate passes are separate bridges |
| One sample at a junction matched no road | 5 m of "unknown material" at 20 turns | It joins the nearer of the two connected roads |
| The profile sent to the app dropped short peaks | A tight bend could be missing on long routes | Peaks of grade and curvature are kept |
| The surface state was hidden wherever the material was unknown | Unpaved roads read "100 % unknown" | Hidden only where nothing is known about the surface |

Found correct and left alone: rain units and the integration of water by hand, coordinates (no
duplicates, no artificial reversals), and heights in section overlaps (within 0.41 m). A 2.9 m step
on a motorway at km 13.0 has no mapped structure near enough to justify a correction. The
driveway's 23.5 % is real as far as the lidar shows.

**Model limitation, unchanged.** In heavy rain the surface model behind v1.0 holds 10–25 mm of water
because it drains 0.5 per hour. Training stopped at 9.37 mm, so 115 km of Boston → driveway stay
outside the model. See [limitations](limitations.md).

## Performance

Recorded responses, Apple M1 Pro, other programs running, so differences under 10 % mean little.

| Existing analysis, seconds | Before | After |
| --- | --- | --- |
| mountain_12, cold / warm | 0.79 / 0.73 | 0.86 / 0.97 |
| hills_49, cold / warm | 2.36 / 2.11 | 2.59 / 2.46 |
| long_107, cold / warm | 6.80 / 6.00 | 5.55 / 4.96 |
| Providence → Adirondacks (484 km), cold / warm | 29.6 / 19.4 | 23.1 / 21.4 |
| Estimate for 1 / 12 vehicles, 337 km | 0.39 / 1.50 | 0.32 / 0.98 |

Analyses with more windows (26 → 32 on hills_49) take longer: 0.1–0.35 s up to 50 km, 2 s on 484 km.
Unchanged windows are not computed again. Memory is unchanged (0.72 GB on 484 km), and the answer
grows by 13–23 %.

| Simulator for the gaps, 337 km, 101 window runs | |
| --- | --- |
| First run | 3.0 s, 8.9 s of CPU, 897 MB in 5 processes (416 MB idle) |
| Same request again / another vehicle | 0.05 s / 2.4 s |
| Cancel | stops in 0.06 s, no CPU use afterwards |
| Server stop | 0.5 s, no process left |

The first 100 windows of the 484 km route took 5.2 s on a busy machine. The simulation starts after
the analysis is shown, so it delays nothing.

## Validation

- Backend suite, frontend tests, type check, lint and build pass, also from a clean checkout
  without the model or datasets.
- The 165 physics baselines are bit-identical, and the checksums of release v1.0 verify.
- The HTTP API only gained optional fields. No field or endpoint was removed.
- `tests/test_representative_routes.py` runs one offline route per kind of road and gap in the data.
  Longer cases use the recorded routes above.
- Four recorded routes driven the other way have the same coverage within 0.14 km.
- The coverage sections of all 20 runs (16 routes, 4 of them also reversed) follow one another
  without gap or overlap and add up to the routed distance, for the model alone under every scenario
  and provider and together with the simulator.
- Checked in a browser on desktop and phone size: planning, coverage, assumptions, clicked places,
  comparison and the offline demo.

## Still without a result

- Roads whose surface no source describes at all: 98 km here, from driveways to untagged highways.
- Deep snow in part: the model was trained up to 34 cm, and the simulator's snow data ends at 37 cm.
  Above it a trial counts only if it already exceeds a limit.
- Compacted gravel or dirt under water, sand and paving stones: no friction was measured.
- Unpaved roads with chains or socks when dry.
- Stretches left out by the mountain and last-mile modes, and routes whose weather or terrain
  service fails.
- Closures and private roads are shown, but nothing checks whether the road is open.

## Before: baseline and causes (13A)

Measured on `990ae7c` by replaying recorded provider answers, with one vehicle (SUV, AWD,
all-season tires, automatic, 30 km/h) and no maintenance. "Boston → driveway" is the reported
337 km route. It was still in the local history and replays exactly: same terrain, road intervals
and surface states. No data service failed on it.

| Route | km | Model estimate | Outside the domain | Insufficient data | Not analysed (mode) |
| --- | --- | --- | --- | --- | --- |
| Boston → driveway | 337.1 | 51.6 % | 48.4 % | 0 | 0 |
| Same driveway, short approach | 19.1 | 80.0 % | 20.0 % | 0 | 0 |
| Resort approach | 12.3 | 85.7 % | 14.3 % | 0 | 0 |
| Lincoln Gap (partly compacted gravel) | 14.9 | 37.5 % | 62.5 % | 0 | 0 |
| flat_5 (Illinois) | 5.3 | 0 | 100 % | 0 | 0 |
| flat_20 (Illinois) | 19.0 | 30.0 % | 70.0 % | 0 | 0 |
| mountain_12 | 12.0 | 100 % | 0 | 0 | 0 |
| mountain_32 | 32.3 | 94.1 % | 5.9 % | 0 | 0 |
| hills_42 | 42.3 | 95.4 % | 4.6 % | 0 | 0 |
| hills_49 | 49.2 | 84.6 % | 15.4 % | 0 | 0 |
| long_107 | 107.0 | 82.1 % | 17.9 % | 0 | 0 |
| Mount Snow, mountain mode | 224.0 | 23.2 % | 2.4 % | 0.7 % | 73.7 % |

Every estimate has limited confidence. Almost all distance outside the domain is stopped by one
of these inputs (Boston → driveway, km with the cause, and km where it is the only one):

| Cause | km | Alone |
| --- | --- | --- |
| Water film above 9.37 mm | 115.4 | 48.9 |
| Tightest curve gentler than 495 m (straight motorway) | 104.7 | 44.0 |
| Curve tighter than 15.06 m | 7.7 | 0 |
| Climb above 19.99 % | 3.8 | 0 |
| Descent above 19.99 % | 1.9 | 0 |

### Why the reported values appear

| Value | Place | Finding |
| --- | --- | --- |
| Water 13.4 mm (25.7 mm at most) | km 0–102 and 317–320 | Real forecast rain: 73 mm in 48 h near the start, up to 27 mm in one hour. Units are right; integrating the hourly rain by hand gives the same film. The film is that deep because the surface model of the training data drains with a rate of 0.5 per hour. A **model limitation**, not a data error |
| Water 11.7 mm | same rain, next analysis hour | Same |
| Climb 47.7 % | km 5.7 | **Processing artifact.** The bridge removed from the bare-earth DEM ends 10 m after the end of the mapped bridge, which leaves a 5.8 m step over 20 m |
| Descent 23.9 % and 17 % | km 13.0, 23.8, 214.2 | Steps of 1.5 to 3.5 m on a motorway, near ramps and walls. The road surface there is not what the DEM shows |
| Curvature 0.0861 1/m | km 3.9–5.8 | A real junction turn, 11.6 m radius on the smoothed map line; training stopped at 15 m |

### The final approach is a different case

The last 3.1 km of Boston → driveway are gravel, confirmed by OpenStreetMap and by VTrans, so the
black dashes there have nothing to do with unknown gravel. The two last windows are stopped by
short stretches: a 13.7 m bend at the turn onto the gravel road, and the last 147 m, a driveway
with a 7.5 m bend, a climb of up to 25 % (11 m of height, the same in two analyses) and no surface
tag. Because a window is judged as a whole, 200 m of difficult road removed the estimate for
3.8 km.

### Defects found

1. One short stretch (a junction turn, a 5 m gap in the road match, a driveway) blocks up to
   1.95 km, in the model and in the simulator. The simulator could evaluate 94 % of the blocked
   distance on Boston → driveway but none of the last two windows, because it stops at 5 m of
   unknown material.
2. A section whose terrain is known but whose roads or weather failed is missing from the
   coverage figures, which then add up to less than the route.
3. A gap in the elevation longer than 25 m fails the terrain of the whole section (up to 42 km).
4. Reasons are cut to four per section in the backend, and again in the hover card, the physics
   panel and the comparison. 15 of the 33 sections of Boston → driveway were at the limit.
5. One blocked window removes the route value, and with it the headline and the whole vehicle
   comparison, although values for the other windows are in the answer.
6. The simulator is never asked about sections that the model cannot judge.
7. VTrans names the material of a road (gravel, soil), but only "unpaved" was kept from it.
8. Clicking the map shows demonstration values for a 250 m segment, never the reason for a gap.
