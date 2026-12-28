# Reliability and generalisation of the V2 surrogate (Phase 10C.4B)

Phase 10C.4A showed that the simulator computes its labels correctly under its stated
assumptions. This phase asks how faithfully the experimental V2 model reproduces those labels,
where it fails, and whether failures can be seen in advance.

Everything here is measured against the **DSP-1 simulator**, not against real driving:
- labels are synthetic constraint-exceedance rates, not accident probabilities;
- "calibrated" and "accurate" mean agreement with the simulator only.

Nothing was changed or regenerated:
- the simulator, the 50k dataset and its labels;
- the frozen v1.0 release, `artifacts/models` and `data/models`.

Only train and validation rows were used; reserved test labels were not read. The models were
refitted with the frozen 10C.3A hyperparameters, with no search. They are kept only in
`data/experiments/ml_reliability_10c4b`, and the app still uses the frozen v1.0 model.

**Script:** `scripts/models/ml_reliability_10c4b.py`, with subcommands predict, integrity, parity,
perturb, boundary, analyse and plots.

**Outputs:** tables in `data/experiments/ml_reliability_10c4b/`, figures in
`docs/figures/ml_reliability_10c4b/`.

**Models compared:** XGBoost with dynamic interactions (`xgb_dyn`), with five seeds each:
- the **125-input** model from 10C.3B;
- the **117-input** model recommended in 10C.3C.

Refitting seed 0 reproduces the stored `50k xgb_dyn` model exactly (maximum difference 0.0).

**Statistics.**
- **Confidence intervals:** grouped bootstrap, 1,000 resamples. A group is a geographic cell for
  real windows and a road for synthetic ones: 497 groups in validation, but only 28 cells for
  the real rows.
- **Comparisons between the two models** use the same resamples (paired).
- **Monte Carlo label noise** uses each row's own standard error.

## Answers

1. **How accurately does V2 reproduce DSP-1?** Closely on the validation rows.
   - Overall: MAE 0.0227, RMSE 0.048, R² 0.985, median error 0.005.
   - Tails: 95th-percentile error 0.099, 99th 0.21, maximum 0.48.
   - 1.1% of rows are off by more than 0.20.
   - Monte Carlo noise in the labels explains almost none of the error: RMSE 0.0478 falls only
     to 0.0474 once it is removed.
   - On the 725 eligible development-route windows the MAE is 0.038; on Kancamagus it is 0.068.
2. **Which scenarios produce the largest errors?**
   - **Deep or prolonged snow:**
     - MAE 0.039 at snow depth ≥ 8 cm and 0.045 under prolonged snowfall;
     - large underestimates are 3–5 times more frequent there.
   - **Steep descents** (≥ 10% over 20 m): MAE 0.038.
   - **Snow socks, snow chains and unpaved roads:** MAE 0.03–0.04, from small samples.
   - **The icy-climb stratum.**
   - **Kancamagus** among the development routes.
3. **How often does the model substantially underestimate?** Rarely, and never catastrophically.
   - When the simulator gives ≥ 0.5, the model says < 0.5 in 6.2% of cases (94 of 1,526). The
     average shortfall in those cases is only 0.07, so most sit near the threshold.
   - Counting only rows where the simulated rate is clearly above 0.5, beyond Monte Carlo noise,
     the rate is 2.3%.
   - No row has a simulated rate ≥ 0.75 and a prediction ≤ 0.25. No row has ≥ 0.5 and ≤ 0.10.
   - 0.7% of rows are underestimated by more than 0.20.
4. **Are the predictions calibrated against the simulator?** Yes overall, with a small S-shape.
   - Calibration slope 0.994, intercept 0.001, and a mean of 0.328 against 0.327 simulated.
   - Expected calibration error 0.008, against a Monte Carlo floor of 0.0003.
   - Between 0.1 and 0.5 the model reads 0.01–0.03 low; between 0.5 and 0.9 it reads 0.02–0.03
     high. These gaps are outside both the bootstrap intervals and the Monte Carlo noise.
   - None of this is calibration against real outcomes, for which there is no data.
5. **Does the reduced 117-input model remain reliable?** Yes. It is equivalent to the 125-input
   model on every measure tested:
   - MAE 0.0225 against 0.0227, paired difference −0.0001 (−0.0003 to +0.0002);
   - the same calibration and false-low rates;
   - the same subgroup errors, and the same responses to controlled changes;
   - development-route MAE 0.039 against 0.038.
6. **Can unreliable predictions be identified in advance?** Not by the current check, but other
   signals work.
   - The training-range check passes 99.7% of validation rows and flags **none** of the 51 errors
     above 0.20.
   - Disagreement among the five seeds ranks errors well (Spearman 0.90).
   - An error model fitted on out-of-fold training residuals does better. Withholding its 10%
     least certain rows leaves 7 of the 51 large errors and lowers MAE from 0.022 to 0.015.
   - Separately, inputs alone separate eligible configurations from those the simulator cannot
     resolve (grouped AUC 0.986). The model still returns a number for all of them.
7. **Would 100,000 configurations materially help?** Only modestly for average accuracy, and not
   where it matters most.
   - The 10C.3B learning curves were still falling, roughly as MAE ∝ n^−0.26. At the same
     eligible share, 100k configurations would give about 65k training rows. That extrapolates
     to about 16% lower MAE on the fixed cohorts, from 0.023 to about 0.019. This is an
     extrapolation, not a measurement.
   - The largest errors are in deep snow, steep descents, chains and socks, and unpaved roads.
     Those need targeted rows, not more of the same mix.
   - Neither the missing highway physics nor the unresolved configurations are touched by more
     dsp-1 rows.
8. **Is V2 ready for a frozen independent test?** Yes, conditionally. Before the reserved test
   is opened, three things should be fixed in writing:
   - the 117-input schema;
   - the applicability gate (uncertainty and eligibility, not training ranges alone);
   - the metrics and thresholds.

   The model is stable across seeds (MAE standard deviation 0.0003), free of leakage, and
   consistent with the simulator's responses. Further tuning would only spend the test.
9. **What prevents real-world application?**
   - Every label comes from an uncalibrated simulator: the friction bands, driver presets,
     surface model and the absent packed snow (10C.4A).
   - No real-outcome data exists to calibrate or validate against.
   - Speeds are limited to 60 km/h, which leaves 94% of long-route distance unsupported.
   - The model predicts configurations the simulator itself cannot resolve.
   - The development routes are few and already used for model selection.

## 1. Data and model integrity

All results are in `integrity.json` and `parity.json`.

| Check | Result |
|---|---|
| Inputs, labels and metadata index the same eligible rows | yes: 32,345 train, 4,624 validation |
| Label equals exceeded ÷ evaluable trial count | maximum difference 0 |
| Inputs equal the raw feature table | yes |
| Imputer medians against training medians | difference 0. Training and pooled medians differ in 34 columns, so the medians could only have come from training. |
| One-hot categories | training categories only. No unseen category in validation. |
| Train and validation sharing a road, geometry, physical hash, weather history, seed, cell or corridor | 0 of each |
| Duplicate physical configurations | 0 |
| Identical input rows across splits | 0 |
| Validation windows within 15 m of any training window | 0 of 668 |
| Development routes within 15 m (and within 2 km) of training or validation windows | 0% on all five |
| Strongest single-input rank correlation with the label | 0.59 (`dyn_max_combined_g_on_ice`). No input copies the label. |
| Diagnostic or weather columns among the inputs | none |
| Inputs with missing values | 9, all structural (no ice, no stop, no curve), imputed with an indicator |
| Training features against live extraction on 500 rows | all 125 inputs identical |

- **Training and live parity.** Live inference builds the same inputs from the same physical
  state, through `pipeline.model.inputs`, `local_features` and `window_kinematics`. On 500 rebuilt
  rows, every input matches exactly. The rows were rebuilt read-only: 100 real and 100 synthetic
  validation rows, plus 300 training rows with a stop. What parity
  cannot cover is upstream: live weather, surface reconstruction and OSM attributes. Untagged
  main roads are taken as asphalt (`class_default`) in training but treated as unknown live
  (10C.3B). This concerns 425 validation rows, whose MAE (0.020) is no worse.
- **10 m against 20 m stop grade.**
  - Training and live both compute `max_uphill_grade_at_stop_pct` over 10 m. It matches a direct
    10 m forward grade exactly on 376 stop rows. That is the same window the simulator uses for
    the hill-start label (10C.4A, B2), so inputs and labels are consistent with each other.
  - Using the configured 20 m would move the feature by more than 0.5 points in 13% of stop rows,
    and by up to 12.9 points.
  - Predictions would change by at most 0.011 (mean 0.0001).
  - So the discrepancy is a documentation and configuration matter for ML. If a later label
    version adopts 20 m, the input must change with it.
- **Eligibility selection.** 26% of configurations are not eligible: 21% are unresolved, with no
  evaluable trials, and 5% are partial. The model never sees them.
  - Inputs alone predict ineligibility with a grouped AUC of 0.986.
  - On the development routes, 42% of configured windows cannot be resolved by the simulator. The
    model still predicts there (median 0.013, mean 0.20, up to 0.99), and the training-range check flags
    none of them.
  - In the perturbation study (section 7), 84% of rows become unresolvable with snow chains, yet
    each still gets a prediction.
  - So the model's outputs on such inputs have no label behind them. Applicability must include
    an eligibility gate.

## 2. Predictive accuracy

All tables are in `metrics.csv`. Values are the mean of five seeds with 95% grouped intervals.
Errors are prediction minus simulator.

| Cohort | Rows | Groups | MAE (CI) | RMSE | R² | Median | P90 | P95 | P99 | Max | Bias | > 0.10 | > 0.20 | > 0.25 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| All | 4,624 | 497 | 0.0227 (0.0207–0.0239) | 0.048 | 0.985 | 0.005 | 0.066 | 0.099 | 0.207 | 0.48 | +0.0005 | 4.9% | 1.1% | 0.5% |
| Fixed representative | 1,591 | 360 | 0.0209 | 0.043 | 0.988 | 0.004 | 0.064 | 0.096 | 0.171 | 0.41 | +0.0014 | 4.6% | 0.6% | 0.3% |
| Fixed stress | 1,489 | 333 | 0.0255 | 0.052 | 0.982 | 0.007 | 0.070 | 0.109 | 0.229 | 0.47 | +0.0005 | 5.7% | 1.6% | 0.7% |
| Expansion representative | 822 | 106 | 0.0220 | 0.050 | 0.980 | 0.003 | 0.069 | 0.099 | 0.216 | 0.46 | −0.0018 | 4.9% | 1.2% | 0.6% |
| Expansion stress | 722 | 105 | 0.0214 | 0.046 | 0.985 | 0.005 | 0.060 | 0.091 | 0.212 | 0.39 | +0.0009 | 4.0% | 1.1% | 0.6% |
| Real | 2,778 | 28 | 0.0203 | 0.045 | 0.984 | 0.003 | 0.062 | 0.094 | 0.195 | 0.43 | −0.0002 | 4.3% | 1.0% | 0.4% |
| Synthetic | 1,846 | 469 | 0.0263 | 0.052 | 0.983 | 0.009 | 0.072 | 0.109 | 0.215 | 0.48 | +0.0015 | 5.8% | 1.3% | 0.8% |

- **Coverage.** Both models predict every row. The training-range domain covers 99.7%; 14 rows
  fall outside it, and their MAE is 0.007.
- **Seeds.** The MAE standard deviation across seeds is 0.0002–0.0004 in every cohort.
- **Monte Carlo noise** (RMS 0.006) is 1.6% of the MSE.
- **117 against 125, paired:**
  - −0.0001 (−0.0003 to +0.0002) on all rows;
  - −0.0004 (−0.0007 to −0.0002) on fixed representative rows, a small improvement;
  - +0.0005 (−0.0001 to +0.0010) on expansion representative rows.

**By road, configuration and region.** The full table, `metrics.csv` and `subgroups.csv`, lists
every road stratum, vehicle, tyre, device, drivetrain, speed band, material, maintenance
scenario and region.
- **Real windows:** New England (2,009 rows) and New York (769) have the same MAE (0.020). Each
  rests on only 15 and 13 cells.
- **Drivetrain:** AWD (0.019) and 4WD (0.020) are better than FWD (0.026) and RWD (0.024).
- **Tyres:** winter tyres are best (0.018), all-season worst (0.028).
- **Speed:** 41–60 km/h (0.020) is as good as lower speeds.

![Prediction against simulator](figures/ml_reliability_10c4b/prediction_vs_simulator.png)

## 3. Critical underestimation

Tables: `underestimation.csv`, `confusion.csv`, `conditional_errors.csv`,
`worst_underestimates.csv` and `underestimation_by_factor.csv`. Rows are for the 125-input
model; the 117-input values are within one or two rows.

| Threshold | Simulator ≥ t | False low | Rate (Wilson CI) | Beyond MC noise | Mean shortfall | False high | Rate |
|---|---|---|---|---|---|---|---|
| 0.25 | 2,061 | 54 | 2.6% (2.0–3.4) | 2.1% | 0.14 | 25 | 1.0% |
| 0.50 | 1,526 | 94 | 6.2% (5.1–7.5) | 2.3% | 0.07 | 108 | 3.5% |
| 0.75 | 943 | 23 | 2.4% (1.6–3.6) | 1.7% | 0.15 | 57 | 1.6% |

"Beyond MC noise" counts only rows whose simulated rate minus 1.96 standard errors is still at or
above t.

**Confusion matrix** (rows are the simulator, columns the model; 125-input model):

| Simulator \ prediction | < 0.25 | 0.25–0.5 | 0.5–0.75 | ≥ 0.75 |
|---|---|---|---|---|
| < 0.25 | 2,538 | 22 | 3 | 0 |
| 0.25–0.5 | 53 | 377 | 104 | 1 |
| 0.5–0.75 | 1 | 93 | 433 | 56 |
| ≥ 0.75 | 0 | 0 | 23 | 920 |

- **No two-band errors.** No configuration is off by two bands or more.
- **Simulator 0.75–0.95:** 5% of errors are worse than −0.09 (`conditional_errors.csv`).
- **Worst underestimates** (`worst_underestimates.csv`):
  - simulator 0.58, model 0.13: a synthetic gravel descent of 19% at 40 km/h;
  - simulator 1.00, model 0.64: a real icy climb under freezing rain;
  - simulator 0.88, model 0.54: a synthetic highway with 24 cm of snow at 60 km/h;
  - simulator 0.97, model 0.64: a junction with 19 cm of snow.
- **Concentration.** Underestimates larger than 0.20 occur in 0.7% of rows overall. The rate is
  significantly higher, by Wilson interval, for:
  - prolonged snowfall: 3.3%, 15 rows;
  - deep and partial snow strata: 2.1–2.3%;
  - all-season tyres: 1.4%;
  - asphalt–gravel and synthetic highway roads, with 2 rows each.

  No vehicle type, drivetrain or maintenance scenario stands out.

## 4. Calibration

Tables: `calibration.csv` and `calibration_bins.csv`.

| Set | Slope | Intercept | Logit slope | Logit intercept | ECE | MC floor |
|---|---|---|---|---|---|---|
| All validation | 0.994 | 0.001 | 1.002 | −0.006 | 0.0076 | 0.0003 |
| Representative | 0.993 | 0.002 | 0.992 | −0.005 | 0.0077 | 0.0004 |
| Stress | 0.996 | 0.001 | 1.013 | −0.007 | 0.0075 | 0.0004 |
| Expansion representative | 0.991 | 0.004 | 0.965 | 0.021 | 0.0084 | 0.0006 |
| Training out-of-fold | 0.992 | 0.003 | 0.981 | 0.000 | — | — |

- **Slope and intercept.** Ordinary least squares of simulated rate on prediction, plus a
  fractional logit `sim ~ sigmoid(a + b·logit(p))`.
- **ECE** uses 10 equal-width bins. The Monte Carlo floor is the expected bin error from label
  noise alone.
- **The S-shape.** The prediction bins 0.1–0.2 and 0.7–0.9 read 0.03 too extreme. Their bootstrap
  intervals exclude zero, while the Monte Carlo standard error of a bin mean is below 0.001.
- **Possible correction.** Isotonic recalibration on out-of-fold training predictions would
  remove the S-shape. It was not applied, because this phase must not replace models.

![Reliability diagram](figures/ml_reliability_10c4b/reliability.png)

## 5. Subgroups

Table: `subgroups.csv`, 125-input model, with grouped 95% intervals. A subgroup is **weak** with
fewer than 100 rows or fewer than 20 groups.

| Subgroup | Rows | Groups | MAE (CI) | Bias | P95 | False low at 0.5 |
|---|---|---|---|---|---|---|
| Uphill ≥ 10% (20 m) | 1,128 | 252 | 0.028 (0.026–0.031) | +0.002 | 0.107 | 4.3% |
| Downhill ≥ 10% (20 m) | 471 | 79 | **0.038** (0.032–0.042) | +0.006 | 0.154 | 8.2% |
| Continuous steep ≥ 200 m | 623 | 155 | 0.029 (0.025–0.033) | +0.002 | 0.110 | 3.2% |
| Tight curve (radius ≤ 30 m) | 1,255 | 152 | 0.025 (0.022–0.027) | +0.001 | 0.103 | 6.8% |
| Junction strata | 350 | 83 | 0.027 (0.022–0.033) | +0.003 | 0.129 | 8.1% |
| Uphill stop (≥ 6%) | 438 | 107 | 0.025 (0.022–0.029) | +0.005 | 0.096 | 1.9% |
| Partial ice | 765 | 250 | 0.025 (0.022–0.028) | 0.000 | 0.100 | 9.3% |
| Ice under 10% | 343 | 157 | 0.025 (0.020–0.030) | −0.001 | 0.100 | 9.1% |
| Complete ice | 1,435 | 335 | 0.028 (0.026–0.030) | +0.001 | 0.098 | 5.6% |
| Snow depth 2–8 cm | 629 | 244 | 0.024 (0.022–0.028) | +0.002 | 0.094 | 2.8% |
| Snow depth ≥ 8 cm | 744 | 265 | **0.039** (0.035–0.044) | 0.000 | 0.135 | 4.7% |
| Mixed surface | 1,951 | 382 | 0.028 (0.026–0.030) | +0.002 | 0.100 | 8.0% |
| Rain then freeze or freezing rain | 558 | 194 | 0.024 (0.020–0.027) | +0.001 | 0.084 | 7.1% |
| Snow socks | 96 | 54 | 0.037 (0.029–0.046) | 0.000 | 0.134 | 11% (weak) |
| Snow chains | 72 | 49 | 0.030 (0.021–0.042) | +0.004 | 0.123 | 7% (weak) |
| Gravel | 354 | 115 | 0.032 (0.027–0.038) | −0.004 | 0.116 | 5.3% |
| Unpaved (real stratum) | 68 | 17 | 0.032 (0.021–0.045) | −0.018 | 0.135 | 20% (weak) |
| Mountain roads | 699 | 171 | 0.025 (0.022–0.028) | +0.001 | 0.098 | 2.8% |
| Urban | 834 | 114 | 0.024 (0.020–0.029) | +0.003 | 0.109 | 9.6% |
| Rural | 1,367 | 139 | 0.023 (0.020–0.026) | −0.001 | 0.099 | 8.8% |
| Private and driveway | 384 | 76 | 0.021 (0.018–0.025) | −0.001 | 0.086 | 3.1% |
| Highway classes | 1,340 | 60 | 0.019 (0.017–0.022) | 0.000 | 0.088 | 5.1% |
| No maintenance | 2,085 | 436 | 0.023 (0.022–0.026) | +0.001 | 0.098 | 5.8% |
| Plowing before, during, after or multiple | 624–640 each | 224–235 | 0.021 each | ~0 | 0.08–0.11 | 3.4–8.3% |

**Absent or unsupported strata** (`subgroups_absent.csv`). Nothing can be said about any of
these:
- **packed snow:** 0 rows, because compaction is disabled;
- **requested speeds above 60 km/h**;
- **surface temperatures below −11 °C, and snow deeper than 34 cm;**
- **concrete and paving stones;**
- **salt chemistry and traffic polishing;**
- **cautious and assertive drivers.**

**Weak conclusions.** These subgroups rest on fewer than 100 rows or 20 groups:
- snow chains and socks;
- asphalt–dirt, asphalt–gravel and dirt materials;
- the hairpin, highway, junction, long-climb, motorway, parking, private, state-highway,
  gravel and unpaved strata;
- the regional comparison (28 cells).

Their intervals are wide, and differences among them should not be read as findings.

![Subgroup errors](figures/ml_reliability_10c4b/subgroups.png)

## 6. Out of distribution and uncertainty

Tables: `ood.csv`, `risk_coverage.csv` and `intervals.csv`.

- **Training-range domain.**
  - It passes 99.7% of validation rows and 100% of development windows.
  - It flags none of the 51 errors above 0.20.
  - With 50k rows of every stratum, ranges are wide enough that being in range says little.
- **Distance from training data.** The mean distance to the 10 nearest neighbours, on robustly
  scaled inputs, correlates with |error| (Spearman 0.47).
  - The nearest decile has MAE 0.003, the farthest 0.032.
  - It is a weak filter: withholding the farthest 10% removes only 5 of the 51 large errors.
- **Unseen combinations.**
  - No validation row has a vehicle, tyre, device and drivetrain combination absent from
    training. The same holds for road stratum × environment and material × environment.
  - One row has an unseen road stratum × speed.
  - The validation set is therefore not a test of combinatorial extrapolation.
- **Missing and inferred inputs.** Missing values are structural and do not raise error. Rows
  with inferred material (MAE 0.020) or unknown plow age (0.023) are no worse than average.
- **Seed spread.** The standard deviation of the five seeds' predictions ranks errors well
  (Spearman 0.90).
  - Part of this comes from saturation: predictions near 0 or 1 have both tiny spread and tiny
    error.
  - Its top decile has MAE 0.073.
- **Error model.** An XGBoost model of |residual| was fitted on grouped out-of-fold residuals
  from half the training groups.
  - It is the best withholding score:

    | Rows withheld | MAE | Rows with error > 0.20 |
    |---|---|---|
    | none | 0.022 | 51 |
    | 10% | 0.015 | 7 |
    | 20% | 0.011 | 4 |
- **Intervals.** Normalised split-conformal intervals were built as follows:
  - error-model scale fitted on training groups A;
  - score quantile from the disjoint training groups B;
  - evaluated only on validation.

  Overall coverage is near nominal: 82% at 80%, 92% at 90%, 96% at 95%. Mean 90% width is
  ±0.038.

  They **under-cover where it matters**:
  - deep snow: 87% at 90%;
  - uphill stops: 87%;
  - simulated rates ≥ 0.5: 89%.

  Coverage is not guaranteed. Exchangeability holds at best between whole groups, the validation
  cohorts are stratified differently from training, and the out-of-fold models are slightly
  weaker than the full model. The intervals are a diagnostic, not a guarantee.

![Risk-coverage](figures/ml_reliability_10c4b/risk_coverage.png)

## 7. Physical consistency

**Controlled grid** (`controlled_consistency.csv`). This is the 10C.3A one-factor grid on a 1 km
road, with each sweep including its base point.
- In every ordered sweep, the model moves in the simulator's direction whenever the simulator
  moves by at least 0.05:
  - ice coverage;
  - grade;
  - radius;
  - speed;
  - stops;
  - temperature;
  - surface water.
- No prediction jumps by more than 0.15 where the simulator moves by less than 0.05.
- The largest gap is 0.09. It is the known plateau: 5–100% ice coverage gives 1.00 in the
  simulator and 0.91–0.92 in the model.

**Perturbations on validation rows** (`perturbation_consistency.csv`, `perturbations.csv`).
- **Design.** 150 rows, stratified by simulated rate, were rerun through the unchanged
  generation path with one factor changed at a time.
  - Each row kept its simulation seed, so differences use common random numbers.
  - Every base run reproduces its stored label exactly.
  - Inputs come from the same run, and the predictions are the mean of five seeds.

| Change | Pairs | Simulator moved | Mean change, sim / model | Sign agreement | Reversals | Slope | Spearman |
|---|---|---|---|---|---|---|---|
| Speed −10 km/h | 134 | 52 | −0.113 / −0.106 | 100% | 0 | 0.89 | 0.84 |
| Speed +10 km/h | 142 | 53 | +0.093 / +0.090 | 100% | 0 | 0.93 | 0.83 |
| Summer tyres | 95 | 61 | +0.234 / +0.239 | 100% | 0 | 1.01 | 0.96 |
| Studded winter tyres | 108 | 74 | −0.194 / −0.186 | 100% | 0 | 0.91 | 0.95 |
| Snow chains | 23 | 18 | −0.248 / −0.205 | 94% | 0 | 0.64 | 0.75 |
| AWD | 124 | 41 | −0.066 / −0.058 | 98% | 0 | 0.87 | 0.83 |
| FWD | 98 | 24 | +0.037 / +0.033 | 96% | 0 | 0.80 | 0.75 |
| No maintenance | 79 | 14 | +0.016 / +0.017 | 86% | 1 | 0.58 | 0.56 |
| Pickup | 134 | 9 | −0.009 / −0.006 | 100% | 0 | 0.46 | 0.47 |
| Hatchback | 120 | 7 | +0.010 / +0.008 | 100% | 0 | 0.33 | 0.61 |

- **How to read the columns.**
  - A move counts when |Δ simulator| exceeds 0.02 and twice the paired Monte Carlo error.
  - A reversal is a model change above 0.02 in the opposite direction to the simulator.
- **Mean responses.** For speed, tyres and drivetrain, the model reproduces the simulator's mean
  response within 0.01. Individual responses have a slope of 0.8–1.0.
- **Weaker responses.** Chains, maintenance and vehicle body respond more weakly. The slope is
  0.3–0.6 where the simulator barely moves.
- **The one reversal** is a maintenance change. The simulator rate falls by 0.16; the model's
  rises by 0.07.
- **Chains mostly leave no label.** 84% of rows with snow chains, 20% with summer tyres and 14%
  with studded tyres become unresolvable in the simulator. These are unsupported friction
  combinations, yet the model still predicts them, up to 1.0 (section 1).

No monotonic constraint was imposed. The model already follows the simulator's direction in the
sweeps, so a constraint would add nothing that the evidence asks for.

![Controlled sweeps](figures/ml_reliability_10c4b/controlled.png)

![Perturbation responses](figures/ml_reliability_10c4b/perturbations.png)

## 8. Development routes

Tables: `routes.csv`, `route_aggregates.csv`, `route_ranking.csv`, `route_coverage.csv` and
`boundary_*.csv`.

- **Routes:** Stowe, App Gap, Boston, Kancamagus and Lincoln Gap.
- **Windows:** 36 windows of about 2 km, 5 maintenance scenarios and 7 vehicles.
- **References:** the 10C.3A dynamic simulations (1,260).

**Overlap disclosure.**
- None of these routes comes within 2 km of any training or validation window. The 15 km
  development buffer holds.
- But the same routes were used to compare and choose models in 10C.3A, 10C.3B and 10C.3C. They
  are development data, not an independent test.
- The long routes of 10C.3B do share cells with 575 training and 195 validation windows. They
  are not used here.

| Level | n | MAE | RMSE | Bias | P95 | > 0.20 |
|---|---|---|---|---|---|---|
| Windows, all eligible | 725 | 0.038 | 0.081 | −0.020 | 0.183 | 4.6% |
| Stowe | 150 | 0.024 | 0.070 | +0.009 | 0.167 | 4.7% |
| App Gap | 175 | 0.021 | 0.038 | +0.002 | 0.109 | 0% |
| Boston (all zero) | 50 | 0.000 | 0.000 | 0.000 | 0.000 | 0% |
| Kancamagus | 250 | **0.068** | 0.116 | **−0.057** | 0.296 | 10% |
| Lincoln Gap | 100 | 0.031 | 0.060 | −0.016 | 0.168 | 1% |
| Last window of each route (last mile) | 125 | 0.040 | 0.080 | +0.011 | 0.224 | 5.6% |
| Other windows | 600 | 0.038 | 0.081 | −0.026 | 0.181 | 4.3% |
| Route maximum (per scenario and vehicle) | 125 | 0.053 | 0.093 | −0.007 | 0.239 | 6.4% |
| Route mean | 125 | 0.024 | 0.040 | −0.013 | 0.091 | 0% |
| Windows, shifted by half a window | 800 | 0.033 | 0.083 | −0.020 | 0.167 | 4.5% |

- **Kancamagus** carries most of the development error. The model underestimates it
  systematically.
- **Aggregation.** The route mean is twice as accurate as the route maximum. The maximum is not
  inflated, because the window underestimates offset the selection of the largest prediction
  (bias −0.007).
- **Window boundaries.** Shifting the tiling by half a window changes the route maximum by 0.042
  on average in the simulator, and by up to 0.33. The model changes it by 0.060.
  - The two changes agree only to within 0.035.
  - A route maximum is therefore partly an artefact of where windows are cut, and the model
    amplifies this slightly.
  - The route mean moves as much in the simulator (0.042), but the model follows that change
    to within 0.010.
- **Vehicle ranking.**
  - Kendall's τ between simulated and predicted vehicle order is 0.83 for route maxima and 0.95
    for route means.
  - The predicted most-exposed vehicle is always within the 0.05 tie band of the simulator's.
  - The predicted safest vehicle is within it in 84% of route maxima, and 100% for the 117-input
    model.
- **Partial coverage.** Only 36–71% of configured windows per route are eligible in the
  simulator. Every window passes the training-range check, so the model would report a value
  for all of them (section 1).
- **Last mile.** The final windows are no worse than the others (MAE 0.040 against 0.038), but
  they rest on only 5 route ends.

![Development routes](figures/ml_reliability_10c4b/routes.png)

## 9. Recommendations

1. **Adopt the 117-input schema.** It is equivalent on every measure, and simpler.
2. **Replace the training-range check as the applicability gate.**
   - Add an eligibility classifier, trained to recognise configurations the simulator cannot
     resolve.
   - Add an uncertainty score: the error model or the seed spread, with a threshold chosen on
     training out-of-fold data.
   - Report withheld windows as "no model value", never as low risk.
3. **Pre-register the frozen test.** Fix the schema, the gate, the metrics and thresholds (MAE,
   P95, false-low at 0.25, 0.5 and 0.75, and calibration slope), and the seeds. Only then open
   the reserved test.
4. **For a 100k dataset, add targeted rows** rather than more of the same mix:
   - deep and prolonged snow;
   - steep descents above 10%;
   - chains and socks on supported surfaces;
   - unpaved and mixed materials.

   Packed snow, highway speeds and new strata need simulator versions first (10C.4A). Report
   Monte Carlo-corrected metrics, as done here.
5. **Optionally recalibrate the S-shape** with isotonic regression on out-of-fold predictions, as
   a new version, not a replacement.
6. **Prefer route means, or the distribution of window values, over the route maximum** when
   summarising, and report the maximum's sensitivity to window cuts.
7. **Investigate Kancamagus.** It is the only development route with a systematic
   underestimate, of −0.057.

## Reproduction

```bash
python scripts/models/ml_reliability_10c4b.py predict                 # 5 seeds x 2 schemas, out-of-fold, ~2 min
python scripts/models/ml_reliability_10c4b.py integrity
python scripts/models/ml_reliability_10c4b.py parity --cache plan.pkl  # rebuilds the 50k plan read-only without --cache
python scripts/models/ml_reliability_10c4b.py perturb --cache plan.pkl # ~80 s on six workers
python scripts/models/ml_reliability_10c4b.py boundary                 # 1,435 simulations, ~80 s
python scripts/models/ml_reliability_10c4b.py analyse
python scripts/models/ml_reliability_10c4b.py plots
```
