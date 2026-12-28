# Phase 10C.6B: vehicle dynamics and accessibility validation

This phase audits the vehicle physics behind the labels, the part that decides whether a car can climb, start, stop and turn on a winter road. Each result is kept in one of three groups:
- **mathematical correctness:** does the code compute what its equations say?
- **empirical validation:** do the results agree with published vehicle tests?
- **unsupported assumptions:** inputs with no evidence behind them.

Simulator labels are never used as evidence of real-world accuracy. All simulator values here are model outputs from synthetic scenarios.

**Unchanged:**
- equations, label definitions, production code;
- datasets, models, frozen artifacts;
- reserved test data.

No model was retrained and no dataset was generated.

**Code and outputs.**
- Script: [vehicle_validation_10c6b.py](../scripts/physics/vehicle_validation_10c6b.py), subcommands `math`, `grid`, `reference`, `evidence`, `plots`.
- Tests: [test_vehicle_validation_10c6b.py](../tests/test_vehicle_validation_10c6b.py).
- Literature notes, with citations, URLs, test conditions and how each value was read: [vehicle_evidence_10c6b.md](vehicle_evidence_10c6b.md).
- Outputs: `data/experiments/vehicle_validation_10c6b/`.
- Figures: `docs/figures/vehicle_validation_10c6b/`.

## Summary

1. **The equations are implemented correctly.** Force balance, maximum grade with snow drag, downhill braking, cornering speed and the friction ellipse match independent closed forms to machine precision (1,616 cases). The Monte Carlo labels cross 50 % at the closed-form grade to within 0.5 grade points.
2. **The simplifications cause most of the disagreement with real tests, not the equations.**
   - **Hill starts are labelled exactly like steady climbing.** Published tests show that starting on the slope fails where climbing with a run-up succeeds.
   - **Drivetrain is one fixed driven-axle share:** 0.6 for FWD and RWD, 0.8 for AWD and 4WD. Measured axle loads put RWD cars and empty pickups at 0.40–0.46 on the driven axle, and nothing shifts load on a slope. RWD is too optimistic by 1–6.5 grade points; AWD is too pessimistic by up to 16 points.
   - **Braking on ice is too optimistic.** The registry's ice values give stopping distances 1.7–2.5× shorter than measured car stops on ice. Packed snow agrees within 0–25 %.
   - **Deep snow:**
     - Snow density is not an input, so dense snow resistance is too low.
     - Fresh-snow grip does not change with depth.
     - The route label does not include clearance. A crossover in 35 cm of snow gets a route rate of 0.01, where a comparable light truck was immobilised.
3. **Several scenarios have no defensible answer.** These include hill starts, RWD vehicles, snow deeper than about 33 cm, chains on bare roads or on any tyre other than all-season, cross-slope sliding on ice, and ice near 0 °C for most tyres. See section 6.
4. **v3-exp1 label rules.** They change only slush and wet ice. For wet ice they replace an artificial plateau at a 46 % rate with a real limit: an all-season FWD car on wet ice tops out at 4 % instead of an apparent 24 %.

The ranked corrections are in section 7. None was implemented.

## 1. What the label physics computes

Source: `vehicle/dynamics.py`, `traction.py`, `braking.py`, `cornering.py`, `snow_resistance.py`, `risk/monte_carlo.py`, `risk/constraints.py`. All forces are per unit normal force N = m g cos θ.

| Quantity | Equation in the code | Notes |
|---|---|---|
| Uphill demand | tan θ + Crr + snow coefficient (+ a/(g cos θ) with the driver profile) | point mass; no aerodynamic drag |
| Traction supply | μ_traction · η | η is a fixed driven-axle share: FWD 0.6, RWD 0.6, AWD 0.8, 4WD 0.8, each ± 0.1 |
| Steepest grade | tan θ = μη − Crr − snow coefficient · sec θ | exact, not small-angle |
| Hill start at a stop | the same balance at v = 0, using the snow start factor (1 in the 50k) | no start acceleration, no static/kinetic difference |
| Braking deceleration | g cos θ (μ_braking − tan θ + Crr) | all four wheels at μ (ideal brake balance, ABS); drivetrain and mass do not enter |
| Cornering | v² κ ≤ μ_lateral g cos θ | no superelevation or cross slope |
| Combined grip | √((Fx / Fx,max)² + (Fy / Fy,max)²) ≤ 1 | Fx,max is μη when driving and μ_braking when braking; Fy,max is the whole-vehicle lateral limit |
| Snow resistance | (0.02 · fresh/10 cm + 0.015 · packed/10 cm) + 0.1 · (depth/clearance − 1)⁺ | linear in depth; density fixed (fresh 100, packed 300 kg/m³); deeper than 40 cm is unresolved |
| Clearance | its own exposure target | **not** part of the route rate |
| Rolling resistance | Crr 0.012 ± 20 % | — |

Mass and vehicle type affect the labels only through ground clearance. Everything else is normalised by load.

## 2. Mathematical correctness

`math` compares each simulator function with an independent closed form written in the script (`math.csv`):

| Check | Cases | Max abs error |
|---|---|---|
| normal force, grade force (0–30 %) | 288 each | 2e−12 N |
| traction margin, steepest grade | 288 each | 1e−16, 0 |
| steepest grade with snow drag (sec θ term, solved by bisection) | 12 | 1e−14 % |
| downhill braking deceleration and distance | 288 / 216 | 2e−15 m/s², 1e−12 m |
| cornering limit speed √(μ g cos θ R) | 36 | 4e−15 m/s |
| friction-ellipse utilisation (random cases, both signs of Fx) | 200 | 4e−15 |

The label path uses the same arithmetic:
- On straight constant-grade roads, the grade where the Monte Carlo rate crosses 50 % equals the closed-form central grade within 0.5 points in all 134 single-contact cases. That is the 1 % grade step.
- Hill-start labels equal steady-climb labels exactly in all 2,790 paired runs.

The AASHTO stopping formula uses f − G (small angle). It differs from the exact form by 0.5 %, 1.9 % and 4.2 % at 10, 20 and 30 % downhill.

## 3. Empirical comparison

Full table: `evidence.csv`.
- Values marked "secondary" come from Japanese Automobile Federation (JAF) tests, as reported by Japanese car media; the JAF pages themselves were not read.
- Evidence is mostly from single runs, with unreported temperatures.
- Simulator values are central or Monte Carlo label outputs for a sedan.

| Topic | Scenario | Evidence | Simulator | Verdict |
|---|---|---|---|---|
| climb | packed snow, studless, FWD (G1) | passes 9 %, fails 20 % | 5/50/95 % exceedance at 14/20/28 % | consistent |
| climb | packed snow, studless, 4WD (G1) | passes 20 % | 50 % at 28 % | consistent |
| climb | packed snow, summer, FWD (G2, G3) | fails 10.5–12 % | 50 % at 8 % | consistent |
| climb | ice, studless, FWD (G2, G3) | fails 8.7–9 % | 5/50 % at 6/10 % | optimistic |
| climb | ice, studless + chains (G3) | passes 9 % | all-season + chains: 50 % at 15 % | consistent |
| hill start | packed snow, all-season, FWD, start on 10.5 % (G2) | fails; passes with a run-up | identical to climbing: 50 % at 13 % | **inconsistent** |
| hill start | packed snow, studless, FWD, start on 19–20 % (G2, G3) | fails; passes with a run-up | identical to climbing: 50 % at 20 % | **inconsistent** |
| drivetrain | driven-axle static share (G13, NHTSA database) | FWD 0.59–0.64; RWD car 0.45–0.46; empty RWD pickup 0.40–0.44 | 0.6 / 0.6 / 0.8 | RWD too high; no grade transfer |
| braking | packed snow, 40 km/h, level: studless / all-season / summer (B2) | 17.3 / 22.7 / 29.9 m | 17.4 / 23.1 / 34.6 m | consistent; summer conservative |
| braking | packed snow, 40 km/h, studless, level / 9 % downhill (B3) | 20–22 / 29–33 m | 17.4 / 23.2 m | optimistic 15–25 % / 25–40 % |
| braking | ice, 40 km/h, level: studless / all-season / summer (B2) | 78.5 / 101.1 / 105.4 m | 31.2 / 44.3 / 61.7 m (ice at −5 °C) | **optimistic 2.5× / 2.3× / 1.7×** |
| braking | AWD vs FWD (B3) | equal on the level; 4WD longer on 9 % downhill | drivetrain does not enter braking | consistent; the mass effect is absent |
| tyres | all-season vs Nordic braking (B6, B7) | snow +10–40 %, ice +25–50 % | +33 %, +42 % | consistent |
| devices | socks on all-season vs winter tyre, snow (C5) | about equal | 0.41 vs 0.40 (fresh), 0.35 vs 0.36 (packed) | consistent |
| devices | chains, locked-wheel braking (B5) | ice 0.19 vs 0.08, snow 0.27 vs 0.15 | 0.22 vs 0.13, 0.37 vs 0.26 | consistent in direction |
| devices | chains vs bare winter tyre (C4) | about +50 % | no chains on winter tyres | not comparable |
| combined | lateral / longitudinal ratio: studded on ice; summer on snow (C1) | 0.71; 1.1–1.2 | 0.79; 0.76 | close; summer too low |
| snow | 13 cm, 0.11 Mg/m³, resistance / load (S6) | 0.025 leading axle, 0.015 second | 0.026 (whole vehicle) | consistent |
| snow | 11–19 cm, 0.23 Mg/m³ (S6) | 0.07–0.13 leading axle | 0.02–0.04 (density not an input) | **too low** |
| snow | light 4×4, clearance 14–19 cm, 32–36 cm snow (S8) | immobilised | crossover, 18 cm, 35 cm: route rate 0.01, clearance exposure 1 | **route label misses it** |
| rolling | hard surface (RR1, RR2) | 0.0065–0.0106 (labels), 0.015 (NRMM) | 0.012 ± 20 % | consistent |
| cross slope | stopped vehicles slide on icy superelevation above about 8 % (G7) | design cap e_max 8 % | not modelled | missing |

A pattern runs through the table:
- **Snow is consistent; ice is not.** The JAF ice stops imply μ ≈ 0.06–0.08 for all tyres. That matches the Central-European rig values in 10C.6A, but the registry uses 0.13–0.19. The climbing result on ice (FWD studless still passing 9 % in half the trials) is the same discrepancy, seen through traction.

## 4. Controlled experiments

All runs go through the unchanged `simulate()` with the 50k settings:
- registry `unpaved-v2-evidence`;
- synthetic snow depth with underbody drag;
- Crr 0.012;
- mixture contact policy;
- 400 samples, seed 7.

The road is a straight 300 m asphalt road at a constant grade. The vehicle is a sedan unless stated. There were 13,564 runs, with no errors:

| Experiment | Runs |
|---|---|
| climb | 7,812 |
| hill start | 2,790 |
| descent | 1,395 |
| tight turns | 1,215 |
| snow depth | 352 |

**Factors:**
- **Conditions:** dry, wet, fresh snow (2 cm), packed snow (1 cm), slush, ice (−5 °C) and wet ice (0 °C).
- **Tyres:** summer, all-season, all-weather, winter, studded, all-season + chains, all-season + socks.
- **Drivetrains:** FWD, RWD, AWD, 4WD.
- **Label rules:** v2 and v3-exp1 for slush and wet ice.

### Steepest climbable grade

![Steepest grade](figures/vehicle_validation_10c6b/max_grade.png)

| Condition (FWD; AWD in brackets) | summer | all-season | winter | studded | all-season + chains |
|---|---|---|---|---|---|
| packed snow | 8 (11) | 13 (18) | 20 (28) | 21 (29) | 25 (>30) |
| fresh snow | 10 (14) | 17 (23) | 23 (>30) | 21 (29) | 27 (>30) |
| ice, −5 °C | 4 (5) | 6 (8) | 10 (13) | 13 (17) | 15 (20) |
| wet ice, v3-exp1 | 4 (5) | 4 (6) | 10 (13) | 13 (17) | 15 (20) |
| slush, v3-exp1 | 12 (16) | 18 (24) | 20 (27) | 18 (25) | 17 (23) |

Values are the grade (%) at 50 % traction exceedance. Dry and wet exceed 30 % for every tyre. RWD equals FWD and 4WD equals AWD, by construction.

Notes on reading the table:
- The 5 % grade lies about a third below the 50 % grade (31–45 %, median 34 %). That spread comes from the ±30 % friction band.
- Under v2, wet ice and slush are half wet-pavement mixtures, so their rate plateaus at about 0.46 (curves below). For an all-season car on wet ice:
  - first failures start at 3 %;
  - the 50 % grade appears to be 24 %;
  - under v3-exp1 the curve is a single step, with 50 % at 4 %.

![Rate against grade](figures/vehicle_validation_10c6b/rate_vs_grade.png)

### Drivetrain and weight transfer

`reference` is an independent rigid-body model with axle loads on the grade. Representative geometry comes from the NHTSA inertial database (G13):

| Vehicle | Front-axle share | h/L |
|---|---|---|
| FWD car | 0.61 | 0.21 |
| RWD car | 0.52 | 0.21 |
| empty RWD pickup | 0.57 | 0.22 |
| AWD crossover | 0.58 | 0.24 |

The steepest grade for each drivetrain:
- FWD: tan θ = (μ·front − Crr) / (1 + μ h/L);
- RWD: tan θ = (μ·rear − Crr) / (1 − μ h/L);
- ideal AWD: tan θ = μ − Crr.

Simulator minus reference, grade points:

| μ | FWD car | RWD car | empty RWD pickup | AWD crossover |
|---|---|---|---|---|
| 0.12 (ice) | 0.0 | +1.3 | +1.9 | −2.4 |
| 0.24 (packed snow) | +0.4 | +2.3 | +3.6 | −4.8 |
| 0.40 (snow, winter) | +1.4 | +3.1 | +5.3 | −8.0 |
| 0.80 (dry) | +6.0 | +2.1 | +6.5 | −16.0 |

![Drivetrain reference](figures/vehicle_validation_10c6b/drivetrain_reference.png)

**Starting on the slope.** In the reference model, a modest start acceleration costs 3–6 grade points on ice and snow:

| Vehicle | μ | No start acceleration | 0.03 g | 0.05 g |
|---|---|---|---|---|
| FWD car | 0.12 | 6.0 % | 3.0 % | 1.0 % |
| FWD car | 0.24 | 12.8 % | 9.8 % | 7.8 % |

With 0.05 g, an all-season FWD car on packed snow (μ 0.24) is limited to 7.8 %. A studless one (μ 0.36) is limited to about 14.5 %. Both fail the JAF mid-slope starts (10.5 % and 19–20 %) while still passing with a run-up, which is the JAF result. The 0.05 g value is an assumption chosen for illustration, not a measurement.

### Descents

![Descents](figures/vehicle_validation_10c6b/descent.png)

- **Without a driver** (constant 50 km/h, as in these runs), the braking label only marks grades where the car cannot stop at all (deceleration ≤ 0). For all-season tyres:

  | Surface | First exceedance | Rate reaches 50 % |
  |---|---|---|
  | ice, −5 °C | 11 % downhill | 15 % |
  | wet ice, v3-exp1 | 8–9 % | 12 % |
  | packed snow | 20 % | 28 % |

- **In the 50k dataset**, the driver profile also asks for the deceleration the driver uses to slow for stops and turns, so its labels are stricter than these.
- **Stopping distance:**
  - It is not a label; the plot shows braking distance from 50 km/h with no reaction time.
  - On ice it passes 100 m before 5 % downhill. Given the evidence in section 3, the real distance is likely 2× longer.

### Tight turns

![Turns](figures/vehicle_validation_10c6b/turns.png)

On a flat 25 m hairpin, the combined-grip label for an all-season FWD sedan reaches about 1 at the following speeds:

| Surface | Speed |
|---|---|
| ice, wet ice (v3) | 20 km/h |
| packed snow | 30 km/h |
| fresh snow, slush (v3) | 40 km/h |
| wet | 50 km/h |

Dry is 0.57 at 50 km/h. Two further results:
- Under v2, wet ice again plateaus at 0.46.
- On a 10 % uphill on packed snow, the ellipse adds traction demand, and the label exceeds already at 10–20 km/h (0.19–0.47).

The ellipse treats the driven axle's traction limit and the whole vehicle's lateral limit as independent axes. Physically, the driven axle must supply both, so FWD under power in a curve is optimistic. No data were found to size this.

### Snow depth

![Snow depth](figures/vehicle_validation_10c6b/snow_depth.png)

- **Resistance** grows linearly to 0.04 of the load at 20 cm. Once the snow is deeper than the clearance, undercarriage drag dominates, reaching 0.27 for the sedan at 40 cm.
- **Sedan (14 cm clearance):** the route label starts to exceed at 25 cm on the flat and at 15 cm on a 10 % uphill.
- **SUV and pickup:** the flat route rate stays near 0 up to 45 cm. Only the clearance-exposure target, which is not part of the route rate, is 1.
- **Above 33 cm**, depth draws (± 20 %) leave the 40 cm model range and become unknown. Coverage falls to 0.95 at 34 cm, 0.52 at 40 cm and 0.21 at 45 cm. The 50k quality rule (coverage ≥ 0.9) already marks such routes partial, but their rates are computed only from the shallower draws.
- **Fresh-snow friction does not depend on depth.** CRREL's traction model ties snow traction to contact pressure and snow strength (S10). The snow-over-ice case loses traction above about 1 cm of snow (S11).

### v2 against v3-exp1

The v3-exp1 rules change only slush and wet ice.

| Situation | v2 | v3-exp1 |
|---|---|---|
| wet ice, climbing | apparent 50 % grade of 19–24 % for every tyre, an artefact of the plateau | equals the ice row: 4 % all-season, 10 % winter, 13 % studded (FWD) |
| wet ice, descents (all-season) | a mixture; no single "cannot stop" grade | first exceedance at 8–9 % downhill, 50 % at 12 % |
| wet ice, turns | plateau at 0.46 | 1 at 20 km/h |
| slush, climbing | apparent 24–28 % | 12–20 % |

v3-exp1 slush is closer to the slush evidence (μ 0.26–0.40, 10C.6A).

## 5. Unsupported assumptions

| Assumption | Where | Evidence |
|---|---|---|
| Driven-axle share 0.6 for RWD | `SYNTHETIC_UTILIZATION` | contradicted: 0.40–0.46 measured (G13) |
| AWD / 4WD share 0.8 | same | no source. The ideal is 1.0; real losses are unknown |
| No load transfer on slopes | `dynamics`, `traction` | contradicted by statics (G13, G14) |
| Hill start = steady climb | `hill_start`, stop events | contradicted qualitatively by JAF (G2, G3) |
| Snow resistance coefficients 0.02 and 0.015 per 10 cm, linear | `SnowModel` | fresh at 0.1 Mg/m³: consistent; dense snow: too low (S6) |
| Undercarriage drag 0.1 per unit of depth/clearance above 1 | `k_underbody` | no source. NRMM multipliers are themselves weakly supported (S13) |
| ± 20 % depth, ± 25 % coefficients, ± 0.1 share, ± 20 % Crr | `parameter_draws` | no source; scenario ranges |
| Snow friction independent of depth and density | friction registry | contradicted in principle (S10, S11) |
| Ideal braking at μ on all wheels | `operating_balance` | AASHTO and test practice use vehicle-level decelerations. ABS lengthens stops on loose surfaces (B4, snippet only) |
| No reaction time, no cross slope, no aerodynamic drag | — | design practice includes the first two (B1, G7) |

## 6. Where the simulator cannot give a defensible answer

1. **Hill starts** on snow, slush or ice. The label is the steady-climb label, and starting is measurably harder.
2. **RWD vehicles**, especially empty pickups and vans. Their traction is overstated, and the error grows with grade.
3. **AWD / 4WD vs 2WD comparisons.** The 0.8 share is unsourced, and it understates AWD against the physics.
4. **Ice near 0 °C**, including wet ice, for any tyre except all-season. Only all-season tyres have a temperature curve, and car stops on ice are 1.7–2.5× longer than the registry gives.
5. **Snow deeper than about 25 cm**, or denser than fresh snow:
   - resistance has no density input;
   - immobilisation is not part of the route label;
   - beyond 33 cm, labels come from a truncated set of draws.
6. **Traction devices** anywhere other than all-season tyres on snow, slush or ice. Chains on bare roads and chains on winter tyres have no row.
7. **Sliding sideways when stopped** on icy cross slopes or superelevation.
8. **Load and mass effects.** A loaded vehicle's CG moves back. The heavier 4WD cars stopped longer downhill in the JAF test.
9. **Stopping sight distance.** There is no reaction time, and braking is ideal.

## 7. Recommended corrections, ranked

Ranked by expected effect on accessibility answers, the strength of the evidence, and simplicity. None was implemented. Each one changes labels, so it needs a new label version and a paired rerun like 10C.6A.

| # | Correction | Evidence | Effect | Complexity |
|---|---|---|---|---|
| 1 | **Ice friction near 0 °C and for "winter" tyres** (registry). Recalibrate ice braking and traction toward car-level values (μ about 0.06–0.10 for non-studded tyres), and extend a temperature curve to all tyres. | JAF ice stops (B2); Svendenius rig (C1); 10C.6A | ice and wet-ice climb limits drop by about 3–5 points; stopping distances double | low: coefficients only |
| 2 | **Hill start with a start requirement.** Require a small start acceleration plus its load transfer at stops. Size it against the JAF pass/fail outcomes, with a sensitivity range of 0.02–0.05 g. | JAF G2, G3 (qualitative); statics | hill-start limits drop by 3–6 points on snow and ice; separates starting from climbing | low |
| 3 | **Axle loads with weight transfer per vehicle type.** Replace the fixed η with the static driven-axle share by type and drivetrain, plus the h/L term on grades. | NHTSA database (G13), statics | RWD −1 to −6 points; empty pickups most | low: closed form, two parameters per type |
| 4 | **AWD / 4WD share near 1.0**, with a sourced penalty or none. | statics; JAF G1; NCHRP B5 (direction only) | AWD +2 to +8 points on snow and ice | trivial; the penalty needs a source |
| 5 | **Clearance and immobilisation in the route label**, or an explicit "not passable" outcome when snow is deeper than clearance. Mark depths beyond the model range unresolved instead of truncating the draws. | CRREL S8, NRMM deep-snow rule (S12) | deep-snow routes for all vehicle types | low |
| 6 | **Snow resistance from depth and density.** Use a CRREL-type form calibrated for passenger-car wheels, or at least a density factor. | CRREL S5, S6, S9 (light truck) | dense or wet snow resistance about 2–4× | medium: needs a passenger-car check |
| 7 | **Devices on all tyre types, and "not applicable" on bare roads**, rather than unresolved. Apply the chains speed limit. | Stiftung Warentest (C4), StVO (G11) | device scenarios | low |
| 8 | **Lateral/longitudinal ratios** per tyre from the rig data (summer on snow, studded on ice). | Svendenius (C1) | turns | low: coefficients only |
| 9 | **Cross slope or superelevation** for stopped vehicles on ice. | AASHTO via Iowa DOT (G7) | needs road cross-slope data, which OSM lacks | medium–high |
| 10 | **Driven-axle combined grip** for FWD under power in curves. | none quantitative | turns while climbing | medium; low priority |

Not recommended:
- detailed tyre models (Pacejka) or slip dynamics;
- engine torque or gearing limits;
- aerodynamics;
- snow microphysics.

The evidence does not support their parameters at this scale, and labels are dominated by friction.

## 8. Uncertainty and limitations

- **Evidence quality.**
  - Most real-vehicle grade and braking data are single JAF runs, read through secondary reports. Their temperatures, surface preparation and start conditions are not reported.
  - The CRREL snow data are for a light truck at 5 km/h.
  - Gillespie, Wong and the AASHTO Green Book were not read directly. The weight-transfer equations are standard statics derived here, and checked only for internal consistency.
- **Monte Carlo spread.** The 5–95 % range of each threshold comes from the ±30 % scenario band on friction. It is not a calibrated uncertainty.
- **Reference model scope.** It is a rigid-body, quasi-static check with representative geometry from 1998 US vehicles. It is not a model of any specific vehicle.
- **Driver profile not used.** The experiments use constant speed on straight or single-hairpin roads; real routes combine grades, curves and stops.
- **Not validated against observations.** No result here validates the frozen ML model or the labels against real accessibility outcomes.
