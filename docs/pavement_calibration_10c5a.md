# Pavement temperature model calibration (Phase 10C.5A)

Phase 10C.4D showed that the production surface model is no better than ERA5 air temperature
at predicting the pavement temperature measured by road sensors:

| Model | MAE °C | Daytime bias °C |
|---|---|---|
| Production model | 2.99 | +2.9 (overheats) |
| ERA5 air | 2.98 | — |

This phase builds a separately versioned, experimental energy-balance pavement model. It adds
the processes one at a time, calibrates three parameters under a protocol frozen beforehand,
and evaluates them on winters the calibration never saw.

**Nothing in production changed:**
- the simulator, its parameters, the application, the 50k dataset and the ML models;
- no surrogate was trained;
- no reserved data was accessed.

**Files:**

| What | Where |
|---|---|
| Model | `src/slopeaware/surface/pavement_v2.py` (`VERSION = "pavement-v2.0-experimental"`), not imported by any production path |
| Script | `scripts/surface/pavement_calibration_10c5a.py`: fetch, prepare, calibrate, evaluate, verify, plots |
| Protocol | `docs/pavement_calibration_protocol_10c5a.md` (frozen before calibration; one documented deviation) |
| Tests | `tests/test_pavement_v2.py` (9 deterministic regression tests) |
| Tables | `data/experiments/pavement_10c5a/` (gitignored) |
| Figures | `docs/figures/pavement_10c5a/` |

All numbers below are development-winter results (2024-25 and 2025-26; 13 stations; 72,887 hours
common to every model) unless stated otherwise. Brackets are paired 95% storm-block bootstrap
intervals (71 blocks, 2,000 resamples).

## Answers

1. **Does the new model outperform ERA5 air temperature?** Yes.

   | Model | MAE °C | RMSE °C | MAE change vs ERA5 air °C |
   |---|---|---|---|
   | ERA5 air (A) | 2.95 | 3.97 | — |
   | Calibrated model (E-cal) | 2.33 | 3.01 | −0.61 [−0.76, −0.47] |
   | Literature parameters (E-lit) | 2.45 | — | −0.49 [−0.64, −0.35] |

   It also beats the production model (B) by 0.60 [0.48, 0.73] °C.
   - The gain holds in every winter, both partitions and all three states.
   - In the calibration winters (out-of-fold: station and winter both held out) E-cal reaches
     2.32 against 2.73 for air, a change of −0.41 [−0.55, −0.28].
   - It is better than both baselines at 11 of 13 stations. The exceptions are listed under
     Regressions.

2. **How much daytime overheating was removed?** All of it on average. The parameters that
   remove it sit at their physical limits.

   | Model | Daytime bias °C | Daytime MAE °C |
   |---|---|---|
   | Production (B) | +2.73 | 4.05 |
   | Literature parameters (E-lit) | +0.75 | 2.88 |
   | Calibrated (E-cal) | −0.21 | 2.45 |

   - With literature parameters, 73% of the bias is removed; with calibrated parameters, 108%.
   - The afternoon peak of the mean error falls from +5.8 °C to +0.8 °C
     (`day_night_residuals.png`).
   - The calibrated albedo (0.25) and h0 (15 W/m²K) are both at their upper bounds (see
     Calibration).

3. **Does night accuracy improve?** No; it gets slightly worse.

   | Model | Night MAE °C | Night bias °C |
   |---|---|---|
   | Production (B) | 2.15 | −0.36 |
   | Calibrated (E-cal) | 2.25 | −1.82 |
   | Literature parameters (E-lit) | 2.15 | −1.62 |

   The cold night bias has two parts of similar size:
   - **ERA5 air is too cold at night.** With observed air temperature the E-cal night bias falls
     to −0.95.
   - **Observed pavement stays above air at night; E-cal does not.** ERA5 air is 1.0 °C colder
     than observed air at night. Observed pavement is +0.7 °C above observed air at night.
     E-cal predicts pavement at ERA5 air temperature on average (0.0 °C).

   The physics behind the second part is missing from the model:
   - traffic heat;
   - sky-view obstruction by terrain and trees, which reduces night longwave loss;
   - Brutsaert's documented low bias of about 11 W/m² in incoming longwave
     (Flerchinger et al. 2009).

4. **Does freezing-point prediction improve?** Partly.

   | Metric | Production (B) | Calibrated (E-cal) | ERA5 air (A) |
   |---|---|---|---|
   | F1, pavement at or below 0 °C | 0.923 | 0.947 | 0.934 |
   | F1, observed −3 to +3 °C band | 0.741 | 0.819 | 0.794 |
   | Band MAE °C | 2.45 | 1.74 | 2.19 |
   | Freeze/thaw transitions within 3 h | 74% | 68% | 47% |

   - The F1 gain comes from recall (0.90 → 0.97) at the cost of precision (0.95 → 0.93), a
     consequence of the cold night bias. Balanced accuracy is unchanged (0.88 → 0.87).
   - E-cal predicts close to the observed number of freeze and thaw transitions (2,134 against
     2,171). B predicts far too many (2,977).
   - However, E-cal catches fewer of the observed transitions within 3 hours.
   - Nothing here evaluates ice or black-ice detection.

5. **Which processes contribute most?**
   - **Conduction into the pavement column dominates.** Replacing it with the production slab
     raises MAE by 0.93 [0.86, 1.01] °C.
   - **Snow insulation fails.** Adding it raises MAE by 0.70 [0.52, 0.89] °C, because the
     no-maintenance scenario overstates road snow (Phase 10C.4D).
   - **Longwave, the albedo formulation and wind-dependent convection are not individually
     significant with the calibrated parameters.**

     | Removed from E-cal | MAE change °C |
     |---|---|
     | Longwave | −0.13 [−0.29, +0.03] |
     | Albedo (production absorptivity 0.55 instead) | +0.04 [−0.00, +0.09] |
     | Wind dependence (constant h) | +0.00 [−0.01, +0.01] |

     Under the frozen decision rule only the column is retained without doubt.
   - **Longwave is physically required but miscalibrated.** It is what lets the column model
     cool at night. Removing it trades daytime accuracy (day MAE 2.45 → 3.16) for night
     accuracy (2.25 → 1.53). A better incoming-longwave estimate is therefore a priority, not a
     reason to drop the term.
   - **In the incremental sequence, C and D are worse than B.**
     - C (albedo only, absorbing 0.90 of sunlight instead of 0.55) raises MAE to 4.36.
     - D (adding longwave) brings it to 3.87.
     - Only with the column (E, 2.54) does the energy balance close realistically.
     - So the production absorptivity of 0.55 was an implicit compensation for missing heat
       storage and longwave loss.

6. **Is it ready for integration with evaporation and surface-water reconstruction?** Not
   yet. It is ready as a research component, not as a production replacement.
   - **For it:**
     - it conserves energy to 1e-8 J/m² per step;
     - with its new processes off it reproduces the production model exactly;
     - it keeps the production latent-heat and water logic, so evaporation can be added as one
       more flux;
     - it removes the daytime overheating that dominated production errors.
   - **Against it:**
     1. **Parameters at their bounds.** The calibrated albedo and h0 sit at their bounds, so the
        fit is compensating for something absent. Likely candidates are terrain and tree
        shading of ERA5 sunshine at mountain stations, and wet-surface evaporation.
     2. **Cold night bias.** The night bias is −1.8 °C, and its pavement component needs
        traffic heat or sky-view terms.
     3. **Snow coupling.** The snow-cover coupling is fragile:
        - insulation degrades results;
        - the snow albedo ramp makes the 10-minute step sensitive (up to 2.7 K in rare melt
          hours, 0.05 K on average).
     4. **Longer history for deployment.** The column needs months of history; the app keeps
        72 hours (Open-Meteo `past_days` allows 92).

     Evaporation should be added and tested in the same frozen-protocol framework, together
     with a shading or sky-view term, before any integration.

7. **Which existing training labels could be affected?**
   - **How the 50k dataset depends on the model.** It was generated with the production surface
     model (`dataset/generation.py`: single slab, absorptivity 0.55, h = 16.7 W/m²K, 10-minute
     steps). Its "shade" patch mechanism scales that absorptivity. Every label downstream of the
     simulated surface temperature could change:
     - the end-of-history surface state: snow, packed snow and ice water equivalent, liquid
       water, condition class;
     - the friction derived from that state;
     - the route-level synthetic constraint-exceedance targets.
   - **Daytime melt.** With roughly 3 °C less daytime warming, daytime melt of snow and ice
     would be slower. Snow and slush labels after sunny days would persist longer.
   - **Night refreezing.** Colder nights would refreeze more water to ice. Wet-to-ice
     transitions would occur earlier and more often.
   - **Shade patches.** Shade patches would matter less, because conduction damps the solar
     effect.
   - **Unaffected labels.** Labels that do not depend on surface temperature (geometry and
     kinematics) are unaffected.
   - **No regeneration.** The dataset was not regenerated; this is a list of exposure, not a
     measured change.

## Data

**Stations and partitions**
- **Stations:** the 13 reliable stations from Phase 10C.4D.
- **Calibration:** winters 2019-20, 2021-22, 2022-23 and 2023-24. 35 of 52 station-winters met
  the frozen 50% coverage rule:
  - New Hampshire has no archive in 2021-22 and 2022-23 (15% coverage);
  - Massachusetts reports no pavement temperature before 2022.
- **Development:** winters 2024-25 and 2025-26, all 26 station-winters.
- **Never downloaded or inspected:** VT028, VT035, VT038, VT033, VT039, or any 2026-27 data.

**Forcing**
- ERA5 (`era5_seamless`, Open-Meteo archive), 1 September to 1 April, for column spin-up.
- Each hour is matched with the nearest valid RWIS pavement and air reading within 20 minutes.
- Range checks are applied, and runs of 24 identical readings are removed as stuck.

**Common cohort**
- 168,235 hours.
- Development: 72,887 hours in the common cohort, all models.
- Calibration out-of-fold: 95,348 hours.
- The observed-air diagnostic uses the 66,960 development hours with observed air.

## Physics

The model is vectorised over independent runs. With all switches off it is exactly the
production slab: the largest difference over sampled real windows is 9e-15 K.

| Process | Equation (SI) | Switch |
|---|---|---|
| Absorbed shortwave | (1 − α) S. Albedo α = α_road + c (α_snow − α_road), where the cover c rises linearly from 1 to 6 mm of road snow water equivalent (METRo) | `albedo` |
| Longwave | ε L↓ − ε σ T_s⁴, with T_s⁴ linearised about the previous step | `longwave` |
| Incoming longwave | L↓ = ε_a σ T_a⁴<br>ε_a = (1 − 0.84 c_cl) ε_clr + 0.84 c_cl (Unsworth and Monteith 1975)<br>ε_clr = 1.24 (e / T_a)^(1/7), with e in hPa (Brutsaert 1975)<br>e from the dew point (Alduchov and Eskridge 1996) | `longwave` |
| Convection | h (T_a − T_s), h = h0 + h_wind U10 | `h0`, `h_wind` |
| Conduction | Backward-Euler finite volume; 10 layers to 2 m; zero-flux bottom | `column` |
| Snow insulation | Series resistance d / k_snow, with k_snow from Sturm et al. (1997) | `snow_insulation` |
| Phase change | Production rule: energy that would carry the top node across 0 °C freezes water or melts fresh snow, packed snow and ice, in that order | always |

**Deferred processes**
- evaporation and condensation;
- salt and brine;
- traffic heat;
- sky-view and terrain shading.

**Column setup**
- The column is solved by an upward elimination, whose coefficients are constant for a fixed
  step, and a top-node equation that carries the phase change exactly. Per window this costs
  about as much as the slab.
- Columns start from a bare-pavement run from 1 September on ERA5 alone. It uses hourly steps
  and starts at a uniform temperature equal to the mean September air temperature.
- Windows follow the app protocol: dry surface 72 h before each day, no maintenance, the day's
  24 hours kept.

## Parameter provenance

| Parameter | Value | Kind | Source |
|---|---|---|---|
| Asphalt albedo | 0.25 (bounds 0.05–0.25) | calibrated | EPA cool-pavements compendium (new about 0.05, aged up to 0.15–0.2); METRo and FMI RoadSurf default 0.10 |
| h0 | 15.0 W/m²K (2–15) | calibrated | Jürges form 5.8 + 4.1U as cited by Wang et al. (2014); FASST windless term 2 W/m²K |
| h_wind | 1.62 W·s/m³K (0.5–6) | calibrated | as above |
| Road-snow albedo | 0.60 | literature | RoadSurf 0.6; METRo 0.5; ECMWF 0.5 (old) to 0.85 (fresh) |
| Snow albedo ramp | 1–6 mm water equivalent | literature | METRo `balanc.f` |
| Pavement emissivity | 0.92 | literature | METRo; reported range 0.81–0.98 |
| Asphalt k, C | 1.16 W/m/K, 2.1 MJ/m³K | literature | MEPDG/LTPP k; METRo C |
| Base k, C | 0.95, 2.1e6 | literature | METRo crushed rock |
| Subgrade k, C | 1.0, 2.0e6 | literature | METRo sand |
| Layers | asphalt 0.10 m, base 0.40 m, subgrade 1.50 m | assumption | typical secondary-road section; not measured at the stations |
| Bottom boundary | zero flux at 2 m | literature | METRo (zero flux) |
| Cloud coefficient | 0.84 | literature | Unsworth and Monteith (1975) |
| Snow density | fresh 100, packed 300 kg/m³ | production | unchanged |
| Water drainage, retention | 0.5 /h, 0.5 mm | production | unchanged |

No parameter is measured at the stations: none of the 13 publishes its pavement section,
material or albedo. ERA5 provides all forcing.

## Calibration

The objective was pooled hourly MAE, minimised by bounded Nelder-Mead in logit coordinates. The
grouped cross-validation had 8 folds, each leaving out one winter and one state (protocol).

| Fold | Asphalt albedo | h0 | h_wind | Train MAE °C |
|---|---|---|---|---|
| 2019-20 NH | 0.25 | 15.0 | 3.46 | 2.05 |
| 2019-20 VT | 0.24 | 14.9 | 2.65 | 2.28 |
| 2021-22 VT | 0.25 | 2.0 | 4.36 | 2.47 |
| 2022-23 MA | 0.25 | 15.0 | 1.15 | 2.38 |
| 2022-23 VT | 0.25 | 14.7 | 0.66 | 2.49 |
| 2023-24 MA | 0.25 | 10.8 | 1.82 | 2.29 |
| 2023-24 NH | 0.25 | 15.0 | 1.82 | 2.14 |
| 2023-24 VT | 0.25 | 11.9 | 0.65 | 2.41 |
| all | 0.25 | 15.0 | 1.62 | 2.26 |

**Identifiability**
- The albedo goes to its upper bound in every fold.
- h0 and h_wind trade off along a ridge: fold 2021-22 VT reaches a similar effective h (about
  15–20 W/m²K at the mean 3 m/s wind) with h0 at its lower bound.
- The MAE surface (`identifiability.png`) falls monotonically towards high albedo and high h0.
  The optimum lies outside the physically allowed box.
- The wind dependence is not identifiable from ERA5 10 m wind: a constant h changes
  development MAE by 0.002 °C.

The parameters therefore compensate rather than measure. Two physical effects can produce the
same result as a higher albedo and stronger convection:
- unmodelled shading (fewer absorbed watts);
- evaporative cooling of wet pavement.

**Overfitting**
- Out-of-fold calibration MAE: 2.32 °C.
- Development MAE: 2.33 °C, against 2.26 in-sample.

There is no sign of overfitting. The calibrated parameters beat the literature ones on
development data by 0.12 [0.08, 0.16] °C. Under the frozen rule the calibrated model is
preferred, but the bound-hitting means a structurally richer model, not a wider bound, is the
right next step.

**Sensitivity** (calibration winters, one parameter at a time from E-cal, MAE 2.26 °C):

| Parameter | Low | MAE change | High | MAE change |
|---|---|---|---|---|
| Asphalt albedo | 0.05 | +0.18 | 0.25 | 0 |
| h0 | 2 | +0.33 | 15 | 0 |
| h_wind | 0.5 | +0.02 | 6 | +0.06 |
| Snow albedo | 0.40 | −0.08 | 0.85 | +0.17 |
| Emissivity | 0.90 | −0.02 | 0.98 | +0.05 |
| Snow ramp full at | 2 mm | +0.03 | 12 mm | −0.03 |
| Conductivity ×0.7 / ×1.3 | ×0.7 | +0.12 | ×1.3 | −0.08 |
| Heat capacity ×0.8 / ×1.2 | ×0.8 | +0.10 | ×1.2 | −0.08 |
| Spin-up step 10 min instead of 60 | — | 0.000 | — | — |

The model also prefers more thermal inertia (conductivity and heat capacity) and darker road
snow: both point the same way as the albedo, towards less daytime heating. None of these
values was adopted; they were fixed by protocol.

## Ablation and evaluation

`ablation.png`. Development winters, common cohort:

| Model | MAE [95%] | RMSE | Bias | Day bias | Night bias | Band MAE | F1 ≤ 0 °C | Band F1 |
|---|---|---|---|---|---|---|---|---|
| A ERA5 air | 2.95 [2.75, 3.14] | 3.97 | −2.29 | −2.93 | −1.84 | 2.19 | 0.934 | 0.794 |
| B production | 2.93 [2.79, 3.07] | 3.93 | +0.92 | +2.73 | −0.36 | 2.45 | 0.923 | 0.741 |
| C + albedo | 4.36 [4.03, 4.68] | 6.58 | +2.54 | +6.21 | −0.05 | 4.06 | 0.896 | 0.695 |
| D + longwave | 3.87 [3.65, 4.08] | 5.08 | −0.48 | +2.45 | −2.55 | 2.96 | 0.924 | 0.759 |
| E + column | 2.54 [2.41, 2.66] | 3.38 | −0.32 | +1.37 | −1.51 | 2.04 | 0.941 | 0.800 |
| E literature h | 2.45 [2.32, 2.57] | 3.21 | −0.64 | +0.75 | −1.62 | 1.92 | 0.944 | 0.807 |
| E calibrated | 2.33 [2.19, 2.46] | 3.01 | −1.16 | −0.21 | −1.82 | 1.74 | 0.947 | 0.819 |

The calibration-winter out-of-fold results have the same ordering:

| Model | MAE °C |
|---|---|
| ERA5 air | 2.73 |
| Production | 2.82 |
| E literature h | 2.42 |
| E calibrated, out-of-fold | 2.32 |

**Observed-air diagnostic** (not deployable):

| Model | ERA5 air MAE °C | Observed air MAE °C |
|---|---|---|
| E-cal | 2.31 | 1.62 |
| Production | 2.96 | 2.62 |
| Air alone | 2.90 | 2.19 |

Forcing error is now the largest remaining share for the new model. With observed air the
production model still overheats by day (+3.4 °C).

**Snow-covered and bare roads** (Vermont codes only):

| Surface | Hours | Production MAE °C | E-cal MAE °C | Change [95%] |
|---|---|---|---|---|
| Observed snow or ice | 2,932 | 2.56 | 1.89 | −0.66 [−0.80, −0.53] |
| Bare | 24,732 | 3.06 | 2.23 | −0.83 [−0.99, −0.67] |

**By group** (development MAE, °C):

| Group | ERA5 air | Production | E-cal |
|---|---|---|---|
| VT | 2.64 | 2.93 | 2.13 |
| NH | 3.48 | 2.99 | 2.67 |
| MA | 2.49 | 2.83 | 2.07 |
| 2024-25 | 2.99 | 2.94 | 2.38 |
| 2025-26 | 2.91 | 2.93 | 2.28 |

- **Geographic generalisation.** In the calibration winters, held-out-state MAE is 1.92 (MA),
  2.71 (NH) and 2.20 (VT). Every held-out state improves on the production model and on air.
  New Hampshire, the coldest and most shaded group (Franconia Notch), has the largest
  residual error and a night bias of −2.4 °C.
- **Coverage.** 61 of 78 station-winters are eligible. The cohort holds every hour of them
  with a valid pavement observation (99.97%). Station-winter coverage ranges from 51% (VT022,
  2023-24) to 100%. No model hour is missing.

## Regressions

- **001NH (Lincoln, I-93 exit).** Development MAE 3.20 against 3.03 for the production model.
  Its night bias reaches −3.4 °C. In the calibration winters it is 3.38 against 3.39, a tie.
- **VT022 (Jay, VT 105).** Development MAE 2.16 against 2.02 for ERA5 air. Air is already
  close here: its night bias is only −0.2 °C.
- **005NH (Lancaster).** Calibration out-of-fold MAE 2.57 against 2.53 for production. In
  development it improves (2.56 against 2.68).
- **Night MAE overall.** 2.25 against 2.15 for production. The night bias worsens from −0.36
  to −1.82 °C.
- **Freeze/thaw hits within 3 h.** 68% against 74% for production.
- **Freezing precision.** 0.925 against 0.951.
- **Incremental steps C and D.** Each is much worse than B on its own (see Answer 5).

## Numerical verification

`scripts/surface/pavement_calibration_10c5a.py verify`, plus `tests/test_pavement_v2.py`:

| Check | Result |
|---|---|
| Energy residual, every variant, all development windows | ≤ 7.4e-9 J/m² per step |
| Production equivalence (sampled real windows) | 9e-15 K |
| Time step vs a 2-min reference: mean / max abs difference | 5 min 0.017 / 1.5 K; 10 min 0.045 / 2.7 K; 60 min 0.32 / 9.1 K |
| Time step, bare pavement only (test) | monotone convergence, < 1 K at 60 min |
| Spin-up: ±5 K initial offset, residual on 28 Nov | surface 0.024 K, 2 m layer 0.70 K |
| Stability: −30 °C air, 1000 W/m², 20 m/s, 60-min steps | finite and bounded |
| Solar response to +100 W/m² for 1 h | bare +1.64 K, snow-covered +1.03 K |
| Night surface minus air, synthetic clear vs overcast | −1.54 K vs +1.37 K |
| Missing dew point at hour 20 | unknown from hour 20 to the end, never filled |
| Longwave linearisation error (hourly bound) | 0.17 W/m² |

**Units and constants**
- σ = 5.670374419e-8 W/m²K⁴.
- Fluxes are in W/m², capacities in J/m²K, conductances in W/m²K and energies in J/m².
- Sky emissivity at −20, 0 and +10 °C (clear sky) is 0.55, 0.68 and 0.75.

**The large maximum time-step differences** all occur in rare hours when snow falls on warm
pavement. Melt there is coupled to the snow-albedo ramp, so a coarser step lets snow persist
for a step longer. The production model's 10-minute step was kept; its mean effect is
0.05 K.

## Limitations

- **Pavement structure is assumed, not measured.** No station publishes its pavement section.
- **ERA5 forcing is a grid-cell estimate.** Air and sunshine are not representative of notches
  and valleys. The observed-air run shows air alone accounts for about 0.7 °C of MAE.
- **Night longwave is low.** Brutsaert under-predicts incoming longwave. Open-Meteo offers no
  ERA5 downward longwave, so it could not be used directly.
- **Road snow is overstated.** Snow comes from the production no-maintenance scenario, which
  overstates snow on maintained roads (Phase 10C.4D). This is why snow insulation fails here;
  the insulation physics itself was not shown to be wrong.
  - The horizontal band at 0 °C in `observed_vs_predicted.png` shows the same effect: modelled
    snow pins the surface at melting point while the observed road is bare and warmer.
- **The development winters are not fully independent.** Phase 10C.4D already analysed them,
  and they were used to choose between variants. Winter 2026-27 at the five reserved stations
  remains the untouched confirmation test.
- **Surface state is not a sensor test of ice.** Vermont codes are used only as a stratifier.
  No black-ice claim is made.

## Sources

- Flerchinger G.N. et al. (2009) Comparison of algorithms for incoming atmospheric long-wave
  radiation. Water Resour. Res. 45, W03423.
- Brutsaert W. (1975) Water Resour. Res. 11, 742–744.
- Unsworth M.H., Monteith J.L. (1975) Q. J. R. Meteorol. Soc. 101, 13–24.
- Crevier L.-P., Delage Y. (2001) METRo. J. Appl. Meteor. 40, 2026–2037. Parameter values were
  taken from the GPL METRo source (`macadam.c`, `balanc.f`, `lib_therm.f`), because the paper
  was not accessible.
- Karsisto V. (2024) RoadSurf 1.1. Geosci. Model Dev. 17, 4837.
- Frankenstein S., Koenig G. (2004) FASST. ERDC/CRREL SR-04-1.
- Sturm M. et al. (1997) J. Glaciol. 43(143), 26–41.
- US EPA (2008) Reducing urban heat islands: cool pavements compendium.
- Mirzanamadi R. (2017) Chalmers thesis (pavement thermal properties compilation).
- Alduchov O.A., Eskridge R.E. (1996) J. Appl. Meteor. 35, 601–609.
- ERA5 via the Open-Meteo archive API; IEM RWIS archive (Iowa Environmental Mesonet).

Some of these sources could not be checked against the primary text. METRo's longwave tables,
Hermansson (2004) and Solaimanian and Kennedy (1993) were read only through secondary sources,
and no value was taken from them.

## Reproduction

```bash
python scripts/surface/pavement_calibration_10c5a.py fetch
```

```bash
python scripts/surface/pavement_calibration_10c5a.py prepare
```

```bash
python scripts/surface/pavement_calibration_10c5a.py calibrate
```

```bash
python scripts/surface/pavement_calibration_10c5a.py evaluate
```

```bash
python scripts/surface/pavement_calibration_10c5a.py verify
```

```bash
python scripts/surface/pavement_calibration_10c5a.py plots
```

`fetch` reuses the RWIS files cached by Phases 10C.4C and 10C.4D. Calibration takes about
10 minutes on 7 processes.
