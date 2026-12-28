# Phase 10C.6B.1: drivetrain, weight transfer and hill-start physics

This phase adds a separately versioned experimental vehicle-dynamics model, **dyn-exp1**. It replaces two simplifications that 10C.6B found:
- the fixed driven-axle share η;
- labelling a hill start exactly like a steady climb.

It compares dyn-exp1 with the frozen model (**v2**), using paired experiments and independent vehicle measurements.

**What this phase does not change:**
- production code, defaults and the app;
- friction coefficients, including ice;
- snow and deep-snow physics, braking and cornering;
- datasets, models, frozen artifacts and reserved test data.

**What was not done:** no dataset was regenerated, no model was retrained, and there is no transmission, clutch, engine or gear model.

All simulator values below are model outputs from synthetic scenarios, not observations. Labels are synthetic constraint-exceedance rates, not accident probabilities.

**Files:**
- Model: `src/slopeaware/experimental/vehicle_dynamics.py`
- Config: `configs/experimental/vehicle_dynamics_exp1.json` (the 50k config plus `vehicle_dynamics: dyn-exp1`)
- Script: [vehicle_dynamics_10c6b1.py](../scripts/physics/vehicle_dynamics_10c6b1.py), with subcommands `math`, `tables`, `grid`, `sensitivity`, `evidence`, `pilot`, `report` and `plots`
- Tests: [test_vehicle_dynamics_10c6b1.py](../tests/test_vehicle_dynamics_10c6b1.py) (31 tests)
- Source notes: [vehicle_dynamics_evidence_10c6b1.md](vehicle_dynamics_evidence_10c6b1.md)
- Outputs: `data/experiments/vehicle_dynamics_10c6b1/`

## Summary

1. **The model is derived, not tuned.**
   - Driven-axle load comes from a rigid-body moment balance. Grade and acceleration shift load from the front axle to the rear.
   - The vehicle geometry is the median measured axle share and centre-of-gravity height per vehicle class (NHTSA database).
   - A hill start must reach a starting acceleration of 0.3 m/s². That is the lowest net acceleration recorded in a successful instrumented hill start on snow (Michigan State Police tests).
   - AWD is limited by how much torque its coupling can send rearward, using the range manufacturers publish, rather than assumed perfect.
2. **It reproduces the drivetrain and hill-start measurements that v2 misses.**
   - **JAF 2017 test** (original pages, same car and site): the model agrees with 16 of 18 pass/fail outcomes. The other 2 fall within the friction uncertainty band.
   - v2 gets two restarts at 12 % wrong, all-season and spray-chain: it predicts a pass where the car failed. A third case, studless at 20 %, is within the friction band. v2 cannot tell restarts from climbs.
   - **Michigan State Police, same car in RWD and AWD on packed snow:** measured AWD/RWD acceleration ratio 1.78–2.41 (mean 2.04). dyn-exp1 predicts 2.12–2.23; v2 predicts 1.35.
3. **Effect on climbing limits, packed snow, all-season tyres** (central limits, v2 → dyn-exp1):

   | Vehicle | Steady climb | Hill start |
   |---|---|---|
   | FWD sedan | 13.1 % → 12.9 % | 13.1 % → 9.8 % |
   | RWD sedan | 13.1 % → 10.1 % | 13.1 % → 7.0 % |
   | Empty RWD pickup | 13.1 % → 9.2 % | 13.1 % → 6.1 % |
   | AWD / 4WD | 17.9 % → 22.7 % | 17.9 % → 19.5 % |

   On level ground FWD is nearly unchanged. RWD loses on every grade, AWD gains.
4. **Paired pilot.** 320 50k train/validation routes, each run as production, as "v2" and as dyn-exp1.
   - "v2" reproduces production and all 15 stored targets exactly. Features are unchanged.
   - dyn-exp1 changes the route rate by +0.005 on average (mean absolute change 0.026). The direction depends on drivetrain:
     - RWD up: +0.04 without stops, +0.07 with stops;
     - AWD and 4WD down: −0.003 to −0.06;
     - FWD routes with stops: hill-start rate +0.11.
   - 13 routes (4 %) change risk category.
5. **Still unresolved:**
   - the starting acceleration is a defined threshold, not a physical constant;
   - friction on ice is still optimistic (10C.6B), and dyn-exp1 does not fix it;
   - side-to-side (split-μ) traction, open differentials and traction-control strategy are not modelled.

## 1. The model

All forces are divided by the normal force N = m g cos θ. tan θ is the grade, and a_n = a / (g cos θ) is the acceleration term.

**Axle loads.** Take moments about the rear contact patch. Rolling, snow and traction forces act at ground level and have no moment there. Aerodynamic forces are neglected at these speeds. This gives:

```
front load / N = φ − χ (tan θ + a_n)          rear load / N = 1 − front load
```

Here φ is the static front-axle share and χ = h / L (centre-of-gravity height over wheelbase). The relation is exact, not a small-angle approximation, and is clipped to [0, 1].

**Usable traction per drivetrain:**

| Drivetrain | Usable traction / N | Notes |
|---|---|---|
| FWD | μ × front load | |
| RWD | μ × rear load | |
| AWD (on-demand coupling) | μ × min(1, front load / (1 − r)) | r is the most torque the coupling can send rearward |
| 4WD | μ | centre locked, or a full-time centre differential with slip control |

Demand is tan θ + C_rr + snow coefficient + a_n, so the margin is supply minus demand.

**Steepest steady grade:**

| Drivetrain | tan θ_max |
|---|---|
| FWD | (μφ − C_rr) / (1 + μχ) |
| RWD | (μ(1 − φ) − C_rr) / (1 − μχ) |
| 4WD | μ − C_rr |
| AWD | the 4WD value; when that point is front-limited, the FWD form with μ / (1 − r) |

For the restart grade, the same balance must hold at v = 0 with a = a_start. The script solves it exactly by bisection, because a_n depends on θ.

**Labels.** `applied("dyn-exp1", vehicle)` replaces the label balance in `risk/monte_carlo.py` for one simulation:
- **Route segments:** the driver profile's own acceleration (50k "typical" driver: up to 1.2 m/s² after stops and bends) now also moves load between axles.
- **Stop events:** each stop must reach a_start. The hill-start margin is supply minus (static demand + a_n).
- **Shared random draws:** v2 drew η as base ± 0.1. That draw is reused as a uniform u ∈ [−1, 1], which moves φ across its range (and r across its range for AWD). So v2 and dyn-exp1 runs of one scenario share every random draw.
- **Unchanged:** features keep the v2 model. "v2" is a no-op.

### Parameters and sources

| Parameter | Value | Source and status |
|---|---|---|
| φ, χ: FWD car | 0.62, 0.20 | NHTSA inertial database (Heydinger et al. 1999, SAE 1999-01-1336), 65 FWD-car rows, medians. Measured; the database holds 1998 vehicles. |
| φ, χ: RWD car | 0.545, 0.21 | same, 13 rows |
| φ, χ: 4WD SUV | 0.51, 0.265 | same, 80 rows; at GVWR 0.48, 0.26 |
| φ, χ: pickup (empty) | 0.58, 0.215 | same, 62 + 12 rows |
| φ, χ: FWD van / RWD van | 0.59, 0.226 / 0.55, 0.25 | same, 25 / 24 rows |
| φ, χ: crossover (transverse engine) | 0.59, 0.25 | Honda spec sheets (2023 CR-V 58–60 % front, both drivetrains); χ from the 1998 CR-V (0.246) |
| φ: transverse SUV | 0.56 | Honda Pilot 55–57 % front |
| φ range per class | ± 0.02 to 0.04 | interquartile spread of the class rows, roughly. The extremes are unreliable (some database rows are mis-paired). |
| AWD rear torque limit r | 0.5–1.0 | manufacturer descriptions: Toyota Dynamic Torque Control up to 50:50; Haldex / Subaru Active Torque Split "up to 100 %"; Toyota Dynamic Torque Vectoring up to 80 % rear |
| a_start | 0.3 m/s² | Michigan State Police 2015: successful hill starts on groomed snow recorded 0.27–0.43 m/s² (RWD, 7–10 %) and 0.32–0.68 m/s² (AWD, 15–25 %). 0.3 is the low end. |

Context for a_start (not used to set it):
- Normal drivers on dry roads first accelerate at 0.07–0.08 g for about 0.9 s (Kodsi & Muttart 2010).
- On Sapporo winter streets, mean start accelerations were 0.17–0.26 g, falling as skid number fell (PIARC 2002).

a_start is a **threshold for "started"**, not a property of the car. Section 5 shows that every restart outcome is sensitive to it.

## 2. Mathematical correctness

Results are in `math.csv`.

| Check | Cases | Max abs error |
|---|---|---|
| Restart grade (bisection) against an independent force/moment balance in newtons and angles | 819 | 2e−14 % |
| Closed forms against the same balance | 819 | 2e−14 % |
| Infeasible cases (NaN) agree | 819 | 0 |
| Label path: first failing grade (central draw, 0.25 % grade grid) against the closed form, steady and restart, 13 vehicles, packed snow and ice | 52 | 0.25 % (the grid step) |
| "v2" patch against unpatched labels | 24 | 0 differences |

In the paired grid, the Monte Carlo grade at 50 % exceedance matches the central closed form within −0.06 to +0.36 points (559 cases).

The 31 tests cover:
- static loads and transfer direction;
- every closed form against an independent balance;
- AWD bounds: r = 0 gives FWD, r = 1 gives 4WD, and the limit rises with r;
- restart = climb at a = 0, and restart decreasing in a;
- patching and restoring the label balance;
- segment and start margins against hand formulas;
- label thresholds;
- "v2" identity;
- config validation.

## 3. Maximum climbable and restart grades

![Maximum grades](figures/vehicle_dynamics_10c6b1/max_grades.png)

Central limits (%) with the 50k settings: C_rr 0.012 plus the 1–2 cm snow coefficient, registry μ, and AWD r at its mid-range 0.75.

| Vehicle | Packed, all-season (μ 0.24): v2 | climb | restart | Packed, winter (μ 0.36): v2 | climb | restart | Ice, winter (μ 0.18): v2 | climb | restart |
|---|---|---|---|---|---|---|---|---|---|
| sedan / hatchback FWD | 13.1 | 12.9 | 9.8 | 20.3 | 19.6 | 16.5 | 9.6 | 9.6 | 6.5 |
| crossover FWD | 13.1 | 12.1 | 9.0 | 20.3 | 18.2 | 15.2 | 9.6 | 9.0 | 6.0 |
| van FWD | 13.1 | 12.2 | 9.1 | 20.3 | 18.4 | 15.3 | 9.6 | 9.1 | 6.0 |
| sedan RWD | 13.1 | 10.1 | 7.0 | 20.3 | 16.3 | 13.2 | 9.6 | 7.3 | 4.2 |
| SUV RWD | 13.1 | 11.1 | 8.0 | 20.3 | 18.0 | 14.9 | 9.6 | 8.0 | 4.9 |
| van RWD | 13.1 | 10.1 | 7.0 | 20.3 | 16.3 | 13.2 | 9.6 | 7.2 | 4.2 |
| pickup RWD (empty) | 13.1 | 9.2 | 6.1 | 20.3 | 14.9 | 11.8 | 9.6 | 6.6 | 3.6 |
| any AWD / 4WD | 17.9 | 22.7 | 19.5 | 27.5 | 34.7 | 31.4 | 13.2 | 16.8 | 13.7 |

What the table shows:
- **FWD:** the grade takes load off the driven axle, but its static share (0.59–0.62) is close to v2's 0.6, so climbing changes by 0–2 points.
- **RWD:** the grade adds load to the driven axle, but the static share is much lower (0.42–0.49), so RWD loses 1.6–5.3 points. An empty pickup is weakest.
- **AWD / 4WD:** all four wheels deliver traction, replacing η = 0.8, which raises the limit by 3.6–7.2 points. On-demand AWD stays at the 4WD value whenever the front axle keeps at least 1 − r of the load. That holds for r ≥ 0.5 below about 30 % grade with the crossover geometry.
- **Hill starts:** a_start = 0.3 m/s² removes about 3.1 points of grade for every vehicle (a_n ≈ 0.031).
- **Paired labels:** the grid (40,300 runs, no errors) shows the same thresholds in the label rates (`crossings.csv`).
  - Packed snow, all-season, 50 % exceedance: FWD sedan climb 13.0 %, restart 9.9 %; RWD pickup 9.3 % / 6.2 %; AWD 22.9 % / 19.7 %. v2 gives 13.2 % / 13.2 % for 2WD and 18.2 % / 18.2 % for AWD.
  - The 5–95 % spread of each threshold is about ±30 % of its value. It comes mostly from the friction band.

Margins at 10 % on packed snow with all-season tyres (per unit N, v2 → dyn-exp1):

| Vehicle | Margin |
|---|---|
| FWD sedan | 0.030 → 0.030 |
| RWD sedan | 0.030 → 0.001 |
| Empty RWD pickup | 0.030 → −0.008 (fails) |
| AWD | 0.078 → 0.126 |

![Rate against grade](figures/vehicle_dynamics_10c6b1/rate_vs_grade.png)

## 4. Agreement with independent measurements

**Evidence available.** JAF ran both T1 tests and its companion braking test at Shibetsu (Hokkaido), and their original pages were read.
- **T1 (2017-02-12):** an FWD compact (Nissan Note in the photos) on six new tyre set-ups, on 50 m packed-snow slopes at 12 % and 20 %, with three runs each. Each set-up was run with a flat run-up and with a stop part-way up and restart. One extra run was on 9 % ice.
- **Companion braking test (2017-02-13):** the same tyres on the same site, braking with ABS from 40 km/h. The test gives a **same-site friction proxy** μ ≈ v² / (2 g d).
- **G1 (2018-02-14):** two FWD and two 4WD cars on studless tyres, with level ABS stops.

**Caveats:**
- The proxy is an ABS braking value, not drive traction. A band of ±15 % is shown.
- The Note's own axle loads are not published, so the FWD-car medians stand in.
- Temperature, traction-control setting and run-up speed are not stated.

![JAF T1](figures/vehicle_dynamics_10c6b1/jaf_t1.png)

| Case | Observed | μ proxy | v2 limit | dyn-exp1 climb / restart | v2 | dyn-exp1 |
|---|---|---|---|---|---|---|
| summer, 12 %, run-up and restart | fail, fail | 0.21 | 11.4 | 11.4 / 8.3 | agrees | agrees |
| studless, 12 %, run-up and restart | pass, pass | 0.36 | 20.6 | 19.9 / 16.8 | agrees | agrees |
| studless, 20 %, run-up | pass | 0.36 | 20.6 | 19.9 / — | agrees | within band (run-up momentum) |
| studless, 20 %, restart | **fail** | 0.36 | 20.6 | — / 16.8 | within band | agrees |
| all-season, 12 %, run-up | pass | 0.28 | 15.4 | 15.2 / — | agrees | agrees |
| all-season, 20 %, run-up | fail | 0.28 | 15.4 | 15.2 / — | agrees | agrees |
| all-season, 12 %, restart | **fail** | 0.28 | 15.4 | — / 12.1 | **disagrees** | within band |
| AutoSock, 12 % restart / 20 % run-up | pass / fail | 0.31 | 17.6 | 17.1 / 14.1 | agrees | agrees |
| spray chain, 12 %, restart | **fail** | 0.26 | 14.5 | — / 11.2 | **disagrees** | agrees |
| studless, ice 9 %, run-up | fail | 0.08 | 3.6 | 3.7 / 0.7 | agrees | agrees |
| G1: Wagon R and Prius FWD, 9 % pass / 20 % fail | as stated | 0.29–0.31 | 16–17 | 15.6–16.7 | agrees | agrees |
| G1: C-HR AWD, Prado 4WD, 20 % pass | pass | 0.29–0.32 | 21.7–24.0 | 27.4–30.3 | agrees | agrees |

**Reading the table:**
- dyn-exp1 agrees with 16 of 18 outcomes; the other two are within the friction band.
- The studless run-up pass at 20 % is above the steady limit (19.9 %). The 50 m slope and the run-up speed allow momentum to carry the car, which a steady-climb label does not credit.
- v2 is wrong on two restarts and within the band on a third, because it cannot separate a restart from a climb.
- With the same-site friction values, every T1 restart outcome is matched for a_start between 0.35 and 0.50 m/s² (`evidence_accel.csv`). The sourced 0.3 m/s² is just below that range. It is not tuned to JAF: at 0.3 m/s² the all-season 12 % restart limit is 12.1 %, a borderline case.

**Michigan State Police 2015 (NIJ 250594, read in full).** A Dodge Charger in RWD and AWD versions, on the same packed snow (drag factor 0.18–0.23), accelerating from 0 to 30 mph, 10 runs per tyre and traction-control setting.
- Friction is inferred from the AWD run as a/g + C_rr, assuming the AWD is ideal.
- The RWD run is then predicted with the RWD-car medians.
- This tests the drivetrain *ratio*, not μ. Tyre sizes and drivers differed between the cars, and the Charger's own axle loads are not stated.

| | Measured | dyn-exp1 | v2 |
|---|---|---|---|
| AWD / RWD acceleration ratio, 8 tyre × traction-control cases | 1.78–2.41 (mean 2.04) | 2.12–2.23 | 1.35–1.36 |
| RWD acceleration, mean absolute error | — | 0.013 g | 0.028 g |

**Qualitative and other evidence:**
- **Measured hill starts.** In the Michigan State Police tests, AWD still started on 25 % groomed snow at 0.32–0.42 m/s². No RWD hill-start chart exists above 10 %. Consistent: the model's AWD restart limit at friction about 0.3 is about 26 %, RWD sedan's about 10 %.
- **Driven axle only.** JAF 2018 chain test: a Prius on summer tyres climbed 12 % with chains on the front (driven) wheels and failed with chains on the rear. Neither model can represent chains on one axle.
- **NILIM national-road survey (Japan, 2019).** Vehicles that could not climb: 4,578 sites, mostly 4–6 % grades on packed snow at 0 to −4 °C. Failures to restart at signals are cited. Large vehicles are 62 % of cases, so this is context only.
- **Tyre Reviews, secondary.** On a 15 % snow hill start, an RWD BMW 320d started where a similar FWD Audi A4 was marginal. With static shares of about 0.50 and 0.60, dyn-exp1 gives similar limits (17.6 % vs 18.4 % at μ 0.35). That is consistent with "comparable", not a test.

## 5. Sensitivity to uncertain parameters

`sensitivity.csv` holds one-at-a-time ranges.

![Sensitivity](figures/vehicle_dynamics_10c6b1/sensitivity.png)

Ranges tested:
- **φ:** the class spread (± 0.02–0.04);
- **χ:** ± 0.03;
- **μ:** ± 30 %;
- **C_rr:** ± 20 %;
- **a_start:** 0.1–0.6 m/s²;
- **r:** 0.3–1.0.

| Parameter | Effect on the limits |
|---|---|
| μ | Dominates everywhere: ± 4 points (2WD) to ± 7 points (AWD) on packed snow. |
| a_start | Moves every restart limit by about −3 to +2 points over 0.1–0.6 m/s², and by about 10 points per 1 m/s². Restart labels are only as good as this threshold. |
| AWD coupling limit r | No effect for r ≥ 0.5 in these cases. At r = 0.3, which is outside the sourced range, AWD loses 3.7–5.3 points. |
| φ (2WD) | ± 0.5–1 point; RWD and FWD move in opposite directions. |
| χ | Small, at most ± 0.1 point at winter μ. |
| C_rr | ± 0.25 point. |

**4WD with an open centre differential and no slip control** delivers 2 × min(front, rear) load rather than 1. For the SUV that costs 1.2, 2.2 and 5.0 points at μ 0.18, 0.24 and 0.36. dyn-exp1 assumes a locked centre or slip control, which is the best case.

## 6. Paired pilot on existing labels

The sample is 320 eligible train/validation routes of the 50k dataset: 40 per drivetrain, with and without stops, seed 20362. Each was run three times with the same seed:
- production `run_one`;
- `vehicle_dynamics.run_one` with "v2";
- the same with the dyn-exp1 config.

Only metadata, plan and train/validation labels were read.

**Reproducibility:**
- "v2" is identical to production in all 320 runs (`runtime_s` excluded).
- All 15 stored targets are reproduced to 0.
- dyn-exp1 leaves features unchanged (320 of 320) and changes no quality status.

![Pilot](figures/vehicle_dynamics_10c6b1/pilot.png)

| Drivetrain, stops | Routes | Mean route change | Mean abs | Max abs | Share up / down | Traction rate | Hill-start rate |
|---|---|---|---|---|---|---|---|
| FWD, none | 40 | +0.004 | 0.005 | 0.12 | 0.18 / 0.10 | +0.013 | — |
| FWD, stops | 40 | +0.024 | 0.025 | 0.17 | 0.43 / 0.10 | +0.028 | +0.107 |
| RWD, none | 40 | +0.042 | 0.042 | 0.27 | 0.35 / 0.00 | +0.079 | — |
| RWD, stops | 40 | +0.071 | 0.071 | 0.46 | 0.53 / 0.00 | +0.080 | +0.066 |
| AWD, none | 40 | −0.003 | 0.003 | 0.03 | 0.00 / 0.15 | −0.025 | — |
| AWD, stops | 40 | −0.060 | 0.060 | 0.39 | 0.00 / 0.40 | −0.082 | −0.007 |
| 4WD, none | 40 | −0.015 | 0.015 | 0.21 | 0.00 / 0.25 | −0.025 | — |
| 4WD, stops | 40 | −0.032 | 0.032 | 0.22 | 0.00 / 0.40 | −0.072 | −0.000 |

**Reading the table:**
- Weighted over the drivetrain and stop strata, the route rate moves by +0.005 on average (mean absolute 0.026). Braking, cornering and clearance are unchanged.
- 13 routes (4 %) change risk category.
- For FWD the hill-start constraint drives the change; for RWD it is the weaker driven axle on every uphill.
- AWD and 4WD fall because v2's η = 0.8 is replaced by all-wheel traction.

## 7. What dyn-exp1 still cannot answer

1. **Restart thresholds.** a_start is a definition of "started", sourced from instrumented tests on snow and consistent with JAF. Real drivers vary it, and traction control or clutch control changes what is achievable. Restart labels near the threshold carry about 3 points of grade uncertainty from a_start alone.
2. **Run-up momentum.** Short steep pitches that cars clear with speed (JAF studless at 20 %) are still labelled as steady climbs. That is conservative.
3. **Split-μ, open differentials and traction-control strategy.** One wheel on ice and one on snow, or open axle differentials without brake-based control, can limit an axle to the weaker wheel. This is not modelled.
4. **Actual vehicle geometry and load.** The geometry is from class medians of 1998 vehicles plus a few modern spec sheets. Load and towing move the centre of gravity rearward (NHTSA at GVWR: φ 0.51 → 0.48 for SUVs), which helps RWD and hurts FWD. Not modelled.
5. **Ice.** Ice friction is unchanged and was found optimistic in 10C.6B, so ice limits remain optimistic for every drivetrain.
6. **Unusual combinations in the 50k grid** (FWD pickup, 4WD hatchback) use the class geometry of their layout. They are synthetic combinations, not real vehicles.

## 8. Recommendation

- **The physics agrees with independent data where v2 does not.** dyn-exp1 matches the AWD/RWD ratio (Michigan State Police) and the restart-vs-climb distinction (JAF). Its equations are exact and tested.
- **Before adopting it in a new label version:**
  1. Fix a definition of the hill-start threshold (a_start, or a time-to-move criterion) and record it as a label definition.
  2. Combine it with the v3-exp1 rules and the ice recalibration from 10C.6A and 10C.6B in one paired pilot, so the label version changes once.
  3. Decide whether vehicle load is a scenario input.
- **Do not regenerate the dataset** on dyn-exp1 alone. The pilot changes are moderate on average but systematic by drivetrain. RWD is up to +0.46 on single routes.
