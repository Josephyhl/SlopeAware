# Phase 10C.2.1: Dataset V2 refinement before scaling

This phase follows [Phase 10C.2](v2_pilot_10c2.md). It refines the generator and features before
any 100,000-configuration run:
- rejection sampling on the reconstructed surface;
- refined local features;
- more validation regions;
- streaming output.

It then compares a refined 10,000-configuration pilot with the original one. Labels still come
from the Monte Carlo simulator, so every model predicts **synthetic constraint exceedance**, not
real-world risk. The frozen v1.0 release, `large_v1` and the original pilot are unchanged.
Experimental models are not saved to the release or used by the app.

## Summary

- **Rejection sampling works.**
  - Screened strata reach their target in 79–95% of configurations, against 21–48% on the first
    draw. Partial ice went from 32% to 89%, thin ice near freezing from 21% to 79%.
  - Among eligible rows, partial ice of 0–50% rose from 7–8% of rows to 31–32%, and ice within
    1 °C of freezing from 10–11% to 28–31%.
  - Every accepted row was re-checked against its final features, with 0 mismatches in 5,526.
  - Screening adds 3.7 minutes per 10,000 configurations.
- **The largest gain comes from a feature, not the data.** Kinematic demand on icy and snowy
  curves (speed² × curvature / g, and its combination with grade on icy curves) lowered MAE on
  every cohort, with five seeds each:

  | Cohort | Compact features | + speed interactions |
  |---|---|---|
  | Development routes | 0.063 | 0.054 |
  | Representative real validation | 0.037 | 0.026 |
  | Stress real validation | 0.047 | 0.033 |
  | `large_v1` validation | 0.0236 | 0.0202 |

  The new icy-curve grade and icy-run features add little.
- **Refined data alone gives mixed results.**
  - On common support, R (refined data) and O (original data) are within noise on every real
    cohort. R has fewer large errors on the development routes (43 vs 56) and is better on stress
    synthetic validation.
  - Over all representative real rows, including rows outside the frozen model's domain, R is
    worse (MAE 0.037 vs 0.030, p99 0.44 vs 0.24).
  - Targeted training skews the training distribution away from ordinary weather.
- **Controlled 5% ice.** The simulator gives 1.00. The frozen model gives 0.07, O 0.39, R 0.57
  and RF (refined data plus all refined features) 0.79. RF also gets closer on the base case and
  on ice on straights.
- **Geography.**
  - Validation now covers 49 sub-regions (46 with eligible rows) in 15 parent cells, up from
    12 regions.
  - 1,844 real windows in total (1,358 km), against 853 in the original pilot.
  - The 31 reserved test cells were never sampled.
- **Streaming output.** The parent process peaked at 255 MB against 507 MB before. The final
  write takes 6 s and no longer holds results in memory.
- **Readiness.** The generator is technically ready for 100,000 configurations: about 2.5 h of
  screening and simulation on 6 workers, plus 2–3 h to build more real windows, and about 2.3 GB
  of dataset. Three changes should come first (Recommendations).

## 1. Targeted sampling

Before any Monte Carlo trial, each configuration in a screened stratum is reconstructed:
weather history, maintenance, surface simulation, V1 features and local features. If it misses
the stratum's target, only its weather draw and surface patches are redrawn. The road, vehicle,
maintenance scenario and simulation seed stay fixed.
- **Bounds:** at most 6 attempts. Rows that exhaust their attempts keep their first draw and are
  flagged `exhausted`.
- **What is checked:** acceptance uses the reconstructed surface only. Physical states are never
  edited, and targets play no part. The checks are in `slopeaware.dataset.v2_screening.check`.

| Stratum | Target on the reconstructed surface | Rows | First-draw yield | Accepted | Attempts per row |
|---|---|---|---|---|---|
| partial ice | Ice covers 1–50% of the road | 1,958 | 32% | 89% | 2.9 |
| thin ice | Ice present, warmest icy section ≥ −1 °C, mean icy thickness ≤ 1 mm | 1,470 | 21% | 79% | 3.5 |
| icy climb | Steepest uphill grade on ice 4–12% | 852 | 48% | 84% | 2.4 |
| local ice | Ice present, longest icy run ≤ 100 m | 1,003 | 40% | 95% | 2.4 |
| partial snow | Snow covers part of the road, on a ≥ 4% descent or a curve under 150 m radius | 1,179 | 28% | 82% | 3.2 |

The local-ice stratum and the 4–12% climb anchor for patches are new. Strata whose terrain a
road lacks, for example an icy climb on a road with no 4–12% grade, are excluded for that road
before drawing. That decision uses the road's geometry only.

**Rejection reasons**, in attempts:

| Reason | Attempts |
|---|---|
| No ice | 6,979 |
| Snow not partial | 2,584 |
| Ice over 50% | 1,115 |
| Ice colder than −1 °C | 973 |
| Ice thicker than 1 mm | 709 |
| Icy run over 100 m | 500 |
| Icy climb outside 4–12% | 480 |
| No snow on a descent or curve | 224 |

**Sampling bias** (`screening_bias.csv`, `screening_weather_bias.csv`):
- **Weather families.** Selection removes some families entirely within a stratum. Snow then
  warming never yields partial ice, and repeated freeze–thaw never yields thin near-freezing ice.
  Rapid temperature drops and rain then freeze are over-represented in the accepted draws.
- **Temperatures.** Accepted thin-ice rows average −0.1 °C against −0.7 °C at first draw.
  Partial-ice and local-ice rows end about 1 °C colder.
- **Road strata.** Screening does not favour road types: acceptance runs from 82% to 89% across
  them.

**Cohorts.**
- Validation configurations are split 50/50 into two cohorts. The **representative** cohort uses
  the `large_v1` weather mix with no screening. The **stress** cohort uses the screened targeted
  mix.
- Training uses the targeted mix only.
- The cohorts differ as intended: the representative real cohort has no partial ice, while the
  stress real cohort has 32% partial ice and 29% ice within 1 °C. Partial ice in this simulator
  arises only from patches, so ordinary weather never produces it.

## 2. Features

The 50/100/250 m window features were dropped from the experimental feature set. The 25 m icy
climb grade duplicates the steepest uphill grade on ice (ρ = 0.999), which is kept. The
**compact** set is the 16 single-scale local features from 10C.2, without `icy_max_water_mm`.

Candidates tested, reusing the V1 and 10C.2 definitions where possible:

| Group | Features |
|---|---|
| Icy-curve grades | Steepest uphill and downhill grade on icy curves (radius ≤ 150 m); steepest downhill grade on snowy curves |
| Icy runs | Icy run count, longest and shortest icy run, icy climb (≥ 4%) run count, shortest icy climb |
| Speed interactions | v²κ/g on the sharpest icy curve and on the sharpest snowy curve; √((v²κ/g)² + grade²) using the steepest icy-curve grade |

The speed interactions combine the configured steady speed with geometry measured on icy or
snowy sections. They use no friction coefficient or simulator output.

### Ablation

These fits use `large_v1` plus the refined pilot training data with the v1.0 hyperparameters,
five seeds each. Values are MAE, mean ± sd:

| Feature set | Development (700) | Representative real (499) | Stress real (502) | Original pilot real (634) | `large_v1` validation (3,695) |
|---|---|---|---|---|---|
| V1 only | 0.0676 ± 0.0026 | 0.0395 ± 0.0013 | 0.0486 ± 0.0009 | 0.0337 ± 0.0007 | 0.0241 ± 0.0002 |
| Compact | 0.0630 ± 0.0016 | 0.0371 ± 0.0011 | 0.0467 ± 0.0014 | 0.0326 ± 0.0004 | 0.0236 ± 0.0001 |
| + icy-curve grades | 0.0609 ± 0.0009 | 0.0375 ± 0.0009 | 0.0467 ± 0.0007 | 0.0328 ± 0.0005 | 0.0236 ± 0.0001 |
| + icy runs | 0.0629 ± 0.0017 | 0.0384 ± 0.0009 | 0.0471 ± 0.0010 | 0.0332 ± 0.0007 | 0.0236 ± 0.0002 |
| + speed interactions | **0.0539 ± 0.0016** | **0.0261 ± 0.0007** | **0.0332 ± 0.0002** | 0.0257 ± 0.0002 | **0.0202 ± 0.0001** |
| All refined | 0.0549 ± 0.0012 | 0.0263 ± 0.0006 | 0.0337 ± 0.0011 | **0.0255 ± 0.0008** | 0.0203 ± 0.0002 |
| 10C.2 set (17 kept) | 0.0656 ± 0.0025 | 0.0379 ± 0.0006 | 0.0480 ± 0.0008 | 0.0338 ± 0.0007 | 0.0237 ± 0.0001 |

![Feature ablation](figures/v2_refined/ablation.png)

- **Speed interactions** lower large errors from 40 to 30 on the development routes, from 14 to 5
  on representative real rows and from 20 to 14 on `large_v1` validation.
- **Icy-curve grades** help a little on the development routes, by about one sd, and not
  elsewhere.
- **Icy runs** do not help.

## 3. Geographic coverage

Each 0.5° × 0.4° cell was split into four 0.25° × 0.2° sub-regions, which inherit the cell's
split. No original training cell became validation, so original-pilot models can be scored on
the new validation windows without leakage.
- **Buffers.** Windows are walked inside a core inset by 2.5 km, which leaves at least a 5 km gap
  between sub-regions.
- **Original windows.** Windows from the original build were assigned to sub-regions by their
  centroid.
- **Leakage checks.** Corridors from both builds are checked across splits, and windows matching
  the first build are dropped.

| Item | Original pilot | Refined pilot |
|---|---|---|
| Real windows | 853 (634 km) | 1,844 (1,358 km): 853 + 991 new |
| Validation regions with windows | 12 cells | 49 sub-regions in 15 cells; 46 with eligible rows |
| Train regions | 75 cells | 252 sub-regions |
| New windows by stratum | – | 349 rural, 242 main, 224 residential, 176 private |
| Reserved test cells | 31, not built | 31, not built |
| Failed or deferred | 1 cell rerun | 1 sub-region deferred after two catalog failures; 4 terrain failures |

Grouped bootstrap intervals are given by sub-region (42–46 groups) and by parent cell (15
groups). Both groupings give similar intervals.

## 4. Performance on the M1 Pro, 16 GB

| Step | Original pilot | Refined pilot |
|---|---|---|
| Real windows | 43 min, 853 windows | 2,361 s single process, then about 50 min in 3 disjoint partitions: 991 windows from 727 sub-regions. Mostly USGS catalog latency and 504 retries |
| Screening | – | 220 s for 6,462 rows and about 19,100 attempts, about 0.07 core-s per attempt |
| Monte Carlo, 6 workers | 628 s (15.9 per s) | 673 s (14.9 per s) |
| Final write | In memory | Streamed from batch files in 6 s |
| Peak memory | Tree 1.42 GB, parent 507 MB | Tree 1.42 GB, parent 255 MB |
| Dataset | 209 MB | 229 MB, of which 163 MB are batch files |
| Experiments | – | 198 s for 3 models, 10 seed refits, 35 ablation fits and bootstrap; 3.8 GB peak |

**Robustness changes.**
- **DEM windows** are written under a temporary name, so an interrupted download is never reused.
  The metadata file is replaced atomically.
- **Catalog queries** keep the deterministic window bounding box, cached by the client. A larger
  fixed box was tried first and timed out more often.
- **Retries.** Catalog retries are bounded at 3 attempts with backoff. Cells that still fail are
  retried in a second pass, then left deferred.
- **Window builds** can run as disjoint cell partitions (`--part k/n`). Corridors from all saved
  cells are preloaded, so the cross-split check still sees every validation corridor.
- **Lane tags.** OSM `lanes=0` is now read as unknown. One window built before the fix caused 3
  failed configurations in this pilot.

## 5. Original vs refined pilot

Models O, R and RF use `large_v1` plus a pilot's training split, with the v1.0 hyperparameters:

| Model | Pilot data | Features | Rows |
|---|---|---|---|
| A | Frozen v1.0 | V1 | 17,125 |
| O | Original | V1 + compact | 23,024 |
| R | Refined | V1 + compact | 22,633 |
| RF | Refined | All refined | 22,633 |

### Prediction coverage

Prediction coverage, meaning every input inside the model's training range, reported separately
from accuracy:

| Cohort | A | O | R | RF |
|---|---|---|---|---|
| Original pilot validation, real | 52% | 96% | 99% | 99% |
| Refined representative, real | 48% | 98% | 100% | 99% |
| Refined stress, real | 45% | 97% | 99% | 99% |
| `large_v1` validation | 100% | 100% | 100% | 100% |

### Common support

MAE on the rows every model covers, with 95% intervals grouped by region:

| Cohort (rows, regions) | A | O | R | RF | R − O | RF − R |
|---|---|---|---|---|---|---|
| `large_v1` validation (3,683, 824 roads) | 0.0244 | 0.0240 | 0.0235 | **0.0200** | −0.0005 [−0.0012, 0.0001] | −0.0035 [−0.0042, −0.0028] |
| Original pilot, real (326, 12) | 0.0388 | 0.0316 | 0.0344 | **0.0258** | +0.0028 [−0.0002, 0.0056] | −0.0086 [−0.0127, −0.0048] |
| Refined representative, real (237, 43) | 0.0333 | 0.0271 | 0.0259 | **0.0223** | −0.0012 [−0.0065, 0.0047] | −0.0037 [−0.0068, −0.0003] |
| Refined stress, real (227, 42) | 0.0654 | 0.0496 | 0.0471 | **0.0327** | −0.0026 [−0.0080, 0.0037] | −0.0144 [−0.0203, −0.0088] |
| Refined stress, synthetic (136, 60) | 0.0682 | 0.0480 | 0.0389 | **0.0342** | −0.0091 [−0.0166, −0.0025] | −0.0047 [−0.0102, 0.0004] |

![MAE by cohort](figures/v2_refined/mae_by_cohort.png)

### Every row each model covers

Five seeds; MAE with p99 absolute error and large errors (≥ 0.25):

| Cohort | O | R |
|---|---|---|
| Development routes (700) | 0.0647, p99 0.448, 62 large | 0.0630, p99 0.441, 40 large |
| Refined representative, real (499) | **0.0300**, p99 0.243, 5 large | 0.0371, p99 0.439, 14 large |
| Refined stress, real (502) | 0.0492, p99 0.397, 22 large | **0.0467**, p99 0.428, 19 large |
| Original pilot, real (634) | **0.0314** | 0.0326 |

### Targeted subsets

Common support, single fit:

| Subset, cohort (rows) | A | O | R | RF |
|---|---|---|---|---|
| Partial ice, stress real (87) | 0.091 | 0.060 | 0.051 | **0.040** |
| Partial ice, stress synthetic (53) | 0.109 | 0.068 | 0.047 | **0.038** |
| Ice within 1 °C, stress real (75) | 0.083 | 0.059 | 0.053 | **0.038** |
| Simulator value ≥ 0.5, stress real (40) | 0.163 | 0.117 | 0.123 | **0.065** |
| High-target underestimation, stress real | 0.112 | 0.078 | 0.087 | **0.044** |
| High-target underestimation, development | 0.124 | 0.112 | 0.112 | **0.099** |

### Development routes, aggregation and controlled ice

Results on the 700 in-domain Phase 10A windows:

| Model | MAE | p99 | Large errors | Partial-ice MAE | Ordering | Route bounds contain route | Max-window MAE vs route |
|---|---|---|---|---|---|---|---|
| A | 0.0805 | 0.503 | 75 | 0.144 | 0.965 | 46% | 0.081 |
| O | 0.0597 | 0.424 | 56 | 0.096 | 0.991 | 74% | 0.060 |
| R | 0.0601 | 0.392 | 43 | 0.101 | 0.985 | 76% | 0.060 |
| RF | **0.0504** | **0.329** | **26** | **0.093** | 1.000 | 62% | **0.052** |

Bounds are narrower for RF (0.23 vs 0.25), and its max-window bias is +0.028. That is why fewer
routes fall inside its bounds even though its window errors are smaller.

| Controlled case | Simulator | A | O | R | RF |
|---|---|---|---|---|---|
| 5% of road iced, on the curve | 1.00 | 0.07 | 0.39 | 0.57 | **0.79** |
| 25% iced on the curve | 1.00 | 0.64 | 0.69 | 0.71 | **0.79** |
| 25% iced on a straight, 5% grade | 0.47 | 0.23 | 0.27 | 0.41 | 0.43 |
| Fully iced, 0% grade | 0.54 | 0.32 | 0.19 | 0.20 | 0.31 |

![Controlled coverage](figures/v2_refined/controlled_coverage.png)

## 6. Limitations

- **Unresolved.** Unsupported unpaved friction combinations stay unresolved: 23.7% of refined
  configurations (24.1% real, 23.3% synthetic). No coefficients were added.
- **Small subsets.** Representative partial ice does not occur, and several subsets have fewer
  than 40 rows.
- **Development routes.** The five routes also guided feature design; the gains confirmed on 46
  independent sub-regions are the more reliable evidence.
- **Region independence.** Sub-regions inside one parent cell are closer than whole cells. The
  parent-cell intervals (15 groups) are reported beside them and are similar.
- **One test.** All comparisons are against the simulator; nothing here is validated against real
  driving.

## 7. Readiness for 100,000 configurations

**Technically ready:**
- screening, cohorts, streaming output and resumable batches all ran at 10,000 configurations;
- the parent process stays flat and the worker tree is about 1.4 GB;
- isolation checks pass.

**Recommended before running:**
1. **Keep representative weather in training.** Use about a third of training configurations
   with no screening, to undo the representative-cohort loss seen with R.
2. **Fix the weather-family bias.** Stratify targeted draws by weather family, or cap the
   rejection rate per family, so selection does not remove families such as snow then warming
   from the partial-ice stratum.
3. **Model features.** Use the compact set plus speed interactions, and optionally the icy-curve
   grades. Drop icy runs and the window scales.

**Config for the full run.** `configs/dataset_v2_full.json` is this config scaled to 10,000
synthetic roads × 5 (50,000 synthetic) and 50,000 real configurations, with seed 2040 and output in
`data/datasets/v2_full`. It samples three drivetrains (FWD, RWD, AWD) instead of four: AWD and 4WD
use the same traction utilisation (0.8) in the simulator, so 4WD rows only repeated AWD. Items 1
and 2 above are not applied yet, and the extra real windows still have to be built.

**Estimated cost** at 50,000 synthetic and 50,000 real configurations:

| Item | Estimate | Basis |
|---|---|---|
| Screening | About 37 min on 6 workers | 65% of rows screened at 2.9 attempts × 0.07 core-s |
| Monte Carlo | About 1.9 h on 6 workers | 14.9 configurations per s |
| Real windows | About 2,700 more windows for about 10 configurations each: 2–3 h in 3 partitions, about 1.8 GB DEM cache | 991 windows in about 1.5 h |
| Total wall time | About 4.5–5.5 h | Windows can be built beforehand |
| Disk | About 2.3 GB, of which 1.6 GB are batch files and can be removed after the final write; DEM cache 1.8 GB | 229 MB per 10,000 |
| Memory | Worker tree about 1.5 GB, parent under 1 GB; plan and roads are held for 100,000 rows | Measured at 10,000 |

## Reproduce

```bash
python scripts/datasets/build_v2_real_windows.py --refined --part 0/3   # and 1/3, 2/3 in parallel
python scripts/datasets/v2_refresh_local.py                             # refreshed local features, exact V1 match
python scripts/datasets/generate_v2_pilot.py --config configs/dataset_v2_refined.json
python scripts/models/v2_refined_experiments.py
```

- **Tables:** in `data/processed/v2_refined/`.
- **Figures:** in `docs/figures/v2_refined/`.
- **Refreshed local features:** `data/experiments/v2_refined/`. Both rebuilds matched the stored
  V1 features exactly (20,820 `large_v1` rows and 7,278 original-pilot rows).
