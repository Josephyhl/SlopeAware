# Dynamic-speed dataset and initial models (Phase 10C.3A)

This phase generates the first dataset labelled entirely by the dynamic-speed simulator of
[Phase 10C.2.3](dynamic_speed_10c23.md) and trains seven models on it. Labels are synthetic
constraint-exceedance rates from the Monte Carlo simulator. They are not accident probabilities
and have not been validated against real outcomes.

The frozen v1.0 release, `large_v1`, earlier datasets and the reserved test cells were not touched.
No constant-speed label was reused. The experimental models are kept apart from the release and
the app does not use them.

## Summary

- **Dataset.**
  - 20,000 configurations × 2,000 trials (40 million planned), half real and half synthetic.
  - 14,496 eligible, 4,392 unresolved, 1,106 partial, 6 failed.
  - Took 24 min on six workers, with 1.16 GB peak memory and 475 MiB on disk.
- **Expandable.** Rows do not depend on the dataset size.
  - A 50,000 or 100,000 configuration run reuses every existing row and screening decision and
    keeps the validation cohorts identical (tested).
- **Best model.** XGBoost `reg:logistic` with dynamic-speed interactions:
  - validation MAE 0.0290 (95% grouped CI 0.0268–0.0313), R² 0.976, against 0.0363 without the
    interactions;
  - on partial ice, MAE halves (0.035 against 0.070) and p99 error falls from 0.63 to 0.32;
  - on representative real validation every boosted model is within noise (0.022–0.023).
- **Development routes.**
  - On the five development routes, against matching dynamic Monte Carlo runs, the best models
    reach MAE 0.057 (CI 0.036–0.083).
  - The interactions do not help significantly there (−0.004, CI −0.013 to +0.005).
  - This is the weakest result. Errors concentrate on Kancamagus, Lincoln Gap and partial ice at
    Stowe.
- **Controlled 5% ice.** The dynamic simulator gives 1.00, as before.
  - XGBoost with interactions gives 0.90, plain XGBoost 0.71.
  - The best earlier experimental model gave 0.79, against a constant-speed reference.
- **Learning curves.** Validation MAE is still falling at 100% of the training data: 0.031 at
  75%, 0.029 at 100%; partial ice 0.039 to 0.036. Development-route error is flat within its wide
  interval.
- **50,000 configurations: justified, with one condition.** Build more real windows first; see
  section 7.

## 1. Frozen specification

`configs/dataset_v2_dynamic_20k.json`, output `data/datasets/v2_dynamic_20k`.

| Setting | Value |
|---|---|
| Speed profile | `dsp-1` (checked at start; a different version is refused) |
| Driver | typical: 0.30 g lateral, 1.2 m/s² acceleration, 2.5 m/s² braking |
| Primary grade window | 20 m. The 30 m columns are stored but are not model inputs |
| Friction registry | `unpaved-v2-evidence` |
| Local velocities and accelerations | from the speed profile, in every interval |
| Road width | excluded from predictive inputs (`ml.v2.DYNAMIC_DROPPED`) |
| Trials, eligibility | 2,000; at least 1,800 evaluable trials and 90% coverage |

## 2. Dataset

### Composition

| | Train | Validation |
|---|---|---|
| Synthetic roads × 5 configurations | 1,600 roads, 8,000 | 400 roads, 2,000 |
| Real-window configurations | 8,000 on 1,374 windows | 2,000 on 468 windows |
| Regions (sub-cells) | 252 | 49 |
| Cohorts | 5,294 ordinary (33.1%), 10,706 targeted | 2,008 representative, 1,992 stress |
| Eligible | 74.6% ordinary, 69.7% targeted | 79.2% representative, 74.7% stress |

- **Ordinary weather.** One third of training configurations use the ordinary weather mix with no
  screening, as the representative validation cohort does. The rest use the targeted mix.
- **Targeted strata.** Partial ice, thin ice near freezing, icy climbs, local ice, partial snow,
  freeze–thaw, cold snow, and a new **deep snow** stratum: heavy, prolonged or windy snowfall,
  no maintenance, screened for at least 8 cm.
- **New road stratum.** `uphill_stop`: 6–18% climbs with one or two stops, for restarts. It joins
  the 10C.2.3 driveway (15–30%, 5–15 m turns), urban junction and mountain access strata.

**Screening.** Rows that exhaust six attempts keep their first draw and are flagged.

| Stratum | First draw | Accepted |
|---|---|---|
| deep snow | 75% | 100% |
| local ice | 40% | 94% |
| partial ice | 29% | 89% |
| partial snow | 28% | 83% |
| icy climb | 48% | 80% |
| thin ice | 23% | 79% |

**Eligibility by road.**

| Source | Stratum | Eligible |
|---|---|---|
| Real | main | 93% |
| Real | rural | 75% |
| Real | residential | 68% |
| Real | private | 50% |
| Synthetic | uphill stop | 84% |
| Synthetic | general | 81% |
| Synthetic | climb | 81% |
| Synthetic | urban junction | 81% |
| Synthetic | junction | 76% |
| Synthetic | long climb | 71% |
| Synthetic | mountain access | 70% |
| Synthetic | driveway | 56% |
| Synthetic | gravel | 26% |

Most unresolved rows are gravel or dirt under snow or ice, which the evidence registry does not
cover. Unresolved and partial rows are kept in the dataset and excluded from training and scoring.

**Failures.** All 6 failed rows are on one real window (`r00854`) whose OSM lane count is 0. This
is an input-data defect in the window inventory and is not related to the simulator.

**Labels** (eligible rows):
- mean 0.372; 38% zero, 24% above 0.75;
- mean by cohort: ordinary 0.31, targeted 0.41, representative 0.32, stress 0.39.

### Isolation and expansion

- **Isolation.**
  - Real windows keep their cell split. A region or corridor appears in only one split, and
    the plan checks this on every build.
  - Development cells and the 31 reserved test cells supply no windows, and no test label is read.
  - Synthetic validation roads come from a separate seed stream.
- **Expansion** (`dataset.v2.make_plan_expandable`):
  - **Fixed validation.** Validation roads and configurations are set by `validation` in the
    config.
  - **Training rows.** Training rows come from `train` and draw from per-row seeds:
    - strata are balanced in blocks of 100 roads;
    - real configurations cycle through a fixed permutation of the training windows.
  - **Fingerprint.** The batch fingerprint excludes the training counts. A larger config with
    `reuse: ["data/datasets/v2_dynamic_20k"]` recovers every existing batch and screening
    decision and computes only new rows.
  - **Check.** Smoke tested at 290 → 340 configurations: the 290 existing labels were identical
    and only the 50 new rows were computed.

## 3. Models

All models use the same 125 inputs and fixed hyperparameters, with no tuning. Preprocessing
(median imputation with missing indicators, one-hot categories, scaling for ridge) sits inside
each pipeline and is fitted on training rows only. Training uses 11,416 eligible rows.

| Model | Settings |
|---|---|
| Dummy | training mean |
| Ridge | α = 1, standardised inputs |
| Random forest | 300 trees, min leaf 2, 33% of features per split |
| XGBoost | `reg:logistic`, the v1.0 hyperparameters |
| XGBoost + dynamic interactions | as above, plus lateral and combined demand at the local speed on icy and snowy intervals (4 inputs) |
| LightGBM | cross-entropy, 800 trees, learning rate 0.03, 63 leaves |
| CatBoost | RMSE, 1,500 iterations, depth 8 (its regressor has no cross-entropy loss), clipped to [0, 1] |

**Inputs.** Every model uses:
- the v1.0 inputs without width;
- the refined local surface features;
- 20 m grade and genuine-turn geometry;
- the kinematic summary (local speeds, slowed share, acceleration, braking and lateral demand).

The interactions use geometry, the speed profile and the reconstructed surface only, never
sampled friction or simulator output, and are computed by the same function live inference uses.
Training took 0–20 s per model; the whole stage took 106 s with a peak of 854 MB.

## 4. Validation results

Validation set: 3,080 eligible rows. Grouped bootstrap: 1,000 resamples by region for real rows
and by road for synthetic rows.

![Model comparison](figures/v2_dynamic_20k/model_comparison.png)

| Model | MAE | RMSE | R² | P95 | P99 | High-target underestimation | Errors > 0.25 |
|---|---|---|---|---|---|---|---|
| Dummy | 0.356 | 0.391 | −0.01 | 0.62 | 0.62 | 0.446 | 2,351 |
| Ridge | 0.138 | 0.191 | 0.760 | 0.40 | 0.52 | 0.163 | 604 |
| Random forest | 0.069 | 0.116 | 0.912 | 0.26 | 0.41 | 0.084 | 175 |
| XGBoost | 0.036 | 0.077 | 0.961 | 0.15 | 0.31 | 0.030 | 57 |
| **XGBoost + interactions** | **0.029** | **0.060** | **0.976** | **0.12** | **0.25** | **0.022** | **30** |
| LightGBM | 0.035 | 0.075 | 0.963 | 0.15 | 0.31 | 0.030 | 53 |
| CatBoost | 0.049 | 0.087 | 0.950 | 0.19 | 0.34 | 0.055 | 83 |

High-target underestimation is the mean shortfall on rows whose target is at least 0.5.

**By cohort**, MAE with the 95% grouped interval:

| Cohort | XGBoost | XGBoost + interactions | LightGBM | Interactions − XGBoost |
|---|---|---|---|---|
| Representative, real (827) | 0.023 | 0.023 | 0.023 | −0.001 (−0.002, +0.001) |
| Stress, real (781) | 0.045 | 0.029 | 0.044 | −0.016 (−0.022, −0.010) |
| Representative, synthetic (764) | 0.031 | 0.031 | 0.031 | 0.000 (−0.002, +0.002) |
| Stress, synthetic (708) | 0.048 | 0.034 | 0.045 | −0.013 (−0.019, −0.009) |

**Five seeds** (mean ± sd of MAE):

| Set | XGBoost | XGBoost + interactions | LightGBM |
|---|---|---|---|
| All validation | 0.0365 ± 0.0003 | 0.0290 ± 0.0001 | 0.0351 ± 0.0002 |
| Partial ice | 0.0719 ± 0.0013 | 0.0359 ± 0.0006 | 0.0664 ± 0.0008 |
| Tight junction (radius ≤ 15 m) | 0.0417 ± 0.0006 | 0.0322 ± 0.0003 | 0.0402 ± 0.0004 |
| Steep (≥ 15% over 20 m) | 0.0419 ± 0.0009 | 0.0375 ± 0.0008 | 0.0382 ± 0.0005 |
| Uphill restart (stop on ≥ 6%) | 0.0369 ± 0.0005 | 0.0313 ± 0.0006 | 0.0338 ± 0.0004 |
| Development windows | 0.0583 ± 0.0033 | 0.0560 ± 0.0018 | 0.0556 ± 0.0011 |

**Physical subsets** (seed 0):

![Errors on physical subsets](figures/v2_dynamic_20k/subset_errors.png)

| Subset | Rows | MAE, XGBoost → + interactions | P99 | Errors > 0.25 |
|---|---|---|---|---|
| Partial ice | 507 | 0.070 → 0.035 | 0.63 → 0.32 | 28 → 7 |
| Ice under 10% | 228 | 0.079 → 0.037 | 0.74 → 0.29 | 15 → 3 |
| Tight junction | 1,009 | 0.041 → 0.032 | 0.37 → 0.27 | 21 → 12 |
| Steep, 20 m | 455 | 0.043 → 0.038 | 0.30 → 0.25 | 6 → 5 |
| Driveway stratum | 179 | 0.035 → 0.032 | 0.18 → 0.19 | 0 → 0 |
| Uphill restart | 388 | 0.036 → 0.031 | 0.24 → 0.22 | 4 → 2 |
| Deep snow | 507 | 0.046 → 0.049 | 0.27 → 0.33 | 9 → 8 |

Deep snow is the one subset where the interactions slightly hurt, and LightGBM and XGBoost tie.

**Coverage.** 99.1% of validation rows lie within the training range of every input: 98.8% of
representative real rows and 100% of steep, driveway and restart rows.

**Geography.** On the 15 validation parent cells, the interaction model's per-cell MAE ranges from
0.013 to 0.036 (median 0.024), against 0.017 to 0.049 without the interactions. No cell is worse
than 0.036.

## 5. Development routes

**Method.**
- The 1,260 Phase 10A windows (5 routes × scenarios × 7 vehicles) were re-simulated with the
  frozen specification, using the same seeds and window physics as Phase 10B.
- 725 are eligible (57.5%), the same count as under constant speed.
- Model inputs use the live `window_kinematics` function.
- 96.6% of eligible windows are within every model's training range.

| Model | MAE (95% CI, 29 window groups) | P99 | High-target underestimation | Errors > 0.25 | Bias |
|---|---|---|---|---|---|
| XGBoost | 0.062 (0.041–0.085) | 0.39 | 0.119 | 50 | −0.039 |
| XGBoost + interactions | 0.057 (0.037–0.083) | 0.42 | 0.109 | 47 | −0.030 |
| LightGBM | 0.057 (0.036–0.082) | 0.47 | 0.116 | 40 | −0.036 |
| CatBoost | 0.074 (0.050–0.101) | 0.45 | 0.160 | 65 | −0.045 |
| Random forest | 0.094 (0.064–0.124) | 0.49 | 0.201 | 84 | −0.048 |

**By route**, MAE of XGBoost with interactions:

| Route | All windows | Partial ice |
|---|---|---|
| Boston | 0.000 | – |
| Stowe | 0.024 | 0.138 |
| App Gap | 0.040 | 0.021 |
| Lincoln Gap | 0.081 | – |
| Kancamagus | 0.092 | 0.089 |

**Findings.**
- Every model underestimates on these routes: the bias is negative throughout.
- Partial ice on the development routes (MAE 0.086) is much harder than on validation (0.035).
- The development-route constant-speed results from Phase 10C.2.1 used another reference and
  another label definition, so they are not comparable.

## 6. Controlled 5% ice

The controlled grid of Phase 10C.1 was re-simulated with the dynamic simulator. Its base case is
an 80 m curve at 30 km/h, where the typical driver does not slow (0.09 g). The reference is
therefore unchanged: ice on 5% of the road, centred on the curve, gives 1.00.

![Controlled ice coverage](figures/v2_dynamic_20k/controlled_ice.png)

| Ice on the curve | Simulator | XGBoost | + interactions | LightGBM | CatBoost | Random forest |
|---|---|---|---|---|---|---|
| 0% | 0.00 | 0.00 | 0.00 | 0.00 | 0.01 | 0.00 |
| 5% | 1.00 | 0.71 | 0.90 | 0.76 | 0.49 | 0.47 |
| 25% | 1.00 | 0.72 | 0.91 | 0.78 | 0.54 | 0.49 |
| 100% | 1.00 | 0.76 | 0.91 | 0.81 | 0.61 | 0.52 |

Ice on a flat 80 m curve (simulator 0.54) shows the same pattern: 0.62 with the interactions,
against 0.13 for XGBoost and LightGBM.

## 7. Learning curves and expansion

**Method.** XGBoost with interactions, trained on nested subsets of training roads and windows,
three repeats. Validation is unchanged throughout.

![Learning curves](figures/v2_dynamic_20k/learning_curves.png)

| Training share (rows) | All validation | Representative real | Stress real | Partial ice | Development windows |
|---|---|---|---|---|---|
| 25% (2,838) | 0.044 | 0.032 | 0.043 | 0.058 | 0.068 |
| 50% (5,682) | 0.035 | 0.027 | 0.036 | 0.045 | 0.063 |
| 75% (8,587) | 0.031 | 0.024 | 0.031 | 0.039 | 0.053 |
| 100% (11,416) | 0.029 | 0.023 | 0.029 | 0.036 | 0.056 |

- Validation error falls by 6–8% from 75% to 100% on every cohort, so more data still helps.
- Development-route error does not improve beyond 75%, and its intervals (about ±0.025) are
  wider than any change.

**Is 50,000 justified?** Yes for the validation cohorts. For real routes, more of the same windows
is unlikely to help:
- At 50,000 with a 50% real share, each of the 1,374 training windows would carry about 17
  configurations, against 5.8 now.
- The development-route errors point to geography and partial ice, not configuration count.

**Recommendation.** Before expanding:
1. Build more real training windows, or keep the real share at 8,000 and add synthetic rows.
2. Fix the zero-lane window.

**Estimated cost of 50,000**, from measured throughput (18.1 configurations/s in Monte Carlo,
screening 5.6 min per 20,000):

| Item | Estimate |
|---|---|
| New rows | 30,000 |
| Runtime | About 28 min of Monte Carlo plus about 8 min of screening on six workers, plus the time to build new real windows if done |
| Memory | About 1.2 GB peak across workers; batches stream to disk |
| Storage | About 1.2 GB in total for the 50k folder, or about 0.7 GB new if the 20k batches are reused in place |

## 8. Measured cost of this phase

| Stage | Wall time | Peak memory |
|---|---|---|
| Smoke test (290 configurations) | 22 s | 1.1 GB |
| Screening (9,111 configurations, up to 6 attempts) | 5.6 min | |
| Monte Carlo (20,000 configurations) | 18.4 min (18.1 /s) | 1.16 GB across workers; parent 258 MB |
| Writing the tables | 10 s | |
| Reference simulations (1,315), on 2 extra workers | 6.4 min | |
| Model training, five-seed repeats, evaluation | 106 s | 854 MB |
| Learning curves (12 fits) | 41 s | 793 MB |

**Storage.**
- Dataset: 475 MiB, of which 123 MiB are final tables and the rest batch checkpoints.
- Experimental models: 129 MiB (`data/models/v2_dynamic_20k`, mostly the random forest).
- Metrics: 0.6 MiB (`data/experiments/v2_dynamic_20k`).

## Files

- **Generator.** `dataset/v2.py`: expandable plan, per-row screening cache, deep-snow and
  uphill-stop strata.
- **Configs.** `configs/dataset_v2_dynamic_20k.json`; `configs/dataset_v2_dynamic_smoke.json`.
- **Experiment.** `scripts/models/dynamic_training.py`, with the stages `references`, `models`, `curves`,
  `summary` and `plots`.
- **Tests.** `tests/test_dataset_v2.py::test_expandable_plan_keeps_rows_and_validation`.

## Limitations

- **Labels.** They come from one assumed driver, uncalibrated, who does not slow for ice or snow.
- **Unpaved roads.** Evidence-only friction leaves 74% of synthetic gravel unresolved, so unpaved
  roads are under-represented among eligible rows.
- **Development routes.** Only 29 window groups, so their intervals are wide.
- **Not done.** No hyperparameter search. No model was promoted, and the app still uses v1.0.
