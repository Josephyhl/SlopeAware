# Night bias, identifiability and thermal initialisation (Phase 10C.5A.1)

Phase 10C.5A's experimental pavement model removed the production model's daytime
overheating, but it has two problems:
- its night bias worsened to −1.82 °C;
- two of its three calibrated parameters sat at their physical upper bounds.

This phase traces both problems and tests two practical questions:
- published alternatives for incoming longwave radiation and terrain shading;
- how much weather history the pavement column really needs.

**Nothing in production changed:**
- the simulator, the application, the 50k dataset and the ML models;
- no reserved station or 2026-27 observation was accessed;
- the 10C.5A experiment and its outputs are preserved and reproduce unchanged.

**Files:**

| What | Where |
|---|---|
| Model | `src/slopeaware/surface/pavement_v2.py`, now `pavement-v2.1-experimental`; with default settings it reproduces v2.0 bit for bit |
| Script | `scripts/surface/pavement_night_10c5a1.py`: fetch, night, identify, init, evaluate, plots |
| Protocol | `docs/pavement_night_protocol_10c5a1.md`, frozen before any new option was scored |
| Tests | `tests/test_pavement_v2_night.py` (5 new); the 9 tests of 10C.5A still pass |
| Tables | `data/experiments/pavement_10c5a1/` (gitignored) |
| Figures | `docs/figures/pavement_10c5a1/` |

**Reading the numbers:**
- Development winters are 2024-25 and 2025-26: 13 stations, 72,887 hours, of which 39,275
  are night hours with observed air.
- Brackets are paired 95% storm-block bootstrap intervals.
- "Night" means ERA5 shortwave of 10 W/m² or less.

## Summary

| | 10C.5A model | Recommended candidate |
|---|---|---|
| Night bias (°C) | −1.82 | −1.46 |
| Night MAE (°C) | 2.25 | 1.97 (production: 2.15) |
| Overall MAE (°C) | 2.33 | 2.15 [2.04, 2.25] |

1. **Night bias: most of it is the forcing, not the pavement physics.**
   - Replacing ERA5 air and dew point with the observed values removes 0.83 °C of the
     −1.77 °C night bias.
   - Replacing Brutsaert's sky emissivity with a better published formula removes 0.27 °C.
   - Terrain sky view removes 0.01 °C.
   - Initialisation and plausible changes to conductivity or heat capacity move it by at most
     0.2 °C.
   - About −0.66 °C remains even with observed forcing. That is equivalent to roughly
     15 W/m² of missing surface heat. Candidate sources are traffic, trees and the stored heat
     of a road on a warm embankment. None was measured, so none is modelled.
2. **Parameters at their bounds: day and night want opposite values.**
   - Daytime errors alone favour asphalt albedo of 0.35–0.40 and h0 of 20–28 W/m²K, above
     the physical bounds.
   - Night errors alone favour albedo near 0 and h0 of 4–8.
   - With the better longwave formulation and terrain, h0 moves inside its bounds (13.4).
     The albedo still sits at or next to its bound (0.24–0.25) in every fold.
   - Some unmodelled daytime cooling or shading remains. Terrain shading is too small to
     explain it.
3. **Longwave and terrain (physically supported).** On the calibration winters:
   - Prata (1996) replaces Brutsaert, lowering MAE by 0.10 [0.08, 0.12] °C. Dilley and
     O'Brien (1998) is statistically tied.
   - Terrain horizons and sky view from the USGS DEM lower it by a further 0.026 [0.021,
     0.030] °C.
   - Both were adopted under the frozen rule.
4. **Initialisation: a full season is not needed.**
   - A 30-day history starting from a climatological ground profile matches the full-season
     run (MAE 2.153 against 2.149), with a mean warm-up error of 0.05 K.
   - A 72-hour history with the same profile is within 0.11 K, costs 0.05 s per location, and
     does not raise MAE.
   - A uniform start from air temperature is what the app could do today. It costs 0.12 °C of
     MAE at 72 hours.
5. **Recommended candidate.** The Prata + terrain model with refitted parameters.
   - Development MAE 2.15 [2.04, 2.25] °C against:
     - 2.33 for 10C.5A (−0.18 [−0.22, −0.15]);
     - 2.93 for production;
     - 2.95 for ERA5 air.
   - Out-of-fold in the calibration winters: 2.23 against 2.32 for 10C.5A's own out-of-fold
     run (−0.08 [−0.11, −0.05]).
   - Night MAE is now better than the production model's.
   - Freeze and thaw timing is still worse than production at 3 and 6 hours (Regressions).

## 1. Night error decomposition

**Attribution.** Night hours of the development winters, 10C.5A calibrated parameters.
Shapley attribution averages each factor's effect over every order, so contributions add up
and do not depend on sequence.

| Source | Night bias change (°C) | Night MAE change (°C) | How it was isolated |
|---|---|---|---|
| ERA5 air and dew-point error | +0.83 | −0.84 | RWIS observed air and dew point instead of ERA5 |
| Brutsaert longwave estimate | +0.27 | −0.20 | Dilley and O'Brien instead (Prata: +0.33) |
| Terrain sky view | +0.01 | −0.01 | DEM horizons; terrain emits at air temperature |
| Thermal initialisation | −0.19 / +0.02 | +0.16 / −0.02 | 72 h uniform start / climatological profile, against the full season |
| Ground conduction | −0.17 to +0.15 | −0.11 to +0.14 | Conductivity ×0.7–1.3, heat capacity ×0.8–1.2 |
| Remaining (missing heat sources and structure) | −0.66 | — | Observed forcing, Dilley, terrain |

**Implied missing heat.** The model's night response to an extra surface flux is 0.042 K per
W/m². The remaining −0.66 °C therefore corresponds to about 16 W/m² (Prata: 15 W/m²).

This is the size of heat the model lacks at night, not a measurement of any source. Possible
contributors that cannot be separated with these data:
- traffic;
- warmer embankment or bridge structure;
- trees and snowbanks reducing the sky view;
- the air sensor sitting in a shallow cold layer.

**Night bias by condition:**

| Night type | Hours | ERA5 air minus observed air | Observed pavement minus air | 10C.5A bias | Observed forcing + Dilley + terrain |
|---|---|---|---|---|---|
| Clear (ASOS) | 13,538 | −1.33 | +1.06 | −2.39 | −0.86 |
| Cloudy (ASOS) | 24,464 | −0.91 | +0.53 | −1.44 | −0.54 |
| Dry pavement (Vermont) | 6,968 | −0.83 | +1.51 | −2.23 | −1.29 |
| Wet pavement (Vermont) | 6,467 | −0.62 | +0.37 | −1.23 | −0.59 |
| Snow or ice (Vermont) | 1,968 | −0.29 | +0.94 | −1.14 | −0.73 |
| Calm, < 2 m/s (ERA5) | 10,400 | −1.19 | +1.11 | −2.27 | −0.96 |
| Windy, > 5 m/s (ERA5) | 4,496 | −0.48 | +0.41 | −0.68 | −0.11 |

**Notes on the strata.**
- Clear, calm and dry nights carry the largest error. ERA5 misses the cold air near the
  ground at the sensor, but the observed pavement stays well above even the observed air.
  An exposed surface radiating to a clear sky should run colder than the air (the model's own
  test case: −1.5 K). That points to heat from below or a partly obstructed sky.
- Wet nights have smaller errors, consistent with latent heat buffering, which the model has
  only through freezing.
- ASOS sky cover is from the nearest airport, 7–36 km away. It is a proxy for the station's
  sky, not an observation of it.

## 2. Parameter identifiability

**Why the bounds were hit.** Day-only and night-only fits (10C.5A physics, calibration winters)
pull the parameters apart:

| Fit to | Asphalt albedo | h0 | h_wind | MAE |
|---|---|---|---|---|
| Daytime hours only | 0.25 (upper bound) | 15.0 (upper bound) | 2.97 | 2.59 |
| Night hours only | 0.05 (lower bound) | 8.2 | 0.85 | 1.80 |

**Profiles beyond the bounds** (`sensitivity_profiles.png`; diagnostic only, never adopted):
- Daytime MAE is lowest at an albedo of 0.35–0.40 and h0 of 20–28.
- Night MAE is lowest at an albedo of 0 and h0 of 0–4. Night MAE barely depends on albedo,
  as expected.
- The pooled optimum lies outside the box because daytime errors are larger.

**Correlations of estimates** (Gauss–Newton covariance of hourly residuals,
`parameter_correlations.png`):

| Parameter pair | Correlation |
|---|---|
| h0 and h_wind | −0.72 to −0.74 |
| Asphalt albedo and emissivity | −0.69 to −0.71 |
| Conductivity and heat capacity scales | −0.92 |
| Asphalt albedo and h0 | −0.16 to −0.42 |

- The two convection terms are hard to separate. A constant h fits as well (10C.5A).
- Albedo and emissivity both act on surface energy, so fixing emissivity from the literature
  matters.
- The conductivity and heat-capacity scales are nearly unidentifiable separately; only thermal
  inertia matters.

**Literature against calibrated**, by grouped cross-validation (leave one winter and one state
out):

| Model | Calibration out-of-fold MAE | Development MAE | Albedo | h0 | h_wind |
|---|---|---|---|---|---|
| 10C.5A, Brutsaert, literature | 2.42 | 2.45 | 0.10 | 5.8 | 4.1 |
| 10C.5A, Brutsaert, calibrated | 2.32 | 2.33 | 0.25 (bound) | 15.0 (bound) | 1.62 |
| Prata + terrain, literature | 2.29 | 2.28 | 0.10 | 5.8 | 4.1 |
| Prata + terrain, calibrated | 2.23 | 2.15 | 0.25 (bound) | 13.4 | 1.80 |

**Fold spread for the refit:**
- Albedo is 0.24–0.25 in all 8 folds.
- h0 ranges 5.9–15.0, upper bound in 2 of 8 folds.
- h_wind ranges 1.6–6.0, upper bound in 2 of 8 folds.

**Calibrated against literature.** On development data the calibrated Prata + terrain model
beats the literature one by 0.135 [0.091, 0.179] °C, so it is preferred under the frozen rule.
Its albedo still marks a structural gap, discussed under Limitations.

## 3. Longwave radiation and shading

**Clear-sky formulas.** Three published formulas were compared, each with the Unsworth and
Monteith cloud term on ERA5 cloud cover. The equations are as tabulated by Flerchinger et al.
(2009).
- Brutsaert's clear-sky emissivity is 0.55 at −20 °C (dew point −25 °C); Prata gives 0.68 and
  Dilley 0.67.
- In warm air all three agree within 0.02.
- Flerchinger et al. report a −11 W/m² bias for Brutsaert across 21 sites; these results
  agree.

**Calibration winters, literature parameters:**

| Longwave | Terrain | MAE | Change vs Brutsaert, flat | Day bias | Night bias |
|---|---|---|---|---|---|
| Brutsaert | flat | 2.417 | — | +0.95 | −1.31 |
| Prata | flat | 2.316 | −0.101 [−0.124, −0.079] | +1.29 | −0.98 |
| Dilley | flat | 2.318 | −0.099 [−0.118, −0.080] | +1.21 | −1.03 |
| Brutsaert | terrain | 2.394 | −0.023 [−0.027, −0.019] | +0.83 | −1.30 |
| Prata | terrain | 2.291 | −0.127 [−0.148, −0.107] | +1.16 | −0.99 |
| Dilley | terrain | 2.294 | −0.123 [−0.141, −0.106] | +1.08 | −1.04 |

**Terrain.**
- Horizons come from the USGS 3DEP 1 arc-second DEM: 72 azimuths, 90 m to 20 km, with an
  earth-curvature correction.
- Sky-view factors range from 0.92 (NHLRV, Lost River) and 0.94 (NHFN1, Franconia Notch) to
  1.00 (VT001, MA014).
- Maximum horizons range from 3.5° to 26.8°.
- ERA5 direct beam is removed while the sun is below the horizon at its azimuth; diffuse is
  scaled by the sky-view factor.
- The effect is real but small: terrain alone leaves at least 92% of the sky open at every
  station.

**Not modelled.** No tree cover, building or traffic value was assigned to any road.

**Station metadata.** IEM elevations differ from the DEM by 56–96 m at VT022, VT023, VT014 and
001NH. The listed coordinates or elevations are therefore approximate. Near-field horizons
(under 90 m, such as road cuts and snowbanks) are excluded because of this.

**Hypothetical scenarios** (development, Prata + terrain calibrated; not adopted, no
road-specific value claimed):

| Scenario | MAE | Change [95%] | Day bias | Night bias |
|---|---|---|---|---|
| Recommended candidate | 2.149 | — | +0.09 | −1.46 |
| +5 W/m² uniform surface heat | 2.089 | −0.060 [−0.073, −0.046] | +0.32 | −1.24 |
| +10 W/m² | 2.047 | −0.103 [−0.129, −0.075] | +0.55 | −1.02 |
| +20 W/m² | 2.011 | −0.139 [−0.192, −0.083] | +1.01 | −0.59 |
| Sky view −0.1 (for example trees) | 2.097 | −0.052 [−0.062, −0.043] | +0.24 | −1.32 |
| Sky view −0.2 | 2.052 | −0.098 [−0.117, −0.079] | +0.38 | −1.18 |

These show that a few tens of W/m² of night heat, or a 10–20% loss of sky view, would close
much of the remaining night gap. They cannot show which is responsible, and none is supported
by station data.

## 4. Thermal initialisation

**Setup** (development winters, 10C.5A calibrated physics).
- Every option uses only weather before the evaluated day.
- Histories of 72 hours or more run the column bare with hourly steps, then the standard
  72-hour window with surface stores.
- "Cached" starts from the full-season profile computed k days before the 72-hour window,
  without bridging the gap.

**Results.** Warm-up error is the gap to the full-season run.

| History, start | Mean warm-up (K) | 95th pct (K) | MAE change vs full [95%] | Night bias | Runtime per location |
|---|---|---|---|---|---|
| 24 h, uniform first air | 0.51 | 1.39 | +0.10 [0.07, 0.14] | −2.02 | 0.02 s |
| 24 h, climatological | 0.41 | 1.48 | −0.03 [−0.08, 0.00] | −1.79 | 0.02 s |
| 72 h, uniform first air | 0.32 | 0.81 | +0.12 [0.09, 0.16] | −2.02 | 0.05 s |
| 72 h, climatological | 0.11 | 0.26 | −0.01 [−0.03, 0.00] | −1.80 | 0.05 s |
| 7 d, climatological | 0.07 | 0.18 | −0.01 [−0.02, −0.00] | −1.79 | 0.05 s |
| 14 d, climatological | 0.07 | 0.14 | −0.01 [−0.02, −0.00] | −1.79 | 0.07 s |
| 30 d, climatological | 0.05 | 0.09 | +0.00 [−0.00, 0.01] | −1.82 | 0.10 s |
| 92 d, uniform first air | 0.03 | 0.07 | +0.01 [0.01, 0.01] | −1.85 | 0.22 s |
| Full season (from 1 Sep) | 0 | 0 | — | −1.82 | 0.27 s |
| Cache 1 d old, then 72 h | 0.03 | 0.08 | −0.00 [−0.01, −0.00] | −1.82 | 0.05 s |
| Cache 7 d old, then 72 h | 0.11 | 0.27 | −0.02 [−0.03, −0.00] | −1.80 | 0.05 s |
| Cache 30 d old, then 72 h | 0.32 | 0.63 | −0.07 [−0.10, −0.04] | −1.65 | 0.05 s |

**Climatological profile.** It is the annual harmonic of 2009–2019 ERA5 daily mean air
temperature, damped and lagged with depth by the column's own diffusivity. It contains no
data from any evaluated winter.

**Minimum required history.** Under the frozen rule (mean warm-up under 0.1 K and an MAE
interval including zero) it is **30 days with the climatological start**.
- The 7- and 14-day climatological starts also stay under 0.1 K. They fail the rule only
  because they are slightly better than the full season, an interval just below zero.
- The 72-hour climatological start misses the threshold narrowly (0.107 K).

**Practical recommendation for the app.**
- **Climatological profile plus 7–30 days of history.** Open-Meteo's `past_days` allows up to
  92. This costs 0.05–0.10 s per location.
- **Cached states.** A daily-refreshed cache is also accurate, but staleness grows to 0.3 K
  after 30 days.
- **Stale caches** look better on MAE only because a warmer old profile happens to offset the
  cold bias. That is a compensating error, not an improvement.

## 5. Evaluation

**Development winters**, common cohort of 72,887 hours. The calibrated candidate uses
parameters fitted on all calibration winters.

| Model | MAE [95%] | RMSE | Day bias | Night bias | Night MAE | MAE −3…+3 °C | Precision | Recall | F1 | False freezes per 1,000 unfrozen h |
|---|---|---|---|---|---|---|---|---|---|---|
| ERA5 air | 2.95 [2.75, 3.14] | 3.97 | −2.93 | −1.84 | 2.45 | 2.19 | 0.909 | 0.960 | 0.934 | 293 |
| Production | 2.93 [2.79, 3.07] | 3.93 | +2.73 | −0.36 | 2.15 | 2.45 | 0.951 | 0.897 | 0.923 | 141 |
| 10C.5A calibrated | 2.33 [2.19, 2.46] | 3.01 | −0.21 | −1.82 | 2.25 | 1.74 | 0.925 | 0.971 | 0.947 | 241 |
| Prata + terrain, literature | 2.28 [2.17, 2.38] | 3.03 | +0.97 | −1.25 | 1.88 | 1.89 | 0.938 | 0.950 | 0.944 | 190 |
| Prata + terrain, calibrated | 2.15 [2.04, 2.25] | 2.79 | +0.09 | −1.46 | 1.97 | 1.68 | 0.930 | 0.966 | 0.948 | 222 |
| Same, 30-day climatological start | 2.15 [2.05, 2.26] | 2.80 | +0.10 | −1.46 | 1.97 | 1.68 | 0.930 | 0.966 | 0.948 | 222 |

**Paired differences for the calibrated candidate:**

| Against | MAE change [95%] |
|---|---|
| 10C.5A | −0.18 [−0.22, −0.15] |
| Production | −0.79 [−0.89, −0.68] |
| ERA5 air | −0.80 [−0.94, −0.65] |
| Its literature version | −0.14 [−0.18, −0.09] |

**Calibration winters, out-of-fold** (95,348 hours):

| Model | MAE °C | Change vs 10C.5A out-of-fold [95%] |
|---|---|---|
| ERA5 air | 2.73 | — |
| Production | 2.82 | — |
| 10C.5A, out-of-fold | 2.32 | — |
| Prata + terrain, literature | 2.29 | −0.03 [−0.09, 0.03] |
| Prata + terrain, calibrated, out-of-fold | 2.23 | −0.08 [−0.11, −0.05] |

Night bias out-of-fold is −1.17 against −1.49 for 10C.5A.

**Freeze and thaw timing:**

| Model | Development hit within 1 h | 3 h | 6 h | Predicted / observed events |
|---|---|---|---|---|
| ERA5 air | 0.31 | 0.47 | 0.55 | 1,701 / 2,171 |
| Production | 0.46 | 0.74 | 0.83 | 2,977 / 2,171 |
| 10C.5A | 0.50 | 0.68 | 0.73 | 2,118 / 2,171 |
| Prata + terrain, literature | 0.54 | 0.73 | 0.79 | 2,458 / 2,171 |
| Prata + terrain, calibrated | 0.52 | 0.70 | 0.76 | 2,194 / 2,171 |

**Generalisation** (development MAE, °C):

| Station | ERA5 air | Production | 10C.5A | Candidate |
|---|---|---|---|---|
| 001NH | 4.24 | 3.03 | 3.20 | 2.91 |
| 005NH | 3.53 | 2.68 | 2.56 | 2.34 |
| MA012 | 2.28 | 2.89 | 1.95 | 1.86 |
| MA014 | 2.71 | 2.77 | 2.18 | 2.00 |
| NHFN1 | 3.55 | 2.84 | 2.65 | 2.38 |
| NHFNS | 3.58 | 3.00 | 2.80 | 2.62 |
| NHLRV | 2.49 | 3.37 | 2.16 | 1.98 |
| VT001 | 2.85 | 2.47 | 1.98 | 1.78 |
| VT014 | 2.45 | 3.04 | 2.09 | 1.91 |
| VT018 | 3.01 | 2.64 | 2.11 | 1.93 |
| VT021 | 2.55 | 3.12 | 2.21 | 2.06 |
| VT022 | 2.02 | 3.52 | 2.16 | 2.17 |
| VT023 | 2.93 | 2.82 | 2.23 | 2.00 |
| Winter 2024-25 | 2.99 | 2.94 | 2.38 | 2.20 |
| Winter 2025-26 | 2.91 | 2.93 | 2.28 | 2.10 |

**Improvements**
- Overall, night and near-freezing MAE against every reference.
- Night bias: −1.46 against −1.82.
- Day bias near zero.
- All three states and both development winters improve.
- 12 of 13 stations improve on 10C.5A.
- 001NH, a 10C.5A regression against production, now beats production (2.91 against 3.03).

**Regressions**
- **Freeze and thaw timing.** Within 3 h: 0.70 against 0.74 for production; within 6 h: 0.76
  against 0.83.
- **False freezing detections.** 222 per 1,000 unfrozen hours against 141 for production
  (although fewer than 10C.5A's 241).
- **Freezing precision.** 0.930 against 0.951 for production.
- **VT022.** 2.17 against 2.02 for ERA5 air and 2.16 for 10C.5A.
- **Calibration winters, out-of-fold.**
  - MA012: 1.92 against 1.82 for 10C.5A in-sample, and 1.80 for air.
  - VT014 and VT022 are slightly worse than 10C.5A in-sample.
  - Winter 2019-20 is slightly worse than 10C.5A in-sample.

All of these follow from the remaining cold night bias: the model still crosses 0 °C too
readily at night.

## 6. Numerical verification

`tests/test_pavement_v2.py` (9) and `tests/test_pavement_v2_night.py` (5) are deterministic.

| Check | Result |
|---|---|
| v2.1 defaults against v2.0 | identical arrays; 10C.5A runs reproduce with difference 0.0 |
| Dilley and Prata clear-sky values | equal the published formulas; unknown formula raises |
| Cold and warm agreement | formulas agree within 0.02 when warm; Brutsaert at least 0.1 lower when cold |
| Sky view 0.8 and +10 W/m² | both warm the night; energy residual below 1e-3 J/m² |
| Solar position at 42.36 N against the equinox and solstice noon geometry | within 0.3° |
| Energy conservation | unchanged from 10C.5A (≤ 1e-8 J/m² per step) |

## Recommendation for surface-water and evaporation experiments

Use **pavement-v2.1 with Prata (1996) longwave, DEM terrain sky view and shading, and the
refitted parameters**:

| Parameter | Value |
|---|---|
| Asphalt albedo | 0.25 |
| h0 | 13.4 W/m²K |
| h_wind | 1.80 W·s/m³K |

Start each column from the climatological profile with at least 30 days of ERA5 history. Seven
days is an acceptable lighter option.

**Why this model:**
- It is the most accurate on both partitions, and the improvement over 10C.5A is significant
  on both.
- Every addition is a published or measured input. Nothing is invented for individual roads.

**Why it is not final:**
1. **Albedo at its bound.** The asphalt albedo still sits at its upper bound, so about 1 °C of
   daytime surplus is being absorbed by the parameter. Wet-surface evaporation is the leading
   physically plausible candidate, which is exactly what the next phase adds.

   With evaporation:
   - re-run the protocol;
   - albedo should return inside its bounds;
   - if it does not, shading by trees or snowbanks must be measured, not fitted.
2. **Night bias.** −1.46 °C remains. About half is ERA5 air error that no surface model can
   fix. Observed or downscaled air temperature would help more than further pavement physics.
3. **Freeze and thaw timing.** Timing and false-freeze rates remain worse than production.
   Phase-change decisions downstream should be evaluated on those metrics, not on MAE alone.

## Limitations

- **Sky observations.** ASOS sky cover is 7–36 km from the stations. Vermont surface codes are
  the only wet/dry evidence. No station observes downward longwave.
- **ERA5 longwave unavailable.** ERA5's downward longwave would avoid the parameterisation, but
  the Open-Meteo archive does not provide it, and the Copernicus data store requires an
  account.
- **Terrain resolution.** Horizons use a 30 m DEM and approximate station coordinates. Trees,
  snowbanks and buildings, which matter most on mountain roads, are not represented.
- **Re-used development winters.** They are the third use of these winters (10C.4D, 10C.5A,
  here). The choices made here used calibration winters, but the reported gains are still not
  a confirmation. Winter 2026-27 at the five reserved stations remains the untouched test.

## Sources

- Prata A.J. (1996) Q. J. R. Meteorol. Soc. 122, 1127–1151.
- Dilley A.C., O'Brien D.M. (1998) Q. J. R. Meteorol. Soc. 124, 1391–1401.
- Brutsaert W. (1975) Water Resour. Res. 11, 742–744.
- Unsworth M.H., Monteith J.L. (1975) Q. J. R. Meteorol. Soc. 101, 13–24.
- Flerchinger G.N. et al. (2009) Water Resour. Res. 45, W03423.
- NOAA Global Monitoring Laboratory, general solar position equations.
- USGS 3D Elevation Program, 1 arc-second DEM (public).
- ERA5 via the Open-Meteo archive API: hourly direct and diffuse shortwave, and daily mean air
  temperature 2009–2019.
- IEM RWIS and ASOS archives.

## Reproduction

```bash
python scripts/surface/pavement_night_10c5a1.py fetch
```

```bash
python scripts/surface/pavement_night_10c5a1.py night
```

```bash
python scripts/surface/pavement_night_10c5a1.py identify
```

```bash
python scripts/surface/pavement_night_10c5a1.py init
```

```bash
python scripts/surface/pavement_night_10c5a1.py evaluate
```

```bash
python scripts/surface/pavement_night_10c5a1.py plots
```

The steps need the 10C.5A inputs (`scripts/surface/pavement_calibration_10c5a.py prepare`). `identify`
takes about 30 minutes on 7 processes.
