# Protocol: surface water, evaporation and road drying (Phase 10C.5B)

This protocol was frozen before any variant below was scored or fitted. It extends the 10C.5A
and 10C.5A.1 protocols. Every rule of those two protocols still applies, notably:
- the partitions;
- the reserved stations and winter;
- the grouped folds and parameter bounds;
- the paired storm-block bootstrap.

## Data

**Same inputs as 10C.5A.1.** No new observation is downloaded.
- **Forcing:** ERA5 forcing from Open-Meteo, with the 10C.5A.1 terrain shading and sky view.
- **Temperature target:** RWIS pavement temperature at the 13 stations.
- **Partitions:**
  - calibration: 2019-20, 2021-22, 2022-23 and 2023-24;
  - development: 2024-25 and 2025-26.

**Surface-water evidence.** Only the Vermont surface codes, harmonised as in 10C.4D:
- **Groups used:** bare_dry (Dry), bare_liquid (Moist, Wet, Wet Below Freezing) and frozen (Slush, Frost, Snow/Ice Warning).
- **Excluded:** alert (Snow/Ice Watch) and unknown hours.
- **Not used:** New Hampshire codes (inconsistent). Massachusetts reports no codes.
- **Role of the codes:** they decide whether a moisture process is kept (a structural choice). They are never fitted.

**Air pressure.** From each station's IEM elevation, using the US Standard Atmosphere.

**Precipitation.** From ERA5 at each station. An hour is precipitating if rain plus snow water
equivalent is at least 0.1 mm.

## Physics (surface-water-v1, `src/slopeaware/surface/surface_water.py`)

**Bulk vapour transfer with the Lewis analogy.** The moisture transfer coefficient equals the
sensible-heat coefficient h = h0 + h_wind·U10 already in the energy balance (METRo `balanc.f`
uses one coefficient for both):

    E = h / c_p · 0.622 · (e_s(T*) − e_a) / p      [kg m⁻² s⁻¹ = mm s⁻¹]

| Term | Definition |
|---|---|
| c_p | 1005 J kg⁻¹ K⁻¹ |
| T* | surface temperature at the start of the step (explicit) |
| e_a | saturation vapour pressure at the ERA5 dew point, capped at air temperature |
| e_s | saturation over water; over ice when the surface is at or below 0 °C and holds no liquid water |
| saturation formulas | Alduchov and Eskridge (1996) |

**Latent heat** (METRo and NORTRIP constants):
- L_v = 2.501×10⁶ J/kg;
- L_f = 3.34×10⁵ J/kg (the production value);
- L_s = L_v + L_f, so that every phase path has the same enthalpy.

**Processes:**
- **Evaporation (C)** draws only on liquid water, never more than is stored.
- **Sublimation (E)** draws only on snow and ice, when no liquid water is present: fresh snow, then packed snow, then ice.
- **Condensation (E)** deposits dew as liquid above 0 °C and frost as ice at or below 0 °C, on wet or dry pavement (METRo SRFHUM; NORTRIP).
- **Energy coupling:** the latent energy of each step leaves or enters the top node of the energy balance.
- **Missing dew point:** where it is needed, the stores become unknown.

**Drainage:**
- **Exponential (production, A–C):** water above 0.5 mm drains at 0.5 per hour.
- **Overflow (D):** water above the storage capacity of 0.5 mm runs off within the step.
- **Why overflow:** METRo (0.2 mm, 333 s relaxation), RoadSurf 1.1 (1 mm clip) and NORTRIP (0.6 mm instant) all remove the excess within minutes.
- **Capacity:** the production value of 0.5 mm, which lies inside the published 0.2–1.0 mm range, is kept. 0.2 mm (METRo) and 1.0 mm (RoadSurf) are reported as sensitivity runs only.

**Not included:**
- salt chemistry;
- traffic spray or wear;
- snow compaction (unchanged);
- plowing.

## Variants (fixed parameters)

| | Model |
|---|---|
| A | Production surface model (`pavement_v2.PRODUCTION`: slab, no longwave, 72 h from first air) |
| B | 10C.5A.1 recommended model: Prata, terrain, column, refitted albedo 0.25, h0 13.4, h_wind 1.80, 30-day climatological column start, stores from 72 h before each day, no evaporation |
| C | B + evaporation |
| D | C + overflow drainage |
| E | the adopted C or D + dew/frost, + sublimation, + both |

All B–E variants share B's parameters and initialisation.

## Selection rules (calibration winters, fixed parameters)

**Statistics.**
- Temperature uses all 13 stations; surface metrics use Vermont only.
- Identical cohorts: rows where every compared method has a value.
- Intervals are paired 95% storm-block bootstrap intervals, 2,000 draws.

**Rules.**
1. **C** is kept unless either of these is significantly worse than B (interval above zero):
   - temperature MAE;
   - false frozen-alarm rate.
2. **D** is adopted over C only if all of these hold:
   - the upper bound of its temperature MAE difference is at most +0.02 °C;
   - at least one of these improves with its interval excluding zero: false frozen-alarm rate, wet/dry balanced accuracy, frozen/bare balanced accuracy;
   - none of the three is significantly worse.
3. **E** applies the same rule against the adopted C or D, for dew/frost and for sublimation separately. If both pass, the combination must also pass, or only dew/frost is kept.

## Recalibration

**Fit.**
- Refit asphalt albedo, h0 and h_wind on the adopted structure.
- Same bounds (not widened), start, logit coordinates and Nelder–Mead settings as 10C.5A.1.
- Same leave-one-winter-and-one-state-out folds, plus an all-winter fit.
- Objective: pavement temperature MAE.
- Fixed and never fitted: storage capacity and drainage.

**Decisions.**
- **Recalibrated against fixed:** the recalibrated model is preferred over the fixed-parameter one if both hold on development winters:
  - MAE is lower with the interval excluding zero;
  - the false frozen-alarm rate is not significantly worse.
- **Albedo bound:** the albedo counts as "at its bound" if the all-winter fit is at least 0.245.

## Store history

- The adopted model is run with stores starting 72 h and 30 days before each day.
- 30 days replaces 72 h only if, on development winters, either the false frozen-alarm rate or MAE improves with the interval excluding zero, and neither is worse.

## Metrics

**Temperature:**
- MAE, bias and RMSE;
- day and night MAE and bias;
- MAE for observed pavement between −3 and +3 °C;
- freezing precision, recall and F1, with freezing defined as pavement at or below 0 °C;
- false freezes per 1,000 observed-unfrozen hours;
- freeze and thaw timing within 1, 3 and 6 h.

**Model surface class**, using the production threshold of 0.01 mm:
- frozen if snow plus ice is at least 0.01 mm;
- otherwise liquid if water is at least 0.01 mm;
- otherwise dry.

**Vermont surface metrics:**
- false frozen-alarm rate: model frozen on observed bare hours;
- frozen/bare precision, recall, F1 and balanced accuracy;
- wet/dry balanced accuracy and accuracy on observed bare hours, where model moist means any store;
- model and observed wet shares.

**Breakdown by time since ERA5 precipitation.** Bins: 0–1, 1–3, 3–6, 6–12, 12–24, 24–48,
48–72 and over 72 h, where 0 means precipitating now.

**Drying time (Vermont):**
- **Episode end:** a precipitating hour followed by at least 6 dry hours.
- **Drying time:** hours from the end to the first of two consecutive dry hours, observed and modelled.
- **Censoring:** at the next precipitation or after 72 h.
- **Inclusion:** episodes need at least 80% of hours with a known code.
- **Reported:** hits within 1, 3 and 6 h, the error in hours, and the share of episodes in which the model dries, separately for rain and snow endings.

**Maintenance attribution.** Remaining false frozen alarms are classified as:
- liquid reported at or below 0 °C (chemical treatment likely);
- within 6 h of precipitation;
- snow persisting after the storm (plowing likely);
- ice from refrozen water with the sensor bare.

These are attributions by circumstance, not proofs of cause.

**Runtime and time-step convergence:** reported on development forcing.

## Deviations

None at freezing. Found or made afterwards; no selection changed:
1. **Store-history comparison.** The 30-day store comparison was run with the recalibrated parameters (F) and with B, not with the finally adopted fixed-parameter D. The decision is unaffected: 30-day stores are much worse for both (+0.26 and +0.18 °C MAE, false frozen alarms 0.78 and 0.80).
2. **Attribution order.** Alarms are attributed in a fixed order: chemical signature first, then within 6 h of precipitation, then persisting snow, then refrozen ice. The attribution was also reported for D, not only for B and F.
3. **Extra diagnostic.** Day and night bias on observed-wet and observed-dry Vermont hours was added for question 3.
