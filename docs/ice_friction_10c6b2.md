# Phase 10C.6B.2: ice friction and braking validation

Phase 10C.6B found that the simulator's ice stops are 1.7 to 2.5 times shorter than measured vehicle stops. This phase explains why. It then adds a separately versioned experimental ice model, **ice-exp1**, that uses only whole-vehicle measurements.

It compares ice-exp1 with the frozen model (**v2**) in three ways:
- controlled scenarios;
- vehicle measurements that were not used to build ice-exp1;
- a small paired label pilot, including the v3-exp1 label rules and the dyn-exp1 vehicle dynamics.

**What this phase does not change:** production code, defaults, the app, deep-snow and other non-ice physics, datasets, models, frozen artifacts and reserved test data. No dataset was regenerated and no model was retrained.

All simulator values below are model outputs from synthetic scenarios, not observations. Labels are synthetic constraint-exceedance rates, not accident probabilities.

**Files:**
- Model: `src/slopeaware/experimental/ice_friction.py`
- Config: `configs/experimental/ice_friction_exp1.json` (the 50k config plus `ice_friction: ice-exp1`)
- Script: [ice_friction_10c6b2.py](../scripts/physics/ice_friction_10c6b2.py), with subcommands `tables`, `evidence`, `sensitivity`, `grid`, `pilot`, `report` and `plots`
- Tests: [test_ice_friction_10c6b2.py](../tests/test_ice_friction_10c6b2.py) (11 tests)
- Source notes: [ice_friction_evidence_10c6b2.md](ice_friction_evidence_10c6b2.md)
- Outputs: `data/experiments/ice_friction_10c6b2/`
- Figures: `docs/figures/ice_friction_10c6b2/`

## Summary

**Why the simulated ice stops are too short.** Four causes, in order of size:

1. **Temperature.** Ice near its melting point is much slipperier than ice a few degrees colder. Paired whole-vehicle tests of the same tyre lose 35–45 % of their ABS deceleration between about −2…−5 °C and about 0…+1 °C; studded tyres lose about 12 %. v2 has no temperature effect, except a mild 0.75 factor at 0 °C on all-season tyres. JAF does not state its ice temperature. Its decelerations (0.060–0.080 g) match the measured near-0 °C values, not the cold ones.
2. **The winter row is too high at any temperature.** v2 uses 0.19. Temperature-stated vehicle tests at −2…−5.5 °C give:
   - 0.095–0.111 g for Central-European winter tyres;
   - 0.12–0.20 g for Nordic and other snow tyres.
3. **Test-rig friction is not vehicle performance.** Rig and device values overstate what a car achieves:
   - ABS achieves about 0.65–0.92 of peak friction on a low-friction surface and about 0.85 on snow;
   - on glare ice, ground friction devices read 0.13–0.24 while an aircraft with anti-skid braking achieved 0.10–0.12 g.

   The v2 ice rows behave like peak values; ice-exp1 uses vehicle mean ABS decelerations.
4. **Devices.** JAF fitted chains and socks to summer tyres. The simulator's chain and sock rows are on all-season tyres and have no temperature effect.

**ice-exp1** changes only rows whose condition is ice:
- **Cold-ice braking level:** where at least three temperature-stated whole-vehicle tests exist (summer, winter, studded), the level is their median.
- **Temperature curve:** one curve for every ice row: factor 1 down to −3 °C, falling linearly to 0.60 at 0 °C (0.88 for studded tyres).
- **Everything else keeps v2:** direction ratios, device ratios and coverage. There is no separate ABS or wet-ice factor.

**Accuracy against vehicle measurements not used to build ice-exp1** (n = 23):

| Comparison | v2 | ice-exp1 |
|---|---|---|
| Typical error factor (geometric mean of predicted/measured) | 1.57 | 1.19 |
| Points within ±25 % | 4 | 16 |
| JAF 2017, five tyres and devices | 2.09 | 1.29 |

- **Fixed temperature:** the tests with no stated temperature are credited with the best temperature in 0…−5 °C. With the temperature fixed instead, the error factor is 1.36 for ice-exp1 at 0 °C and 1.52 at −5 °C; v2 gives 1.56 and 1.68.
- **Largest remaining errors:**
  - all-season and socks on JAF ice (1.45–1.52 at 0 °C);
  - Nordic studless tyres in cold Finnish tests, where ice-exp1 is 0.78–0.82 of measured, i.e. too slippery;
  - one CE all-season tyre at 0.052 g, which ice-exp1 overpredicts by 1.73.

**Impacts** (central coefficients, sedan):

| Scenario | v2 | ice-exp1 |
|---|---|---|
| Winter tyre, 40 km/h stop on level ice at 0 °C | 31 m | 77 m (JAF studless: 79 m) |
| Winter tyre, the same stop at −5 °C | 31 m | 49 m |
| Steepest downhill where a winter tyre can still stop, 0 °C | 20 % | 8 % |
| Winter FWD steady climb (dyn-exp1), −5 °C | 9.6 % | 5.5 % |
| Winter FWD steady climb (dyn-exp1), 0 °C | 9.6 % | 2.9 % |
| Winter FWD restart from a stop, 0 °C | 6.5 % | cannot restart on level ice |
| Studded tyre, level stop at 0 °C | 25 m | 33 m |
| Summer tyre, level stop at −5 °C | 62 m | 57 m |

Summer tyres on cold ice are the one case that gets slightly better.

**Label pilot** (300 icy 50k routes): ice-exp1 raises the weighted mean route exceedance rate by:
- +0.036 under v2 label rules;
- +0.048 with v3-exp1;
- +0.045 with v3-exp1 and dyn-exp1.

The rise is concentrated on warm ice (+0.08) and winter tyres (+0.12). 29–35 routes change category, almost all upward. v2 is identical to production and features are unchanged on all routes.

## 1. The model

### What v2 does on ice

Each tyre's ice row is a fixed triple (traction, braking, lateral) with a ±30 % band (`friction/parameters.py`). For example, winter is (0.18, 0.19, 0.15) and studded (0.23, 0.24, 0.19).

| Behaviour | v2 |
|---|---|
| Temperature | Only all-season asphalt ice has a curve: 0.9 at −20 °C, 1.0 at −5 °C, 0.75 at 0 °C, unresolved outside −20…0 °C. Every other row is constant. |
| Braking | The label decelerates at g cos θ (μ_b + tan θ + crr): ideal ABS on all wheels. |
| Wet ice (ice with liquid water) | Under v2 label rules, an equal draw between the ice row and the wet-pavement row (μ ≈ 0.6). v3-exp1 removes the wet-pavement draw. |

### What ice-exp1 changes

ice-exp1 is applied by `ice_friction.extend(physics, "ice-exp1")` (with-block form `ice_friction.applied`). It changes the registry the dataset path loads, so friction profiles, mixture contacts and Monte Carlo draws all see the same rows. Features are not affected (section 7 checks this).

**1. Cold-ice braking level.** A tyre category gets a new level only if at least three whole-vehicle ABS stops on ice have a stated temperature of −6 to −1.5 °C.
- The braking central is their median.
- The band spans all the points and is at least ±30 %.
- Traction and lateral keep their v2 ratio to braking and the same relative band.

| Tyre | Points (g) | v2 braking | ice-exp1 braking (band) |
|---|---|---|---|
| summer | TÜV 0.099, 0.087 [full]; Eddie 0.18 [secondary] | 0.09 | 0.099 (0.069–0.18) |
| winter | TÜV 0.111, 0.095; Vi Bilägare 0.098, 0.123 [full]; Moottori 0.179 [snippet]; Eddie 0.20 [secondary] | 0.19 | 0.117 (0.082–0.20) |
| studded | Vi Bilägare 2010 0.150 [full]; Vi Bilägare 2024 0.214, 0.201 [snippet] | 0.24 | 0.201 (0.141–0.261) |
| all-season | Eddie 0.15 [secondary] only | 0.13 | unchanged |
| all-weather | none | 0.15 | unchanged |

**2. Temperature.** Every ice row uses one curve on the section's surface temperature:
- factor 1 at or below −3 °C;
- linear between −3 °C and 0 °C;
- at 0 °C and above: 0.60 for non-studded tyres and devices, 0.88 for studded tyres.

The 0 °C factors are medians of paired tests of the same tyre:

| Pair | Ratio |
|---|---|
| Vi Bilägare 2010 Nordic, +1 vs −2 °C | 0.60 |
| Vi Bilägare 2010 CE winter, +1 vs −2 °C | 0.58 |
| Eddie 1994 snow tyre with ABS, ice −1.9 vs −5.4 °C | 0.65 |
| Vi Bilägare 2010 studded, +1 vs −2 °C (the only studded pair) | 0.88 |

Each row keeps its v2 temperature domain, so the set of resolved scenarios is unchanged. All-season stays unresolved outside −20…0 °C; other rows have no limit.

**3. What is deliberately not added:**
- **No separate ABS efficiency.** The new levels are already vehicle mean ABS decelerations, so an efficiency factor would double count.
- **No wet-ice factor beyond temperature.**
  - The near-0 °C pairs describe melting, wet ice.
  - Rig evidence for free water on ice ranges from 0.58 to 0.89 times dry ice.
  - Hunter 1993 is a counter-example: "wet ice" 0.24 against "glare ice" 0.19.
  - So the evidence supports only a range, not a coefficient.
- **No new direction ratios.** Traction/braking and lateral/braking evidence on ice comes from two or three tests and was partly inferred (section 5).
- **No new device multipliers.** Chains and socks keep their v2 ratio to the all-season row and only receive the temperature curve.

### Rig versus vehicle

| Source | Kind | Value |
|---|---|---|
| NASA TP-2917, glare ice at −17…−15 °C | ground friction devices | 0.13–0.24 |
| NASA TP-2917, same ice | B-727 anti-skid deceleration | 0.10–0.12 g |
| NHTSA DOT HS 809 747, wet basalt | ABS deceleration / trailer peak | 0.65–0.92; locked wheels beat ABS in 8 of 10 |
| Hjort et al. 2024, snow | ABS friction / slip-curve peak | about 0.85 |
| Kurczyński & Zuska 2022, black ice | mean fully developed / peak deceleration | 0.61 |
| FAA AC 25-32 | aircraft operational value | ice 0.08; wet ice "nil" |

A rig or device μ therefore needs a transfer factor before it can be used as a vehicle deceleration. None of the ice-exp1 levels come from rigs. Rig data (Bhoopalam 2015 and Jimenez 2018, −3 against −10 °C) are used only to confirm the direction of the temperature effect.

## 2. Controlled scenarios

All rows use central coefficients, the label's braking formula and crr 0.012 (`tables`).

### Braking coefficient by temperature

| Tyre | v2 at −5 / −1 / 0 °C | ice-exp1 at −5 / −1 / 0 °C |
|---|---|---|
| summer | 0.090 / 0.090 / 0.090 | 0.099 / 0.073 / 0.059 |
| all-season | 0.130 / 0.104 / 0.098 | 0.130 / 0.095 / 0.078 |
| all-weather | 0.150 / 0.150 / 0.150 | 0.150 / 0.110 / 0.090 |
| winter | 0.190 / 0.190 / 0.190 | 0.117 / 0.086 / 0.070 |
| studded | 0.240 / 0.240 / 0.240 | 0.201 / 0.185 / 0.177 |
| all-season + chains | 0.220 / 0.220 / 0.220 | 0.220 / 0.161 / 0.132 |
| all-season + socks | 0.140 / 0.140 / 0.140 | 0.140 / 0.103 / 0.084 |

![braking against temperature](figures/ice_friction_10c6b2/temperature.png)

### Dry ice versus wet ice

Results are for 0 °C, with 0.5 mm of water for wet ice (`wet_ice.csv`).

- **Under v2 label rules,** half of the wet-ice draws use the wet-pavement row (μ_b 0.50–0.61), whatever the ice model.
- **Under v3-exp1,** wet ice uses only the ice row. It then equals dry ice at the same temperature. In ice-exp1 that value is the near-0 °C level (winter 0.070, against 0.190 in v2).

The two changes are complementary:
- v3-exp1 removes an unsupported grip source;
- ice-exp1 sets how slippery the remaining ice is.

### Stopping distance, level and downhill

Central label stopping distance from 40 km/h (`stopping.csv`, figure below). "Hold" is the steepest downhill grade with a finite stop, 100 (μ_b + crr).

| Tyre, surface | v2: level / 6 % down / hold | ice-exp1: level / 6 % down / hold |
|---|---|---|
| winter, −5 °C | 31 m / 44 m / 20 % | 49 m / 91 m / 13 % |
| winter, 0 °C | 31 m / 44 m / 20 % | 77 m / 284 m / 8.2 % |
| all-season, −5 °C | 44 m / 77 m / 14 % | 44 m / 77 m / 14 % |
| all-season, 0 °C | 57 m / 127 m / 11 % | 70 m / 210 m / 9.0 % |
| studded, 0 °C | 25 m / 33 m / 25 % | 33 m / 49 m / 19 % |
| summer, 0 °C | 62 m / — / 10 % | 88 m / — / 7.1 % |

**Downhill:** the label applies grade physics. No measured stop on an icy downgrade was found. The nearest test is JAF 2018 on compacted snow at a 9 % downhill:
- 2WD cars stopped 1.4–1.6 times further than on the level, against 1.43 from grade physics.
- Heavy 4WD cars stopped 1.7–2.0 times further.

Grade physics is therefore supported for light cars on snow and untested on ice.

![downhill stopping](figures/ice_friction_10c6b2/downhill.png)

### Climbing, restart and turns

Results use a sedan and the central traction coefficient (`climb.csv`, `turns.csv`). Restart means reaching 0.3 m/s² from rest under dyn-exp1.

| Tyre, surface | v2 η climb | dyn-exp1 FWD / RWD / AWD climb, v2 friction | dyn-exp1 FWD / RWD / AWD climb, ice-exp1 | FWD restart, v2 → ice-exp1 |
|---|---|---|---|---|
| winter, −5 °C | 9.6 % | 9.6 / 7.3 / 16.8 % | 5.5 / 3.9 / 9.9 % | 6.5 → 2.5 % |
| winter, 0 °C | 9.6 % | 9.6 / 7.3 / 16.8 % | 2.9 / 1.9 / 5.5 % | 6.5 → none |
| studded, 0 °C | 12.6 % | 12.5 / 9.7 / 21.8 % | 9.0 / 6.8 / 15.8 % | 9.4 → 5.9 % |
| all-season, 0 °C | 4.2 % | 4.3 / 3.0 / 7.8 % | 3.2 / 2.1 / 6.0 % | 1.2 → 0.2 % |
| all-season + chains, 0 °C | 14.4 % | 14.2 / 11.2 / 24.8 % | 8.2 / 6.1 / 14.4 % | 11.1 → 5.2 % |
| summer, −5 °C | 3.6 % | 3.7 / 2.5 / 6.8 % | 4.2 / 2.9 / 7.6 % | 0.6 → 1.1 % |

**JAF climbing check (10C.6B.1).** A FWD car on studless tyres failed a 9 % ice slab with a run-up; with chains it climbed.
- ice-exp1 places studless (winter) FWD at 2.9–5.5 %, consistent with the failure.
- Chains on summer tyres (not the model's all-season base) reach 8.2–14 %.

**Turns.** Lateral-limit speed on a 100 m radius:
- winter tyre at 0 °C: 26.5 km/h (v2: 43.7);
- studded tyre: 42.2 km/h (v2: 49.1).

## 3. Accuracy against independent measurements

Predictions are compared as μ_b + crr against measured mean ABS deceleration (`evidence_*.csv`, `evidence_summary.json`).
- **Temperature stated:** the prediction at that temperature is used.
- **Temperature not stated:** the prediction is credited with the best temperature between 0 and −5 °C.

| Set | n | v2 factor | ice-exp1 factor | v2 within ±25 % | ice-exp1 within ±25 % |
|---|---|---|---|---|---|
| All independent points | 23 | 1.57 | 1.19 | 4 | 16 |
| Temperature stated | 5 | 1.59 | 1.27 | 1 | 3 |
| Temperature not stated, best in 0…−5 °C | 18 | 1.56 | 1.17 | 3 | 13 |
| Same, fixed at 0 °C | 18 | 1.56 | 1.36 | 3 | 8 |
| Same, fixed at −5 °C | 18 | 1.68 | 1.52 | 2 | 7 |
| JAF 2017 (5 tyres and devices) | 5 | 2.09 | 1.29 | 0 | 2 |
| +1 °C points of the pairs (ratio used, level not) | 3 | 2.66 | 1.32 | 0 | 1 |

"Factor" is the geometric mean of predicted/measured or its inverse, so 1 is perfect.

**JAF 2017** (40 km/h, ABS, mean of 3 runs, ice temperature not stated). Distances are derived from deceleration rounded to three decimals.

| Tyre | Measured | v2 | ice-exp1 at −5 °C | ice-exp1 at 0 °C | Ratio v2 / ice-exp1 at 0 °C |
|---|---|---|---|---|---|
| summer | 105 m | 62 m | 57 m | 88 m | 1.70 / 1.19 |
| all-season | 101 m | 57 m (at 0 °C) | 44 m | 70 m | 1.77 / 1.45 |
| studless (winter row) | 79 m | 31 m | 49 m | 77 m | 2.53 / 1.03 |
| chain on summer (row: all-season + chains) | 59 m | 27 m | 27 m | 44 m | 2.17 / 1.35 |
| sock on summer (row: all-season + socks) | 100 m | 41 m | 41 m | 66 m | 2.41 / 1.52 |

![JAF ratio](figures/ice_friction_10c6b2/jaf_ratio.png)

![predicted against measured](figures/ice_friction_10c6b2/evidence.png)

### Where ice-exp1 still misses

- **All-season and socks on JAF ice: 1.45–1.52 times too much deceleration even at 0 °C.**
  - The all-season cold level stays at v2 because only one temperature-stated point exists (Eddie 0.15 at −3.6 °C, which would argue for a higher value).
  - Near-0 °C all-season tests elsewhere fit ice-exp1 well: Tire Rack 0.086 g against 0.090 predicted.
  - JAF's ice slab is at the slippery end of the evidence: JAF 2013 measured 0.075 g on the same kind of slab.
- **Nordic studless tyres on cold ice are underpredicted (0.78–0.82).**
  - The single "winter" category mixes Central-European and Nordic tyres, which differ by 1.25–1.6 times in the same test.
  - The ice-exp1 band (0.082–0.20) covers both, but the central value sits nearer the Central-European tyres.
- **Tire Rack 2026's "near freezing" winter tyre (0.120 g) is underpredicted by 0.68.** The temperature is not a measured ice temperature, and the source is a snippet.
- **Worst studded tyre at +1 °C (Vi Bilägare 2010, 0.098 g) is overpredicted by 1.93.** The studded central value is the category median, not the worst tyre.

## 4. Sensitivity

Each variant moves one ice-exp1 choice to the end of its evidence range (`sensitivity.csv`).

| Variant | Independent factor | Within ±25 % | JAF factor | Winter 40 km/h stop at 6 % downhill, 0 °C |
|---|---|---|---|---|
| ice-exp1 | 1.19 | 16 | 1.29 | 284 m |
| warm ratio 0.56 | 1.16 | 16 | 1.23 | 360 m |
| warm ratio 0.65 | 1.23 | 15 | 1.39 | 225 m |
| onset −5 °C | 1.20 | 16 | 1.29 | 284 m (−1 °C: 200 m) |
| onset −2 °C | 1.19 | 16 | 1.29 | 284 m (−1 °C: 138 m) |
| cold levels at band lower ends | 1.30 | 11 | 1.24 | no practical stop |
| cold levels at band upper ends | 1.25 | 14 | 1.58 | 88 m |
| all-season level from its single point (0.15) | 1.23 | 15 | 1.33 | 284 m |
| no temperature curve | 1.51 | 9 | 2.05 | 91 m |

- **The temperature curve is the largest lever.** Without it, ice-exp1 loses most of its improvement.
- **Downhill stopping is very sensitive near 0 °C.** On a 6 % descent the winter stop ranges from 88 m to no stop across the band. A downhill label on melting ice is therefore as uncertain as the cold-ice level itself.
- **Where the temperature effect starts (the onset) changes only the −3…0 °C range.** Its location is uncertain: Eddie's pair implies an earlier start than Vi Bilägare's.

## 5. Braking, acceleration and lateral separately

Directional evidence on ice comes from TÜV 2001 (indoor ice, −3.6…−1.8 °C), with partial support from TM 2015 and Kurczyński & Zuska 2022 (`evidence_directional.csv`).

| Direction | Measured | v2 | ice-exp1 | Reading |
|---|---|---|---|---|
| Traction, CE winter (driven-axle μ from full-throttle 5→15 km/h) | 0.064 / 0.080 | 0.18 | 0.106 | Both too high; ice-exp1 by 1.3–1.7×. Full-throttle wheelspin without traction control biases the measurement low. |
| Traction, summer | 0.042 / 0.058 | 0.08 | 0.084 | Both 1.4–2.0× too high |
| Lateral, CE winter (16 m circle) | 0.124 / 0.099 | 0.15 | 0.089 | v2 1.2–1.5× high; ice-exp1 0.72–0.90× |
| Lateral, summer | 0.121 / 0.108 | 0.06 | 0.063 | Both about 0.5× |

- **Traction/braking ratio.** The evidence puts it at about 0.6–0.85 (TÜV, TM 2015, KZ22, inferred via axle-load share). v2's ratio of about 0.95 is kept.
- **Lateral/braking ratio.** On a steady low-speed circle it is about 1.0–1.2 (TÜV, KZ22). v2's 0.67–0.80 is kept.
- **Why neither ratio changes:** the evidence comes from two or three tests. The circle lateral values assume an 8 m path radius, and they are low-speed steady values with ESC, not peak lateral friction at road speed.
- **Uncertainty:**
  - traction on ice may still be about 20–40 % optimistic;
  - lateral grip may be pessimistic for summer tyres.

## 6. Monte Carlo label grid

The grid covers seven tyres and devices, FWD and AWD sedans, and grades −12…12 % in 3 % steps. Each route is 300 m long, at 8 m/s, with and without one stop. Surfaces are ice at −8, −3, −1 and 0 °C, and wet ice at 0 °C. There are four version combinations and 400 samples per run, giving 5,040 label runs with no errors (`grid.csv`).

Mean route exceedance rate:

| Surface | v2 | ice-exp1 | v3+dyn | v3+dyn+ice |
|---|---|---|---|---|
| ice −8 °C | 0.174 | 0.175 | 0.150 / 0.232 | 0.144 / 0.233 |
| ice −3 °C | 0.180 | 0.175 | 0.155 / 0.237 | 0.144 / 0.233 |
| ice −1 °C | 0.188 | 0.296 | 0.165 / 0.247 | 0.264 / 0.366 |
| ice 0 °C | 0.194 | 0.390 | 0.171 / 0.253 | 0.361 / 0.466 |
| wet ice 0 °C | 0.100 | 0.223 | 0.171 / 0.253 | 0.361 / 0.466 |

The v2 and ice-exp1 columns do not depend on the stop. For v3+dyn, the two values are without / with the stop; dyn-exp1 separates hill starts.

**By tyre** (mean over all states): winter rises from 0.08 to 0.30, all-weather from 0.16 to 0.27, socks from 0.17 to 0.32. Summer falls slightly, from 0.41 to 0.37.

**Cold ice barely moves on average.** Lower winter and studded levels are offset by a higher summer level.

![grid](figures/ice_friction_10c6b2/grid.png)

## 7. Paired label pilot

### Sample

The sample is 300 eligible icy routes from the 50k train/validation plan, with seed 20363. It is stratified by:
- **water:** "wet" means the icy sections hold at least 0.01 mm of liquid water;
- **temperature:** "cold" means the warmest icy section is at or below −3 °C;
- **stops:** with or without stops.

Every wet-ice route is warm, so there are six strata of 50 routes. Means are weighted to stratum size: 19,084 icy routes in total. Each route ran under production and six version combinations, all with the same seeds (`pilot_runs.csv`, `pilot_summary.json`, `pilot_by_group.csv`).

### Checks

- "v2" through the experimental wrapper is identical to production on 300 of 300 routes.
- It equals the stored train/validation labels exactly on all 15 targets.
- Features are identical under every combination (300 of 300 each).
- No route changed quality.

### Route exceedance rate, paired, weighted

| Pair | Mean before → after | Mean change | Mean absolute change | Routes up / down | Category changes (up) |
|---|---|---|---|---|---|
| ice-exp1 vs v2 | 0.493 → 0.529 | +0.036 | 0.042 | 25 % / 3 % | 35 (33) |
| v3-exp1 + ice-exp1 vs v3-exp1 | 0.594 → 0.642 | +0.048 | 0.054 | 25 % / 3 % | 30 (28) |
| v3-exp1 + dyn-exp1 + ice-exp1 vs v3-exp1 + dyn-exp1 | 0.592 → 0.638 | +0.045 | 0.052 | 20 % / 4 % | 29 (27) |

### By stratum and tyre

Values are unweighted means of the change in route rate (ice-exp1 vs v2 / with v3-exp1 / with v3-exp1 + dyn-exp1).

| Stratum | Change |
|---|---|
| dry, cold, no stops | +0.024 / +0.024 / +0.023 |
| dry, cold, stops | +0.012 / +0.012 / +0.013 |
| dry, warm, no stops | +0.086 / +0.086 / +0.085 |
| dry, warm, stops | +0.082 / +0.082 / +0.096 |
| wet, warm, no stops | +0.045 / +0.082 / +0.070 |
| wet, warm, stops | +0.032 / +0.065 / +0.063 |
| winter tyres | +0.116 / +0.133 / +0.144 |
| all-weather | +0.060 / +0.083 / +0.085 |
| studded | +0.041 / +0.042 / +0.052 |
| all-season | +0.024 / +0.038 / +0.025 |
| summer | −0.004 / −0.004 / −0.009 |

### By constraint

Weighted mean change for ice-exp1 vs v2:

| Constraint | Change |
|---|---|
| traction | +0.046 |
| braking | +0.029 |
| cornering | +0.024 |
| no finite stop | +0.011 |
| hill start | +0.009 |
| clearance | unchanged |

### Reading

- **Labels rise mostly on warm ice and for winter tyres.** These are the two places where the evidence and v2 disagree most.
- **Cold ice changes little.**
- **Wet-ice routes change about twice as much under v3-exp1.** Under v2 rules, half of their draws use the wet-pavement row, which ice-exp1 does not touch.
- **The combinations are close to additive.** dyn-exp1 slightly increases the effect on warm routes with stops, through hill starts.
- **Devices are barely tested:** only 3 of 300 routes carry chains or socks.

![pilot](figures/ice_friction_10c6b2/pilot.png)

## 8. Remaining uncertainties

- **Ice temperature.** Most vehicle tests state no ice temperature, or state only the air temperature. Two paired whole-vehicle tests define the warm ratio; one studded pair defines the studded ratio. Where the decline starts (−5…−2 °C) is not constrained.
- **Ice texture.** Polished, prepared ice and thin black ice over asphalt differ by more than tyre type. Kurczyński & Zuska measured 0.23 g on summer tyres on thin black ice at −1 °C, outside every ice-exp1 band. The model describes smooth, continuous ice only.
- **Tyre categories.** "winter" mixes Central-European and Nordic/Japanese studless tyres. All-season and all-weather cold levels are unchanged from v2 for lack of temperature-stated tests.
- **Devices.** Only JAF (on summer tyres) and TÜV give whole-vehicle ice values for chains and socks.
  - On winter tyres, chains lengthened ABS ice stops (auto motor und sport 2012), and socks reduced ice grip to 0.70× (Stiftung Warentest 2003). Neither effect is modelled.
  - Sock traction gains of 2–3.6× (TÜV) are not modelled either.
- **Direction ratios** are unchanged from v2 (section 5).
- **Wet ice** is represented only through temperature. A bounded factor of 0.55–0.9 relative to dry ice is all the evidence supports.
- **Downhill braking on ice** has no measurement. Grade physics is supported only on snow for light cars; heavy 4WD cars did 10–20 % worse.
- **Short test windows.** 20→5 and 30→5 km/h tests may read slightly higher than 40→0 km/h stops.
- **Source quality.** Several points are snippets or secondary reproductions; the labels are carried in the code and the evidence notes.

## 9. Reproduce

```bash
python scripts/physics/ice_friction_10c6b2.py tables
python scripts/physics/ice_friction_10c6b2.py evidence
python scripts/physics/ice_friction_10c6b2.py sensitivity
python scripts/physics/ice_friction_10c6b2.py grid --workers 8
python scripts/physics/ice_friction_10c6b2.py pilot --workers 7
python scripts/physics/ice_friction_10c6b2.py report
python scripts/physics/ice_friction_10c6b2.py plots
```

The pilot reads only the 50k train/validation plan, metadata, local features and stored train/validation labels. No reserved or test labels are read.
