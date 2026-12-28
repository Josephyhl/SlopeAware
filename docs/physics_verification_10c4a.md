# Independent physics and numerical verification (Phase 10C.4A)

This phase checks whether the simulator's calculations and the 50k training labels are correct.
It does not assume that a calculation is right because its existing tests pass. Each quantity is
recomputed from first principles in a separate script and compared with the production code.

Labels are synthetic constraint-exceedance rates from the Monte Carlo simulator. They are not
accident probabilities, and nothing here validates them against real roads.

Nothing frozen changed:
- the v1.0 release, `artifacts/models` and the production friction registry;
- the 50,000-row dataset and its labels; nothing was regenerated;
- the label definition, DSP-1 and the physical assumptions.

No model was retrained, and reserved test labels were not read. The 50k dataset has only train
and validation rows.

One display bug was fixed in `pipeline/segmented.py` (B1). The output before the fix is kept in
`segmentation_helpers_before_fix.csv`, and the original code is in commit 64e2eaa.

**Scripts**
- `scripts/physics/verify_physics_10c4a.py` has one subcommand per check: analytic, mc_exact, dsp,
  surface, consistency, segments, dataset, mc, mc_summary, stop_window and plots.
- `tests/test_physics_independent.py` holds the regression tests.

**Outputs** are in `data/experiments/physics_10c4a/`, with figures in
`docs/figures/physics_10c4a/`.

## Answers

1. **Are the implemented equations correct?** Yes. The force balance has no small-angle
   simplification. It covers traction, braking, lateral, combined, gradeability, hill start and
   snow resistance.
   - 2,065 analytic checks agree with first-principles references to 8 × 10⁻¹⁵ relative error.
   - Monte Carlo rates agree with closed-form probabilities.
   - DSP-1, the surface water balance and the label aggregation are exact to rounding.

   Three implementation bugs were found:
   - B1, in the long-route speed summary, affected the app only and is fixed.
   - B2: a configured 20 m stop-grade window is never passed on, so 10 m is used. It changes one
     hill-start label in 120 and no route labels.
   - B3: a long-route mean speed comes from the first section only. Nothing displays it.

   The simplifications are listed with their size in section 2.
2. **Are 2,000 trials sufficient?** Yes, for training and validation.
   - The route-rate RMSE is 0.0047 (maximum 0.0114 at rates near 0.5), and Wilson intervals
     cover at 95.5%.
   - On validation, the RMS Monte Carlo standard error is 0.0060. Its square is 1.6% of the
     current model's mean squared error.
   - Plausible alternative physical assumptions move labels by 4–20 times the Monte Carlo error.

   Use more trials only for evaluation sets once a model's RMSE approaches 0.01 (section 10).
3. **Are the labels reliable under the stated assumptions?** Yes, as a deterministic function of
   the stated inputs and assumptions.
   - A stratified sample of 52 rows reproduces bit-for-bit through the production path.
   - An independent recomputation from the recorded inputs agrees to 9 × 10⁻¹⁶.
   - Invariants hold on all 50,000 rows.

   They are not reliable as statements about real roads, because the friction bands, snow
   resistance, driver presets and surface parameters are uncalibrated.
4. **Which limitations matter most for winter mountain roads?**
   - **Pavement temperature.** Air temperature stands in for it. With no longwave radiation or
     ground heat flux, the model never forms radiative frost or black ice on clear nights, and
     bridges behave like ordinary road.
   - **Friction.** The bands are uncalibrated, independent of speed and perfectly correlated
     along the route.
   - **Driver behaviour** has the largest single effect, up to 0.61 in route rate.
   - **Missing winter processes:** no compaction in the 50k configuration, so no packed snow; no
     evaporation; no salt chemistry; and a dry start 48 h before.
   - **Front-wheel-drive climbing** is overstated by up to 8% on steep grades, because there is
     no grade load transfer.
5. **Does the 50k dataset need regeneration?** No. No bug changes a route label, and the only
   bug that reaches labels (B2) changes 1 in 120 hill-start labels. Regenerate only as a new
   label version when a physical assumption is deliberately changed (section 14).
6. **Is the simulator ready for independent ML evaluation?** Yes, as a synthetic-label
   benchmark. The labels are correct, reproducible and free of leakage, and their numerical
   noise is known and small. It is not a validated safety model, and model scores on it say
   nothing about accident risk.

## 1. Method

**Independence.** The reference functions in the script use only `math` and `numpy`, with
formulas written from the force balance of a rigid vehicle on an inclined plane (Gillespie
1992, chs. 2–3; Wong 2008, ch. 3). They do not call production physics helpers, which are only
the system under test. Three steps use production code because they record inputs:
- rebuilding the 50k plan read-only from copies of the screening caches;
- running `run_one` with its force-balance inputs captured;
- the surface model's forcing types.

**Tolerances.**
- **Closed-form identities:** 10⁻⁹ relative. Double precision over about 100 operations gives
  about 10⁻¹⁴. The bisection for gradeability stops at 10⁻⁹.
- **Monte Carlo against exact probabilities:** |z| < 4 for each seed. A correct estimator
  passes each check with probability 0.99994.
- **Interval coverage:** compared with 0.95 ± 2 binomial standard errors.
- **Surface relaxation:** the first-order bound dt/(2τ)·|ΔT| against the continuous solution,
  and 10⁻⁹ against the exact discrete scheme.
- **Physical approximations** are measured separately in section 2. They are never folded into a
  tolerance.

## 2. Equations

Forces are per unit mass and normalised by the normal load g cosθ, with θ = atan(G/100). The
variables are:
- μ_t, μ_b, μ_l: traction, braking and lateral friction;
- η: the driven-axle share of the normal load;
- C_rr: rolling resistance; c: snow resistance;
- a: requested acceleration;
- κ: horizontal curvature.

| Quantity | Implemented | First-principles reference | Result |
|---|---|---|---|
| Normal load | g cosθ | Gillespie (1992), ch. 2 | exact |
| Resistance | tanθ + C_rr + c | m g sinθ + (C_rr + c) m g cosθ | exact |
| Longitudinal demand | f_x = a/(g cosθ) + resistance | m a = F − resistances | exact |
| Traction margin | η μ_t − f_x | driven axle carries ηN | exact |
| Braking capacity | g cosθ (μ_b + tanθ + C_rr + c) | all wheels braked, gravity signed | exact |
| Stopping distance | v² / (2 × capacity), infinite if ≤ 0 | constant deceleration | exact |
| Lateral demand | v²κ / (g cosθ) against μ_l | unbanked road | exact |
| Combined | hypot(f_x/limit_x, f_y/μ_l); limit_x is ημ_t when driving, μ_b when braking | driven-axle friction ellipse (Pacejka 2012) | exact |
| Gradeability | 100(ημ − C_rr − c), or bisection with a force | θ = atan A − asin(d/√(1+A²)) | exact |
| Hill start | ημ_t − (tanθ + C_rr + c_start) | static restart | exact |
| Snow resistance | k_f (d_f/10)^p + k_p (d_p/10)^p + k_u max(d/clearance − 1, 0) | as in `docs/snow_resistance.md` | exact |

Signs: grade is positive uphill. On a downhill tanθ < 0, which lowers braking capacity and the
traction demand, as it should. The simplifications behind these equations, and their size, are
below (`approximation_magnitudes.csv`).

| Simplification | 5% | 10% | 15% | 20% | 25% | Direction |
|---|---|---|---|---|---|---|
| Lateral demand v²κ_h instead of (v cosθ)²κ_h | +0.25% | +1.0% | +2.3% | +4.0% | +6.25% | conservative |
| Speed kinematics on horizontal, not along-slope, distance | 0.12% | 0.50% | 1.1% | 2.0% | 3.1% | small |
| Driven share without grade load transfer (FWD, h/L = 0.2) | −1.7% | −3.3% | −5.0% | −6.7% | −8.3% | FWD climbs overstated, RWD understated |
| AASHTO small-angle braking formula against the exact one | −0.12% | −0.50% | −1.1% | −1.9% | −3.0% | textbook, not code |

The code is exact where AASHTO (2018) is not. The difference in the last row is the textbook's
small-angle approximation.

Aerodynamic drag is left out. Its size is estimated here and was not simulated: at 60 km/h, a
typical car (C_dA 0.6–0.8 m², 1,500–1,800 kg) has 0.5ρC_dA v²/(m g) ≈ 0.006–0.008. That is about
half of C_rr, and about 4% of η μ_t on ice. dsp-1 limits requested speeds to 60 km/h for this
reason (10C.3B).

## 3. Controlled analytical cases

`analytic_cases.csv` has 2,065 checks over 243 cases:
- flat road;
- grades of ±5, 10, 15, 20 and 25%, with η 0.6 and 0.8, and a hill start at each uphill grade;
- curves of radius 30, 60, 120 and 250 m at 8.3, 13.9 and 25 m/s, on 0% and 10% grades;
- acceleration at +1.2 m/s² and braking at −2.5 m/s² on an R60 curve at −10, 0 and +10%;
- each of these on dry, wet, packed-snow and ice friction;
- snow coefficients for three fresh and packed depths, including the underbody term;
- gradeability at μ 0.12–0.8 with a constant extra force of 0–800 N.

| Quantity | Checks | Failures | Max absolute error | Max relative error |
|---|---|---|---|---|
| Longitudinal demand | 227 | 0 | 2.8 × 10⁻¹⁷ | 2.0 × 10⁻¹⁶ |
| Traction margin | 227 | 0 | 1.1 × 10⁻¹⁶ | 8.0 × 10⁻¹⁵ |
| Braking deceleration (m/s²) | 227 | 0 | 1.8 × 10⁻¹⁵ | 1.8 × 10⁻¹⁵ |
| Braking distance (m) | 227 | 0 | 2.3 × 10⁻¹³ | 4.2 × 10⁻¹⁶ |
| Longitudinal, lateral and combined use | 681 | 0 | 3.6 × 10⁻¹⁵ | 2.2 × 10⁻¹⁶ |
| Lateral limit speed | 227 | 0 | 0 | 0 |
| Theoretical and maximum grade | 243 | 0 | 7.1 × 10⁻¹⁵ | 2.1 × 10⁻¹⁶ |
| Snow coefficient | 6 | 0 | 0 | 0 |

## 4. Monte Carlo against exact probabilities

For one-constraint cases, the exceedance probability under the stated draws has a closed form:
- μ ~ U[0.7μ̄, 1.3μ̄];
- η = η̄ + 0.1 U[−1, 1];
- C_rr = 0.012 (1 + 0.2 U[−1, 1]).

The μ integral is analytic, and η and C_rr use a 2,001² midpoint grid, with error below 10⁻⁶.
Each case ran 200 seeds × 2,000 trials (`mc_exact_*.csv`).

| Case | Exact | Mean of 200 | Bias (z) | SD across seeds | Reported SE | Wilson coverage |
|---|---|---|---|---|---|---|
| 12% climb, packed snow: traction | 0.3755 | 0.3753 | −0.0002 (−0.30) | 0.0114 | 0.0108 | 0.930 |
| Flat R60 curve at 12 m/s: cornering | 0.7756 | 0.7755 | −0.0001 (−0.21) | 0.0096 | 0.0093 | 0.955 |
| −10% stop, braking at 2.5 m/s² | 0.4724 | 0.4714 | −0.0010 (−1.15) | 0.0120 | 0.0112 | 0.945 |
| 15% uphill stop: hill start | 0.3997 | 0.3994 | −0.0003 (−0.35) | 0.0113 | 0.0109 | 0.925 |

The estimator is unbiased, and its spread matches the binomial standard error. The four cases
share seeds 0–199, so their deviations are correlated:
- the spread across seeds is 3–8% above the reported standard error, within 1.6 standard errors
  of the spread estimate;
- coverage with 200 seeds has a standard error of 0.015.

## 5. DSP-1 speed profiles

`dsp_random_roads.csv` and `dsp_summary.json` compare DSP-1 with an independent O(n²) envelope.
The envelope takes the minimum over every cap of √(v_cap² + 2a|Δx|) forward and backward, on
500 random roads with curves, stops and grades.

- **Speeds and accelerations:** the largest speed error at an edge is 1.4 × 10⁻¹⁴ m/s. The
  acceleration error is 2 × 10⁻¹³ m/s².
- **Limits:** accelerations are within the driver limits, speeds are under every cap, lateral
  acceleration is within the driver's preset g, and every stop is at zero.
- **Braking and restart:** a 25 m/s → 0 stop at 2.5 m/s² brakes over 124.5 m on the 0.5 m grid
  (exact 125 m). Braking and restart speeds agree to 10⁻¹³.
- **No circularity.** Speeds are identical for every friction value. DSP-1 is a driver model and
  does not read μ (`test_dsp_speeds_do_not_depend_on_friction`), so friction cannot leak into
  the speeds the labels are computed at.
- **Continuity between sections:** a section's pad must be at least the settle distance
  cruise²/(2a). The largest settle distance is 693 m (cautious at 33.3 m/s). With no pad, core
  speeds are wrong by up to 28 m/s. With 1 km (the app's `PAD_M`), every tested driver and
  speed gives 0 (`dsp_section_continuity.csv`).

This shows that DSP-1 computes its own definition exactly. It does not show the speeds are
realistic. Its driver presets (typical 0.30 g lateral, 1.2 m/s² acceleration, 2.5 m/s² braking)
are behavioural assumptions without empirical calibration. Section 11 measures their effect.

![Core speed error against section padding](figures/physics_10c4a/section_padding.png)

## 6. Surface reconstruction

`surface_checks.csv` covers 29 checks, all passing.

| Check | Expected | Actual |
|---|---|---|
| Melt in 1 h at +4 °C; refreeze in 1 h at −4 °C | 0.7186 mm | equal to 10⁻¹⁵ |
| Drainage over 2 h | 1.4197 mm | exact |
| Snowfall depth, 5 h at 2 cm/h | 10 cm | exact |
| Implicit-Euler relaxation | discrete solution | 10⁻¹⁵ |
| Relaxation against the continuous solution | within dt/(2τ)·\|ΔT\| | within |
| Solar steady state | 8.2000 °C | 8.19987 °C |
| Water balance over 300 random 48 h histories with plowing and salting | 0 | at most 3.6 × 10⁻¹⁴ mm |
| Negative water, snow, ice or salt stores | 0 | 0 |
| One missing weather hour | unknown from then on | first unknown at 9 h 10 min, all later states unknown |
| Effect of future weather on earlier states (leakage) | 0 | 0 |
| End temperature after a +5 °C initial offset | — | 4.9 × 10⁻⁵ °C |
| End condition after 0.5 mm initial ice | — | changes in 8.5% of histories |

The numerical scheme and the mass balance are correct. Initial temperature does not matter after
48 h, but initial ice does.

Missing processes, each confirmed by a direct test:
- **No longwave radiation and no ground heat flux.** The lumped slab follows air temperature
  plus absorbed sunshine, so pavement never cools below air on a clear night. This is the key
  pavement-temperature substitution. METRo (Crevier & Delage 2001) solves a full energy balance
  with longwave exchange and a ground-conduction column, because pavement temperature departs
  from air temperature in both directions. The model keeps the daytime solar departure that
  Solaimanian & Kennedy (1993) describe, but not night-time radiative cooling. Frost and black
  ice from radiative cooling are missed, and bridges are not distinguished.
- **No evaporation or sublimation.** The 0.5 mm water retained after rain stays for 72 h of warm
  sun and turns into 0.50 mm of ice at the next frost. This overpredicts ice, which is
  conservative.
- **No salt chemistry.** Salting changes no ice, because the freezing point does not move. Salt
  mass is tracked and washed off correctly. The anti-icing literature (Ketcham et al. 1996)
  treats brine concentration as the main control, so this is out of scope for the synthetic
  labels.
- **No compaction.** The 50k configuration sets `hourly_compaction_fraction = 0`, so packed snow
  never forms. The dataset has 0 packed-snow rows against 9,124 ice rows.
- **Dry initial state** 48 h before the analysis.

## 7. Physical consistency

All 15 monotonic sweeps hold with no violation (`consistency.csv`):
- traction margin falls with grade, and braking capacity rises with grade;
- lateral use rises with |grade|, speed and curvature;
- every friction measure improves with μ;
- the maximum grade rises with η and falls with C_rr;
- the margin falls with requested acceleration;
- with common random numbers, the route rate rises with uphill grade and falls as friction is
  scaled up.

Monotonicity is tested only where physics demands it. Two results that look wrong were
investigated, and both are justified:
- **R40 curve.** At steady speed the rate reaches 1.0 from 14 m/s. Under DSP-1 it levels off at
  0.7045 for any cruise above 12 m/s. The typical driver slows to the 0.30 g comfort speed,
  √(0.30 g × 40) = 10.8 m/s, whatever the cruise speed.
- **Assertive driver lowers the route rate** in one row (0.987 → 0.924; deep snow, constant 4.4%
  climb, 30 km/h). The typical driver slows for a curve and must re-accelerate uphill on snow:
  traction rate 0.398. The assertive driver holds 30 km/h through the curve, so traction is 0
  but cornering rises from 0.50 to 0.79. Being more cautious in a curve can add traction demand
  on the climb after it.

Similarly, doubling snow resistance can lower braking exceedance slightly (0.272 → 0.266),
because snow helps the vehicle stop.

Boundary values match their limits:
- at μ = 0 on a level road, the margin is −C_rr;
- at ημ = tanθ + C_rr, the margin is 0;
- standing still, the stopping distance is 0;
- a 45° descent at μ 0.3 gives a negative braking capacity of −4.77 m/s²;
- a straight road has an infinite lateral speed limit;
- classification is exact at 0.

## 8. Segmentation and aggregation

**Simulator** (`segmentation_simulator.csv`). One road was split into three sections that share
draws.
- The union of the section exceedances equals the full-route rate (0.423).
- That equals the largest section rate, the Fréchet lower bound. The trial-level friction
  percentile is shared by every section, so the exceedance events are nested.
- Treating the sections as independent would instead approach the upper bound of 0.96. This is
  a modelling choice (A2), not a numerical error.
- On this test road a 100 m pad already makes core intervals identical. With no pad, a core
  interval's rate changes by up to 0.126. In general the pad must exceed the settle distance
  (section 5).

**Long-route coverage** (`segmentation_coverage_runs.csv`). Thirty 10C.3C runs, 5.8–333 km.
- The five coverage classes sum to the route length within 0.07 m.
- Analysed plus basic distance is exact.
- No interval is duplicated or omitted: intervals are chained end to start, and gaps become
  explicit unknown intervals.

**Earlier fixes, rechecked.**
- **Distance weighting.** `_weighted` gives 0.20 for 30 km at 10% plus 10 km at 50% ice.
- **Missing data.** Unknown elevation samples are interpolated only for display and are flagged
  `unknown`, so the stretch gets the full analysis. This was reviewed by reading the code at
  `segmented.py:73-77`.
- **Bridge dips.** The 250 m median is applied only to the displayed basic profile. Screening
  still uses the raw grade, so it flags more sections, never fewer. This was also reviewed by
  reading; it does not reach the labels.

**Bug B1 (fixed).** The route speed summary averaged `slowed_distance_ratio` over sections
without weighting, and each section's value included its padding. In the regression case it
reported 0.4996 instead of 0.3499: 30 km at 20% slowed and 10 km at 80% slowed. It now
accumulates slowed and core distance over the cores only and reports 0.3501. The remaining 10⁻⁴
comes from the midpoint rule on the stub grid.

Only the app's long-route speed panel is affected (`live.ts` `slowedShare`). Labels and dataset
features come from the unsegmented speed profile.

`mean_local_speed_mps` in the same summary still comes from the first section only. The frontend
does not use it (B3).

## 9. Dataset audit (50k)

**Sample** (`dataset_row_checks.csv`, `dataset_label_recomputation.csv`). 52 rows were drawn,
stratified by route-rate bin, environment stratum and quality:
- 47 train and 5 validation rows;
- 48 eligible, 2 partial and 2 unresolved;
- 9 environment and 18 road strata.

Each row was rerun read-only with its force-balance inputs captured.

| Check | Result |
|---|---|
| Reproduction of all 15 labels by the production path | error 0 |
| Independent recomputation from the recorded inputs | at most 8.9 × 10⁻¹⁶ |
| Per-trial agreement of exceedance states | 100% |
| Grade against the elevation profile; normal force; side force v²κ; acceleration and speed against the DSP envelope | exact (grade 1.6 × 10⁻⁹) |
| η, C_rr and snow coefficient against the stated draws | exact |
| One friction percentile per trial, shared across intervals and directions | spread 0 |
| Uniformity of percentiles (KS against U[0, 1], 40 rows) | mean D 0.020; 3 of 40 above the 5% critical value 0.0304, as expected with 40 tests |
| Stop grade against the profile (10 m window) | exact |

**Invariants on all 50,000 rows** (`dataset_invariants.json`).
- **Quality:** 36,969 eligible, 2,402 partial and 10,629 unresolved.
  - Unresolved rows have no evaluable trials at all.
  - Partial rows have 307–1,794 evaluable trials. Almost all (2,363) contain an unsupported
    surface candidate.
  - Eligible rows have at least 1,804 evaluable trials of 2,000 and 90.2% distance coverage.
- **Label checks:** no rate outside [0, 1] and no quality mismatch. No route rate is below its
  lower bound, and one is below its largest component by 3.7 × 10⁻⁵.
- **Partial exceedances:** 15 eligible rows contain them. Route minus confirmed rate averages
  −8.5 × 10⁻⁷, with a maximum of 0.010.
- **Leakage:** no feature has a label-like name, and no road, geometry, physical hash or seed is
  shared across splits.
- **Monte Carlo error:** the mean standard error is 0.0039. On eligible validation rows the RMS
  is 0.0060, with a maximum of 0.0112.

**Bug B2.** `grade_window_m: 20` in the dataset configuration is never read. `run_one` calls
`route_dynamics` with its default `forward_window_m=10`, so stop and hill-start grades use a
10 m window.
- On 120 eligible uphill-stop and junction rows, using 20 m changes the hill-start rate in one
  row (−0.17). It changes no route rate, because the DSP launch interval at 1.2 m/s² dominates
  the restart (`stop_grade_window.csv`).
- `test_configured_stop_grade_window_reaches_simulator` records the bug as a strict expected
  failure.
- **Proposed correction:** pass the configured window in a new label version, or set the
  configuration to the 10 m actually used. Changing it now would silently change existing hill
  start labels.

## 10. Monte Carlo convergence

**Design.** 24 eligible rows were chosen across 8 route-rate bins. Each ran 5 seeds × 20,000
trials, and the 100,000 pooled trials are the reference.
- The reference's own error is at most 0.0016, a third of the 2,000-trial error.
- Each seed is cut into disjoint blocks of n, giving 1,000 blocks at n = 100 and 50 at
  n = 2,000.
- The first 2,000 trials of seed 0 reproduce the stored labels exactly.
- At 20,000 every block is a fifth of the reference, so those figures are optimistic.

| Trials | Route RMSE (mean / max) | Binomial SE | Wilson coverage | p95 combined use: bias / RMSE | p05 margin: bias / RMSE |
|---|---|---|---|---|---|
| 100 | 0.0209 / 0.0511 | 0.0209 | 0.963 | −0.0185 / 0.066 | +0.0015 / 0.0052 |
| 500 | 0.0094 / 0.0234 | 0.0094 | 0.959 | −0.0036 / 0.028 | +0.0003 / 0.0023 |
| 1,000 | 0.0067 / 0.0164 | 0.0066 | 0.969 | −0.0018 / 0.020 | +0.0002 / 0.0016 |
| **2,000** | **0.0047 / 0.0114** | **0.0047** | **0.955** | **−0.0010 / 0.014** | **+0.0001 / 0.0011** |
| 5,000 | 0.0029 / 0.0084 | 0.0030 | 0.958 | −0.0004 / 0.009 | +0.0001 / 0.0007 |
| 10,000 | 0.0019 / 0.0057 | 0.0021 | 0.967 | −0.0003 / 0.006 | 0.0000 / 0.0005 |
| 20,000 | 0.0010 / 0.0028 | 0.0015 | 1.000 | 0.0000 / 0.004 | 0.0000 / 0.0003 |

- **Rate labels.** The error falls as n^−½ and matches the binomial standard error. Their bias is
  zero by construction here, because the blocks tile the reference. Section 4 shows they are
  unbiased against exact values.
- **Quantile labels** (p95 and p05) carry the small order-statistic bias of a finite sample. At
  2,000 trials it is a tenth of their RMSE.
- **Other labels at 2,000 trials:** the longest exceeded stretch has an RMSE of 0.80 m, and the
  hill-start rate 0.0014 (7 rows).
- **Evaluable trials:** all 2,000 trials were evaluable in all 24 rows, and none was unresolved.
  In the dataset, eligible rows have at least 1,804 evaluable trials, which inflates the
  standard error by at most 5%.
- **Runtime.** 0.067 s per 1,000 trials (median, one core), so 0.13 s at 2,000 trials within a
  0.20 s row and about 1.3 s at 20,000.
  - Halving the error needs four times the trials.
  - Estimate, not run: 10,000 trials for all 50k rows would take about 1.7 h on six workers.

**Three kinds of uncertainty**, which should be reported separately:

| Source | Size in route rate |
|---|---|
| Numerical: Monte Carlo at 2,000 trials | RMSE 0.0047; validation RMS SE 0.0060 |
| Physical assumptions (section 11) | mean \|Δ\| 0.019–0.095 per assumption, up to 0.61 |
| Model: XGBoost on validation (10C.3B) | RMSE 0.048, MAE 0.023 |

Spread in μ, η, C_rr and snow inside a run is part of the label definition, not noise.

![Monte Carlo convergence](figures/physics_10c4a/mc_convergence.png)

![Runtime against precision](figures/physics_10c4a/mc_runtime_precision.png)

**Verdict.** 2,000 trials are enough. Monte Carlo noise adds 0.0060² = 3.6 × 10⁻⁵ to the
validation MSE of 2.3 × 10⁻³ (1.6%). If a future model reaches an RMSE near 0.01, the noise would
be a third of its MSE. Then evaluation sets need 10,000 trials (SE 0.0021), or noise-corrected
metrics (MSE minus the mean SE²). Training sets can stay at 2,000.

## 11. Assumption sensitivity

The 24 convergence rows were rerun with one assumption changed at a time. Production code was
patched only inside a context manager and restored (`mc_sensitivity.csv`).

| Alternative assumption | Mean change | Mean \|change\| | Range |
|---|---|---|---|
| Cautious driver | −0.095 | 0.095 | −0.61 to 0 |
| Assertive driver | +0.064 | 0.070 | −0.06 to +0.52 |
| Steady speed instead of DSP-1 | −0.011 | 0.046 | −0.43 to +0.28 |
| Friction bands ±45% instead of ±30% | 0.000 | 0.050 | −0.13 to +0.12 |
| η − 0.1 | +0.048 | 0.048 | 0 to +0.25 |
| η + 0.1 | −0.040 | 0.040 | −0.19 to 0 |
| Friction bands ±15% | −0.006 | 0.028 | −0.16 to +0.09 |
| Snow resistance × 2 | +0.027 | 0.027 | −0.002 to +0.21 |
| Triangular instead of uniform bands | −0.004 | 0.019 | −0.11 to +0.07 |
| Stop grade over 20 m | 0 | 0 | 0 |
| *Monte Carlo noise at 2,000 trials (RMSE)* | — | *0.0047* | *max 0.011* |

![Effect of each assumption against Monte Carlo noise](figures/physics_10c4a/assumption_sensitivity.png)

## 12. Findings

Severity is the effect on labels or on what users see:
- **high:** it can change a route's interpretation;
- **medium:** it shifts labels systematically by a few hundredths, or misstates a displayed
  value;
- **low:** it is below Monte Carlo noise, or is not displayed.

| ID | Finding | Class | Severity | Effect on labels and ML |
|---|---|---|---|---|
| V1 | Force balance, braking, lateral, combined, gradeability, hill start, snow coefficient | Verified calculation | — | none |
| V2 | Monte Carlo estimator, stated draws, seeding, Wilson intervals | Verified calculation | — | none |
| V3 | DSP-1 envelope, braking and restart; speeds independent of friction | Verified calculation | — | none |
| V4 | Surface melt, refreeze, drainage, water balance, nonnegativity, missing data, no leakage | Verified calculation | — | none |
| V5 | Label aggregation, eligibility, split separation; 52 rows bit-for-bit | Verified calculation | — | none |
| V6 | Section union, padding, distance classes, weighting | Verified calculation | — | none |
| B1 | Long-route `slowed_distance_ratio`: unweighted mean over padded sections | Implementation bug, **fixed** | medium | none on labels or ML; the app overstated the long-route slowed share (0.50 for 0.35) |
| B2 | `grade_window_m: 20` not passed to `route_dynamics` (10 m used) | Implementation bug, not fixed | low | 1 of 120 hill-start rates changed by −0.17; no route rate |
| B3 | Long-route `mean_local_speed_mps` from the first section only | Implementation bug, not fixed | low | not displayed; none |
| N1 | Lateral demand uses v²κ_h | Numerical approximation | low | +1% at 10% grade, +6.25% at 25%; conservative |
| N2 | Speed kinematics on horizontal distance | Numerical approximation | low | at most 3.1% at 25% |
| N3 | Implicit Euler surface temperature | Numerical approximation | low | within the first-order bound; 5 × 10⁻⁵ °C memory after 48 h |
| N4 | 2,000 trials | Numerical approximation | low | RMSE 0.0047; 1.6% of validation MSE |
| N5 | p95 and p05 order-statistic bias | Numerical approximation | low | −0.001 at 2,000 |
| N6 | 0.5 m DSP grid | Numerical approximation | negligible | 0.5 m in a 125 m stop |
| A1 | Static driven-axle share η, no load transfer; RWD = FWD | Unsupported physical assumption | medium | FWD climbs overstated 5–8% at 15–25%; η ± 0.1 moves route rate 0.04–0.05 (up to 0.25) |
| A2 | One friction percentile per trial for the whole route | Unsupported physical assumption | medium | route rate is the largest section rate; independent variation would raise long-route rates toward the sum |
| A3 | Unbanked curves | Unsupported physical assumption | low | conservative on superelevated curves |
| A4 | Friction independent of speed | Unsupported physical assumption | medium | non-conservative at higher speeds on wet and icy roads |
| A5 | Air temperature drives a slab with no longwave or ground flux | Unsupported physical assumption | **high** | no radiative frost or black ice; pavement never below air; bridges not distinct |
| A6 | No evaporation; the 0.5 mm film persists | Unsupported physical assumption | medium | more ice after any wetting; conservative |
| A7 | Compaction disabled in the 50k configuration | Unsupported physical assumption | medium | no packed snow in 50k; fresh-snow bands used throughout |
| A8 | Dry initial state 48 h before | Unsupported physical assumption | medium | 8.5% of histories end differently with 0.5 mm initial ice |
| C1 | Friction bands (nominal ±30%, uniform) | Missing empirical calibration | **high** | ±15% / ±45% bands: mean \|Δ\| 0.028 / 0.050 |
| C2 | Driver presets | Missing empirical calibration | **high** | mean \|Δ\| 0.07–0.10, up to 0.61 |
| C3 | Snow resistance coefficients | Missing empirical calibration | medium | ×2: +0.027 mean, up to 0.21 |
| C4 | Surface parameters (heat capacity, transfer, absorptivity, retention, drainage) | Missing empirical calibration | medium | not measured here |
| O1 | Speeds above 60 km/h, aerodynamic drag | Out-of-scope physical behaviour | low under dsp-1 | drag about 0.007 at 60 km/h |
| O2 | Salt and brine chemistry, traffic polishing, plow timing | Out-of-scope physical behaviour | high for real roads | none on synthetic labels |

## 13. Assumption inventory

| Area | Assumption | Source of value | Status |
|---|---|---|---|
| Vehicle | Rigid body, static axle share η (FWD/RWD 0.6, AWD/4WD 0.8) ± 0.1 | engineering judgement | uncalibrated |
| Vehicle | C_rr 0.012 ± 20% | Wong (2008) range for passenger tyres on paved road | plausible |
| Vehicle | No drag, no superelevation, no load transfer | design simplification | quantified in section 2 |
| Friction | Nominal μ per condition ± 30%, uniform, one percentile per trial | Wallman & Åström (2001) ranges | uncalibrated |
| Friction | Independent of speed and temperature within a condition | simplification | unsupported |
| Snow | k_f 0.02, k_p 0.015 per 10 cm, power 1 ± 20%, underbody 0.1 ± 30%, depth over 40 cm unresolved | Richmond (1995), qualitative | uncalibrated |
| Driver | DSP-1 presets: lateral g, acceleration, braking, creep speed | behavioural choice | uncalibrated |
| Speed | Starts at cruise; stops are exact edges; requested speeds ≤ 60 km/h | design | verified as implemented |
| Surface | Lumped slab C = 120 kJ/m²K, h = 16.7 W/m²K, absorptivity 0.55 | engineering judgement | uncalibrated |
| Surface | No longwave, ground flux, evaporation or salt effect; 0.5 mm retention | simplification | unsupported (section 6) |
| Surface | Dry start 48 h before; condition threshold 0.01 mm; compaction 0 in 50k | configuration | assumption |
| Weather | Hour-ending rates; precipitation total equals its components | data contract | verified |
| Labels | Exceedance = demand > capacity + 10⁻¹²; route = union of physical categories; partial exceedances excluded | definition | verified |
| Eligibility | Finite rate, at least 1,800 evaluable trials, at least 90% coverage | definition | verified |

## 14. Recommendations for the 50k dataset

1. **Keep it as it is.** It is numerically correct and reproducible, and no route label is
   affected by a bug.
2. **Document B2 in the dataset notes:** stop and hill-start grades use 10 m, not the configured
   20 m. Wire the window only in a new label version.
3. **Report Monte Carlo noise in evaluations.** On validation, the irreducible RMSE is about
   0.006. Report MSE minus the mean SE² next to raw MSE.
4. **Keep partial and unresolved rows out of the targets** (13,031 rows, 26%), as now.
   Unresolved rows have no evaluable trials, so the exclusion depends on input support, not on
   outcomes. Their share varies by stratum, from 6% (snow) to 31% (partial snow). Report
   metrics by stratum.
5. **Physical changes** for a later, versioned dataset, after calibration evidence is gathered:
   enable compaction, add longwave and ground heat flux, add grade load transfer and pass the
   stop-grade window. Each changes the label definition and needs a new version, not an edit.
6. **Evaluation sets.** If models approach an RMSE of 0.01, simulate them with 10,000 trials.
   Training can stay at 2,000.
7. **Sensitivity strata.** Add driver and friction-band variants as labelled strata, not hidden
   noise. Their effect is 4–20 times the Monte Carlo error.

## Reproduction

```bash
python scripts/physics/verify_physics_10c4a.py analytic   # likewise mc_exact, dsp, surface, consistency, segments
python scripts/physics/verify_physics_10c4a.py dataset --cache plan.pkl  # also mc, mc_summary, stop_window
python scripts/physics/verify_physics_10c4a.py plots
python -m pytest tests/test_physics_independent.py -q
```

The `dataset` and `mc` steps rebuild the 50k plan read-only. That takes about 30 s, and `--cache`
keeps it between runs. `mc` takes about 20 min on six workers.

## References

- AASHTO (2018). *A Policy on Geometric Design of Highways and Streets*, 7th ed. Braking
  distance and 3.4 m/s² deceleration.
- Brown, L. D., Cai, T. T. & DasGupta, A. (2001). Interval estimation for a binomial proportion.
  *Statistical Science* 16(2), 101–133.
- Crevier, L.-P. & Delage, Y. (2001). METRo: a new model for road-condition forecasting in
  Canada. *J. Appl. Meteor.* 40, 2026–2037.
- Gillespie, T. D. (1992). *Fundamentals of Vehicle Dynamics*. SAE R-114.
- Ketcham, S. A., Minsk, L. D., Blackburn, R. R. & Fleege, E. J. (1996). *Manual of Practice
  for an Effective Anti-icing Program*. FHWA-RD-95-202.
- Pacejka, H. B. (2012). *Tire and Vehicle Dynamics*, 3rd ed. Butterworth-Heinemann.
- Richmond, P. W. (1995). *Motion Resistance of Wheeled Vehicles in Snow*. CRREL Report 95-7.
- Solaimanian, M. & Kennedy, T. W. (1993). Predicting maximum pavement surface temperature
  using maximum air temperature and hourly solar radiation. *Transportation Research Record*
  1417, 1–11.
- Wallman, C.-G. & Åström, H. (2001). *Friction Measurement Methods and the Correlation between
  Road Friction and Traffic Safety*. VTI meddelande 911A.
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference.
  *JASA* 22, 209–212.
- Wong, J. Y. (2008). *Theory of Ground Vehicles*, 4th ed. Wiley.
