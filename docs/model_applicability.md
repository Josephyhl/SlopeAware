# Frozen model on real routes

Research model v1.0 (`xgboost_logistic_opt_D`, [model card](model_card_v1.md)) was trained on
synthetic roads. This note explains how a real route is turned into the model's inputs, when an
estimate is shown or withheld, and how it compares with the simulator on the five Phase 10A routes.
The model and its preprocessing are used as released: nothing was retrained or refitted, and no
test labels were read.

## What the number is

The model's target is the share of 2,000 simulator trials in which a vehicle exceeds a traction,
braking, cornering, hill-start or clearance limit on one road of 0.2–2 km. On a real route it is
the same quantity for that vehicle under the reconstructed surface. It is not an accident
probability, an accessibility guarantee or a safety recommendation, and its agreement with the
simulator says nothing about agreement with real driving.

## Loading

`slopeaware.ml.frozen.release()` loads `artifacts/releases/v1.0` once per process through
`load_release`, which verifies every SHA-256 in the manifest. It then checks that the schema's
inputs equal the training columns plus the spatial features, and that the fitted
`ColumnTransformer` uses exactly the schema's 84 inputs. Any mismatch raises `ModelUnavailable`
and the API answers 503. The fitted imputers, missing-value indicators and one-hot encoders are
reused as they are.

## Windows

Training roads were 200.6–1,999.96 m long (99% under 1,975 m), and lengths, distances, counts
and heading totals all grow with length. A 12 km route given to the model as one road is outside
the training range on `total_distance_m` and several cumulative features (see the audit below).
Routes are therefore cut into equal windows of at most 1,950 m. Each window goes through
`dataset.features.extract`, the same extractor used for training, with a surface profile and
surface states built from the route's own data. A final step shorter than half the 5 m spacing is
merged into the previous one before curvature is computed. A 0.27 m end step had made a 25 m
hairpin look like a 3.4 m one.

Since Phase 13 a window is cut in two or more where its road alone keeps it out of the domain: a
bend or grade beyond the training range, or too much unknown or untrained material. The difficult
stretch gets a window of at least 100 m and the model judges the road on both sides of it. Pieces
shorter than the shortest training road stay with the difficult stretch. Each piece is described
and checked like any other window. Windows without such a stretch keep their values.

A route event happens if any window has one. With window values `p`, the route value is therefore
at least `max(p)` and at most `min(1, sum(p))`, whatever the dependence between windows. These are
the Fréchet bounds of a union. They hold for exact window values, but not for model estimates.
Against the simulator they contained the route value in only 46% of cases (see below and
[model_diagnostics_10c1.md](model_diagnostics_10c1.md)). The app therefore headlines the largest
window value, labelled diagnostic, with the measured disagreement. It shows the bounds only in a
collapsed "not validated" table and never multiplies window values as if they were independent.

## Input mapping

| Model input family | Real-route source | Notes |
|---|---|---|
| Grade, elevation, steep distances | USGS 3DEP profile resampled every 5 m | Bridge decks interpolated between abutments, as in Phase 9 |
| Curvature, turns, heading | OSRM geometry, Gaussian-smoothed over 10 m | OSM polylines have corners where roads have arcs. Smoothing keeps a 100 m arc within 8% while rounding a polyline corner, and 5 m and 15 m runs measure the sensitivity |
| Material ratios (asphalt, gravel, dirt) | OSM `surface`, VTrans in Vermont | Concrete, paving stones and compacted gravel were never trained: up to 5% limits confidence, more is out of domain. Unknown material over 20% means insufficient data |
| Width | OSM `width` (kerb-to-kerb carriageway), VTrans | Often missing; the fitted median is used and confidence is limited. Widths from the 2007 MassGIS import are right-of-way, not carriageway, and are treated as unknown ([audit](route_domain_width.md)) |
| Stops and stop signs | OSM stop signs that apply in the travel direction | Traffic signals are not stops, since the simulator has no signal timing; a window with one has limited confidence |
| Private, winter maintained | Road responsibility and winter policy from OSM and VTrans | An unknown policy on a road not known to be private is treated as maintained, the training default |
| Plowing, salting, sanding observations | The scenario being evaluated (below) | Never invented: "none" means no observation, as in training |
| Estimated snow, ice, water, surface temperature, state ratios | Phase 9 surface reconstruction, 48 h from a dry start, Open-Meteo (NWS on request) | Same spin-up as training; any window without a surface state means insufficient data |
| Weather features | The same forcing, cut at departure | |
| Vehicle, drivetrain, tire, device, transmission | The user's choice | Combinations absent from eligible training rows are out of domain |
| Speed | The user's steady speed, 5–40 km/h | Posted speed limits are not used as a stand-in for operating speed |

## Maintenance scenarios

Maintenance timing is rarely known. Every window is evaluated under no maintenance and under
plowing 1, 3, 6 and 12 h before departure, each on its own surface history. The observations use
the training convention: no maintenance is a synthetic observation at departure with nothing done,
and plowing K h before is a plowing observation with `hours_since_plowing = K`. The app shows the
smallest lower bound and the largest upper bound over the scenarios that have an estimate, without
weights. Custom events entered by the user are evaluated separately and kept out of that range.
The range covers maintenance uncertainty only. The model's own error is reported separately: MAE
0.024, 95% of absolute errors below 0.115 on held-out synthetic roads.

## Applicability status

Statuses are computed per window and scenario. The route takes the worst window status. Ranges
are compared with the 17,125 eligible training rows only.

| Status | When | Estimate shown |
|---|---|---|
| Supported | Every input inside the 1st–99th training percentile and no condition below | Yes |
| Limited confidence | An input beyond the 1st or 99th percentile but within the training range; unknown material on up to 20%; untrained material on up to 5%; width imputed; traffic signals; snow 20 cm or deeper; mixed paved and unpaved surface; partial ice; surface within 1 °C of freezing; window values moving by more than 0.05 between 5, 10 and 15 m smoothing; road width or maintenance observation coverage beyond the training range (neither is read by the simulator) | Yes, labelled |
| Insufficient data | Surface state unknown on any part; material unknown on more than 20%; an input missing that was never missing in training | No |
| Outside training domain | Any physical input beyond the training minimum or maximum; untrained material on more than 5%; mostly gravel or dirt without snow ([why](#snow-free-gravel-and-dirt)); speed outside 5–40 km/h; a tire and device pair no eligible training row had; snow chains or socks on anything but asphalt fully covered in snow or ice; ice without snow on it or above −1 °C ([why](#ice)) | No |

The coverage of a route puts every metre in one class: the two statuses with an estimate, then
"Physics simulation only" and "Depends on the assumed material" (both from the
[simulator](physics_simulator_demo_10c6e.md#7-where-the-model-has-no-estimate), only where the model
has no estimate), then outside the domain, insufficient data, and basic terrain only. Only the first
two count as model coverage. A user may state a material where no source confirms one, or a
maintenance state, for a stretch. The estimate is then recomputed for the affected windows, is
never better than limited, and names the assumption.

A blocked window no longer hides the rest of the route. Each scenario also carries its window
values (null where blocked) and, when the route has no estimate, a partial block: the largest
window value and capped sum over the usable windows, the share of the route they cover, and every
excluded section with its kilometre range and blocking reasons. The partial values describe the
covered sections only; the excluded ones can only add exceedances. Grade and curvature reasons
name the kilometre of the extreme.

The limited-confidence conditions come from the test-error breakdowns in the
[evaluation](model_evaluation.md) and from the disagreements found below. Seasonal closures and
`access=no` or private roads do not change the model status. The app shows them above the estimate
because they decide whether the road can be used at all.

## API and frontend

`POST /api/analysis/{id}/estimate` takes up to 24 vehicles and a weather provider. It reuses the
job's windows, terrain, weather and surface, so changing only the vehicle costs one batch
prediction and no new data requests. It returns, for each vehicle and scenario: status, bounds,
window status counts, completeness, smoothing spread and reasons with their kilometre range. It
also returns the maintenance range, the model name, version and hash, and the limitations. Model
inputs stay in the API process's memory; a restarted server answers 422
`model_inputs_unavailable` and the analysis must be rerun. The planner card shows the range,
scenario table, reasons and limitations. Compare sends the 16 drivetrain × tire combinations in one
request and ranks them on the windows where every one of them has an estimate, with the distance
compared and the road left out. No window values are drawn on the map.

## Simulator agreement on the five routes

`scripts/models/model_validation.py` replays the five Phase 10A routes from their cached provider
responses (departure 25 Dec 2026 22:00 UTC, Open-Meteo, 10 m smoothing) and runs the Monte Carlo
simulator on exactly the windows, surfaces and states the model sees. It uses 2,000 trials per run
and the dataset generator's simulator settings. Seven configurations cover four tires, all four
drivetrains, both transmissions, two speeds, chains and socks, each under five maintenance
scenarios. That is 36 windows and 1,260 window runs, plus 175 runs of each route as one road.
Results are in `data/processed/model_validation.{json,csv}`. **This measures agreement with the
simulator the model was trained to imitate, not agreement with real driving.**

**Coverage.** Out of 1,260 window rows, 50 were supported, 650 limited and 560 outside the
training domain. No row lacked data. Route status: App Gap and Kancamagus limited (outside for the
two traction-device configurations); Stowe, Boston and Lincoln Gap outside.

| Rejection reason | Rows |
|---|---|
| Tire and device pair absent from eligible training rows (all-weather + chains, winter + socks) | 360 |
| Junction turns with radius under the 15 m training minimum (Stowe, Boston, Lincoln Gap) | 140 |
| Untrained material: compacted gravel on 56–93% of three Lincoln Gap windows | 105 |
| Width 14.7 and 26 m (Boston arterials); training range 3–8 m | 70 |
| Grades over 20% (Lincoln Gap) | 70 |

The simulator could not resolve 535 runs (fewer than 1,800 evaluable trials or under 90% coverage),
usually because no friction parameters exist for a device on that surface. All 535 were already
outside the domain, and all 700 supported or limited rows were resolvable.

**Window agreement** (model vs simulator, same inputs):

| Set | n | MAE | RMSE | Bias | p95 abs | Max abs |
|---|---|---|---|---|---|---|
| Supported or limited | 700 | 0.081 | 0.144 | −0.035 | 0.337 | 0.598 |
| Supported only | 50 | 0.0003 | 0.0005 | 0.0003 | 0.001 | 0.001 |
| Simulator above zero | 345 | 0.152 | 0.203 | −0.083 | 0.427 | 0.598 |
| Outside, for reference | 25 | 0.057 | 0.070 | 0.049 | 0.116 | 0.135 |

By route the MAE was Boston 0.0003, Stowe 0.012, Lincoln Gap 0.059, App Gap 0.080 and Kancamagus
0.145. By tire it fell from 0.115 (all-season sedan, 30 km/h) to 0.030 (studded 4WD pickup). The
50 supported rows are Boston windows where both values are near zero, so they say little. Agreement on real
windows is about three times worse than the 0.024 test MAE on synthetic roads. 75 rows differ by
0.25 or more, in 15 window and configuration pairs on App Gap and Kancamagus, with the model below
the simulator in 65 of the 75. All of them are icy windows on modest grades (4–9%). Five have
partial ice or a surface within 1 °C of freezing, and both conditions now mark a window as limited.
Three Kancamagus windows are fully icy at −2.6 °C and carry no extra flag; their limited status
comes from other inputs. The model's values were not changed.

**Vehicle comparison.** Within a window, pairs of configurations whose simulated rates differ by
more than 0.05 are ordered the same way by the model in 96.5% of 681 pairs. Route lower bounds
agree in 92.5% of 67 pairs.

**Route bounds.** 50 of the 175 single-road simulations could be resolved and had a model
estimate. The simulated route rate always lay within the bounds built from the simulated windows
(100%), which supports the max/sum construction. It lay within the bounds built from model windows
in 46% of cases. The model's lower bound was 0.081 from the simulated route on average (bias
+0.066), because the maximum of several window estimates picks up their positive errors. The mean
width of the model's bounds was 0.22. Phase 10C.1 traced the misses to window error: the
simulated route equals its largest simulated window to within 0.004 on average, while the largest
model window selects overestimated windows. The API reports these numbers as `simulator_check`,
with `route_bounds_validated: false`. An experimental model trained on the Dataset V2 pilot with
local surface features raised this to 84% ([Phase 10C.2](v2_pilot_10c2.md)), but it is not
served, and the frozen v1.0 numbers above are the ones that apply to the app.

**Full route as one road.** Fed to the model in one piece, the five routes put 52 input values
outside the training range: length, turn counts, elevation gain, heading change. Cut into
windows, only 16 values in already-rejected windows were outside.

**Latency and memory** (M1 Pro, 16 GB). Cold: 0.28 s to load and verify the release, read the
training ranges and answer the first request. Warm: median 0.11 s for one vehicle and 0.26 s for 16
vehicles in one batch. That covers 105 rows per vehicle on a seven-window route: 7 windows, 5
scenarios and 3 smoothings. Peak resident memory was 431 MB in the main process and 1,605 MB with
the four pipeline and simulator worker processes. The simulator takes a median 0.30 s per window
and 2.0 s per route.

## Snow-free gravel and dirt

In Phase 13 the app put two numbers side by side for one stretch of an unpaved road in New Hampshire
(km 3.6–5.3 of a 10.9 km route, assumed gravel, 21 m bend, wet; SUV, AWD, all-season tires,
30 km/h): 0.9 % from the model and 9 % from the [simulator](physics_simulator_demo_10c6e.md#7-where-the-model-has-no-estimate).
Both describe the same window. Its geometry, elevation, material, water, temperature and departure
were compared and are equal. The assumed speed is not: the model takes a steady speed, the simulator
a driver who slows for the bend.

| On that window | Any limit exceeded |
|---|---|
| Model v1.0 | 0.9 % |
| Simulator that labelled the training data, steady 30 km/h | 27.7 % |
| phys-exp2, steady 30 km/h | 27.6 % |
| phys-exp2 as in the app, slowing to 23.5 km/h | 11.4 % |
| The same with the app's 500 trials | 9.0 % (95 % interval 6.8–11.8 %) |

Simulator rows are means of three runs of 2,000 trials, except the last. The physics version makes
no difference here and the number of trials little. At the speed the model assumes, its error is
27 points, more than the two numbers in the app suggest.

**Cause.** 1,170 of the 30,000 training roads are mostly gravel or dirt, and every one of them has
snow over its whole length. The applicability check compared each input with its own range. It could
not see that a combination, here gravel without snow, never occurred, so the window passed with
limited confidence.

**Extent before the rule.** On the 16 recorded routes, 388 windows had a model value that the training
simulator can check. On 353 paved windows without snow or ice the two differ by at most 0.4 points.
Of the four gravel windows without snow, three agree near zero. The fourth is wet with a 24 m bend:
1.1 % by the model, 11.6 % by the training simulator and 10.2 % by phys-exp2.

Six more windows are gravel under ice without snow. The training simulator could evaluate five of
them; the model is up to 17 points above it and 12 below. The friction of wet gravel
is an assumed value in both simulators, not a measurement.

**Rule since Phase 13.1.** A window has no model estimate if `gravel_ratio + dirt_ratio` is above 0.5
and `estimated_snow_covered_ratio` is 0. `frozen.domain()` evaluates the same condition on the 17,125
eligible training rows: 424 are mostly gravel or dirt, none of them without snow. The simulator is
asked instead, as for any other window outside the domain. The model and its values elsewhere are
unchanged. The effect on the recorded routes is in
[route_coverage_13.md](route_coverage_13.md#gravel-and-dirt-without-snow-131).

## Other combinations absent from training

Phase 13.1 counted 1,282 pairs of 53 conditions (material, surface state, temperature, maintenance,
geometry, speed, vehicle) in the eligible training rows. The table lists what never occurs although
at least 5 rows would be expected if the two conditions were independent. "Expected" is that number.
Combinations of three or more conditions were not searched.

| Never in training | Expected | Why | Stopped by a rule |
|---|---|---|---|
| A straight road with a bend | 1,857 | By definition | Not needed |
| Slush on a surface below −4 °C (liquid water: 3 rows) | 819 | Physics | Not needed |
| Chains or socks on road without snow or ice, on unpaved road, or with other than all-season tires | 69–195 | Design | Yes |
| Chains or socks on ice without snow | 57 | 17 such rows, none eligible | Yes, as all such ice |
| Chains or socks on a private road or one without winter maintenance | 132, 48 | Design | No |
| Summer tires on a private road | 421 | Design | No |
| Summer tires on any gravel or dirt | 470 | Design | Only without snow |
| 7–35 % dirt without snow | 229 | No friction data for any of the 421 such rows. 7–35 % gravel without snow occurs 107 times | No |
| Mostly gravel or dirt with snow on part of it, with slush, or warmer than −4 °C | 17, 28, 121 | Design | Only without snow |
| Mostly dirt with ice | 50 | No friction data | Only without snow |
| Between 35 % and all of the road unpaved | – | Design | Only above 50 % without snow |

Phase 13.1 added no further rule. Three of the combinations can occur on the 16 recorded routes where
the model gave a value, depending on the vehicle. They were compared with the training simulator:

- **Chains or socks on ice without snow** (18 windows, 20.8 km near Mount Snow with NWS weather): see
  below.
- **Summer tires on a private road** (3 windows, 5.2 km, no snow or ice): at most 0.2 points apart.
- **Summer tires on partly gravel road** (1 icy window, 1.8 km): the training simulator could not
  evaluate it.

The other combinations did not occur there and are untested. A model value on one of them is an
extrapolation.

### Ice

Since Phase 13.4 the model gives no value for a window with ice that is not all under snow, or with any
ice while the surface is above −1 °C. The [simulator](physics_simulator_demo_10c6e.md#7-where-the-model-has-no-estimate)
is asked instead. The reason is not a gap in the training data. The training labels give tires more grip
on ice than vehicle tests do, and there the model is 12 to 51 points below the app's simulator at the
same speed ([audit](ice_discrepancy_13_3.md)). Colder ice under snow keeps its value: the gap is 6 to 9
points, and no test shows which method is closer. The rule replaces the one for chains below.

### Snow chains and socks on ice

All 447 eligible training rows with chains and all 423 with socks have snow over the whole road.
Phase 13.2 compared the model with the training simulator (2,000 trials, steady speed, same inputs)
on the Mount Snow windows and on 36 asphalt windows of 10 other recorded routes. Those were put under
ice (1 mm water equivalent at −5 °C, 5 mm at −2 °C) and, as a control, under packed snow with and
without ice below, each with four vehicles. Errors are model minus simulator, in points:

| All-season tires with | No device | Chains | Socks |
|---|---|---|---|
| Ice alone, 10 routes (288 runs each): mean error | +1 | **+13** | +2 |
| – mean absolute error | 8 | **15** | 8 |
| – more than 10 too high | 20 % | **37 %** | 15 % |
| Packed snow, same windows: mean absolute error | 6 | 3 | 4 |
| Ice alone, Mount Snow (18 windows): mean error | +3 | **+15** | +17 |
| – mean absolute error | 8 | **15** | 18 |

With chains the model is too high for each of the four vehicles. Phase 13.2 withheld it there; the rule
for [ice](#ice) now covers it. With socks the evidence is mixed: as good as without a device on the other
routes, twice the error on Mount Snow.

**The app's simulator disagrees in the other direction.** On the 18 Mount Snow windows phys-exp2 gives
40 % with chains, against 20 % by the model and 4 % by the training simulator. The cause is its ice
friction, taken from vehicle tests ([ice_friction_10c6b2.md](ice_friction_10c6b2.md)) and scaled by an
assumed ratio for chains and socks: with the older ice friction it gives 4 % too. This is not specific
to chains. Without a device the three values are 82, 43 and 40 %, with socks 80, 31 and 14 %. On ice
the model repeats the higher friction it was trained with, which no applicability rule can detect.
[Phase 13.3](ice_discrepancy_13_3.md) compares the three methods on more roads and kinds of ice.

## Not shown

Real-world validation would need observed road states and vehicle outcomes, which
this project does not have. The five routes do not cover rain-on-snow, freezing rain, deep snow or
unpaved climbs. The insufficient-data path was exercised by tests, not by these routes.
