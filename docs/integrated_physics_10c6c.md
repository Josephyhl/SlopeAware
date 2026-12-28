# Phase 10C.6C: integrated vehicle physics validation

Experimental and not used by production, the app or any dataset.

Every simulator number here is model output from synthetic scenarios, not an observation. Labels are synthetic constraint-exceedance rates, not accident probabilities or validated safety recommendations.

Not done: production, frozen artifacts (`artifacts/releases/v1.0`, `artifacts/models`), existing datasets and reserved test data are unchanged. No ML model was retrained and no dataset was generated. No new physics was introduced.

## 1. Summary

**Configuration.** `phys-exp1` (`configs/experimental/phys_exp1.json`) combines four earlier modules:
- `v3-exp1` label rules;
- `dyn-exp1` drivetrain and hill-start physics;
- `ice-exp1` ice friction;
- `snow-exp1` snow resistance and clearance handling.

It keeps the original (`v2`) snow traction coefficients. `trac-sens-*` appear only as sensitivity runs. Experimental pavement reconstruction (10C.5A) stays separate: the loader rejects any pavement key.

**Integration is correct.**
- All six patch points compose in a fixed order and are restored on exit.
- The determinism checks pass.
- Probes show no double counting:
  - driven-axle share replaces η, it does not multiply it;
  - snow drag is drawn once and reused as the start resistance;
  - wet ice is a single ice contact.
- Unknown trials never sit outside the reported bounds (64,640 / 64,640 finite cells).

**Effect.** On a stratified paired pilot of 4,358 existing 50k configurations (identical seeds; weights restore the 50k population):
- The integrated model raises the weighted mean route exceedance rate by **+0.062** (95 % CI 0.051–0.072) on routes eligible in both.
- The mean absolute change is 0.100, and 27 % of routes move by more than 0.10.
- Severity changes on 23 % of weighted routes.
- Eligibility rises from 73.9 % to 77.2 %.
- By module: label rules +0.042, ice-exp1 +0.021, dyn-exp1 −0.005, snow-exp1 −0.006, interaction +0.008.
- Ice routes rise most (+0.13); snow routes fall slightly (−0.02).

**Non-monotonic results.**
- Most come from known physics: restarting downhill in deep dense snow, and drag helping braking on a downhill bend.
- One is an inconsistency that should be fixed before a 100k dataset: **all-weather tyres now outperform studless winter tyres on ice**.
  - ice-exp1 recalibrated winter but left all-weather at its v2 level.
  - The 10C.6B.2 evidence itself puts all-weather below winter on ice.

**Unknowns.** Unknowns cannot lower an eligible rate by more than the eligibility bound: at most 10 % of trials are unknown, and the largest observed bound width is 0.10.
- In the controlled grid, only 2 eligible cells have a decrease that unknown trials could explain. Both are ≤ 0.055 in v2.
- In the pilot, 1 of 605 routes whose rate fell has a decrease that unknown trials could explain.

**Evidence.**
- Integrated labels agree with 10 of 15 published vehicle go/no-go outcomes, the same count as v2.
- The Brier score improves from 0.21 to 0.15.
- Of those 15, 12 are reused calibration rows; only 3 (Richmond 1993) are independent.

**Readiness.** **Ready to generate after three decisions, not after more physics.**
1. Fix the all-weather/winter ice inversion.
2. Decide how unsupported unpaved materials are handled: they leave 43–75 % of driveway, private and unpaved routes ineligible.
3. Decide whether snow density varies in the next dataset (today the surface model holds it constant).

Runtime is not a constraint: about 0.22 s per configuration, roughly 65–80 min for 100k on 7 workers (Section 9).

## 2. Configuration (`slopeaware.experimental.integrated`)

| Key | Value | Source phase |
|---|---|---|
| `label_rules` | `v3-exp1` (wet-ice factor 1.0, slush row) | 10C.6A.1 |
| `vehicle_dynamics` | `dyn-exp1` (axle loads, driven share, start acceleration 0.3 m/s² at stops) | 10C.6B.1 |
| `ice_friction` | `ice-exp1` (vehicle-test cold level, temperature curve) | 10C.6B.2 |
| `snow_resistance` | `snow-exp1` (density-dependent drag, sinkage, clearance bound) | 10C.6B.3 |
| `snow_traction` | `v2` (original coefficients) | 10C.6B.4 |

- `integrated.applied(names, vehicle)` enters the modules in a fixed order: rules → dynamics → ice → snow resistance → snow traction.
- `load_config` requires `base` and `physics`, and accepts `snow_traction` only from the sensitivity list. It rejects:
  - any other key (pavement among them);
  - a base config that already names a module;
  - a `snow-exp1` base whose resistance is not `synthetic_depth`.
- `integrated.run_one(cfg, row, road)` labels one plan row and tags the module names in its metadata.
- Production `dataset.generation` ignores these keys, so a dataset writer must call `integrated.run_one`.

## 3. Integration checks (`integrity.json`, `tests/test_integrated_physics_10c6c.py`)

| Check | Result |
|---|---|
| Composition | `operating_balance` = `snow_resistance.bounded(vehicle_dynamics._balance)`; `_snow_draws`, `interval_states`, `targets`, the friction registry and `mixed_surface.candidates` are all patched |
| Order | entering dynamics after snow resistance drops the clearance bound; `applied` fixes the order and a test guards it |
| Restoration | every patch point is restored on exit |
| η double counting | FWD, level: available/μ = 0.62 = front-axle share (v2: 0.60 from η); η is replaced, not multiplied |
| Snow drag counted once | Monte Carlo drag 0.072 = closed form 0.072; start resistance = running drag (start factor 1); background rolling 0.012 with explicit drag |
| Clearance | remaining = gap − sinkage (20 mm for 12 cm sinkage, 140 mm clearance); clearance exposure stays a separate category, not in the route rate |
| Wet ice | one ice contact; braking 0.078 = dry ice-exp1 at 0 °C; no extra wet factor (v3 factor 1.0, ice-exp1 warm factor applied once) |
| Ice braking | braking and no-finite-stop rates identical between ice-exp1 alone and phys-exp1 (−15 %, summer tyres, three drivetrains) |
| Determinism | identical labels for repeated runs with the same seed |
| Numerical stability | no errors or non-finite values outside the 320 cells per variant with no applicable constraint (dry or wet, no grade or curve) |

## 4. Controlled experiments (`controlled.csv`)

**Grid.**
- 8 vehicle/drivetrain pairs: sedan, hatchback and van FWD; crossover FWD and AWD; SUV 4WD; pickup RWD and 4WD.
- 7 tyres.
- 15 surfaces: dry, wet, fresh snow 5/15/30 cm at 100/250 kg/m³, packed snow, slush, ice at −10/−3/−1/0 °C, wet ice.
- 10 geometry cases: level, 8 % and 15 % climbs, hill starts at 8/15/25 %, downhill stops at −8/−15 %, a 30 m hairpin on the level and at −8 %.
- 8 variants, 400 samples per label: 67,200 labels in 7.6 min on 7 workers.

**Mean route exceedance rate by surface** (all pairs, tyres and cases):

| Surface | v2 | rules | dyn | ice | snow | phys | phys+low | phys+high |
|---|---|---|---|---|---|---|---|---|
| dry | 0.000 | 0.000 | 0.005 | 0.000 | 0.000 | 0.005 | 0.005 | 0.005 |
| wet | 0.011 | 0.011 | 0.032 | 0.011 | 0.011 | 0.032 | 0.032 | 0.032 |
| fresh 5 cm, 100 | 0.154 | 0.154 | 0.189 | 0.154 | 0.152 | 0.187 | 0.357 | 0.149 |
| fresh 5 cm, 250 | 0.154 | 0.154 | 0.189 | 0.154 | 0.172 | 0.208 | 0.386 | 0.165 |
| fresh 15 cm, 100 | 0.191 | 0.191 | 0.224 | 0.191 | 0.180 | 0.215 | 0.397 | 0.171 |
| fresh 15 cm, 250 | 0.191 | 0.191 | 0.224 | 0.191 | 0.257 | 0.288 | 0.490 | 0.231 |
| fresh 30 cm, 100 | 0.401 | 0.401 | 0.417 | 0.401 | 0.250 | 0.281 | 0.481 | 0.225 |
| fresh 30 cm, 250 | 0.401 | 0.401 | 0.417 | 0.401 | 0.435 | 0.442 | 0.675 | 0.371 |
| packed snow | 0.214 | 0.214 | 0.247 | 0.214 | 0.220 | 0.253 | 0.253 | 0.253 |
| slush | 0.077 | 0.191 | 0.108 | 0.077 | 0.077 | 0.226 | 0.226 | 0.226 |
| ice −10 °C | 0.577 | 0.577 | 0.596 | 0.598 | 0.577 | 0.615 | 0.615 | 0.615 |
| ice −3 °C | 0.581 | 0.581 | 0.599 | 0.598 | 0.581 | 0.615 | 0.615 | 0.615 |
| ice −1 °C | 0.587 | 0.587 | 0.604 | 0.709 | 0.587 | 0.711 | 0.711 | 0.711 |
| ice 0 °C | 0.588 | 0.588 | 0.605 | 0.754 | 0.588 | 0.755 | 0.755 | 0.755 |
| wet ice | 0.347 | 0.588 | 0.369 | 0.457 | 0.347 | 0.755 | 0.755 | 0.755 |

**Reading the table.**
- **Snow density now matters; in v2 it did not.**
  - At 30 cm, light snow (100 kg/m³) falls from 0.40 to 0.28.
  - Dense snow (250 kg/m³) rises to 0.44.
  - The drop is physics, not unknowns (Section 6).
- **Ice depends on temperature only above −3 °C**, as ice-exp1 specifies: the curve is flat up to −3 °C, with a ×0.60 non-studded warm ratio at 0 °C.
- **Wet ice equals ice at 0 °C (0.755)**: v3-exp1 makes it a single ice contact, and ice-exp1 applies the near-0 °C curve once.
- **Slush rises with the v3 slush row**: 0.08 → 0.19 with rules, 0.23 integrated.
- **Dyn-exp1 adds a small amount on dry and wet roads**, from hill starts at 25 % (FWD front-axle unloading). Studded tyres on dry pavement exceed most often (0.20), matching their lower dry friction in the registry.
- **Snow traction sensitivity dominates fresh snow**: the low variant adds 0.17–0.23, the high variant removes 0.02–0.06.

**Hill start, packed snow, 15 %, winter tyres** (hill-start exceedance rate):

| Pair | v2 | dyn | phys |
|---|---|---|---|
| sedan / hatchback FWD | 0.12 | 0.38 | 0.40 |
| van FWD | 0.12 | 0.45 | 0.49 |
| crossover FWD | 0.12 | 0.47 | 0.50 |
| pickup RWD | 0.12 | 0.79 | 0.83 |
| crossover AWD, SUV / pickup 4WD | 0.00 | 0.00 | 0.00 |

- v2 gave every two-wheel-drive vehicle the same rate.
- The integrated model orders them AWD/4WD < FWD < RWD (an unladen pickup RWD is worst). This is consistent with the MSP AWD/RWD climb ratio (measured 2.01, dyn-exp1 2.14), which is reused evidence.

**Ice braking, −15 % stop, winter tyres** (braking exceedance rate):
- v2: 0.04 at every temperature.
- phys-exp1: 0.455 at −10 and −3 °C, 0.895 at −1 °C, 1.000 at 0 °C.

All of this change comes from ice-exp1 (identical to `ice` alone).

**Module interactions.**
- Per cell, interaction = (phys − v2) − Σ(single-module deltas), over 8,080 cells finite in all six runs.
- The overall mean interaction is 0.001, the mean |interaction| 0.027.
- 14 % of cells exceed 0.05 and 8 % exceed 0.10.
- Interactions concentrate where two modules touch the same contact:
  - wet ice (35 % of cells > 0.05): rules make it ice, and ice-exp1 then sets its temperature;
  - deep snow: dyn-exp1 start acceleration acts on snow-exp1 drag;
  - slush;
  - ice near 0 °C.
- Averaged over the grid, the modules are close to additive: summed deltas 0.076 against an integrated delta of 0.077.

## 5. Published vehicle measurements (`evidence_labels.csv`, `evidence_summary.json`)

**Reuse.** "Reused" means the module being tested was calibrated or selected against that source in an earlier phase, so agreement there is not independent validation.

| Source | Rows | Reuse | v2 agree | phys agree |
|---|---|---|---|---|
| JAF 2017 hill tests, FWD compact, packed snow, 9–20 % | 11 | **reused** (10C.6B.1 dyn-exp1) | 8 | 8 |
| Richmond 1993 HMMWV 4×4 slopes, 12.5 cm of 80 kg/m³, 19/25/30 % | 3 | independent | 2 | 2 |
| CRREL 95-7 set 5, FWD light truck, 34 cm of 160 kg/m³, level | 1 | **reused** (10C.6B.3 snow-exp1) | 0 | 0 |
| **All** | 15 | | **10** | **10** |

**Brier score** (predicted rate against the observed fail = 1), lower is better:

| Group | v2 | phys |
|---|---|---|
| all | 0.206 | 0.146 |
| JAF (reused) | 0.137 | 0.124 |
| Richmond (independent, n = 3) | 0.271 | 0.127 |
| CRREL 95-7 (reused, n = 1) | 0.768 | 0.439 |

**Details.**
- **JAF 20 % studless.** The observed outcomes are mixed: 2 fails, 3 passes on the flat; 1 fail at restart. The integrated rate is 0.56 on the flat and 0.85 at restart; v2 gives 0.47 for both. Matching the threshold count is not meaningful for these rows; the Brier score is.
- **Richmond 25 %.** The vehicle passed. phys gives 0.54, borderline; v2 gives 0.81.
- **CRREL 95-7 set 5.** The vehicle was immobilised. phys gives 0.34 (v2 0.12), so both under-predict. The proxy vehicle (pickup FWD) is not the test truck.

**Earlier module-level evidence, reused and not recomputed:**
- **Ice braking, independent n = 23** (10C.6B.2). Geometric-mean error factor: v2 1.57, ice-exp1 1.19. Within ±25 %: 4 against 16.
- **MSP AWD/RWD climb ratio** (10C.6B.1, **reused**). Median measured 2.01, dyn-exp1 2.14, v2 1.36.
- **CRREL 90-9 snow resistance** (10C.6B.3, **reused**: fitted there). See `crrel_90_9` in the summary.
- **Independent snow traction cases** (10C.6B.4: Richmond, Bernhardsson). The registry central is inside or near the implied ranges.

The evidence supports the direction of each module. It is too small to establish integrated label accuracy: 3 independent go/no-go outcomes.

## 6. Monotonicity and unknown handling (`monotone_violations.csv`, `monotone_summary.json`)

**Sweeps** (tolerance 0.02): grade (with and without a stop), downhill stop, snow depth at two densities, density at three depths, ice temperature, tyre order on ice and packed snow, chains against bare tyres.

| Sweep | v2 | phys | Cause |
|---|---|---|---|
| downhill stop, −8 → −15 % | 20 | 20 | Physics. In deep dense snow, drive force at a downhill restart is drag minus the grade component; steeper means less drive needed (e.g. pickup RWD summer 30 cm/250: hill start 0.69 → 0.11). Coverage 1.0, no unknowns. |
| snow depth 5 → 15 cm, −8 % hairpin | 16 | 8 | Physics, 0.02 at the tolerance: deeper snow decelerates the vehicle before the bend. Present in v2. |
| tyre order on ice, winter → all-weather | 0 | 16 | **Inconsistency.** ice-exp1 lowered winter to the vehicle-test level but left all-weather at its v2 value (10C.6B.2: "All-season and all-weather are unchanged"). At −3 °C, 8 % climb: winter 0.66 vs all-weather 0.64 (FWD); 0.12 vs 0.00 (AWD/4WD). The 10C.6B.2 evidence file puts all-weather at about 0.5–0.7 × the best winter tyre on ice. |
| ice temperature, depth, density, chains | 0 | 0 | none |

**Unknown handling.**
- Reported rates use known trials only: exceeded / evaluable.
- snow-exp1 masks outcomes where the clearance-bounded drag cannot decide them. Confirmed exceedances stay known (`known_exceedance`), and a braking exceedance under the lower-bound drag becomes unknown.
- Eligibility requires at least 1,800 of 2,000 evaluable trials and 90 % coverage. An unknown share above 10 % therefore makes a route `partial`, not a lower `eligible` rate.
- `known_exceedance` only turns unknown trials into exceedances. Each conversion adds one to both numerator and denominator, so it can raise a rate but never lower it.

**Controlled grid.**
- Every finite reported rate lies within [exceeded / N, (exceeded + unknown) / N]: 64,640 / 64,640.
- The widest bound for an eligible cell is 0.10.
- Possible masking (exceedances fall by more than 2 % of trials while unknowns rise): 95 phys cells, all at 30 cm / 100 kg/m³.
  - In 88 of them, the fall in exceedances (mean 149 of 400 trials) is far larger than the unknown count (mean 27): the decrease is physical (lower drag in light snow).
  - In 7 cells the unknowns could explain the decrease. 5 are already `partial`. 2 are eligible: sedan FWD, downhill stop, v2 rates 0.028 and 0.055, phys 0.

**Paired pilot** (Section 7; routes eligible in both runs unless stated).

| Run | Rate fell | Explainable by unknowns | More unknown trials than v2 | Eligible → partial | Widest eligible bound |
|---|---|---|---|---|---|
| rules | 3 | 0 | 0 | 0 | 0.093 |
| dyn | 706 | 0 | 0 | 0 | 0.093 |
| ice | 85 | 1 | 0 | 0 | 0.093 |
| snow | 792 | 0 | 18 | 8 | 0.081 |
| phys | 605 | 1 | 18 | 8 | 0.083 |

- "Explainable" means the decrease disappears when every unknown trial counts as an exceedance.
- The 32 phys routes where exceedances fell while unknowns rose are all physical decreases.
- The 8 routes whose unknowns rose past 10 % became `partial` rather than reporting a lower eligible rate.
- **Conclusion.** Unknown conditions cannot materially reduce a reported eligible rate: the bound is ≤ 0.10 by construction, and in practice 1 route in 3,031 depends on it.
- The 100k dataset should still store the evaluable and unknown counts, so the bounds can be recomputed downstream.

## 7. Stratified paired pilot (`pilot_sample.csv`, `pilot_runs.csv`, `pilot_summary.json`, `pilot_by_group.csv`)

**Design.**
- Strata: road stratum × environment (snow, ice, general from the 50k design), 63 cells, seed 20366.
- 110 routes per cell in priority strata (mountain_access, hairpin, climb, long_climb, driveway, private, unpaved, uphill_stop) and 45 per cell elsewhere: 4,358 routes, 2,603 of them priority.
- Each route carries weight = cell population / sampled. Weighted totals restore the 50k (priority strata are 31 % of it).
- Eight runs per route with identical seeds: production (v2), rules, dyn, ice, snow, phys, phys+trac-sens-low, phys+trac-sens-high.
- Every 8th route is also run through `integrated.run_one` with all-v2 names.
- 23 min on 7 workers.

**Identity.**
- `integrated.run_one` under v2 equals production on 545 / 545 routes.
- Production equals the stored 50k labels (max difference 0).
- Features are identical across all eight runs on every route: the physics changes labels only.

**Changes in route exceedance rate** (weighted, routes eligible in both runs):

| Run | Routes | Mean Δ (95 % CI) | Mean |Δ| | Up | Down | |Δ| > 0.1 |
|---|---|---|---|---|---|---|
| rules (v3-exp1) | 3,039 | +0.042 (0.036, 0.049) | 0.043 | 13 % | 0 % | 11 % |
| dyn-exp1 | 3,039 | −0.005 (−0.008, −0.001) | 0.032 | 15 % | 20 % | 12 % |
| ice-exp1 | 3,039 | +0.021 (0.016, 0.027) | 0.028 | 14 % | 3 % | 10 % |
| snow-exp1 | 3,031 | −0.006 (−0.008, −0.004) | 0.006 | 3 % | 19 % | 2 % |
| **phys-exp1** | 3,031 | **+0.062 (0.051, 0.072)** | 0.100 | 30 % | 16 % | 27 % |
| phys + trac-sens-low | 3,034 | +0.117 (0.106, 0.128) | 0.131 | 43 % | 6 % | 33 % |
| phys + trac-sens-high | 3,030 | +0.049 (0.039, 0.060) | 0.102 | 26 % | 20 % | 26 % |

**phys-exp1 by constraint** (mean Δ):
- traction +0.045, braking +0.042, cornering +0.041, hill start +0.062;
- no finite stop +0.011;
- clearance exposure −0.027: snow-exp1 subtracts sinkage from the gap instead of comparing the full depth.

**By group** (phys, mean Δ; eligibility v2 → phys):

| Group | Mean Δ | Eligible |
|---|---|---|
| env: ice | +0.133 | 70 → 73 % |
| env: snow | −0.016 | 78 → 80 % |
| env: general | +0.038 | 76 → 79 % |
| RWD / FWD / AWD / 4WD | +0.111 / +0.075 / +0.046 / +0.017 | |
| winter / all-weather / studded / all-season / summer | +0.119 / +0.062 / +0.057 / +0.043 / +0.043 | |

**Priority strata** (phys; by environment, mean Δ ice / snow / general):

| Stratum | Mean Δ | Eligible v2 → phys | Ice | Snow | General | Hill-start Δ |
|---|---|---|---|---|---|---|
| mountain_access | +0.084 | 71 → 72 % | +0.185 | −0.029 | +0.066 | +0.046 |
| hairpin | +0.066 | 83 → 83 % | +0.170 | −0.030 | +0.040 | 0 |
| climb | +0.083 | 80 → 87 % | +0.160 | −0.022 | +0.067 | +0.067 |
| long_climb | +0.110 | 68 → 80 % | +0.199 | −0.036 | +0.095 | 0 |
| uphill_stop | +0.050 | 75 → 89 % | +0.132 | −0.057 | +0.016 | +0.091 |
| driveway | +0.005 | 56 → 57 % | +0.133 | −0.045 | −0.044 | +0.029 |
| private | +0.069 | 41 → 42 % | +0.170 | +0.002 | +0.032 | 0 |
| unpaved | +0.033 | 23 → 25 % | +0.188 | +0.018 | −0.013 | 0 |

**Severity** (`severity.png`; bins 0.01 / 0.1 / 0.5 / 0.9).
- 22.9 % of weighted routes change severity; 8.9 % move up two or more bins.
- Main flows: high → severe 4.7 %, moderate → severe 3.2 %, ineligible → severe 2.7 % (newly resolved deep-snow routes), moderate → high 2.4 %.
- Downgrades total about 4 %: low → none 1.0 %, high → moderate 1.5 %, severe → high 0.9 %.

**Eligibility (phys).**
- 108 unresolved and 83 partial routes become eligible; 8 eligible routes become partial.
- The new eligibility comes from snow-exp1's `known_exceedance` rule, which applies on every route once snow-exp1 is active, not only on snow:
  - a trial that exceeds in a supported section counts as an exceedance even when another section is unsupported;
  - this is exact, because a route exceeds if any section does;
  - snow-exp1's explicit drag also decides trials that v2's background-rolling guard left unknown.
- Newly eligible routes have essentially no unknown trials left: mean bounds 0.874–0.876 against a reported 0.876.
- **v2 selection effect.** On some ice-patch routes, the draws that put ice on an unsupported section are also the hazardous ones. v2 therefore reported a known-only rate of 0.000 on 1,016 trials, where the integrated run resolves all 2,000 at 1.0 (`st01534-c4`). v2 had flagged those routes `partial`, so no eligible v2 label carried the effect.
- v3-exp1 rules alone make 4 partial unpaved/ice routes unresolved: no supported candidate for ice on that material.
- Overall weighted eligibility: 73.9 → 77.2 %. Priority strata: 58.3 → 62.1 %.

**Unsupported trials (unchanged by integration).** Eligibility in last-mile strata is limited by friction-registry material coverage, not by the new physics:

| Material | Pilot routes | Eligible (v2 → phys) |
|---|---|---|
| asphalt | 2,645 | 97 % |
| gravel | 812 | 42 % |
| dirt | 263 | 18 → 21 % |
| asphalt_dirt / asphalt_gravel | 392 | 17 / 36 → 59 / 70 % |
| compacted, ground, fine_gravel, sand, concrete | 246 | 0 % (all trials unknown) |

**Interactions** (`interactions.png`; 3,030 routes eligible in all six runs).
- Mean interaction +0.008, mean |interaction| 0.020; 9.8 % of routes exceed 0.05.
- The 85 routes with |interaction| > 0.2 are mostly partial or local ice on climbs:
  - v3 rules turn the mixed patch into an ice contact (rate about doubles);
  - ice-exp1 then lowers that contact's friction;
  - together they saturate at 1.0.
- This is compounding on one contact, not double counting (Section 3, wet-ice probe).
- A few negative interactions involve summer tyres, whose ice friction ice-exp1 raises.

**Traction sensitivity** (phys + low / high − phys, weighted): +0.062 / −0.014 over all routes, +0.12 on snow routes. On snow routes this exceeds every other module's effect.

## 8. Feature schema and live inputs (`schema.csv`)

| Input | Physics | 50k features | Live inference now | Recommendation |
|---|---|---|---|---|
| snow density | snow-exp1 drag, sinkage, clearance | absent | **absent**: both paths use constants (100 fresh, 300 packed; no compaction) | keep density as a label sampling axis only; a live feature needs a validated weather-derived density model (new physics) |
| ground clearance | snow-exp1 underbody, clearance category | `ground_clearance_mm`, 0 % non-missing | derivable from `vehicle_type` preset; no request field | fill from the class preset in both paths with one function, or keep excluded |
| vehicle mass | resistance per unit weight | `vehicle_mass_kg`, 0 %, dropped by the v1.0 schema | preset | class-derived, low priority |
| wheel radius | snow-exp1 sinkage | absent | preset | implicit in `vehicle_type` |
| axle shares, CG height, wheelbase | dyn-exp1 | absent | preset | implicit in `vehicle_type` × `drivetrain` |
| drivetrain, tyre, traction device | all | categorical inputs | user input; the default is a placeholder sedan/FWD/winter | keep; label the placeholder in the UI |
| surface temperature | ice-exp1 | 100 % | surface model on GFS/HRRR and NDFD | keep; oversample −3…0 °C |
| stops on grades | dyn-exp1 hill start | `max_uphill_grade_at_stop_pct`, 15 % | OSM stop signs only; **traffic signals are not stops** | add signals as stops in both paths before relying on hill-start labels live |
| fresh vs packed depth | snow-exp1, contacts | total depth only | **available** in the live surface state, not exported by `features.extract` | export both depths (no new physics) |
| private / driveway class | maintenance, material | `private_ratio` | private only from VTrans responsibility; **driveway is never produced live** | align the live road classifier with the dataset's OSM tags (`access`, `service=driveway`, `track`) |
| winter maintenance | surface state | 100 % | scenario fan-out only; never observed; the request field is unused | keep as a scenario input; report the range |
| road width | context | 12 % | mostly missing | keep NaN-tolerant |

**Conclusion.**
- **New physical inputs are needed only for the labels, not for live features.**
  - Snow density, clearance, wheel radius and axle geometry all enter the labels.
  - Only fresh/packed depth is both new and available live.
  - Clearance and geometry come from the vehicle class, which the model already receives.
  - Snow density is not observable live. A model trained on density-varying labels without a density feature will learn the density-averaged rate. That is acceptable if the sampling distribution of density is realistic, and the spread should be reported as label uncertainty.
- **Two train/serve mismatches matter for the priority strata more than any new input:**
  - driveways and private roads are classified differently live;
  - traffic signals are not modelled as stops.

## 9. Readiness for a 100,000-configuration dataset

**Verdict.** The integrated physics is correct, stable and deterministic, and it changes labels in the directions the evidence supports. It is ready for a 100,000-configuration dataset once three items are settled. None of them is new physics research.

| # | Item | Why it blocks | Proposed resolution |
|---|---|---|---|
| 1 | All-weather ice row above winter | integrated labels rank all-weather better than studless winter on ice (16 controlled cells, up to 0.12); a model would learn the inversion | set the all-weather cold-ice level from the existing 10C.6B.2 evidence (all-weather about 0.5–0.7 × the best winter tyre on ice), or cap it at winter; record it as `ice-exp1.1` |
| 2 | Unsupported unpaved materials | compacted, ground, fine_gravel, sand and concrete are always unresolved, and dirt is 79 % ineligible; driveway, private and unpaved strata are 43–75 % ineligible | either alias compacted → gravel and ground → dirt (a label-rule decision, documented as an assumption), or keep them ineligible and oversample those strata 2–4× |
| 3 | Snow density is constant | snow-exp1 now responds to density, but the surface model fixes it at 100 / 300 kg/m³, so a 100k dataset would not span it | add a scenario-level density class for fresh snow (labelled synthetic), or accept and state the density-averaged limitation |

**Writer integration (required, mechanical).**
- `dataset.generation` ignores the experimental keys, so the 100k writer must call `integrated.run_one` with `configs/experimental/phys_exp1.json`.
- It must store the module names and config hash in the manifest, and keep the base dataset name so plan seeds stay reproducible.
- Store the evaluable and unknown counts per target, so unknown bounds can be recomputed.

**Recommended sampling** (all values are design weights; store them so results can be reweighted to the population):

| Axis | Recommendation |
|---|---|
| Road strata | about 50 % priority: mountain_access 12 %, hairpin / climb / long_climb 12 %, driveway 10 %, private 6 %, unpaved / gravel (unmaintained) 6 %, uphill_stop 6 %; the rest as in the 50k. Oversample last-mile strata by 1 / eligibility (about 2× driveway, 2.5× private, 4× unpaved) unless item 2 is resolved |
| Environment | snow 35 %, ice 35 %, general 30 %; within ice, at least 40 % of ice-hours between −3 and 0 °C (ice-exp1 changes labels most there); deep snow (> 20 cm) at least 10 % of snow routes, so the clearance region is covered for sedans (140 mm) and SUVs (220 mm) |
| Snow density (if item 3 is adopted) | fresh 60–120 kg/m³ 50 %, 120–200 30 %, 200–300 20 %; packed unchanged |
| Grade at stops | stops at ≥ 10 % on at least 25 % of stop routes; driveways 8–25 % |
| Vehicles | every drivetrain × tyre cell ≥ 1,500 configurations; RWD pickups and FWD vans explicitly included (largest dyn-exp1 effect); all-weather only after item 1 |
| Maintenance | none / unknown ≥ 50 % in priority strata (unmaintained roads) |

**Expected runtime.**
- The integrated run costs 0.223 s per configuration (median 0.197, p95 0.42), against 0.220 s for production.
- The 50k production run computed 22.5 configurations per second on 6 workers, including screening.
- 100k on 7 workers: about 65–80 min. With 2–4× oversampling of ineligible-prone strata: about 1.5–2.5 h.
- Peak memory in the 50k run was 1.9 GiB for the worker tree.

**Evidence limitations to state with the dataset.**
- Only 3 independent integrated go/no-go outcomes. Module evidence is partly reused calibration: JAF and MSP (dyn), CRREL 90-9 and 95-7 (snow).
- Ice braking has 23 independent points.
- Snow traction is uncertain by up to +0.23 at the integrated label level (trac-sens).
- Density, maintenance and private/driveway class are unobserved live.
- Labels remain synthetic constraint-exceedance rates, not accident probabilities or validated safety recommendations.

## 10. Limitations

- Every label is synthetic. Only 3 integrated go/no-go outcomes are independent; the rest were used to build the modules.
- Snow density, maintenance and driveway class are unobserved at inference time.
- The ice temperature curve is flat below −3 °C by design. The data from −2 to −5.5 °C show no clear trend.
- Snow traction is the largest single uncertainty in fresh snow (trac-sens spread up to +0.23).
- The vehicle proxies in the evidence comparison (HMMWV as SUV 4WD, CRREL truck as pickup FWD) are approximate.

## 11. Figures

- `docs/figures/integrated_physics_10c6c/controlled_surfaces.png`: controlled grid by surface, every variant.
- `docs/figures/integrated_physics_10c6c/hill_start_drivetrain.png`: hill-start rate by grade and drivetrain, v2 against phys.
- `docs/figures/integrated_physics_10c6c/pilot_strata.png`: pilot change by road stratum and module.
- `docs/figures/integrated_physics_10c6c/severity.png`: severity transitions, v2 → phys.
- `docs/figures/integrated_physics_10c6c/interactions.png`: distribution of module interactions in the pilot.

## 12. Reproduce

```bash
python scripts/physics/integrated_physics_10c6c.py integrity
python scripts/physics/integrated_physics_10c6c.py controlled --workers 7
python scripts/physics/integrated_physics_10c6c.py monotone
python scripts/physics/integrated_physics_10c6c.py evidence
python scripts/physics/integrated_physics_10c6c.py pilot --workers 7
python scripts/physics/integrated_physics_10c6c.py report
python scripts/physics/integrated_physics_10c6c.py schema
python scripts/physics/integrated_physics_10c6c.py plots
```

Outputs: `data/experiments/integrated_physics_10c6c/`; figures: `docs/figures/integrated_physics_10c6c/`.
