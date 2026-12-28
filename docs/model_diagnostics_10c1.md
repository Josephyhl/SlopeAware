# Phase 10C.1: why the frozen model generalises poorly to real routes

On held-out synthetic roads, research model v1.0 has an MAE of 0.024. On the windows of the five
Phase 10A routes it is 0.081 against the simulator, and its route bounds contained the full-route
simulation in 46% of cases. This report separates implementation errors from distribution shift,
isolates the causes with controlled experiments, and proposes a second dataset. Nothing was
retrained, no frozen artifact was changed, and only `labels_train.csv` was read. Every number below
compares the model with the simulator, not with real driving.

```sh
python scripts/models/model_diagnostics.py      # about 3 min after a one-off 45 s replay; tables in
                                         # data/processed/diagnostics/, figures in docs/figures/diagnostics/
```

Figures: [percentiles](figures/diagnostics/audit_percentiles.png),
[novelty](figures/diagnostics/audit_novelty.png), [curvature parity](figures/diagnostics/parity_curvature.png),
[window errors](figures/diagnostics/errors_scatter.png),
[controlled experiments](figures/diagnostics/errors_controlled.png),
[route bounds](figures/diagnostics/aggregation_bounds.png), [simulator fallback](figures/diagnostics/fallback.png).

## Summary

1. **No new implementation error.** The feature extractor, surface parameters, maintenance
   conventions and units are the training ones. Window length and placement move the largest
   window value by at most 0.033. The two real errors were found and fixed in Phase 10B: windows
   of exactly 2,000 m, and a sub-metre final step that turned a 25 m bend into a 3.4 m one.
2. **The errors come from a sparse part of the training distribution.** The worst windows are long
   (median 1.8 km, 89th training percentile) and have no stops. They climb 4–8% on thin ice
   (0.4–0.6 mm) at or just below 0 °C, often with ice on only part of the length. Ice with the
   surface at −1 °C or warmer covers 8.5% of training roads but 42% of real windows. Partial ice
   in that band covers 0.8% against 17%. Only 39 of 17,125 training roads are icy, gentle,
   moderately graded and stop-free.
3. **The model misses the "worst stretch" physics.** In each trial the simulator samples one set
   of tire and vehicle parameters for the whole road, so a single icy uphill stretch decides the
   outcome. On a training-style road with 5% of its length iced, the simulator gives 1.00 and the
   model 0.07. Window-wide averages hide that stretch. This is a representation limit, not a bug.
4. **Route bounds fail because of window errors, not the aggregation rule.** The full-route
   simulation equals the largest simulated window (mean difference 0.004). Taking the maximum of
   model windows selects their positive errors (bias +0.066), and the upper bound is nearly always
   100%. Assuming independent windows would be worse (+0.17).
5. **Direct simulation is reproducible and fast enough for one vehicle** (2 s per route at 2,000
   trials). But three of the five full routes cannot be resolved at all: 27–38 m of unknown
   material at the ends, or unsupported compacted gravel. A hybrid is possible only with an
   explicit policy for such gaps.
6. Live mode no longer presents bounds as route intervals (see the last section).

## 1. Training distribution audit

78 numeric inputs were compared between the 17,125 eligible training rows and the 180 real window
rows (36 windows × 5 maintenance scenarios). The full table is
`audit_features.csv`; the percentile plot is `docs/figures/diagnostics/audit_percentiles.png`.

| Shift | Training | Real windows |
|---|---|---|
| Inputs with a value beyond the training range | | 7 of 78 (turn radius, curvature, width, grades on ice and snow, grades) |
| Inputs in the outer 1% tails | | 15 |
| `total_distance_m` median | 1,081 m | 1,795 m |
| Roads with a stop sign | 85% | about 11% |
| Left / right turn count median | 1 / 1 | 3 / 3 |
| More than 6 turns | 9.4% | 50% |
| Width missing (median imputed) | 0% | 89% |
| Ice with surface ≥ −1 °C | 8.5% | 41.7% |
| Partial ice with surface ≥ −1 °C | 0.8% | 16.7% |
| Partial ice | 7.5% | 19.4% |
| Grade on ice ≥ 4% | 32.5% | 52.8% |
| Turn radius < 15 m (junctions) | 0% | 11.1% |
| Width > 8 m | 0% | 5.6% |
| Unpaved length | 16.9% | 8.3% |

**Joint coverage.** Measured as distance to the nearest training road in a scaled input space,
the median real window sits at the 81st percentile of training-to-training distances. 17% sit
beyond the 99th percentile (`audit_novelty.csv`): 15 Lincoln Gap, 10 Boston and 5 App Gap rows,
mostly windows already rejected by the applicability rules for curvature, grade or material. The icy windows
look ordinary one input at a time and are novel only in combination.

**Route context** (`audit_routes.csv`).
- **Speed:** posted limits exceed 40 km/h on 81–100% of each route, but the model only knows
  steady speeds of 5–40 km/h.
- **Junctions:** at 30 km/h, a 10 m junction radius demands 6.7–7.0 m/s² of lateral acceleration,
  which no winter surface supports. Real drivers slow down there; the simulator and the model hold
  speed.
- **Untrained material:** Lincoln Gap has 26% compacted gravel.
- **Signals:** Boston has 13 traffic signals, which no training road had.

## 2. Feature parity

| Check | Result |
|---|---|
| Extractor, `pilot_inputs`, column order | Same code path (`dataset.features.extract`); enforced by tests |
| Surface model | Same parameters (no compaction, 10 min steps, 48 h from a dry start); plowing simulated, not only flagged |
| Maintenance conventions | "None" and "plowed K h" observations match `sampling.surface_profile` |
| Units | No input differs by a unit factor; real medians lie inside the training 1st–99th percentiles except length and turn counts |
| Short final step | 2 real routes ended with a step under 1 m; fixed in 10B (`window_index`). Live App Gap last window: radius 3.4 → 25.6 m, heading 5,146° → 684° |
| Window boundaries | Lengths 1.0/1.5/1.95 km × 3 offsets: largest model window moves ≤ 0.033, simulated ≤ 0.037 (`aggregation_sensitivity.csv`) |

**Geometry representation** (`parity_geometry.csv`, `parity_curvature.png`). Training roads are
exact arcs; real roads are OSM polylines that are resampled every 5 m and smoothed over 10 m.
Synthetic 90° arcs were passed through that path with vertices every 10, 20 and 40 m. Real routes
have a median of 17–23 m between vertices in curves (Boston 7 m), and 43–75 m at the 90th
percentile.

| True radius | Seen with 20 m vertices | Seen with 40 m vertices | Model, exact → 40 m vertices |
|---|---|---|---|
| 15 m | 18 m | 25 m | 0.99 → 0.98 |
| 50 m | 46 m | 33 m | 0.94 → 0.98 |
| 150 m | 142 m | 94 m | 0.27 → 0.65 |
| 300 m | 298 m | 200 m | 0.25 → 0.25 |

At typical spacing the radius is within 10%. Sparse vertices invent tighter curves and the model
reacts to them as it should; this is input noise that the simulator would see too, not a
disagreement between them. The
same roads show the model below the simulator even with exact training geometry (straight icy
climb: 0.13 against 0.46). Geometry is not the main cause. Smoothing sensitivity is still
material: across 5, 10 and 15 m smoothing the window value moves by more than 0.05 in 26% of real
window-scenarios, by 0.22 at the 95th percentile and by up to 0.31, mostly on Kancamagus hairpins.

## 3. Large-error investigation

All 700 in-domain window runs (`errors_by_factor.csv`, `errors_scatter.png`):

| Factor | MAE | Bias | Runs off by ≥ 0.25 |
|---|---|---|---|
| No ice | 0.001 | +0.001 | 0 of 250 |
| Full ice | 0.115 | −0.023 | 40 of 300 |
| Partial ice | 0.143 | −0.121 | 35 of 150 |
| Partial ice, surface above 0.5 °C | 0.248 | −0.190 | 15 of 25 |
| Grade 4–8% | 0.102 | −0.063 | 65 of 350 |
| Straight or radius > 150 m | 0.102 | −0.092 | 50 of 300 |
| All-season sedan | 0.111 | −0.089 | 45 of 280 |
| Studded 4WD pickup | 0.030 | +0.024 | 5 of 140 |
| Maintenance scenario | 0.078–0.084 | about −0.035 | 15 each |

The maintenance scenario hardly matters: these windows were iced by refrozen rain water and
plowing does not remove ice. The 75 large disagreements fall in 15 window-vehicle pairs. In 13 the
model is too low and the simulator's events are uphill **traction** failures; in App Gap window 2
they are also cornering failures. In the other 2 the model is too high: the studded pickup on Kancamagus
window 8 and the winter-tire SUV on window 9 (0.69 against 0.24 on average); straight geometry
removes most of that gap, so it is curvature-driven.

**Swaps on those windows** (`errors_swaps.csv`; mean over the 13 underestimated pairs, no
maintenance):

| Change | Model | Simulator | Gap |
|---|---|---|---|
| As observed | 0.26 | 0.62 | −0.36 |
| Straight geometry | 0.21 | 0.57 | −0.36 |
| Flat profile | 0.02 | 0.09 | −0.07 |
| Partial ice made full | 0.52 | 0.66 | −0.14 |
| Ice at −6 °C, dry | 0.48 | 0.62 | −0.14 |
| 20 km/h | 0.25 | 0.58 | −0.33 |
| Winter tires | 0.06 | 0.02 | +0.04 |

Grade on ice drives the gap, curvature does not, and the model under-reacts to partial ice. The
nearest training roads with the same tire and speed have labels close to the model's values (mean
difference 0.15, label SD 0.37), much closer than the simulator's (0.27). The model is faithful to
a sparse, noisy neighbourhood.

**Controlled single-factor experiments** (`errors_controlled.csv`, `errors_controlled.png`). The
road is training-style: 1 km, exact geometry, constant grade. The ice is the real Kancamagus
state (0.64 mm at −2.65 °C). Base case: full ice, 5% grade, 80 m curve, all-season sedan at
30 km/h. Model / simulator:

| Factor | Levels → model / simulator |
|---|---|
| Ice coverage over the curve | 0%: 0.00/0.00 · 5%: **0.07/1.00** · 10%: 0.39/1.00 · 25%: 0.64/1.00 · 100%: 0.69/1.00 |
| 25% ice placed on the curve vs the straight (5% grade) | 0.64/1.00 vs 0.23/0.46 |
| The same on a flat road | 0.33/0.53 vs 0.04/0.00 |
| Fully icy straight climb, grade 0/6/12% | 0.00/0.00 · **0.40/0.75** · 0.98/1.00 |
| Fully icy straight 5% climb, 0–4 stops | 0.13–0.14 / 0.46–0.49 (stops change neither) |
| Surface temperature −10 → 0 °C | 0.73→0.72 / 0.93→1.00 |
| Freeze–thaw: 0.2–0.4 mm water on the ice at 0 °C | 0.36 / 0.50–0.51 |
| Radius straight/300/150/80/50/30 m | 0.13/0.25/0.27/0.69/0.94/0.98 vs 0.48/0.55/0.70/1.00/1.00/1.00 |
| Speed 10/20/30/40 km/h | 0.28/0.38/0.69/0.86 vs 0.49/0.64/1.00/1.00 |

The model follows every direction correctly, including where the ice sits, but at the wrong level.
On a straight icy climb it needs about twice the grade the simulator needs (12% against 6%)
before predicting failure, and much tighter curves (50 m against 80 m). It treats small icy fractions as nearly harmless, and it expects lower speeds to help
even where the simulator's failure is steady-state traction, which does not depend on speed.

## 4. Route aggregation

For each trial, the simulator draws tire friction, traction utilisation, rolling resistance and
snow parameters once for the whole road (`risk.monte_carlo`, one shared stream). The event is any
exceedance anywhere. Window events are therefore almost comonotone, so the route rate is close to
the largest window rate, not to independence or the sum.

| 50 resolvable full-route runs (App Gap, Kancamagus) | Value |
|---|---|
| Full route minus largest simulated window | mean +0.004, max +0.039 (Monte Carlo SE ≈ 0.011) |
| Full route minus independence (1 − ∏(1 − p)) | mean −0.171 |
| Position inside the simulated-window bounds | median 0.4% of the way from lower to upper |
| Coverage, simulated-window bounds (±0.05 / ±2 SE) | 100% / 96% |
| Coverage, model-window bounds (exact / ±0.05 / ±0.115 / ±0.25) | 38% / 46% / 82% / 90% |
| Misses | all 31 have the model's largest window above the full-route value |
| Largest model window vs full route | MAE 0.081, bias +0.066 |
| Same window largest in model and simulator | 54% |
| Mean width of model bounds | 0.22; the capped-sum upper bound is 100% in 45 of 50 runs |

The max/sum construction is valid for exact window values, and the event definitions match. Window
cuts change little. Coverage is lost because each window carries a model error of about 0.08, the
maximum picks the most overestimated window (window bias is −0.035, but the bias of the maximum is
+0.066), and the bounds include no model error. Adding the synthetic test p95 (±0.115) would give
82%, which is still not a validated interval, and it was tuned on development routes only.

## 5. Simulator fallback

Full-route Monte Carlo on the five routes; 3 vehicles × 5 seeds at each trial count, one core per
run, 4 workers (`fallback_runs.csv`, `fallback_variability.csv`, `fallback.png`).

| Trials | Median s per route | Seed-to-seed SD (median / max) | Binomial SE |
|---|---|---|---|
| 500 | 0.69 | 0.022 / 0.025 | ≈ 0.022 |
| 1,000 | 1.11 | 0.016 / 0.026 | ≈ 0.016 |
| 2,000 | 1.98 | 0.011 / 0.019 | ≈ 0.011 |

- **Reproducibility.** Identical seeds give identical rates, across processes as well.
- **Memory.** Python allocations peak at about 95 MB per run whatever the trial count; 1.8 GB for
  the process tree with four workers.
- **Resolvability.** Only App Gap and Kancamagus could be resolved. Stowe and Boston contain 27.5 m
  and 37.5 m of unknown material at the route ends; Lincoln Gap has 532 m of compacted gravel with
  no friction parameters. One unresolved section makes the whole route unresolved.
- **Hybrid option.** In domain, the simulator could evaluate every window (700/700). Outside the
  domain, it could not evaluate the junction-curvature windows (100 runs) or the compacted-gravel
  windows (75 runs). It could evaluate the windows over 20% grade (25 runs). Road width is not a
  simulator input, so a wide road does not limit the simulator.
- **Hybrid cost.** For one vehicle and five scenarios a route takes about 10 core-seconds, roughly
  3 s on four workers. The 16-vehicle comparison would take 160 core-seconds at 2,000 trials, or
  about 15 s on four workers at 500 trials.
- **Where it should not be used.** Even when it runs, the steady-speed simulator should not
  evaluate junctions: 30 km/h through a 10 m turn is not how anyone drives. Direct simulation is
  practical only where every section has supported physics and the steady-speed assumption is
  credible.

## 6. Dataset V2

The full design is in [dataset_v2_design.md](dataset_v2_design.md): 100,000 configurations, half
synthetic and half real road windows with simulated weather, targeted at the shifts above. Splits
are by geographic region, and the Phase 10A routes are held out as development data. It would
take about 1.5–2 h on 6 workers, 2–3 GB peak memory with streamed batches, and about 2 GB on disk.

## Recommendations, in priority order

1. **Keep route bounds out of the headline (done).** Live mode shows the largest window value,
   marked diagnostic and with the measured simulator disagreement. Bounds sit in a collapsed
   section. Vehicle comparison stays, with the ordering agreement shown (96.5% of window pairs).
2. **Add worst-stretch inputs before retraining**, computed from the existing surface profile:
   - grade over the steepest 50 m on ice or snow;
   - icy uphill length above a grade threshold;
   - minimum temperature, and water, on the icy part;
   - lateral demand v²κ on ice;
   - stop-free icy length.
   Window-wide averages are what hide the 5% icy stretch.
3. **Generate Dataset V2** with targeted coverage: thin ice near 0 °C, partial ice of 5–50% placed
   on grades and curves, stop-free long roads, many turns, real polylines with the same smoothing
   used at inference, speeds up to 90 km/h, widths up to 15 m, and labels for multi-window roads
   to calibrate aggregation.
4. **Validate route-level output on geographically independent real windows** before showing any
   interval. The candidate estimator is the largest window value plus a calibrated error band;
   independence and sum are ruled out by Section 4.
5. **Hybrid simulation as an opt-in for one vehicle**, only where every section is supported and
   there is no junction or signal. Unknown material shorter than 50 m at a route end should be
   disclosed and excluded, never filled.
6. **Speed profiles** (deceleration for curves, junctions and stops) belong in the simulator before
   junctions or posted-speed travel can be evaluated. This changes physical assumptions and is out
   of scope here.
