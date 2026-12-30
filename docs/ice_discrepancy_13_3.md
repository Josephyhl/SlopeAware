# Ice: why the model and the two simulators disagree (Phase 13.3)

On icy roads the frozen model v1.0 gives lower values than the simulator in the app (phys-exp2). This
audit measures by how much, separates the causes, checks both friction tables against published
vehicle tests and compares rules for using the model on ice. Nothing was retrained and no production
code, rule or parameter was changed.

All values are shares of simulated trials in which a vehicle exceeds a limit. No method here was
compared with real drives. Agreement between two of them does not make either right.

## Summary

- **The model repeats its training simulator well on ice.** Its error is 6 to 7 points on bare ice and 4
  under snow, on real roads as on generated ones.
- **The two simulators disagree.** Where the model gives a value on bare ice it is 21 points below
  phys-exp2 at the same steady speed, and 22 to 30 below it as the app runs it. About a third of the
  cases are 25 points or more below it.
- **Ice friction is the main cause,** and on recorded routes nearly the only one (17 of 18 points). On wet
  ice the contact rule adds 35 points. The assumed driver behaviour adds 18 where there is a stop sign.
- **Gaps in the training data matter only with chains and socks.** They never occur on bare ice there.
- **Tests support the newer braking friction better:** 17 of 23 measured stops within 25 %, against 4 of 23.
  The older table has too much grip in all 23. Traction, cornering, chains, socks and wet ice remain mostly
  assumed in both, and no route result was ever validated.
- **Recommended, and in the app since Phase 13.4:** no model value on bare ice, nor on any ice above
  −1 °C. The app's simulator already answers where the model does not.
- **Model V2 needs new labels more than more rows.** The open physics questions are
  [below](#what-model-v2-needs).

## Method

A case is one road window with one surface and one vehicle. Every case went through all methods with
the same geometry, surface state, vehicle, random seed and 2,000 trials:

| Name here | What it is | Speed |
|---|---|---|
| model | Frozen XGBoost v1.0 | steady |
| training simulator | The simulator that labelled the model's training data | steady |
| phys-exp2, steady | The app's simulator with the training data's speed assumption | steady |
| phys-exp2, app | The same as the app runs it | typical driver: slows for bends and stops |

phys-exp2 is the training simulator with seven parts replaced: ice friction, contact rules, vehicle
dynamics, snow resistance, road materials, traffic signals and the speed profile. Swapping the parts
one by one therefore explains the whole difference.

| Set | Cases | Roads | Content |
|---|---|---|---|
| Routes | 4,887 | 11 | Every icy window of 16 recorded routes, without a device, with chains and with socks: in the recorded weather (Open-Meteo and NWS), after an icy spell (bare ice at −5 °C) and after a mixed one (about 1 cm of snow on ice at 0 °C, with some water) |
| Controlled | 4,032 | 163 | 288 windows (21 recorded routes, 150 generated roads), each under the same 14 surfaces |
| Generated | 1,559 | 591 | New roads and weather from the generator of the training data |

Vehicle types, drivetrains, five tires, two devices and four speeds (10–40 km/h) were drawn equally
often. Two thirds of the controlled windows are asphalt, the rest gravel and dirt. Recorded routes that
share more than about 300 m of road count as one road. Intervals are 95 % and resample whole roads.
"Severe" means at least 25 points below the other method. "Bare ice" means ice without snow on it.

## How large the difference is

Model minus the other method in percentage points, where the model gives a value today:

| Ice | Set | Model against | Cases | Roads | Bias (95 % CI) | MAE (95 % CI) | Median | p95 | Max | Severe |
|---|---|---|---|---|---|---|---|---|---|---|
| Bare ice | Routes | training simulator | 932 | 9 | +3.5 (+2.2 to +6.2) | 7.1 (5.3 to 10.8) | 3.0 | 27.7 | 68.3 | 1.7 % |
| | | phys-exp2, steady | 947 | 9 | −20.6 (−24.4 to −18.0) | 25.2 (22.1 to 29.2) | 11.9 | 85.7 | 99.4 | 33.6 % |
| | | phys-exp2, app | 947 | 9 | −21.6 (−25.8 to −18.7) | 26.1 (22.1 to 30.6) | 12.3 | 87.7 | 99.4 | 34.6 % |
| Bare ice | Controlled | training simulator | 1,019 | 93 | −0.2 (−1.7 to +1.0) | 6.2 (5.2 to 7.3) | 2.9 | 23.2 | 57.5 | 1.9 % |
| | | phys-exp2, steady | 1,019 | 93 | −21.0 (−24.6 to −17.1) | 23.4 (19.7 to 26.9) | 9.3 | 85.5 | 99.1 | 31.4 % |
| | | phys-exp2, app | 1,019 | 93 | −29.9 (−35.3 to −25.3) | 31.5 (26.9 to 36.5) | 12.5 | 97.5 | 99.9 | 39.6 % |
| Snow on ice | Routes | training simulator | 747 | 9 | +0.4 (+0.1 to +0.8) | 3.9 (3.1 to 5.1) | 1.7 | 15.6 | 29.1 | 0.8 % |
| | | phys-exp2, steady | 764 | 9 | −19.1 (−21.6 to −17.7) | 20.0 (18.5 to 22.2) | 17.4 | 47.4 | 50.7 | 39.4 % |
| | | phys-exp2, app | 764 | 9 | −19.6 (−22.3 to −17.7) | 21.2 (19.1 to 23.6) | 20.3 | 47.9 | 80.5 | 40.8 % |
| Snow on ice | Controlled | training simulator | 602 | 119 | +0.2 (−0.6 to +0.9) | 4.2 (3.7 to 4.6) | 2.9 | 12.6 | 26.7 | 0.0 % |
| | | phys-exp2, steady | 792 | 148 | −8.7 (−10.4 to −7.0) | 12.1 (10.6 to 13.5) | 7.8 | 37.7 | 56.4 | 16.4 % |
| | | phys-exp2, app | 792 | 148 | −19.1 (−23.8 to −15.7) | 22.0 (19.0 to 26.1) | 16.4 | 65.8 | 99.0 | 34.8 % |
| No ice | Controlled | training simulator | 577 | 141 | −1.6 (−2.4 to −0.9) | 2.6 (1.9 to 3.5) | 0.1 | 17.3 | 45.3 | 2.9 % |
| | | phys-exp2, steady | 662 | 148 | −3.9 (−5.7 to −2.5) | 5.4 (4.1 to 7.0) | 0.1 | 36.2 | 93.3 | 7.6 % |
| | | phys-exp2, app | 662 | 148 | −11.9 (−16.9 to −8.3) | 14.8 (11.5 to 19.4) | 0.3 | 81.2 | 99.8 | 19.2 % |

On new scenarios of the training data's own generator the pattern is the same: on bare ice −22 points
against phys-exp2 at steady speed (158 cases, 136 roads), with a mean absolute error of 6.1 against the
training simulator.

By surface, controlled set. The model gives no value at −12 °C, below its training range:

| Surface | Cases | Roads | Bias, training sim. | MAE, training sim. | Bias, phys-exp2 steady | Bias, app | Severe, app |
|---|---|---|---|---|---|---|---|
| Bare ice, −5 °C | 161 | 93 | +1.2 | 6.1 | −13.4 | −22.6 | 28.6 % |
| Bare ice, −2 °C | 161 | 93 | +0.3 | 6.3 | −18.7 | −26.8 | 32.9 % |
| Bare ice, −0.5 °C | 161 | 93 | +0.1 | 6.6 | −26.4 | −32.7 | 42.2 % |
| Wet ice, 0 °C | 134 | 84 | −0.8 | 5.1 | −51.3 | −57.6 | 83.6 % |
| 3 cm snow on ice | 264 | 148 | +1.0 | 4.1 | −7.5 | −17.9 | 34.5 % |
| 10 cm snow on ice | 264 | 148 | +0.4 | 4.2 | −9.2 | −18.9 | 33.0 % |
| Packed snow on ice | 264 | 148 | −1.0 | 4.2 | −9.2 | −20.7 | 37.1 % |
| Dry | 134 | 84 | +0.1 | 0.5 | +0.1 | +2.1 | 0.0 % |
| 5 cm snow | 264 | 148 | +0.0 | 1.7 | −2.7 | −12.1 | 20.1 % |
| Packed snow | 264 | 148 | −4.8 | 5.2 | −7.1 | −18.8 | 28.0 % |
| Bare ice on 25 % | 134 | 84 | −2.0 | 7.0 | −12.3 | −21.9 | 27.6 % |
| Bare ice on 50 % | 134 | 84 | −1.1 | 6.9 | −13.3 | −24.9 | 33.6 % |
| Bare ice on 75 % | 134 | 84 | +0.2 | 5.4 | −12.6 | −24.2 | 32.1 % |

On the same 134 asphalt cases, going from bare ice at −5 °C to wet ice at 0 °C **lowers** the mean value
from 52 to 31 % in the training simulator and from 54 to 30 % in the model. In phys-exp2 it rises from 76
to 87 %. All paired car tests in our sources found less grip on warmer ice.

Bare ice on asphalt, routes and controlled windows together:

| Bare ice by | | Cases | Roads | Bias, training sim. | MAE, training sim. | Bias, app | MAE, app | Severe, app |
|---|---|---|---|---|---|---|---|---|
| Tire or device | All-season | 270 | 25 | +0.0 | 9.7 | −35.3 | 35.6 | 50.0 % |
| | All-weather | 296 | 23 | +2.4 | 5.2 | −35.7 | 35.9 | 47.0 % |
| | Snow socks | 517 | 19 | +3.9 | 8.1 | −27.8 | 28.8 | 39.8 % |
| | Studded winter | 271 | 20 | +0.4 | 3.2 | −22.8 | 23.5 | 31.4 % |
| | Summer | 305 | 28 | −2.7 | 7.3 | −5.5 | 20.5 | 16.7 % |
| | Winter | 307 | 24 | +3.3 | 5.3 | −27.9 | 29.5 | 37.8 % |
| | Snow chains, no value shown | 914 | 28 | +7.3 | 8.3 | −19.6 | 22.2 | 25.8 % |
| Vehicle | Crossover | 328 | 22 | +2.3 | 7.0 | −26.9 | 29.6 | 40.9 % |
| | Hatchback | 346 | 23 | +0.2 | 5.9 | −29.1 | 32.9 | 40.5 % |
| | Pickup | 310 | 24 | +1.6 | 6.2 | −27.1 | 29.3 | 36.5 % |
| | Sedan | 286 | 18 | −0.4 | 6.6 | −22.4 | 25.1 | 33.2 % |
| | SUV | 371 | 28 | +3.7 | 7.4 | −23.1 | 26.3 | 35.3 % |
| | Van | 325 | 25 | +1.5 | 6.8 | −26.6 | 29.8 | 36.6 % |
| Drivetrain | AWD | 482 | 30 | +2.4 | 8.0 | −19.2 | 22.1 | 27.4 % |
| | 4WD | 447 | 24 | +3.8 | 7.8 | −18.0 | 23.2 | 29.1 % |
| | FWD | 512 | 38 | +0.3 | 5.5 | −30.5 | 33.4 | 43.2 % |
| | RWD | 525 | 32 | +0.2 | 5.6 | −34.3 | 35.6 | 47.4 % |
| Speed, km/h | 10 | 454 | 28 | +1.7 | 6.3 | −29.7 | 33.4 | 42.7 % |
| | 20 | 488 | 32 | +3.2 | 6.7 | −26.8 | 30.7 | 37.5 % |
| | 30 | 512 | 33 | +1.6 | 7.5 | −19.6 | 22.3 | 30.9 % |
| | 40 | 512 | 32 | −0.1 | 6.0 | −28.0 | 29.7 | 38.5 % |
| Steepest grade, % | 0–2 | 162 | 19 | −2.3 | 4.1 | −32.3 | 32.7 | 35.8 % |
| | 2–4 | 510 | 13 | +1.2 | 4.0 | −19.9 | 23.2 | 31.2 % |
| | 4–8 | 716 | 35 | +0.5 | 7.9 | −34.9 | 38.1 | 48.7 % |
| | 8–12 | 328 | 22 | +6.2 | 10.3 | −22.0 | 25.7 | 32.6 % |
| | 12–20 | 250 | 29 | +1.6 | 5.3 | −13.3 | 15.9 | 23.6 % |
| Direction | Climb | 798 | 49 | +2.4 | 8.5 | −27.5 | 31.1 | 39.7 % |
| | Descent | 496 | 33 | +1.8 | 7.3 | −27.4 | 29.9 | 39.9 % |
| | Flat (under 4 %) | 672 | 27 | +0.4 | 4.0 | −22.9 | 25.5 | 32.3 % |
| Tightest bend, m | Under 30 | 221 | 27 | −0.5 | 7.3 | −9.9 | 11.4 | 13.6 % |
| | 30–100 | 398 | 36 | −1.2 | 8.8 | −26.8 | 29.2 | 38.9 % |
| | Over 100 | 1,347 | 48 | +2.7 | 5.9 | −28.3 | 31.7 | 40.6 % |
| Ice temperature, °C | Below −3 | 1,362 | 93 | +2.1 | 6.7 | −20.4 | 24.5 | 30.8 % |
| | −3 to −1 | 218 | 93 | +0.5 | 6.8 | −26.4 | 27.4 | 33.5 % |
| | Above −1 | 386 | 93 | +0.2 | 6.4 | −45.1 | 45.2 | 62.2 % |

- **Ice thickness** is not used by either simulator. Changing 1 mm to 0.3, 3 or 10 mm moves the model by
  0.8 points or less on average and 7.6 at most.
- **Material.** The training simulator can evaluate 23 % of the bare-ice cases on gravel and none on dirt,
  phys-exp2 97 and 99 %. The model gives no value there (Phase 13.1).
- **Monte Carlo error** of one run is 0.3 points (training simulator) and 0.15 (phys-exp2) on average,
  3.6 at most between two seeds. It explains none of the differences, except at traffic lights
  ([limits](#limits-of-this-audit)).

## Causes

**1. Error of the model against its own simulator: small.** It is 6 to 7 points on bare ice and 4 with snow
on it. On new scenarios from its own generator it is also 6.1 (4.6 to 7.6), so real roads are not the
reason. 4 to 6 % of the bare-ice cases are off by 25 points or more, more often too high than too low.

**2. Gaps in the training data: they matter for devices only.** Cases were matched with training rows of
the same ice, tire, temperature band, grade band and presence of stops. Controlled windows, bare ice:

| | No such row | 1–4 rows | 5–19 | 20 or more |
|---|---|---|---|---|
| Tires: mean absolute error | 5.0 | 6.0 | 6.3 | 5.3 |
| Chains or socks: mean absolute error | 14.2 | – | – | – |

On asphalt the model is 14 points too high with chains (6 to 24, 25 roads), which the rule of Phase 13.2
covers. With socks the bias is +2 (−3 to +5) and the mean absolute error 9.1.

**3. Different physics: the main cause.** All combinations of the parts were simulated on 446 cases and
each part got its average effect over every order (Shapley values). The cases are up to 25 per surface and
weather that both simulators can evaluate, also where the model gives no value. Phys-exp2 minus training
simulator, in points:

| | Ice friction | Contact rules | Speed profile | Other four | Total | Cases | Roads |
|---|---|---|---|---|---|---|---|
| Bare ice | +15.3 | +4.4 | +11.2 | +1.1 | +32.0 | 255 | 89 |
| – recorded routes, icy spell | +17.3 | 0 | 0 | +0.4 | +17.8 | 25 | 9 |
| – wet ice, 0 °C | +17.4 | **+35.1** | +12.1 | +0.6 | +65.3 | 25 | 25 |
| Snow on ice | +9.0 | +2.9 | +11.4 | +0.6 | +23.8 | 116 | 53 |
| – recorded routes, mixed spell | +17.4 | +2.2 | +0.2 | +0.1 | +19.8 | 25 | 9 |
| No ice | 0 | 0 | +8.5 | +1.9 | +10.5 | 75 | 56 |
| All icy cases (95 % CI) | +13.3 (8.4 to 17.6) | +3.9 (2.2 to 5.5) | +11.2 (6.6 to 18.0) | | +29.4 (24.3 to 34.6) | 371 | |

- **Ice friction** is the largest part on every kind of ice at the recorded routes. For summer tires it is
  slightly negative (−2.7), since their level went up.
- **Contact rules.** On wet ice the training simulator lets half the trials run on wet pavement (friction
  about 0.6). Phys-exp2 keeps them on ice.
- **The speed profile is an assumption about the driver, not about ice.** It adds 18 points on ice where a
  window has a stop sign and 1 or less where not. Of the route windows 2 % have one.
- **Snow on ice depends on the temperature.** Against phys-exp2 at steady speed the model is 19 to 20 points
  low above −1 °C (routes and generated roads) and 6 to 9 below −3 °C.
- **Vehicle dynamics** change single cases by 4 points on average, in both directions. **Materials** show no
  effect because they only add roads that the training simulator cannot evaluate.

## Physical evidence

**Every ice value of the training simulator is assumed.** Its registry names itself hypothetical and
uncalibrated ([friction_model.md](friction_model.md)). In the newer table (ice-exp1.1) some values are
measured and others are not:

| Part of ice-exp1.1 | Status |
|---|---|
| Braking level of summer, winter and studded tires | Measured: median of whole-vehicle ABS stops at −6 to −1.5 °C, three points for summer and studded, six for winter, bands of ±30 % or more |
| Braking level of all-season and all-weather tires | Derived: winter level times ratios from same-day tests, mostly read as search extracts |
| Lower grip near 0 °C (× 0.60, studded × 0.88) | Measured on four tire pairs, partly by air temperature. The straight line between −3 and 0 °C is assumed |
| Chains and socks | Assumed: the old ratio to all-season tires |
| Traction and cornering | Assumed: the old ratio to braking |
| Wet ice has no contact with wet pavement | Direction supported, size unknown |
| Snow on ice: half the trials touch ice, half snow | Assumed, the same in both simulators |

**Against 23 vehicle stops on ice that did not set the braking levels:**

| Braking friction | Typical error factor | Within 25 % | Direction |
|---|---|---|---|
| Training simulator | 1.57 | 4 of 23 | Too much grip in all 23 |
| ice-exp1.1 | 1.16 | 17 of 23 | Both |

This favours the newer table for braking, with three reservations. In 18 of the 23 tests no ice
temperature is stated, and the score then takes the best temperature between −5 and 0 °C. About half of
the stops come from tests that also gave the ratios behind the all-season and all-weather levels. Only
four were read in the original.

**Where the newer table is not supported either:**

- **Temperature curve for studded tires.** The table of the 2010 Vi Bilägare test, read for this phase,
  gives seven studded tires. Their stops on warmer ice reach 0.75–0.91 of the cold deceleration, median
  0.81. The 0.88 in use comes from the best tire. Both temperatures are air temperatures.
- **One curve for every direction.** In the same test two studless winter tires kept 0.59 of their braking
  but about 0.80 of their traction. ice-exp1.1 applies 0.60 to both.
- **Traction.** TÜV 2001 measured 0.04–0.08 at the driven wheels at about −3 °C. The training simulator
  has 1.4–2.8 times that, ice-exp1.1 1.3–2.0 times. The test drove at full throttle, which lowers the
  result, so the true gap is smaller.
- **Cornering.** Both tables put it below braking. The few circle tests found it equal or higher.
- **Socks.** They raised traction 2.1–3.6 times over summer tires (TÜV 2001). Both tables give
  1.25 times over all-season tires.
- **Thin black ice.** Kurczyński and Zuska (2022) measured 0.23 g with summer tires near −1 °C, more than
  twice either table. One "ice" value cannot cover polished ice and a thin film on asphalt.

Sources and labels are in [ice_friction_evidence_10c6b2.md](ice_friction_evidence_10c6b2.md) and
[dataset_readiness_10c6d.md](dataset_readiness_10c6d.md#2-tyre-consistency-on-ice-ice-exp11). No test
measured the value the methods report, the share of drives over a limit on a real road. Neither
simulator is validated at that level.

## Rules for the model on ice

Each rule is added to today's rules, which already withhold the model with chains on bare ice, on gravel or
dirt without snow and outside its training range. "Simulator" is phys-exp2, which the app then runs instead.
Shares of icy windows without a device in percent, model / simulator / no result:

| Rule | Routes | Controlled | Bias left, steady | Severe left, app |
|---|---|---|---|---|
| Today | 60 / 25 / 15 | 69 / 31 / 0 | −16.9, −15.5 | 33 %, 37 % |
| No model with socks on bare ice | same | same | same | same |
| No model on bare ice above −1 °C | 55 / 30 / 15 | 57 / 43 / 0 | −14.1, −10.8 | 30 %, 31 % |
| No model on bare ice | 26 / 57 / 17 | 27 / 73 / 0 | −18.5, −7.9 | 37 %, 32 % |
| **No model on bare ice or any ice above −1 °C** | 0 / 81 / 19 | 27 / 73 / 0 | –, −7.9 | –, 32 % |
| No model on any ice | 0 / 81 / 19 | 0 / 100 / 0 | – | – |

The last two columns are the model's remaining difference from phys-exp2 on routes and controlled windows.
With chains or socks the model keeps 25 % of the icy route windows today, 11 % without bare ice and none
under the last two rules.

**Recommendation: no model value on bare ice, nor on any ice above −1 °C.** Phys-exp2 answers there, marked
as experimental as it is today.

- There the friction behind the model's labels is contradicted by vehicle tests, and it matters: at
  matched speed the model is 12 to 51 points lower on bare ice and 19 to 20 on snow-covered ice near 0 °C.
- On wet ice the model moves in the wrong direction. No confidence label repairs that.
- On colder ice under snow the gap at matched speed is 6 to 9 points, against 4 without ice. No test shows
  which method is closer there, so the model stays, with limited confidence.
- In the recorded weather no window lost its result with the vehicles drawn here. 14 (Open-Meteo) or 38
  (NWS) of 751 windows change from the model to the simulator. With the vehicle of the coverage tables one
  stretch of 1.9 km does lose it ([13.4](route_coverage_13.md#ice-without-snow-on-it-or-near-freezing-134)).
- The cost appears when a whole route is icy: 19 % of the icy windows have no result instead of 15 %, and
  the longest route needs 298 simulated windows, of which the app runs 100 without being asked.

The smaller step is bare ice only. It leaves the snow-covered ice near 0 °C. A rule for socks alone would
treat an error of the model, not the cause. Withholding all ice also removes the colder snow-covered ice,
for which the evidence is no better than for snow alone.

The rule makes the app follow the better supported friction. It does not make its values right. Phase 13.4
implements it (`overrated_ice` in [frozen.py](../src/slopeaware/ml/frozen.py)). "Today" in the table is
the app before that.

## What Model V2 needs

**Missing from the training data** (17,125 eligible training rows, 1,115 of them on bare ice):

| Gap | Rows now | Needed |
|---|---|---|
| Chains or socks on bare ice | 0 | Draw devices on ice as on snow. The 50,000-row dataset has none either: its generator allows devices only in snowy weather |
| Bare ice without a stop sign | 233 | 78 % of the bare-ice cases in this audit have none |
| Bare ice from −3 to −1 °C | 136 | Even steps up to 0 °C, wet and dry, once the temperature curve is settled |
| Bare ice on gravel or dirt | 0 | With the app's materials: the old simulator evaluates 23 % of such gravel windows and no dirt |
| Winter tires with chains or socks | 0 | Devices are only paired with all-season tires |
| Speed that changes along the road | 0 | Labels at the speed profile the app uses |

More bare-ice rows alone will not help much: the error with tires does not fall where the training data
has more rows of the same kind. The labels have to change.

**Physics to settle first.** The first two had the largest effects here:

1. Wet ice: how much grip it has relative to cold ice (the rig tests say 0.55–0.9).
2. The driver: how hard a driver brakes for a stop on ice. The speed profile is an assumption.
3. Traction, braking and cornering on ice as separate values with their own temperature curves.
4. Chains and socks from tests, per direction, and on winter tires.
5. Studded tires near 0 °C: 0.81 or 0.88. Winter tires: Nordic and central European apart.
6. Polished ice and thin black ice as two conditions.
7. Snow on ice: what the tire touches at 1, 3 and 10 cm.

**Data improvements:** average each label over red and green lights instead of one draw per row. Hold out
whole roads with bare ice and report them apart. Collect measured stops and starts on ice with the
temperature of the ice, not of the air.

## Limits of this audit

- No comparison with real drives. Apart from the friction scores, every number is one method against another.
- The two weather spells and the 14 surfaces are chosen, not frequent. In the recorded weather only three
  of 16 routes have ice, and only Mount Snow has bare ice.
- The routes form only 11 independent roads, nine where the model gives a value. All but two flat ones are
  in the northeastern United States. Their intervals are rough.
- Each controlled window has one vehicle. Differences between vehicles therefore include different roads.
- One seed decides whether a traffic light is red for all trials of a window. Such windows (4 % of all)
  differ by 27 points on average between two seeds of phys-exp2 (18 cases), all others by less than half
  a point. The app uses one fixed seed, with which the first four lights of every window are red.

## Reproduce

```bash
python scripts/benchmarks/ice_discrepancy_13_3.py replay    # recorded routes, offline
python scripts/benchmarks/ice_discrepancy_13_3.py prepare   # cases
python scripts/benchmarks/ice_discrepancy_13_3.py run       # model and simulators
python scripts/benchmarks/ice_discrepancy_13_3.py ablate    # attribution
python scripts/benchmarks/ice_discrepancy_13_3.py report    # every table, also as tables.md
```

On an 8-core laptop shared with other work: 197 s, 48 s, 1,789 s (32,586 simulations), 431 s (5,409) and
3 s. The recorded routes are kept outside Git ([route_performance](../scripts/benchmarks/route_performance.py)).

The friction scores, from `scripts/physics`:

```bash
python - <<'EOF'
import ice_friction_10c6b2 as t
from slopeaware.experimental import ice_friction as ice
t.TABLES["ice-exp1"] = ice.table(t.BASE, ice.MODELS["ice-exp1.1"])
print(t.summarise(t.score(t.INDEPENDENT)))
EOF
```
