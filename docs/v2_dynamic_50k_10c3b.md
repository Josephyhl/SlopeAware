# Geographic expansion and 50,000 dynamic-speed configurations (Phase 10C.3B)

This phase audits the road domain, adds about 4,500 real road windows (New England and New
York), expands the dynamic-speed dataset from 20,000 to 50,000 configurations, and runs a
development-only harness over long routes up to 338 km.

Labels are synthetic constraint-exceedance rates from the Monte Carlo simulator. They are not
accident probabilities and have not been validated against real outcomes.

Nothing frozen was changed:
- the v1.0 release, `artifacts/models` and the production friction registry;
- the app's 50 km limit;
- `large_v1` and the reserved test cells.

The experimental models live in `data/models/v2_dynamic_50k` and the app does not use them.

## Summary

- **Highway speeds are not simulated.** The dsp-1 force balance has no aerodynamic drag, and the
  friction registry has no speed dependence. At 100 km/h the omitted drag is 1.7–1.9× rolling
  resistance and about 14% of ice traction. Requested speeds therefore stay capped at 60 km/h,
  and motorway windows are labelled at 40–60 km/h only.
- **Real windows.** 4,468 new training windows (New England 1,605, New York 2,863) and 297
  validation windows. Together with the earlier 1,374 that makes 5,842 training windows, above the
  4,000–5,000 target. Motorways, ramps and bridges were absent or nearly absent before.
- **Dataset.**
  - 50,000 configurations; only 30,006 were simulated (30,000 new, plus 6 retried rows of the
    zero-lane window).
  - All 20,000 earlier labels are identical (maximum difference 0).
  - Half real and half synthetic. One third of training is under ordinary weather in both tiers.
  - Every new requested speed is ≤ 60 km/h. 36,969 rows are eligible.
  - Took 29 min on six workers, with 1.9 GB peak memory and 831 MiB on disk.
- **Best model.** XGBoost with dynamic interactions on 50k:

  | Validation set | 20k | 50k | 95% CI of the change |
  |---|---|---|---|
  | Fixed cohorts | 0.0291 | 0.0231 | −0.0071 to −0.0048 |
  | New expansion cohorts | 0.0292 | 0.0217 | – |
  | Deep snow | 0.051 | 0.040 | – |

  It is significantly better than plain XGBoost and LightGBM on 50k.
- **Rows, not geography.**
  - Spending the 20k row budget over the 50k geography does not help the fixed cohorts (+0.0007,
    CI −0.0006 to +0.0019).
  - It helps the new expansion cohorts a little (−0.0022, CI −0.0040 to −0.0004).
  - Almost all the gain comes from more rows.
- **Development routes.** MAE improves from 0.057 to 0.039.
- **Long routes.** 1,737 km over 8 routes were analysed in 65 min with 0.98 GB peak memory.
  - **Frozen model:** 51% of distance is supported.
  - **Experimental 50k model:** 86.5% of distance has every input in range, but only **4.2%** is
    usable. 94% of long-route distance has a posted speed above 60 km/h, which dsp-1 does not
    simulate.

## 1. Road-domain audit

Scripts: `scripts/models/road_domain_audit.py physics|matrix`.

Outputs in `data/experiments/v2_dynamic_50k/`:
- `audit_features.csv`, `audit_rules.csv`, `audit_outside_features.csv`;
- `audit_categories.csv`, `audit_physical.csv`, `physics_check.csv`.

The matrix compares the 20k training set with the 1,194 km of development-route windows.

### Coverage matrix

| Category | 20k training km | New training km | New validation km | Route share | Frozen usable |
|---|---|---|---|---|---|
| Interstate, motorway | 0 | 332 | 25 | 66% | 38% |
| Ramps and links | 0 | 128 | 9 | 1% | 41% |
| State highway (trunk, primary) | 159 | 687 | 79 | 29% | 82% |
| Secondary | 113 | 175 | 14 | 2% | 40% |
| Rural (tertiary, unclassified) | 368 | 789 | 44 | 2% | 55% |
| Residential | 277 | 685 | 36 | < 1% | 100% |
| Service and driveways | 60 | 190 | 12 | < 1% | 100% |
| Track | 36 | 251 | 8 | < 1% | 0% |
| Bridges and tunnels | 3 | 68 | 7 | – | – |
| Unpaved material | 308 | 890 | 48 | – | – |
| Class-default material | 0 | 441 | 64 | – | – |

![Road categories](figures/v2_dynamic_50k/road_categories.png)

### Hard rules on the development routes, frozen model (share of distance)

| Rule | Blocks | Sole reason |
|---|---|---|
| A feature outside its training range | 43.9% | 35.9% |
| Surface material unknown > 20% | 11.9% | 4.3% |
| Untrained material (concrete) > 5% | 1.4% | 0.4% |
| Posted speed > 40 km/h (frozen speed range) | 99.4% | – |
| Posted speed > 60 km/h (10C.3B physics cap) | 94.0% | – |

The features most often outside their training range:
- `min_turn_radius_m` above its training maximum of 495 m: 34.5% of distance;
- surface temperature above +10.4 °C on the departure day: 14.3%;
- curvature: 2.8%;
- grade: 1.4%.

### Findings

- **An unnecessary rule.** The frozen domain rejects a turn radius *larger* than seen in
  training. A straighter road is less demanding, yet this rule alone blocks about a third of the
  long-route distance.
  - It should be one-sided, but only in the next versioned release. The frozen rule was not
    changed.
  - The 50k experimental domain no longer has this problem, because its training includes
    near-straight motorway windows.
- **Inconsistent definitions,** listed in `DEFINITIONS` and `audit_features.csv`:
  - grade over 5 m versus 20 m;
  - curvature artifacts at OSM vertices;
  - stop direction, ignored for real windows but used live;
  - width taken from the right-of-way;
  - the speed ranges differ between frozen (5–40) and experimental (5–60);
  - class-default material.
- **Class-default material.**
  - Untagged surfaces on motorway, trunk, primary and `_link` edges are taken as asphalt in the
    new windows only, flagged `material_source = "class_default"`.
  - This applies to 441 km of new training road and 9% of route distance.
  - Live inference still treats them as unknown.
- **Physical targets against what the data reaches** (50k training ranges):

  | Quantity | Target | Reached | Note |
  |---|---|---|---|
  | Grade (20 m) | ±30% | −36% to +45% | Met. |
  | Turn radius | 5–5,000 m and straight | 1.2 m to straight | Met. The tight-turn feature is capped at 15 m by definition. |
  | Requested speed | 5–130 km/h | 5–60 km/h | Capped by physics. |
  | Local speed | down to 0 | 0–60 km/h | Met within the cap. |
  | Surface temperature | −40 to +20 °C | −10.9 to +10.5 °C | Not met. The historical weather does not reach the extremes, and no values were fabricated. |
  | Snow depth | 0–100 cm | 0–34 cm | Not met, same reason. |
  | Ice | partial and complete | partial 22%, complete 30% of eligible training | Met. |

## 2. Physics check: why highway speeds wait for a new simulator

Output: `physics_check.csv`. Values are for a sedan, against rolling resistance (0.012) and central
asphalt ice traction (μ 0.15).

| Speed | Omitted drag | Drag / rolling | Share of ice traction | Ice stop (typical driver) |
|---|---|---|---|---|
| 40 km/h | 0.003 g | 0.27× | 2% | 42 m |
| 60 km/h | 0.007 g | 0.61× | 5% | 94 m |
| 100 km/h | 0.020 g | 1.7× | 14% | 262 m |
| 130 km/h | 0.035 g | 2.9× | 23% | 443 m |

- Only 1 of 148 registry rows has a speed domain. The coefficients are synthetic fixtures with no
  validated speed dependence (hydroplaning, speed-dependent μ).
- Labels above 60 km/h would need drag and speed-dependent friction, under a separately versioned
  simulator (`dsp-2`), and must not be mixed with dsp-1 labels.
- So: requested speed ≤ 60 km/h for every new row. Weights are per speed class; motorway is
  {40: 1, 50: 2, 60: 4}.

## 3. New windows and isolation

Script: `scripts/datasets/build_v2_real_windows.py --region ne|ny --split train|validation [--part k/n]`.

- **Grids.**
  - New England uses the earlier grid.
  - New York (−79.85 to −73.75, 40.45 to 45.05) has its own `n` cells with 2×2 sub-cells.
  - Selectors target motorways, ramps, main roads, rural roads, residential streets, private
    driveways, parking, unpaved roads and bridges.
- **New windows.**
  - New England: 1,605 train, 109 validation.
  - New York: 2,863 train, 188 validation.
  - 3DEP failures (HTTP 502 and 504) were retried in a second pass. A few New York cells failed
    twice and are left out.
- **Development routes.** Boston to Stowe, Killington, Mount Snow, Attitash, Wildcat, Wachusett,
  Cambridge and New York City, plus the existing Stowe driveway route.
  - Their 15 km buffer moved 52 train and 12 validation sub-cells to development. No test
    sub-cell was touched.
  - **Unavoidable existing overlap:** 575 train and 195 validation windows from earlier phases lie
    in the new development cells, and 12 train and 2 validation windows share ≥ 20% of their
    length with a route. They are kept, because changing the fixed cohorts would break
    comparability (`overlap.json`, `overlap_windows.csv`).
- **Cross-split corridors.**
  - The New England train build and the New York validation build ran at the same time.
  - 5 New York validation windows on I 90, Barn Road and Warren Road shared a corridor with New
    England training. They were removed before generation (`v2_real_ny/removed_cross_split.json`).
  - After that the plan passes the road, geometry, region and corridor isolation checks.
- **Fixes.**
  - Window ids of the expansion tier are prefixed (`x1-…`), because the New England build reuses
    the cell grid.
  - The zero-lane window (`lanes = 0`) now maps to unknown lanes.
  - The chunked live matcher crashed on a chunk with no nearby line. This is fixed, with a test.

## 4. The 50,000-configuration dataset

Config: `configs/dataset_v2_dynamic_50k.json`. It reuses `data/datasets/v2_dynamic_20k` through
the screening cache and batch files.

| Tier | Train real | Train synthetic | Validation real | Validation synthetic |
|---|---|---|---|---|
| base (20k, unchanged) | 8,000 | 8,000 | 2,000 | 2,000 |
| x1 (new) | 14,000 | 14,000 | 1,500 | 500 |

- **Specification, unchanged:** dsp-1, typical driver, 20 m grade window,
  `unpaved-v2-evidence`, dynamic interaction features, 2,000 trials.
- **New synthetic strata:** highway, ramp, state highway, hairpin and parking, alongside the
  earlier strata.
- **Validation.**
  - The fixed `representative` and `stress` cohorts are unchanged.
  - New cohorts `x1_representative` (1,031) and `x1_stress` (969) sit in independent new regions.

## 5. Models

Script: `scripts/models/dynamic_training_50k.py models|curves`. Plots: `scripts/models/plot_dynamic_50k.py`.

- Hyperparameters are frozen from 10C.3A. Five seeds; the seed spread of MAE is ≤ 0.0007.
- The models took 139 s in all, with 1.8 GB peak memory.

### Validation MAE, mean of five seeds

| Set | 20k xgb | 20k xgb_dyn | 50k xgb | 50k xgb_dyn | 50k lgbm | 50k geography, 20k rows |
|---|---|---|---|---|---|---|
| All eligible (4,624) | 0.0407 | 0.0291 | 0.0297 | **0.0227** | 0.0292 | 0.0288 |
| Fixed cohorts | 0.0368 | 0.0291 | 0.0307 | **0.0231** | 0.0302 | 0.0295 |
| Fixed representative, real | 0.0242 | 0.0223 | 0.0195 | **0.0177** | 0.0198 | 0.0223 |
| Fixed stress, real | 0.0456 | 0.0293 | 0.0374 | **0.0229** | 0.0368 | 0.0304 |
| Expansion cohorts | 0.0485 | 0.0292 | 0.0279 | **0.0217** | 0.0274 | 0.0272 |
| Motorway, ramp, main | 0.0516 | 0.0264 | 0.0258 | **0.0192** | 0.0259 | 0.0242 |
| Speed ≥ 50 km/h | 0.0636 | 0.0293 | 0.0282 | **0.0202** | 0.0282 | 0.0262 |
| New York regions | 0.0491 | 0.0273 | 0.0263 | **0.0204** | 0.0256 | 0.0255 |
| Partial ice | 0.0724 | 0.0334 | 0.0579 | **0.0254** | 0.0530 | 0.0342 |
| Deep snow (≥ 8 cm) | 0.0520 | 0.0507 | **0.0396** | 0.0402 | 0.0404 | 0.0487 |
| Steep (≥ 15% over 20 m) | 0.0414 | 0.0383 | 0.0348 | **0.0286** | 0.0337 | 0.0382 |
| Tight junction (≤ 15 m) | 0.0422 | 0.0312 | 0.0346 | **0.0252** | 0.0335 | 0.0307 |
| Driveway stratum | 0.0335 | 0.0337 | 0.0294 | **0.0262** | 0.0282 | 0.0344 |
| Unpaved, real | 0.0425 | 0.0426 | 0.0330 | 0.0321 | **0.0287** | 0.0334 |

On all eligible validation rows, 50k xgb_dyn against 20k xgb_dyn:
- RMSE 0.048 against 0.062;
- R² 0.985 against 0.974;
- p99 error 0.21 against 0.26;
- errors > 0.2: 24.6 against 52.8 rows.

The "speed ≥ 50 km/h" rows are extrapolation for the 20k models, which were trained at ≤ 40 km/h.

![Model errors](figures/v2_dynamic_50k/model_errors.png)

### Rows against geography (grouped bootstrap, 95% CI)

The "50k geography, 20k rows" model keeps every road and window with at least one configuration,
then fills at random to the 20k row count.

| Comparison | All | Fixed | Expansion | New York |
|---|---|---|---|---|
| Geography only (geo-20k − 20k) | −0.0002 (−0.0012, +0.0008) | +0.0007 (−0.0006, +0.0019) | −0.0022 (−0.0040, −0.0004) | −0.0013 (−0.0036, +0.0008) |
| Rows (50k − geo-20k) | −0.0061 (−0.0070, −0.0053) | −0.0067 (−0.0077, −0.0057) | −0.0051 (−0.0063, −0.0038) | −0.0039 (−0.0056, −0.0023) |

- **Caveat:** spreading the same rows over more roads also gives each road fewer weather draws,
  so the split is approximate.
- **Reading:**
  - on the fixed cohorts the gain is all rows;
  - new geography helps only the new expansion regions, and by a third as much as the extra rows;
  - on deep snow the extra rows give −0.009 and geography −0.002 (not significant).

### Learning curves (50k xgb_dyn, three repeats, whole roads sampled)

| Training rows | Fixed | Expansion | Motorway, ramp, main |
|---|---|---|---|
| 8,034 | 0.0328 | 0.0305 | 0.0276 |
| 16,132 | 0.0274 | 0.0256 | 0.0228 |
| 24,245 | 0.0249 | 0.0239 | 0.0216 |
| 32,345 | 0.0230 | 0.0217 | 0.0192 |

Error is still falling at 100%: −0.0019 on the fixed cohorts from 75% to 100%.

![Learning curves](figures/v2_dynamic_50k/learning_curves.png)

### Development routes and controlled grid

- **Routes.** Matching dynamic Monte Carlo runs from 10C.3A; 725 eligible configurations.

  | Model | MAE |
  |---|---|
  | 20k xgb_dyn | 0.057 |
  | 50k xgb | 0.041 |
  | 50k xgb_dyn | 0.039 |
  | 50k lgbm | 0.045 |
  | Geography-only model | 0.049 |

  - Kancamagus is still the worst route (0.068).
  - Lincoln Gap improves from 0.072 to 0.033.
  - Stowe stays near 0.024.
- **Controlled 5% ice.** The simulator gives 1.00, 20k xgb_dyn 0.90 and 50k xgb_dyn 0.91.
  - Ice on a flat curve: the simulator gives 0.53 and 50k xgb_dyn 0.52, against 0.60 for 20k.
  - Stops on a straight: the simulator gives 0.49 and 50k xgb_dyn 0.46, against 0.33 for 20k.

## 6. Long-distance harness

Script: `scripts/routes/long_routes.py fetch|run|summary`. Output: `data/experiments/long_routes/`.

- **Segmentation.** Each route is cut into cores of ≤ 40 km, each analysed with 1 km padding.
  Only windows whose midpoint lies in the core are kept, so nothing is counted twice.
  - Stretches shared within 30 m with an already-analysed route are skipped (536 km reused).
  - Each segment is checkpointed, so the run resumes after an interruption.
- **Weather.** Each segment is analysed at its estimated arrival time, departing 2026-12-26 14:00 UTC.
- **Resolution.** One full-resolution pass per segment. The speed and elevation profile is kept at
  50 m, and the model windows are the live 2 km windows.
- **Memory** stays bounded by the segment size: 0.98 GB peak, including four workers.

| Route | km | Shared | Analysed | Windows | Frozen supported | Time |
|---|---|---|---|---|---|---|
| boston_cambridge | 8 | 0 | 8 | 5 | 20% | 79 s |
| boston_wachusett | 85 | 7 | 79 | 41 | 61% | 213 s |
| boston_mount_snow | 224 | 79 | 142 | 75 | 92% | 492 s |
| boston_attitash | 236 | 0 | 235 | 124 | 70% | 787 s |
| boston_wildcat | 251 | 231 | 21 | 11 | 36% | 84 s |
| boston_killington | 262 | 4 | 257 | 133 | 69% | 798 s |
| boston_stowe | 333 | 209 | 123 | 65 | 40% | 460 s |
| boston_nyc | 338 | 6 | 329 | 171 | 9% | 980 s |
| **Total** | **1,737** | **536** | **1,194** | **625** | **51%** | **65 min** |

- **Continuity across the 27 segment joins:**
  - elevation median 0.35 m, maximum 12.3 m (a DEM resampling difference at one join);
  - local speed median 0.0 km/h, maximum 7.1 km/h.
- **Posted speeds** come from OSM limits on 92% of distance; the rest uses class defaults.
- **Frozen model.**
  - Supported distance: 51%.
  - Blocking reasons: turn radius above 495 m 34.5%, surface temperature 14.3%, unknown material
    11.9%, curvature 2.8%, untrained concrete 1.4%, grade 1.4%.
  - All supported windows are "limited", because the posted speed is outside the frozen
    5–40 km/h range.
- **Experimental 50k model (distance-weighted).**

  | Condition | Share of distance |
  |---|---|
  | Inputs in range (20k model) | 0.6% |
  | Inputs in range (50k model) | 86.5%; only surface temperature is out, on 13.5% |
  | Material supported | 87% |
  | Posted ≤ 60 km/h | 6% |
  | All three | **4.2%** |

- **Two separate limits.** The app limit (50 km per request) is a latency and API budget, and
  stays. Model applicability is a separate question, decided per window. Window results are
  reported per window and by distance; they are never combined into a route probability under an
  independence assumption.

![Route coverage](figures/v2_dynamic_50k/route_coverage.png)

## 7. Gaps before 100,000 configurations

1. **Highway physics comes first.** On real long routes 94% of distance is above 60 km/h.
   - More dsp-1 rows cannot cover it.
   - A versioned `dsp-2` is needed, with aerodynamic drag, speed-dependent friction from cited
     sources and highway braking, labelled separately.
2. **Weather extremes.** Surface temperatures below −11 °C and snow deeper than 34 cm are absent.
   - They need historical periods that really reach them (for example northern New England cold
     snaps), not synthetic extremes.
3. **Make the frozen radius rule one-sided** in the next versioned release. It is the largest
   single cause of rejection.
4. **Unknown material on secondary and rural roads** (12% of distance). This needs better surface
   evidence, not wider class defaults.
5. **More rows still help.** The learning curves have not flattened.
   - Geography adds little beyond the new regions, so a 100k expansion should favour more
     configurations per road and window under diverse weather, especially deep snow and steep
     grades.
   - New roads are worth adding only for categories that are still thin: bridges (68 km), parking,
     hairpins.
6. **The worst development route is Kancamagus** (0.068), nearly twice the average. Its errors
   have not yet been broken down by location.

## Reproduce

```bash
python scripts/models/road_domain_audit.py physics
python scripts/datasets/build_v2_real_windows.py --region ne --split validation   # then train, ny
python scripts/routes/long_routes.py fetch && python scripts/routes/long_routes.py run && python scripts/routes/long_routes.py summary
python scripts/models/road_domain_audit.py matrix
python scripts/datasets/generate_v2_pilot.py --config configs/dataset_v2_dynamic_50k.json
python scripts/models/dynamic_training_50k.py models && python scripts/models/dynamic_training_50k.py curves
python scripts/models/plot_dynamic_50k.py
```
