# Phase 10C.2: Dataset V2 pilot and local surface features

This phase tests the two remedies proposed in [Phase 10C.1](model_diagnostics_10c1.md):
- **Better data:** targeted synthetic roads plus real road geometry.
- **Better features:** grades and run lengths measured where the surface is actually icy or snowy.

All labels still come from the Monte Carlo simulator. Every model here predicts **synthetic
constraint exceedance**, not real-world risk. The frozen v1.0 release is unchanged. The
experimental models live in `data/experiments/v2_pilot/models/` and are not used by the app.

## Summary

- **Pilot dataset.** 10,000 configurations at 2,000 trials each: 5,000 on synthetic roads and
  5,000 on 853 real New England road windows from OSM and USGS 3DEP.
  - 7,278 configurations (73%) are eligible for training. 2,255 (23%) are unresolved, mostly
    unpaved materials without friction parameters; these are kept as unresolved, never filled in.
  - Generation took 10.5 minutes on 6 workers, with a 1.4 GB peak for the whole process tree.
- **Feature effect.** Measured on the five Phase 10A development routes, with five seeds per
  model on combined V1+V2 data:
  - local surface features lowered MAE from 0.076 ± 0.003 (D0) to 0.066 ± 0.001 (D);
  - large errors fell from 86 to 62;
  - against the frozen model's 0.0805 and 75 large errors, that is an 18% lower MAE.
  - On the geographically independent V2 validation roads the features made no difference
    (0.0316 vs 0.0323).
- **Data effect.**
  - Training on V2 data extends prediction coverage on real roads from 52% to 96%. Over all
    V2 real validation rows, MAE falls from 0.094 (frozen) to 0.032.
  - On the rows the frozen model already covers, combined data helps slightly: MAE 0.0325 vs
    0.0389, 95% CI of the difference −0.011 to −0.002.
  - A model trained on V2 alone (B, 5,899 rows) is worse than the frozen model on
    `large_v1` validation and on the development routes. The pilot is not large enough to stand
    alone.
- **Controlled 5% ice.** In the 10C.1 test, 5% of a 5% grade iced on a curve. The simulator gives
  1.0 and the frozen model 0.07; D gives 0.42 and C 0.48. That is better, but still far below
  the simulator.
- **Route aggregation.** D's route bounds contain the simulated route value in 84% of 50 runs,
  against 46% for the frozen model.
- **Multi-scale features.** The 25/50/100/250 m window features are near-duplicates of each
  other (Spearman ρ > 0.98), and an ablation over scales shows no difference beyond seed noise.
  The useful signal is in the simpler features: grade measured on ice and snow, icy share of
  climbs, hazard run counts and lengths, and ice thickness on steep sections.
- **Sampling yield.** Targeted surface sampling under-delivered:
  - only 31% of "partial ice" draws ended with partial ice at the analysis time;
  - ice within 1 °C of freezing reached 9–11% of eligible rows, against the 20% aimed for.
  - Geometry targets did land: icy climbs of 4–12% doubled, stop-free roads went from 16% to
    58–87%, and junction radii under 15 m from 0% to 13–41%.

The improvement on the development routes is real but narrow. Those five routes motivated the
features, so part of the gain may not transfer. The independent validation set has only
12 regions. **No model here should replace the frozen release yet.**

## 1. Data

### Real road windows

| Item | Value |
|---|---|
| Source | Geofabrik OSM extracts for VT, NH, ME, MA, CT, RI (784 MB), USGS 3DEP 1 m / 1/3″ COG range reads (305 MB cached) |
| Grid | 0.5° × 0.4° cells, split 70/15/15 by cell: 149 train, 33 validation, 31 test (not built) |
| Development exclusion | 11 cells within 15 km of any Phase 10A route, the Stowe study area or the live App Gap route |
| Windows | 853 (634 km): 719 train, 134 validation, from 75 train and 13 validation cells |
| Length | 224 / 619 / 1,678 m (p5 / median / p95), 200–1,950 m |
| Strata | 324 rural, 210 residential, 205 main, 114 private |
| Features | 43% contain a junction turn, 10% a stop, 6% a bridge |
| Material by length | 444 km asphalt, 103 gravel, 52 compacted, 21 dirt, 8 ground, 6 other |
| Rejected candidates | 12,564 unknown material, 5,909 too short, 55 corridor in another split, 2 terrain failures |

**Window construction.**
- A walk follows one OSM corridor and allows at most one junction turn.
- Geometry goes through the same 5 m resampling and σ = 10 m smoothing as Live mode, and
  bridge decks are interpolated between abutments.
- Material comes from OSM `surface` and `tracktype` tags. Windows with any untagged section are
  rejected rather than assigned a default.

**Isolation, checked when the plan is built:**
- no road, geometry hash, weather seed or simulation seed is shared across splits;
- no OSM corridor (way name or id) appears in two splits;
- every real window inherits its cell's split.

The test cells were never built, so they remain available for a final evaluation.
`large_v1` test labels, `targets.csv` and `diagnostics.csv` were not read.

### Synthetic roads

There are 1,000 roads with 5 configurations each, split 80/20 into train and validation. Road strata:

| Stratum | Share | What it changes |
|---|---|---|
| general | 35% | Lengths 200–2,000 m, grades 1–25% |
| climb | 25% | Grades 4–12% |
| long climb | 15% | Grades 4–12%, 1,200–2,000 m, no stops |
| junction | 10% | Radius 8–15 m, 200–600 m long |
| gravel | 15% | Gravel, dirt and mixed materials |

Across all strata:
- half the roads have no stops;
- half are rendered as 7–60 m polylines and smoothed like real routes;
- widths run 3–15 m, unknown on 30% of roads.

### Weather and surface strata

| Stratum | Configurations | Construction |
|---|---|---|
| partial ice | 2,502 | Thaw–refreeze weather plus seepage or shade patches covering 1–50%, anchored on climbs, descents, curves, stops or anywhere |
| thin ice | 1,958 | Freezing rain, rain then freeze, mixed precipitation or repeated freeze–thaw, with a baseline of −3 to +1 °C and weaker precipitation |
| freeze–thaw | 1,516 | Freeze–thaw families |
| partial snow | 1,507 | Snow families plus maintenance or shelter patches covering 5–50%, on curves, descents or anywhere |
| snow | 1,489 | Snow families |
| general | 1,028 | `large_v1` weather mix |

Maintenance scenarios follow `large_v1`, excluding "unknown".

### Realized composition

Shares among eligible rows:

| Condition | `large_v1` train+val | V2 synthetic | V2 real |
|---|---|---|---|
| Any ice | 38% | 39% | 43% |
| Partial ice, 0–50% of road | 3.4% | 6.7% | 7.8% |
| Ice within 1 °C of freezing | 7.7% | 9.5% | 11.3% |
| Icy climb of 4–12% | 11% | 21% | 21% |
| Partial snow | 3.4% | 4.6% | 4.3% |
| No stops | 16% | 58% | 87% |
| Turn radius under 15 m | 0% | 13% | 41% |

Within each stratum, the surface at analysis time often did not match the stratum's aim:

| Stratum | No ice | Partial ice | Full ice | Ice within 1 °C | Partial snow |
|---|---|---|---|---|---|
| partial ice | 51% | 31% | 18% | 12% | 0% |
| thin ice | 45% | 0% | 55% | 38% | 0% |
| partial snow | 60% | 11% | 29% | 0% | 28% |

Patches only matter when the weather actually leaves ice or snow there at the analysis time.
Sampling inputs is therefore not enough: the 100,000 run needs acceptance sampling on the
realized surface state (Recommendations, item 2).

### Unresolved configurations

There are 2,255 unresolved configurations (23%; `large_v1` had 9%).
- **By material:** gravel 695, compacted 444, asphalt–dirt 297, dirt 259, asphalt–gravel 244,
  asphalt 182, ground 81, fine gravel 30, sand 18, concrete 5.
- **Reasons:** almost all are a material and surface-state pair without friction parameters, for
  example dry, icy or wet compacted gravel.
- **Asphalt cases:** 182 are asphalt-dominant. 81% of them have an unpaved section inside the
  window; the rest are chain or sock combinations the simulator does not support.

None were filled with default parameters. Because of this, about a quarter of real New England
configurations (24.5%) remain outside what any of these models can estimate.

## 2. Local surface features

`src/slopeaware/surface/local.py` computes 33 deployment-available features from the surface
reconstruction, profile and geometry. They use no friction coefficients, simulator outputs or
targets:
- **Directional grades:** the maximum uphill and downhill grade on ice, on snow, and on ice at or
  above −1 °C.
- **Window maxima:** the highest mean icy climb grade, icy descent grade and snow grade, and the
  ice share, over any 25, 50, 100 or 250 m stretch.
- **Run lengths:** the longest continuous icy climb, icy descent and climb (climbs ≥ 4%), and the
  icy share of climbing distance.
- **Steep sections:** the maximum ice thickness on sections of 8% or steeper.
- **Curvature:** the maximum curvature on icy climbs, icy descents and snowy descents.
- **Icy sections:** the warmest surface temperature and the most water film on icy sections, left
  missing when there is no ice.
- **Hazard runs:** the count of separate icy or snowy runs, and the length of the shortest.

V1 feature extraction is unchanged. All 20,820 eligible `large_v1` train and validation rows were
rebuilt from their stored plans, and their V1 features matched the stored ones exactly (maximum
difference 0.0), so V1 rows can carry local features and be combined with V2 (model D).

A redundancy filter drops a local feature when its Spearman ρ with an already kept feature
exceeds 0.98, measured on V2 train. It kept 17 of the 33:
- the 50, 100 and 250 m window features all duplicate the 25 m ones;
- the maximum uphill and downhill grade on ice duplicate the 25 m icy climb and descent grades;
- `icy_max_water_mm` duplicates `estimated_water_mm`.

## 3. Experiments

All models use the frozen model's XGBoost logistic architecture and hyperparameters (577 trees,
depth 8), with no tuning.

| Model | Training data | Features | Rows | Fit |
|---|---|---|---|---|
| A | `large_v1` (frozen v1.0) | V1 (84 used) | 17,125 | – |
| B | V2 | V1 | 5,899 | 2.4 s |
| C | V2 | V1 + 17 local | 5,899 | 2.6 s |
| D0 | `large_v1` + V2 | V1 | 23,024 | 4.0 s |
| D | `large_v1` + V2 | V1 + 17 local | 23,024 | 4.5 s |

- **Data effect:** B against A, and D0 against A.
- **Feature effect:** C against B, and D against D0.
- **Seeds:** each model was refit with five seeds and column orders. Refits of the same
  specification differ by up to 0.008 MAE on the development routes, so single-fit differences
  of that size are noise.

### Seed-averaged MAE

The table gives the mean ± sd over five seeds, with large errors (≥ 0.25) in parentheses. A is
deterministic; its V2 real figure includes rows outside its training domain.

| Set (rows) | A | B | C | D0 | D |
|---|---|---|---|---|---|
| Development windows, 5 routes (700) | 0.0805 (75) | 0.0884 ± 0.0012 (100) | 0.0812 ± 0.0021 (73) | 0.0760 ± 0.0034 (86) | **0.0660 ± 0.0014 (62)** |
| V2 validation, real (634) | 0.0935 (73) | 0.0374 ± 0.0006 (24) | 0.0371 ± 0.0006 (27) | **0.0316 ± 0.0005 (15)** | 0.0323 ± 0.0006 (14) |
| `large_v1` validation (3,695) | 0.0244 (23) | 0.0468 ± 0.0006 (117) | 0.0457 ± 0.0001 (110) | **0.0238 ± 0.0002 (20)** | 0.0239 ± 0.0002 (20) |

![MAE by evaluation set](figures/v2_pilot/mae_by_set.png)

### Common coverage and grouped bootstrap

Comparisons on rows inside every model's training domain, with 95% intervals from 1,000 grouped
bootstrap resamples: by region for real roads, by road for synthetic, by route window on the
development set.

| Set | Rows (groups) | D0 − A | D − D0 | D − A | C − B |
|---|---|---|---|---|---|
| V2 validation, real | 327 (12) | −0.0064 [−0.011, −0.002] | +0.0007 [−0.002, 0.004] | −0.0057 [−0.011, 0.000] | +0.0009 [−0.003, 0.005] |
| V2 validation, synthetic | 327 (87) | −0.0030 [−0.006, 0.000] | −0.0016 [−0.005, 0.001] | −0.0047 [−0.008, −0.002] | −0.0031 [−0.007, 0.001] |
| `large_v1` validation | 3,628 (812) | −0.0005 [−0.001, 0.000] | +0.0008 [0.000, 0.001] | +0.0003 [−0.001, 0.001] | 0.0000 [−0.001, 0.001] |
| Development windows | 700 (28) | −0.0061 [−0.014, 0.002] | −0.0131 [−0.021, −0.007] | −0.0192 [−0.032, −0.008] | −0.0063 [−0.015, 0.003] |

These intervals come from the single fit in `bootstrap.csv`. The seed spread above is a second,
independent source of uncertainty.

**Prediction coverage**, meaning every numeric input inside the model's training range:

| Set | A | B | C | D0 | D |
|---|---|---|---|---|---|
| V2 validation, real | 52% | 96% | 96% | 96% | 96% |
| V2 validation, synthetic | 45% | 96% | 96% | 98% | 98% |
| `large_v1` validation | 100% | 98% | 98% | 100% | 100% |

### Targeted subsets

The table gives MAE on each model's own coverage, single fit. Row counts are small: on V2 real
validation, partial ice has 63 rows, localized snow 26 and ice within 1 °C 65.

| Subset | Set | A | D0 | D |
|---|---|---|---|---|
| Partial ice | Development | 0.144 | 0.131 | **0.104** |
| Partial ice | V2 real | 0.070 | 0.061 | **0.051** |
| Partial ice | V2 synthetic | 0.089 | 0.058 | **0.053** |
| Localized snow | V2 real | 0.059 | 0.067 | **0.058** |
| Localized snow | V2 synthetic | 0.087 | 0.057 | **0.049** |
| Ice within 1 °C | V2 real | 0.065 | 0.060 | **0.055** |
| Simulator value ≥ 0.5 | V2 real | 0.104 | 0.047 | **0.047** |
| Full ice | Development | 0.115 | 0.107 | **0.090** |

High-target underestimation is the mean shortfall where the simulator value is ≥ 0.5. On the
development windows it is 0.124 for A, 0.141 for D0 and 0.130 for D (seed mean). The local
features do not fix the tendency to under-predict severe windows.

### Development routes, ordering and route aggregation

![Development windows](figures/v2_pilot/development_scatter.png)

- **Vehicle ordering.** The share of setup pairs ordered as the simulator ordered them, where the
  simulator differs by more than 0.05, over 681 pairs: A 0.965, B 0.993, C 0.999, D0 0.993,
  D 0.994.
- **Route aggregation.** This uses the 10C.1 bounds: from the largest window value to the sum of
  all window values. Results over 50 full-route simulations:

| Model | Max-window MAE vs route | Bias | Bounds contain route | Mean width |
|---|---|---|---|---|
| A | 0.081 | +0.066 | 46% | 0.22 |
| D0 | 0.064 | +0.021 | 76% | 0.26 |
| D | **0.040** | +0.008 | **84%** | 0.26 |

### Controlled experiments

These use the 10C.1 setup: 1 km of road, a 5% grade, an 80 m curve, −2.65 °C surface, 30 km/h,
and an SUV with AWD on all-season tires.

![Controlled experiments](figures/v2_pilot/controlled.png)

| Case | Simulator | A | B | C | D0 | D |
|---|---|---|---|---|---|---|
| 5% of road iced, on the curve | 1.00 | 0.07 | 0.22 | **0.48** | 0.12 | 0.42 |
| 10% iced | 1.00 | 0.39 | 0.36 | 0.60 | 0.40 | **0.65** |
| 25% iced | 1.00 | 0.64 | 0.75 | 0.72 | 0.57 | 0.71 |
| Fully iced, 0% grade | 0.54 | 0.32 | 0.73 | 0.57 | 0.41 | 0.21 |
| 25% iced on a straight, 5% grade | 0.47 | 0.23 | 0.32 | 0.38 | 0.17 | 0.32 |

- **Small patches.** The local features move small icy patches the right way: at 5% coverage the
  prediction rises from 0.07–0.12 without them (A, D0) to 0.42–0.48 with them (D, C).
- **The plateau.** No model learns that the simulator saturates: once a curve on a grade is
  icy, any coverage gives 1.0.
- **Flat ice.** On a fully iced flat curve D gives 0.21 against the simulator's 0.54, worse
  than A's 0.32.

### Scale ablation

The ablation used combined data, the 13 single-scale local features, and then every feature of
one window scale. Results are means over three seeds:

| Scales added | Development MAE | V2 real MAE |
|---|---|---|
| None | 0.0646 ± 0.0017 | 0.0323 ± 0.0005 |
| 25 m | 0.0646 ± 0.0017 | 0.0326 ± 0.0002 |
| 50 m | 0.0649 ± 0.0020 | 0.0322 ± 0.0007 |
| 100 m | 0.0662 ± 0.0007 | 0.0325 ± 0.0007 |
| 250 m | 0.0658 ± 0.0015 | 0.0317 ± 0.0006 |
| All four | 0.0656 ± 0.0013 | 0.0326 ± 0.0002 |

**No window scale helps.** D's top local features by total gain are:

| Feature | Share of gain |
|---|---|
| `icy_climb_grade_25m` | 13% |
| `max_uphill_grade_on_snow_pct` | 5.0% |
| `steep_ice_max_thickness_mm` | 2.3% |
| `hazard_run_count` | 2.0% |
| `min_hazard_run_m` | 1.7% |

`icy_climb_grade_25m` is a near-copy of the maximum uphill grade on ice (ρ = 0.999), so the
signal is directional grade on ice, not the window.

## 4. Performance on the M1 Pro, 16 GB

All figures below were measured.

| Step | Wall time | Peak memory | Disk |
|---|---|---|---|
| Real windows: 182 cells, 853 windows | 43 min for the final resumable run, after an earlier run stalled on catalog outages. OSM load takes 30 s; the rest is mostly USGS catalog latency, with 502/504 retries | not measured | 5 MB windows, 305 MB DEM cache, 784 MB OSM extracts |
| Generation: 10,000 × 2,000 trials, 6 workers | 10.5 min (15.9 per s; 0.27 core-s each) | 1.42 GB process tree, 0.51 GB parent | 209 MB |
| Rebuilding `large_v1` local features, 6 workers | 85 s | – | 8 MB |
| Experiments: 5 models, 20 seed refits, 18 ablation fits, bootstrap | 3.0 min | 1.36 GB | 12 MB of models |
| Inference | A 13.9 ms per 1,000 rows (release predictor with checks); B–D 4.8–6.4 ms | – | – |

**Reliability.**
- Generation writes each 120-configuration batch to disk and resumes from the last batch.
- The window build checkpoints per cell. Cells whose 3DEP catalog query fails are left for a
  rerun; one cell needed it.

### Estimated cost of 100,000 configurations

| Item | Estimate | Basis |
|---|---|---|
| Labelling | 7.5 core-hours, about 1.8 h on 6 workers | Measured 0.27 core-s per configuration |
| Acceptance sampling for surface targets | Up to 2× labelling, 3–4 h | About a third of targeted draws realize the target; rejected draws are cheap until the simulator runs |
| Real windows | About 4,200 windows for 50,000 configurations at 12 each: about 3.5 h, about 1.5 GB DEM cache | Measured 3.0 s per window |
| Candidate supply | Needs about 5× more windows per cell, or a finer grid | The pilot stopped at 12 per cell; 12,564 candidates were rejected for unknown material |
| Dataset on disk | About 2.1 GB | 209 MB per 10,000 |
| Peak memory | About 1.5 GB for workers. The parent would reach 4–5 GB if results are still gathered in memory before writing, so stream from the batch files | Measured 0.51 GB parent at 10,000 |
| Training | Under 1 minute per fit at about 120,000 rows | 4.5 s at 23,000 rows |

## 5. Recommendations, in priority order

1. **Do not replace the frozen model.**
   - D is the best candidate: its development-route MAE is 18% lower, its large errors 17% fewer,
     and its route bounds contain the route value in 84% of runs instead of 46%.
   - But the features were designed after studying those same routes. On independent validation
     roads they add nothing measurable, and those roads cover only 12 regions.
2. **Before the 100,000 run, accept draws on the realized surface.**
   - Resample weather and patches until the surface reconstruction at analysis time shows the
     targeted state: partial ice of 1–50%, ice within 1 °C, partial snow.
   - Sampling inputs alone gave a 31% yield for partial ice and left near-freezing ice at 10%.
3. **Keep a compact local feature set.**
   - Keep the 13 single-scale features plus the directional grade on ice; drop the
     50/100/250 m families.
   - Add a curve-on-grade-on-ice interaction. The controlled plateau, where the simulator gives
     1.0 at any icy coverage on a graded curve, is still not learned.
4. **Enlarge validation before trusting differences.**
   - Build more validation cells (at least 30 regions with windows) and keep the 31 test cells
     sealed.
   - Re-run the comparison with seed repeats as standard.
5. **Unpaved materials.**
   - About 23% of configurations, and about a quarter of real windows, are unresolved for lack of
     friction parameters.
   - Either source published parameters for compacted gravel, dirt and ground in each surface
     state, with citations, or keep these roads explicitly outside the model's applicability.
     Do not fill them in.
6. **Engineering for 100,000.**
   - Stream the final write from batch files.
   - Raise the per-cell window cap with a finer grid.
   - Cache 3DEP catalog responses per tile, so service outages cost reruns, not hours.

## Reproduce

```bash
python scripts/datasets/build_v2_real_windows.py   # OSM extracts in data/raw/osm, resumable
python scripts/datasets/generate_v2_pilot.py       # data/datasets/v2_pilot, resumable
python scripts/datasets/v2_reconstruct_v1.py       # large_v1 train/validation local features
python scripts/datasets/v2_pilot_summary.py        # data/processed/v2_pilot/dataset_summary.json
python scripts/models/v2_experiments.py          # models, tables and figures
```

Outputs:
- **Tables:** `data/processed/v2_pilot/` holds `metrics.csv`, `bootstrap.csv`,
  `seed_repeats.csv`, `development_*.csv`, `aggregation.csv`, `controlled.csv`,
  `scale_ablation.csv`, `local_redundancy.csv`, `importance_D.csv` and `performance.csv`.
- **Figures:** `docs/figures/v2_pilot/`.
