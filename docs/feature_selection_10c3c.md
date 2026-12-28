# Feature selection and route coverage (Phase 10C.3C)

This phase:
- reviews every model input and simulator input;
- tests removing eight candidates from the experimental schema;
- checks whether transmission affects any label;
- replaces the app's 50 km limit with sectioned analysis up to 500 km.

Labels are synthetic constraint-exceedance rates from the Monte Carlo simulator. They are not
accident probabilities.

Nothing frozen changed:
- the v1.0 release and its 84 inputs, `artifacts/models`, the production friction registry;
- the 50,000 dataset and its labels;
- the label definition and DSP-1 (typical driver).

The app still uses the frozen model. Reserved test labels were not read.

Outputs are in `data/experiments/feature_selection`:
- `inventory.csv`;
- `ablation_*.csv`;
- `weather_inputs.json`;
- `coverage_runs.jsonl`, `coverage_routes.csv`, `coverage_reasons.csv`.

Scripts: `scripts/models/feature_ablation.py` and `scripts/routes/route_coverage_10c3c.py`.

## Summary

- **Feature schema.** Removing all eight candidates (125 → 117 inputs) does not reduce accuracy.
  Every bootstrap interval for the change in error includes zero, except removing stop counts on
  uphill restarts, which improves error. Recommended for the experimental and 100k schema. The
  frozen v1.0 schema stays as it is.
- **Weather.** No weather variable is a direct ML input. Wind speed and solar radiation remain
  surface-reconstruction inputs. Gusts, wind direction and cloud cover are fetched but not used
  by any model, so there was nothing to remove.
- **Transmission** enters no constraint and no label. It stays a Manual/Automatic choice in the
  app. Manual drivers get a qualitative note about uphill starts on snow and ice. No penalty or
  coefficient was added.
- **Long routes.** Routes up to 500 km are analysed in 40 km sections, each at its own estimated
  arrival time. There are three modes: Full route, Mountain sections and Last mile (1, 3, 5 or
  10 km).
  - Analysis availability is now reported separately from ML applicability, in five classes by
    distance and share.
  - Uncovered sections are dashed on the map and never treated as zero risk.

## 1. Feature inventory

`inventory.csv` lists each of the 125 experimental inputs with:
- definition, units and source;
- whether it is a frozen-v1.0 input and whether it enters frozen applicability;
- missing share;
- most-correlated other input (Spearman);
- XGBoost gain importance, averaged over the 10C.3B seeds.

What each input affects:

| Role | Inputs |
|---|---|
| Physical simulation (labels) | grades, curvature, surface states, stops, vehicle and tire choice, requested speed |
| Surface reconstruction | air temperature, precipitation, wind speed, solar radiation, road material, maintenance |
| ML training | all 125 experimental inputs; frozen v1.0 uses 84 |
| Applicability | the frozen model's range checks (84 inputs) and its blocking conditions |
| Display only | elevation gain and loss, road names, posted limits, ownership, gusts, wind direction, cloud cover |

Findings:
- **71 of 125** inputs have gain importance below 0.001. Most are sparse indicators or
  surface-by-geometry interactions that the model splits on rarely.
- **Redundant pairs:**
  - `stop_sign_count` with `has_stop` (ρ 0.98);
  - `elevation_loss_m` with `max_downhill_grade_pct` (0.94);
  - `elevation_gain_m` with `max_climb_m` (0.85);
  - `total_abs_heading_change_deg` with average curvature (0.87).
- **Inconsistent between schemas:** frozen v1.0 uses `avg_road_width_m`, which the experimental
  schema dropped in 10C.3 because mapped widths are often right-of-way rather than carriageway. The
  frozen model still reports width-based limited confidence.
- **Unused fetches:** wind gusts, wind direction and cloud cover are retrieved and shown but enter
  neither the surface model nor any ML input (`weather_inputs.json`).
- **Never modelled:** tire tread depth, tire temperature, axle weight distribution and gear ratios
  are still excluded.

## 2. Ablations

Setup:
- XGBoost with dynamic interactions (`xgb_dyn`), with the same hyperparameters, splits and
  cohorts as 10C.3B;
- 50,000 rows, five seeds;
- one candidate removed at a time, then by group.

Candidate ranks by gain importance: net grade 32, gain 50, downhill stops 67, stop signs 73,
uphill stops 75, transmission 82, loss 99, turning 100.

MAE ×10⁴, mean of five seeds. Columns:
- **all:** all eligible validation rows;
- **fixed:** the fixed cohort;
- **uphill:** uphill restarts (stop on ≥ 6%);
- **steep:** ≥ 15% over 20 m;
- **unpaved:** real unpaved windows;
- **p95:** 95th-percentile absolute error on all rows;
- **sd:** seed-to-seed standard deviation on all rows.

| Variant | Inputs | all | fixed | uphill | steep | unpaved | p95 | sd |
|---|---|---|---|---|---|---|---|---|
| baseline | 125 | 226.6 | 231.3 | 262.6 | 286.1 | 321.2 | 993 | 2.9 |
| − net grade | 124 | 226.6 | 231.1 | 263.3 | 287.8 | 307.1 | 979 | 1.5 |
| − elevation gain | 124 | 226.3 | 230.9 | 259.8 | 287.7 | 317.9 | 986 | 1.5 |
| − elevation loss | 124 | 225.4 | 229.5 | 257.7 | 286.2 | 311.9 | 996 | 1.3 |
| − total turning angle | 124 | 225.6 | 229.7 | 256.2 | 284.8 | 313.1 | 996 | 1.8 |
| − stop counts (3) | 122 | 225.1 | 229.6 | 258.0 | 288.6 | 311.4 | 989 | 1.8 |
| − transmission | 124 | 226.1 | 229.8 | 260.2 | 288.1 | 305.8 | 991 | 2.1 |
| − terrain group | 122 | 226.3 | 230.9 | 259.7 | 288.3 | 296.3 | 976 | 2.0 |
| − geometry group | 121 | 225.5 | 229.7 | 256.7 | 284.2 | 297.4 | 995 | 2.0 |
| − all candidates | 117 | 225.5 | 228.8 | 261.9 | 283.3 | 295.3 | 972 | 1.8 |

Paired bootstrap over road groups, change against the baseline (×10⁴, 95% interval), all eligible
rows (562 groups):
- all candidates: −0.7 (−3.1 to 1.9);
- stop counts: −1.6 (−3.6 to 0.2);
- net grade: +0.7 (−1.4 to 3.0).

On uphill restarts (107 groups):
- stop counts: −5.6 (−10.9 to −0.3). This is the only interval that excludes zero, and it is an
  improvement.
- all candidates: +0.6 (−6.7 to 7.6).

Uphill restarts stay well represented after the counts go. The model keeps:
- `icy_stop_count` (rank 11), `snow_covered_stop_count`;
- `steep_uphill_icy_stop_count`, `steep_uphill_snow_stop_count`;
- `max_uphill_grade_at_stop_pct`.

Stop locations and the simulated restarts themselves are unchanged.

Cost and coverage:

| Variant | Fit (s) | Batch (ms / 1k rows) | Single row (ms) | Dev-route MAE | Route inputs in range | Route windows covered |
|---|---|---|---|---|---|---|
| baseline | 6.0 | 5.7 | 4.23 | 0.0386 | 86.5% | 4.24% |
| − all candidates | 5.0 | 5.1 | 3.84 | 0.0397 | 86.5% | 4.24% |

The development-route MAE rises by 0.0011, which is within the seed spread of that metric (0.0382
to 0.0397 across variants). Route coverage does not change, because none of the candidates
decides applicability.

**Decision.** Drop net grade, gain, loss, total turning angle, the three plain stop counts and
transmission from the experimental and 100k schema (117 inputs). Keep them where they serve other
roles:
- gain and loss stay in the frontend summary;
- stop locations stay in the simulator and in the stop-surface interactions;
- transmission stays a vehicle choice.

## 3. Transmission

- **Constraints.** No constraint, friction coefficient or force term reads transmission.
  `simulation/snow_resistance.py` only copies it into a vehicle configuration. Labels are
  therefore identical for manual and automatic.
- **Frozen v1.0.** It is a v1.0 input with gain rank 82. Any effect in v1.0 estimates is learned
  noise, not physics.
- **Experimental model.** Removing it changes error by +0.1 ×10⁴ (−1.6 to 2.0).
- **Uphill starts.** The real difficulty is holding and starting on a steep, slippery grade. The
  evidence for a validated coefficient is insufficient, so none was added. Choosing Manual in the
  planner shows: "Starting on a steep uphill, especially on snow or ice, takes careful clutch
  control with a manual. The simulator has no transmission physics, so this choice does not change
  any simulated limit."

## 4. Long-distance analysis

`pipeline/segmented.py`:
- **Routes up to 50 km** run as one analysis, as before.
- **Longer routes** are split into equal sections of at most 40 km, each with 1 km of padding.
- **Weather** is fetched for the trip's departure window. Each section reads surface and model
  states at its estimated arrival time (`analyze(..., eta=)`).
- **Merging.** Section results are stitched into one profile, road and surface record:
  - terrain, road and surface items are kept by midpoint in each section's core;
  - model windows are clipped to the core, so sections tile the route.
- **Model estimates** are computed per section and combined.
  - Route bounds (largest window to capped sum) are given only when every section is whole and
    nothing was skipped.
  - Otherwise a partial result reports the covered distance and the excluded sections.
- **Limits.** The 500 km limit and the job timeout (scaled by length) are the only route limits. A
  posted speed above the simulator's range no longer rejects a route. Posted limit, requested speed
  and simulated speed stay separate, and the 60 km/h simulation cap is unchanged.

Modes:
- **Full route:** every section gets the full analysis.
- **Mountain sections:** a 50 m 1/3″ 3DEP screen flags 1 km bins with:
  - |grade| ≥ 8%;
  - ≥ 120 m relief within 2 km;
  - a turn radius ≤ 60 m;
  - or position in the last 3 km.

  Flags grow by 1 km on each side, and gaps under 2 km close. Only the flagged stretches get the
  full analysis. The screen uses raw bare-earth samples, so dips under bridges flag a few extra
  bins. That only costs time. The displayed basic profile uses a 250 m median, so those dips do
  not appear as 30% grades.
- **Last mile:** only the final 1, 3, 5 or 10 km gets the full analysis.

Everything outside the analysed sections is **basic analysis only**: elevation and grade from
3DEP, and no road attributes, surface or model value. Closures and access restrictions are shown
wherever the analysed road data has them, with or without a model value.

Section classes, reported by distance and share with plain-language reasons:

| Class | Meaning |
|---|---|
| Model supported | full analysis, model inputs inside the training range |
| Limited confidence | full analysis, model value with a caveat (e.g. width unknown) |
| Outside model domain | full analysis, inputs outside the training range: no value |
| Insufficient data | full analysis, required inputs missing: no value |
| Basic analysis only | terrain only, in Mountain or Last-mile mode |

Reasons are rewritten from feature names to plain words, for example:
- "Tightest curve 10.4 m is below the trained range (15.1–495 m)."
- "Straighter road than any trained on (curves gentler than 495 m radius); outside the model's
  training range, which says nothing about how safe it is."

The technical message stays in the expandable diagnostics.

## 5. Frontend

- **Planner:**
  - a mode control (Full route / Mountain sections / Last mile with 1, 3, 5 or 10 km);
  - an expected section count for routes over 50 km;
  - the manual-transmission note.
- **Trip summary:**
  - steepest uphill and downhill grade;
  - longest stretch at ≥ 8%;
  - sharp curves (radius < 60 m);
  - the final kilometre: steepest grade, unpaved, private road, unknown maintenance;
  - a coverage notice whenever the full analysis or the model covers less than the whole route.
- **Data coverage section:**
  - a class bar with distance and share per class;
  - the uncovered sections with their reasons; tapping one shows it on the map.
- **Map:** a dashed overlay with a legend row marks stretches without a full analysis or a model
  value.
- **Model card:** shows plain reasons, with the technical message beneath.
- **Separation of claims.** Simulated exceedance stays visually separate from the surface
  estimates and is labelled "Not a crash probability"; nothing is phrased as safety advice.
- **Long-route performance.** Profile and road lookups use bisection, and segments scale to about
  200 per route.

## 6. Route coverage

`scripts/routes/route_coverage_10c3c.py` runs each cached development route in each mode in a fresh
process.
- **Model:** the frozen v1.0 model, for an SUV with AWD, all-season tires, automatic, 30 km/h.
- **Departure:** 2026-12-27 09:00 UTC.
- **Scenario shown:** the worst-status maintenance scenario, as the app's model card shows it.
- **Runs:** each case ran twice. "First" ran with the disk caches left by 10C.3B; section bounding
  boxes differ from 10C.3B's, so most road and terrain requests were new. "Repeat" ran with warm
  caches.
- **Not run in full:** Mount Snow and New York City were stopped by request once the other routes
  were done. Only Mount Snow's full-mode first run finished.

The USGS elevation service returned HTTP 502/504 for part of the session, which caused:
- Boston–Stowe full mode: 3 of 9 sections failed in the first run and 2 in the repeat;
- Boston–Stowe mountain mode: the screen failed outright in both runs.

Since then:
- a failed section is retried once;
- a section that still fails is labelled "analysis failed" rather than "basic analysis only";
- screen chunks that cannot be sampled are sent to the full analysis instead of failing the route.

These fixes have tests but were not rerun on Boston–Stowe.

**Full route** (first run):

| Route | km | Sections | Full analysis | Model value | Outside | Insufficient | Last 5 km with a value | First / repeat (s) | Peak MB |
|---|---|---|---|---|---|---|---|---|---|
| Boston urban | 5.8 | 1 | 100% | 67% | 33% | 0% | 62% | 8 / 5 | 421 |
| Stowe driveway | 19.1 | 1 | 100% | 80% | 20% | 0% | 24% | 16 / 9 | 512 |
| Boston–Stowe | 332.7 | 9 (3 failed) | 67% | 43% | 23% | 0% | 0% | 584 / 214 | 690 |
| Boston–Killington | 261.8 | 7 | 100% | 73% | 27% | 0% | 77% | 398 / 102 | 602 |
| Boston–Mount Snow | 224.2 | 6 | 100% | 81% | 15% | 3% | 62% | 499 / – | 590 |

**Model supported vs limited confidence.** All model values are *limited confidence*: the frozen
model always flags unknown carriageway width. None is "model supported".

**Outside distance on long routes** is mostly the frozen rule that rejects curves *gentler* than
495 m radius. This rule blocks distance only because the training roads were never that straight
(10C.3B audit). Sections citing it:
- Boston–Stowe: 76.0 of 77.9 km (51.3 km cite nothing else);
- Killington: 63.5 of 71.0 km (32.8 km);
- Mount Snow: 28.3 of 34.1 km (28.3 km).

**Other outside reasons:**
- tight junctions: radius 9–13 m, below the trained 15 m;
- climbs of 22–25% on the driveway and at Mount Snow;
- a 21.5% descent at km 6 of the shared Boston start, probably a tunnel ramp that the bare-earth
  DEM does not see;
- concrete paving;
- material unknown on 27–51% of a window, which is *insufficient data*.

A section reason is attached to a merged run of windows. In `coverage_reasons.csv`, the km
against each reason is that run's length, so the figures do not add up.

**Mountain sections and last mile** (first run; the last-mile column uses the mode's own length):

| Route | Mode | Full analysis | Model value | Last km with a value | First / repeat (s) | Peak MB |
|---|---|---|---|---|---|---|
| Boston urban | mountain | 83% | 49% | 57% (5 km) | 35 / 5 | 403 |
| Stowe driveway | mountain | 48% | 32% | 39% (5 km) | 65 / 5 | 481 |
| Boston–Killington | mountain | 30% in 16 sections | 16% | 70% (5 km) | 362 / 52 | 508 |
| Boston urban | last 1 km | 17% | 17% | 100% | 27* / – | 395 |
| Stowe driveway | last 1 km | 5% | 0% | 0% (24.8% climb) | 85 / 2 | 448 |
| Boston–Stowe | last 1 km | 0.3% | 0% | 0% (tight bend) | 55 / 3 | 440 |
| Boston–Killington | last 1 km | 0.4% | 0.4% | 100% | 17 / 3 | 442 |
| Boston urban | last 5 km | 87% | 53% | 62% | 5 / 5 | 420 |
| Stowe driveway | last 5 km | 26% | 10% | 40% | 26 / 3 | 460 |
| Boston–Stowe | last 5 km | 1.5% | 1.1% | 70% | 34 / 5 | 461 |
| Boston–Killington | last 5 km | 1.9% | 1.7% | 90% | 16 / 3 | 454 |

\* The first attempt failed when a data service did not respond; this is the second attempt.

Observations:
- **Mountain mode.** On Killington, mountain mode analysed 30% of the distance but was only 10%
  faster cold (362 s vs 398 s): it ran 16 short sections, each with its own weather and road
  requests. Warm, it took half the time (52 s vs 102 s).
- **Weather** is the largest stage in cold long runs (150–250 s of the total) because each section
  requests it again. Sharing one weather fetch across sections is the obvious next saving.
- **Last mile** costs 15–85 s cold and 2–5 s warm on any route length. It gives the destination
  approach directly. On the driveway and at Stowe that approach is outside the model domain, and
  the report says so instead of showing a value.
- **Memory** peaked at 690 MB (Boston–Stowe full, 9 sections), against under 1 GB in 10C.3B.

**Feature counts:**
- frozen v1.0: 84 inputs, unchanged, still used by the app;
- experimental model: 125 inputs, 117 recommended;
- simulator inputs: unchanged.

**Browser check.** Boston Common to Mount Snow (224 km), Mountain sections, desktop and mobile
(375 × 812). The offline demo runs unchanged, without the mode control. Screenshots are in
`docs/figures/route_coverage_10c3c/`:
- the mode control;
- the summary;
- the coverage section;
- a section focused on the map;
- mobile summary and coverage.

Two fixes came out of this check:
- A surface place inside a basic gap crashed the surface panel. Such places are now skipped.
- The surface shares counted samples, not distance, which overstated ice on sectioned routes.
  They are now distance-weighted, and the verdict reads "Road surface estimated on 25% of the
  route only".

## 7. Recommendations for 100k

**Final feature schema (experimental and 100k).** Use 117 inputs: the 125 of 10C.3B minus the
following, each removed only as a direct model input:
- net grade, elevation gain, elevation loss;
- total turning angle;
- stop-sign, uphill-stop and downhill-stop counts;
- transmission.

No weather variable is added. Wind and solar radiation keep their role in surface
reconstruction. Frozen v1.0 keeps its 84 inputs until a new versioned release.

**Sampling for 100k.** Keep the 50,000 rows and labels unchanged and add 50,000 rows. Weight the
new rows toward the strata that block coverage on the development routes (section 6):
1. **Tight junctions and driveways:** radius below 15 m and curvature above 0.066 1/m. These
   block the urban route and the driveway.
2. **Grades above 20%:** climbs on private driveways and descents on mountain roads.
3. **Destination approaches:** the last 1–3 km of real routes, including unpaved and private
   access roads with unknown maintenance.
4. **Uphill restarts on snow and ice**, at stops on ≥ 6% grades. They carry the largest errors
   among the stop strata.
5. **Straight, gently curved roads at simulated speeds of 60 km/h or less.** They close the
   "straighter than any trained on" side of the domain without simulating highway speeds.

Do not sample above 60 km/h until a separately versioned simulator has aerodynamic drag and
speed-dependent friction. Keep:
- the 50/50 real and synthetic split;
- the geography-grouped splits and fixed validation cohorts;
- the reserved test cells untouched.
