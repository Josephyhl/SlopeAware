# Pavement temperature calibration protocol (Phase 10C.5A)

Frozen on 2026-12-27, before any calibration run and before any experimental-model
prediction was compared with observations in the calibration or development winters. Three
earlier diagnostics are the only exceptions:

- the production model's equivalence check;
- one pooled MAE of the production model and of the literature configuration over all eligible
  hours, used only to time the code;
- the coverage table below.

Any later change is listed under "Deviations" with its reason.

## Data

- **Stations (13).** VT022, VT023, VT014, VT021, VT018, VT001, NHFN1, NHFNS, NHLRV, 001NH,
  005NH, MA012, MA014. These are the stations that Phase 10C.4D found reliable for pavement
  temperature; MA013 and VT026 are excluded for coverage. No independent quality check
  justifies adding stations.
- **Reserved.** Nothing is downloaded or inspected from VT028, VT035, VT038, VT033 or VT039,
  or for winter 2026-27 at any station. Forcing ends on 1 April 2026.
- **Observations.** IEM RWIS archive. Pavement sensor temperature (`tfs0`) and air temperature
  (`tmpf`), each the nearest valid report within 20 minutes of the hour.
  - Range checks: pavement −40 to 60 °C, air −45 to 40 °C.
  - A pavement value repeated for 24 hours or more is treated as a stuck sensor.
  - Surface-state codes are used only as an evaluation stratifier, and only at Vermont
    stations (Phase 10C.4D). They are never a model input or a fitting target.
- **Forcing.** ERA5 through the Open-Meteo archive (`era5_seamless`), hourly, 1 September to
  1 April each winter: air temperature, dew point, cloud cover, 10 m wind, global shortwave,
  rain and snowfall.
- **Evaluation hours.** 1 December to 31 March.
- **Eligibility.** A station-winter is eligible if at least 50% of its December–March hours
  have a valid pavement temperature. This was decided from coverage alone.

| Partition | Winters | Use |
|---|---|---|
| Calibration | 2019-20, 2021-22, 2022-23, 2023-24 | Fitting and grouped cross-validation |
| Development | 2024-25, 2025-26 | Out-of-time evaluation; never used for fitting |
| Confirmation (reserved) | 2026-27 | Not accessed |

There is no Vermont or New Hampshire archive for 2020-21, and the Massachusetts sites report
no pavement temperature before 2022.

## Model protocol

Every variant runs like the application:

- a dry surface 72 hours before each day;
- ERA5 forcing only;
- no maintenance (the production `none` scenario);
- the 24 hours of that day are kept.

The column variants start each window from a bare-pavement column run, also on ERA5 alone.
That run starts on 1 September at a uniform temperature equal to the mean air temperature of
its first 30 days, with hourly steps and a zero-flux bottom at 2 m. No observed pavement
temperature or surface state enters any run.

## Variants (incremental ablation)

| Id | Change from the previous variant |
|---|---|
| A | ERA5 2 m air temperature as the pavement temperature |
| B | Production single-slab model (absorptivity 0.55, h = 16.7 W/m²K, 120 kJ/m²K) |
| C | Shortwave absorbed as (1 − albedo); asphalt 0.10, road snow 0.60, albedo ramp from 1 to 6 mm snow water equivalent (METRo) |
| D | Longwave exchange: emissivity 0.92 (METRo); sky emission from Brutsaert (1975) with the Unsworth and Monteith (1975) cloud correction |
| E | Conduction column (asphalt 0.1 m, base 0.4 m, subgrade 1.5 m) replacing the slab |
| E-lit | E with the literature convection h = h0 + h_wind·U10 (5.8 + 4.1U, Jürges form as cited by Wang et al. 2014) |
| E-cal | E-lit with albedo_asphalt, h0 and h_wind calibrated |

Leave-one-process-out variants of E-cal:

- production absorptivity instead of albedo;
- no longwave;
- slab instead of column;
- constant h;
- added snow insulation (Sturm et al. 1997 conductivity).

The observed-air diagnostic reruns B and E-cal with RWIS air temperature wherever it exists.
It is not a deployable model.

## Calibration

- **Free parameters.** Only these three, with bounds from the literature:

  | Parameter | Start | Lower | Upper |
  |---|---|---|---|
  | albedo_asphalt | 0.10 | 0.05 | 0.25 |
  | h0 (W/m²K) | 5.8 | 2.0 | 15.0 |
  | h_wind (W·s/m³K) | 4.1 | 0.5 | 6.0 |

- **Fixed parameters.** Every other parameter stays at its literature value. A fixed value may
  be corrected only for a documented error against its cited source, and only before
  calibration.
- **Objective.** Pooled MAE of hourly pavement temperature over the training station-winters.
- **Optimiser.** Nelder-Mead in logit-transformed coordinates (the bounds cannot be crossed),
  starting from the literature values, at most 120 iterations.
- **Grouped cross-validation.** Each fold leaves out one calibration winter and one state (VT,
  NH or MA). It trains only on other winters at stations in other states, so neither the test
  winter nor any station in the test state is seen; neighbouring stations share a state.
  Folds with no eligible test station are skipped.
- **Out-of-fold predictions.** These give the calibration-winter evaluation of E-cal. The final
  parameters are fitted once on all calibration station-winters and evaluated on the
  development winters.

## Metrics (fixed in advance)

- **Errors.** MAE (primary), RMSE and bias of hourly pavement temperature.
  - Day and night, where day means ERA5 shortwave above 10 W/m².
  - Hours with observed pavement between −3 and +3 °C.
- **Freezing classification.** Predicted ≤ 0 °C against observed ≤ 0 °C: precision, recall, F1
  and balanced accuracy; for all hours and for the −3 to +3 °C band.
- **Freeze and thaw timing.**
  - Events are sign changes between runs of at least 3 hours.
  - An event is matched to the nearest predicted event of the same kind within 12 hours.
  - A hit is a match within 3 hours.
- **Strata.** Per station, winter and state. Observed snow or ice against bare (Vermont codes).
- **Coverage.** Hours used against hours available.
- **Uncertainty.** Paired block bootstrap, 2,000 resamples. Blocks are regional storm episodes:
  ERA5 precipitation of at least 0.25 mm/h at any station, plus the dry spell that follows. A
  block starts after 24 dry hours. Every method is resampled with the same weights.
- **Cohort.** All methods are compared on the same hours: observed pavement and every main
  variant finite.

## Decision rules

- **Calibrated versus literature.** A calibrated model is preferred to its literature
  counterpart only if its development MAE is lower and the paired 95% interval excludes zero.
- **Keeping a process.** A process is kept only if removing it from E-cal raises development
  MAE with a paired interval above zero. Otherwise the simpler model is preferred.
- **Regressions.** Every station or winter where the selected model is worse than B or A is
  reported.
- **No black-ice claims.** Results are not described as black-ice prediction.

## Deviations

1. **Fixed values replaced by sourced ones (2026-12-27, before any calibration result was
   read).** A first calibration run was started and stopped unread when the literature review
   returned. The draft values had no source, so they were replaced:

   | Parameter | Draft | Adopted | Source |
   |---|---|---|---|
   | Asphalt k, C | 1.2, 2.0e6 | 1.16, 2.1e6 | MEPDG/LTPP k; METRo C |
   | Base k, C | 1.5, 1.8e6 | 0.95, 2.1e6 | METRo crushed rock |
   | Subgrade k, C | 1.3, 2.4e6 | 1.0, 2.0e6 | METRo sand |
   | Emissivity | 0.95 | 0.92 | METRo |
   | Snow albedo ramp | full at 1 mm | 1 to 6 mm | METRo |
   | Low-density snow conductivity | clamped | Sturm et al. (1997) linear branch | Sturm et al. (1997) |
   | Convection start | 6 + 3U | 5.8 + 4.1U | Jürges form |

   Bounds, metrics, partitions, stations and decision rules are unchanged.
