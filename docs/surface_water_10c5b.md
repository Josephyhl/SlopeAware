# Surface water, evaporation and road drying (Phase 10C.5B)

The 10C.5A.1 temperature model, like the production model, keeps the last 0.5 mm of rain on
the road for ever. The film never evaporates, so it refreezes every cold night: a modelled
road never dries after rain. This phase adds evaporation and the other moisture processes
used by published road-weather models, tests them one at a time, and checks the result
against the Vermont surface sensors.

**Nothing in production changed:**
- the simulator, the application, the 50k dataset and the ML models;
- no reserved station and no 2026-27 observation was accessed;
- the earlier experiments and their outputs are preserved, and v2.1 reproduces unchanged.

**Files:**

| What | Where |
|---|---|
| Water model | `src/slopeaware/surface/surface_water.py` (`surface-water-v1-experimental`) |
| Coupling | optional `moisture` argument of `pavement_v2.simulate` (now `pavement-v2.2-experimental`) |
| Script | `scripts/surface/surface_water_10c5b.py`: ablate, calibrate, evaluate, verify, plots |
| Protocol | `docs/surface_water_protocol_10c5b.md`, frozen before any scoring |
| Tests | `tests/test_surface_water.py` (12 tests) |
| Tables | `data/experiments/surface_water_10c5b/` (gitignored) |
| Figures | `docs/figures/surface_water_10c5b/` |

**Reading the numbers:**
- Development winters are 2024-25 and 2025-26: 72,887 temperature hours at 13 stations and 27,664 Vermont surface-code hours.
- Calibration winters are 2019-20 and 2021-24: 95,348 and 39,485 hours.
- Brackets are paired 95% storm-block bootstrap intervals.
- "False frozen alarm" means the model has snow or ice on an hour the Vermont sensor reports bare (dry or wet).

## Answers

1. **Does evaporation reduce post-precipitation false alarms?** Yes, for the alarms it can
   reach.
   - **Overall:** the false frozen-alarm rate falls from 0.68 to 0.60 (−0.078 [−0.116, −0.045]) on development winters and from 0.63 to 0.52 on calibration winters.
   - **12–72 h after precipitation:** from 0.74–0.78 to 0.55–0.64.
   - **Ice alarms:** alarm hours with ice from refrozen water fall from 4,807 to 1,218. Snow alarm hours rise from 12,007 to 13,669.
   - **During and up to 3 h after precipitation:** alarms rise slightly (0.59 to 0.65), because latent cooling keeps snow on the road longer.
   - **What remains:** 92% of the remaining alarms are snow left on the road, which evaporation cannot remove.
2. **Does it improve wet-to-dry transition timing?** Yes, from never to mostly.
   - **Before:** neither the production nor the 10C.5A.1 model dries the road after any of the 86 development rain episodes.
   - **Development rain:** with evaporation and overflow drainage, 85% dry within the window; 52% dry within 1 h of the sensor, 65% within 3 h and 74% within 6 h. The median error is 0 h, the mean absolute error 2.9 h.
   - **Calibration rain:** 78% dry, 47% within 3 h.
   - **Snow endings:** only 22% within 3 h, because the modelled snow is never plowed.
   - **Wet/dry balanced accuracy:** 0.52 to 0.68 (+0.165 [0.115, 0.215]).
3. **Does latent cooling improve daytime temperature?** Yes, modestly.
   - **Daytime MAE:** 2.41 to 2.32 °C on development winters, 2.59 to 2.49 on calibration.
   - **On observed-wet daytime hours:** the bias moves from +0.28 to −0.21 °C.
   - **On observed-dry daytime hours:** it also moves from +0.49 to +0.01. That is partly a compensation: there the model is still drying while the sensor is already dry.
4. **Does asphalt albedo remain at its calibration bound?** Yes. The refit puts it at 0.250 overall and 0.237–0.250 in every fold. The fit instead moves the free-convection coefficient h0 to its lower bound (2.05 against 2.0 W/m²K), and it does not beat the fixed parameters. Missing latent cooling is therefore not what holds the albedo at its bound.
5. **Does nighttime freezing performance improve or regress?** It regresses.

   | Measure (development) | 10C.5A.1 | With evaporation | Production |
   |---|---|---|---|
   | Night bias (°C) | −1.46 | −1.59 | — |
   | False freezes per 1,000 unfrozen hours | 222 | 269 | 141 |
   | Freeze/thaw within 3 h | 0.70 | 0.63 | 0.74 |

   The 10C.5A.1 model's permanent film released latent heat each night as it froze, which hid part of its cold night bias. Removing the film exposes the bias that 10C.5A.1 traced to ERA5 air and missing heat.
6. **How much remaining error may require salt and maintenance modelling?** Most of the remaining surface error.

   | Remaining false frozen alarms, development | Share |
   |---|---|
   | Sensor reports liquid water at or below 0 °C (freezing point lowered, chemical treatment likely) | 51% |
   | Snow persisting after the storm (plowing likely) | 33% |
   | Within 6 h of precipitation | 13% |
   | Ice from refrozen water on a bare sensor (the evaporation target) | 4% |

   - The calibration winters give 46%, 31%, 16% and 7%.
   - **Salt signature:** of the hours the sensor reports liquid, 35% are at or below −2 °C during precipitation, rising to 87% at 48–72 h after it.
   - **About 80% of the remaining alarms coincide with likely treatment or plowing.** This attribution is by circumstance; the data contain no treatment log.
7. **Is the new model ready for Phase 10C.5C?** Yes, as the experimental baseline for maintenance and salt experiments, not for production.
   - **Why it is ready:** its water and energy accounting is exact, it dries roads after rain, and the remaining surface error is dominated by what 10C.5C is meant to model.
   - **What to carry forward:**
     - the regression in night freezing and freeze/thaw timing;
     - the untouched albedo bound;
     - the 72-hour store window, which must not be lengthened until plowing is represented (30-day stores raise false alarms to 0.78).

## Summary

**Development winters**, identical cohorts. "Model" is the 10C.5A.1 model; **D** adds evaporation and overflow drainage.

| Model | MAE °C | Day bias | Night bias | False freezes /1,000 h | Freeze/thaw ±3 h | False frozen alarms | Wet/dry BA | Rain drying ±3 h |
|---|---|---|---|---|---|---|---|---|
| A production | 2.93 | +2.73 | −0.36 | 141 | 0.74 | 0.60 | 0.52 | 0% |
| B 10C.5A.1 | 2.15 | +0.10 | −1.46 | 222 | 0.70 | 0.68 | 0.52 | 0% |
| **D recommended** | **2.14** | −0.33 | −1.59 | 269 | 0.63 | 0.60 | 0.68 | 65% |
| F D recalibrated | 2.11 | +0.20 | −1.35 | 249 | 0.64 | 0.59 | 0.69 | 66% |

![Ablation: temperature, false frozen alarms and wet/dry accuracy](figures/surface_water_10c5b/ablation.png)

## 1. Physics

**Sources read.**
- METRo's Fortran and C source (`balanc.f`, `lib_therm.f` RODCON and SRFHUM, `constPhys.f`, `macadam.c`).
- RoadSurf 1.1 (Karsisto et al. 2024, GMD 17, 4837).
- The NORTRIP source (`NORTRIP_surface_energy_submodel.f90` and the drainage routines).
- The Crevier and Delage (2001) paper, the NORTRIP report and the Danish (Sass) reports could not be read in full; no value is taken from them.

| Process | METRo | RoadSurf 1.1 | NORTRIP | This model (surface-water-v1) |
|---|---|---|---|---|
| Evaporation | bulk, one transfer coefficient for heat and vapour | Calder (1990) resistance form, Eq. 20 | bulk, separate roughness for vapour | bulk, the energy balance's own h (Lewis analogy) |
| Surface humidity | saturation, blended to air humidity on a dry road | saturation, flux only from water | saturation scaled by storage | saturation over water, or over ice for a dry frozen surface |
| Liquid water held | 0.2 mm; excess relaxes in 333 s | 1 mm; excess clipped | 0.6 mm drained at once | 0.5 mm (production); excess drained at once |
| Dew and frost | yes | deposit only | yes (frost as snow) | optional, tested (E) |
| Sublimation | yes | no | yes | optional, tested (E) |
| Traffic | no | wear terms | spray and wear | none |

**Equations** (SI units; mm of water = kg m⁻²):

    E   = h / c_p · 0.622 · (e_s(T*) − e_a) / p          vapour flux, kg m⁻² s⁻¹
    h   = h0 + h_wind · U10                               W m⁻² K⁻¹, as in the energy balance
    Q   = L_v (E_evap − E_dew) + L_s (E_subl − E_frost)   latent energy, W m⁻²
    dW/dt = P_liquid + E_dew − E_evap − R                 liquid water
    R   = max(W − 0.5 mm, 0) / Δt                         overflow runoff (D)

**Parameters.**

| Quantity | Value | Source |
|---|---|---|
| c_p of air | 1005 J kg⁻¹ K⁻¹ | METRo 1005.46; RoadSurf Eq. 13 at 250 K |
| L_v | 2.501×10⁶ J kg⁻¹ | METRo `CHLC`; NORTRIP 2.50×10⁶ |
| L_f | 3.34×10⁵ J kg⁻¹ | production, METRo `CHLF` |
| L_s | L_v + L_f | chosen so that freezing then sublimating costs the same as evaporating directly |
| Saturation vapour pressure | Alduchov and Eskridge (1996), over water and ice | within 0.4% of Murphy and Koop (2005) from −40 to +30 °C (tested) |
| Pressure | US Standard Atmosphere at station elevation | 72–679 m gives 1005–934 hPa |
| Storage capacity | 0.5 mm | production value, within the published 0.2–1.0 mm range |

**Assumptions.**
- **Transfer coefficient.** Vapour shares the calibrated convection coefficient. That includes the 13.4 W/m²K free-convection part h0, which the temperature fit set and which no vapour measurement checks.
- **Explicit flux.** The flux is evaluated at the surface temperature at the start of each 10-minute step. Mass and energy therefore agree exactly in every step.
- **Bare pavement.** The road is treated as impermeable: no pore water, no infiltration.
- **No chemistry or traffic.** No salt, no traffic spray, and no plowing.
- **Precipitation.** Rain and snow come from ERA5, split by the production rule.

**Accounting guarantees** (enforced in code and tested):
- No store goes negative.
- Evaporation never exceeds the liquid water present; sublimation never exceeds the snow and ice present.
- Runoff is counted once.
- The water balance closes to 10⁻⁹ mm.
- The latent energy equals L_v and L_s times the masses exchanged.
- The energy residual stays below 10⁻³ J m⁻².
- Liquid water, fresh snow, packed snow and ice remain separate stores.

## 2. Controlled ablation

**Setup.**
- Fixed parameters: the 10C.5A.1 values, albedo 0.25, h0 13.4, h_wind 1.80.
- Selection used the calibration winters under the frozen rules.
- Differences are paired against the step before.

| Step (calibration winters) | MAE °C | ΔMAE | Δ false frozen alarms | Δ wet/dry BA | Decision |
|---|---|---|---|---|---|
| B 10C.5A.1 | 2.122 | — | — (0.633) | — (0.519) | baseline |
| C + evaporation | 2.112 | −0.010 [−0.034, 0.015] | −0.092 [−0.121, −0.062] | +0.140 | kept |
| D + overflow drainage (vs C) | 2.109 | −0.002 [−0.009, 0.004] | −0.021 [−0.029, −0.014] | +0.010 [0.003, 0.016] | adopted |
| E + dew and frost (vs D) | 2.101 | −0.008 [−0.012, −0.004] | +0.002 [−0.002, 0.006] | +0.003 [−0.001, 0.007] | rejected: no surface gain |
| E + sublimation (vs D) | 2.279 | +0.169 [0.141, 0.199] | −0.116 [−0.148, −0.088] | +0.042 [0.020, 0.067] | rejected: temperature worse |
| E + both (vs D) | 2.268 | +0.159 [0.130, 0.190] | −0.113 [−0.146, −0.084] | +0.050 [0.028, 0.074] | rejected |

**Storage capacity sensitivity** (overflow drainage; reported, not selected):

| Capacity | MAE (calibration / development) | False frozen alarms | Wet/dry BA |
|---|---|---|---|
| 0.2 mm (METRo) | 2.115 / 2.142 | 0.494 / 0.585 | 0.672 / 0.685 |
| 0.5 mm (adopted) | 2.109 / 2.138 | 0.520 / 0.602 | 0.669 / 0.683 |
| 1.0 mm (RoadSurf) | 2.109 / 2.140 | 0.547 / 0.620 | 0.655 / 0.673 |

The smaller published capacity dries roads faster and removes more alarms. No surface-state
parameter was fitted, so 0.5 mm stays.

**Sublimation** is in METRo and NORTRIP, and it would remove about a fifth of the remaining alarms,
but it costs 0.17 °C of MAE. Sharing the calibrated h, including its 13.4 W/m²K free-convection
part, overstates vapour loss from snow in the stable, calm air where snow lingers. A stability-
dependent transfer coefficient (METRo's Monin–Obukhov form) would be needed before
sublimation can be judged fairly.

**Dew and frost** improve temperature slightly but change no surface metric. The Vermont
sensors report Frost on only 23 hours in six winters, so frost cannot be tested here.

## 3. Recalibration and the albedo bound

**Fit.**
- Asphalt albedo, h0 and h_wind were refit on the adopted D structure.
- Same bounds, folds, start and Nelder–Mead settings as 10C.5A.1.
- About 19 minutes on 7 processes.

![Refitted parameters by fold](figures/surface_water_10c5b/refit_parameters.png)

| | Albedo | h0 (W/m²K) | h_wind | Train MAE |
|---|---|---|---|---|
| 10C.5A.1 refit (no evaporation), all winters | 0.250 | 13.40 | 1.80 | 2.116 |
| 10C.5B refit (D), all winters | 0.250 | 2.05 | 3.82 | 2.112 |
| 10C.5B folds | 0.237–0.250 | 2.08–2.57 in 6 of 8 folds; 7.16 and 14.95 in two | 1.64–5.43 | 1.92–2.30 |

**Albedo.** It stays at its bound. The fit shifts convection from the free term to the wind term
along the h0–h_wind ridge found in 10C.5A.1 (correlation −0.72), and h0 now sits at its lower
bound.

**Recalibrated against fixed.**
- **Development:** the recalibrated model is better by 0.025 [−0.058, +0.008] °C. The interval includes zero, so under the frozen rule it is **not preferred**.
- **Calibration winters, out of fold:** it scores 2.194 against 2.109 for the fixed parameters, which were themselves fitted on those winters.

The bounds were not widened. The bound-hitting albedo therefore still stands for a missing
daytime process. It is not missing latent cooling, which is now modelled; candidates remain
shading by trees and snowbanks, and sensor siting.

## 4. Real-world evaluation

### Temperature (13 stations)

| Development | MAE [95%] | RMSE | Day MAE | Night MAE | MAE −3…+3 °C | Freezing precision / recall / F1 |
|---|---|---|---|---|---|---|
| A production | 2.93 [2.79, 3.07] | 3.93 | 4.05 | 2.15 | 2.45 | 0.951 / 0.897 / 0.923 |
| B 10C.5A.1 | 2.15 [2.05, 2.26] | 2.80 | 2.41 | 1.97 | 1.68 | 0.930 / 0.966 / 0.948 |
| D recommended | 2.14 [2.03, 2.24] | 2.78 | 2.32 | 2.01 | 1.60 | 0.917 / 0.977 / 0.946 |
| F recalibrated | 2.11 [2.01, 2.21] | 2.78 | 2.47 | 1.86 | 1.65 | 0.922 / 0.971 / 0.946 |

**Paired differences:**
- D against B: −0.015 [−0.033, +0.006].
- D against production: −0.796.

**Calibration winters.**
- B 2.122 and D 2.109, both with parameters fitted on these winters.
- F out of fold: 2.194.
- Production: 2.821.

**Freeze and thaw timing** (pavement crossing 0 °C, hits within 1 / 3 / 6 h):

| | Development | Calibration |
|---|---|---|
| A production | 0.46 / 0.74 / 0.83 | 0.45 / 0.71 / 0.81 |
| B 10C.5A.1 | 0.52 / 0.70 / 0.76 | 0.52 / 0.69 / 0.75 |
| D recommended | 0.46 / 0.63 / 0.69 | 0.47 / 0.63 / 0.69 |
| F recalibrated | 0.48 / 0.64 / 0.70 | 0.48 / 0.66 / 0.72 |

**Stations and winters.**
- **Development:** D improves on B at 6 of 13 stations (largest at VT022, 2.18 to 2.00), leaves VT001 unchanged, and improves both winters (2.20 to 2.19 and 2.10 to 2.09).
- **Development regressions:** six stations are 0.04–0.07 °C worse, all in New Hampshire and Massachusetts apart from VT018. 001NH: 2.91 to 2.98.
- **Calibration:** the pattern is similar: most Vermont stations improve, most New Hampshire stations are slightly worse.

### Vermont surface state

| Development | False frozen alarms | Frozen precision / recall / F1 | Frozen BA | Wet/dry BA | Model wet share (observed 0.47) |
|---|---|---|---|---|---|
| A production | 0.60 | 0.15 / 0.92 / 0.26 | 0.66 | 0.52 | 0.94 |
| B 10C.5A.1 | 0.68 | 0.14 / 0.95 / 0.25 | 0.64 | 0.52 | 0.94 |
| D recommended | 0.60 | 0.16 / 0.96 / 0.27 | 0.68 | 0.68 | 0.70 |
| F recalibrated | 0.59 | 0.16 / 0.96 / 0.28 | 0.68 | 0.69 | 0.70 |

**D against B:**
- false frozen alarms −0.078 [−0.116, −0.045];
- frozen F1 +0.025 [0.014, 0.038];
- frozen BA +0.042 [0.025, 0.062];
- wet/dry BA +0.165 [0.115, 0.215].

**Frozen precision stays below 0.2,** mostly because of snow on the road, as in 10C.4D.

### Time since precipitation

![Wet share, false alarms and temperature bias by time since precipitation](figures/surface_water_10c5b/time_since_precipitation.png)

| Development | 0–1 h | 1–3 h | 3–6 h | 6–12 h | 12–24 h | 24–48 h | 48–72 h | > 72 h |
|---|---|---|---|---|---|---|---|---|
| Vermont bare hours | 6,288 | 1,528 | 1,957 | 3,406 | 4,930 | 5,307 | 2,208 | 2,040 |
| Observed wet share | 0.80 | 0.73 | 0.65 | 0.53 | 0.37 | 0.24 | 0.18 | 0.31 |
| Model wet share, B / D | 1.00 / 0.97 | 1.00 / 0.89 | 1.00 / 0.85 | 1.00 / 0.76 | 1.00 / 0.66 | 1.00 / 0.60 | 1.00 / 0.55 | 0.21 / 0.11 |
| False frozen alarms, B / D | 0.59 / 0.65 | 0.72 / 0.76 | 0.75 / 0.74 | 0.77 / 0.70 | 0.77 / 0.64 | 0.78 / 0.59 | 0.74 / 0.55 | 0.15 / 0.11 |
| Temperature bias, B / D (°C) | −0.06 / −0.40 | −0.35 / −0.74 | −0.71 / −1.10 | −1.02 / −1.37 | −1.45 / −1.72 | −1.47 / −1.58 | −0.99 / −1.06 | −0.82 / −0.84 |
| Temperature MAE, B / D | 1.63 / 1.55 | 1.89 / 1.85 | 2.03 / 2.08 | 2.22 / 2.25 | 2.58 / 2.58 | 2.53 / 2.56 | 2.46 / 2.46 | 2.33 / 2.32 |

**Notes on the bins.**
- **Model drying:** the model now dries, but too slowly. The observed wet share halves by 12–24 h; the modelled one reaches 0.66 and stays above observed. Most of that gap is snow left on the road (next section).
- **Cold bias:** it grows with time since precipitation, as dry, clear spells follow storms (10C.5A.1).
- **More than 72 h:** these hours are dry spells where the 72-hour store window has emptied.

### Drying after precipitation

![Drying after rain](figures/surface_water_10c5b/drying_after_rain.png)

| Vermont episodes | Episodes | Model dries in window | Within 1 / 3 / 6 h of sensor | Mean absolute error |
|---|---|---|---|---|
| Rain, development, D | 86 | 85% | 0.52 / 0.65 [0.48, 0.79] / 0.74 | 2.9 h |
| Rain, calibration, D | 171 | 78% | 0.30 / 0.47 / 0.56 | 5.5 h |
| Snow, development, D | 354 | 40% | 0.12 / 0.22 / 0.24 | 8.7 h |
| Any episode, A and B | 987 | 0% | 0 / 0 / 0 | — |

Sensors report Dry within a median of about 7 h after the ERA5 precipitation ends.

![Example episode: VT001, March 2026](figures/surface_water_10c5b/example_episode.png)

**The example (VT001, March 2026).**
- The sensor turns dry 9 h after the rain; D dries at 11 h.
- B keeps 0.5 mm and refreezes it twice. It is held near 0 °C by latent heat while the sensor reads +2 to +4 °C.
- D's dry surface instead falls below 0 °C on those nights. That is the cold night bias, no longer masked.

### Surface store history: 72 h against 30 days

| Development | MAE | False frozen alarms | Freeze/thaw ±3 h | Runtime per location |
|---|---|---|---|---|
| F with 72 h stores | 2.11 | 0.59 | 0.64 | 0.12 s |
| F with 30-day stores | 2.37 (+0.26) | 0.78 | 0.35 | 0.49 s |
| B with 30-day stores | 2.33 (+0.18 [0.13, 0.23] against B) | 0.80 | 0.42 | — |

Snow accumulates over 30 days because nothing plows it. **The 72-hour store window stays.** It
acts as an implicit maintenance assumption, and it must stay until plowing is modelled. The
column keeps its 30-day climatological start, which does not depend on the stores.

## 5. Maintenance and salt

![Remaining false frozen alarms by circumstance](figures/surface_water_10c5b/false_alarm_attribution.png)

**Remaining false frozen alarms with D**, by circumstance:

| Circumstance | Development | Calibration |
|---|---|---|
| Sensor liquid at or below 0 °C | 51% | 46% |
| Snow persisting after the storm | 33% | 31% |
| Within 6 h of precipitation | 13% | 16% |
| Ice from refrozen water, sensor bare | 4% | 7% |
| Of all alarms, snow on the road | 92% | 87% |

**What points to treatment.**
- **Liquid well below 0 °C.** Of the hours a Vermont sensor reports liquid, 35% are at or below −2 °C during precipitation and 87% at 48–72 h after it. Pure water cannot stay liquid there; a freezing-point depressant can. These are maintained state highways.
- **Snow gone from the sensor.** The model keeps snow for days where the sensor reports bare pavement within hours. Plowing, traffic and salt are the likely reasons.

**What this does not prove.** There is no treatment log, so these are attributions by
circumstance, not by cause. Sensor misclassification (10C.4D) and ERA5 precipitation timing
also contribute. Evaporation alone cannot explain the surface disagreement; nor can the
maintenance categories, which are proxies.

## 6. Numerical verification

**Synthetic tests** (`tests/test_surface_water.py`, 12 tests):

| Check | Result |
|---|---|
| Water balance with every process and both drainage modes | closes to 10⁻⁹ mm; no negative store |
| Latent energy | equals L_v and L_s times the masses (relative 10⁻¹²); energy residual below 10⁻³ J m⁻² |
| No water, or evaporation switched off | temperature identical to v2.1 |
| Saturated air | no exchange |
| Condensation | only toward a colder surface; frost below 0 °C, dew above |
| Water limit | evaporation never exceeds the water present |
| Sensitivity | rate rises with surface temperature and is proportional to h |
| Time steps of 1, 2, 5 and 10 min | errors shrink with the step; mean difference below 0.05 K; drying hour within 1 h; evaporated mass within 0.01 mm |
| Freeze and thaw | water freezes and thaws without loss; ice sublimates only when enabled |
| Missing dew point | only the affected run becomes unknown |
| Saturation and pressure | within 0.4% of Murphy and Koop (2005); standard pressure at 0 and 1,000 m |

**Real development forcing,** two Vermont station-winters, against 1-minute steps:

| Step | Mean / max temperature difference | Mean ice difference | Dry-state agreement |
|---|---|---|---|
| 2 min | 0.006 / 0.43 K | 0.005 mm | 100.0% |
| 5 min | 0.021 / 0.83 K | 0.013 mm | 99.9% |
| 10 min (used) | 0.044 / 1.22 K | 0.022 mm | 99.9% |
| 30 min | 0.136 / 2.73 K | 0.050 mm | 99.3% |

- Without moisture, the 10-minute step gives 0.046 / 0.78 K.
- In the synthetic test the largest differences occur in the step where the film runs out, and they decay within an hour.

**Runtime per location** (30-day climatological column start, 10-minute surface step):

| Setup | Time |
|---|---|
| 10C.5A.1 | 0.10 s |
| With evaporation | 0.12 s |
| With 30-day stores | 0.49 s |

## Recommendation

**Use pavement-v2.2 with surface-water-v1** for Phase 10C.5C:
- evaporation by the Lewis analogy;
- overflow drainage above 0.5 mm;
- no dew, frost or sublimation;
- the 10C.5A.1 parameters (Prata, terrain, column, albedo 0.25, h0 13.4, h_wind 1.80);
- a 30-day climatological column start;
- 72-hour surface stores.

**Why.** It is the only variant that makes modelled roads dry after rain. It improves every
surface metric, leaves temperature MAE unchanged, and adds every process from published
models with no new fitted parameter.

**What 10C.5C must not lose sight of:**
1. **Night regression.** Night freezing and freeze/thaw timing are worse than in 10C.5A.1 and production. Any maintenance model should be judged on those metrics, not on surface metrics alone.
2. **Snow persistence.** Most remaining false alarms involve snow that the model never removes. Plowing and salt are the next processes. Representing them needs treatment information or explicitly labelled scenarios, not fitted parameters.
3. **Albedo.** It stays at its bound for a reason this phase did not find.
4. **Sublimation.** It deserves a second look with a stability-dependent transfer coefficient.

## Limitations

- **Surface evidence:** Vermont codes come from one wheel-track spot at six stations on maintained highways. They test wet against dry and frozen against bare, not film thickness or ice type.
- **Precipitation:** precipitation timing comes from ERA5, not observed at the stations.
- **Development winters re-used:** this is their fourth use. Every structural choice was made on the calibration winters, but the development results are not a confirmation.
- **Transfer coefficient:** the vapour coefficient is the temperature-calibrated h with neutral stability. No humidity or evaporation measurement checks it.
- **Missing processes:** no porosity, traffic spray or wear, and no shaded or sloping-road drainage differences between sites.
- **Untouched data:** winter 2026-27 at the five reserved stations remains the untouched test.

## Reproduction

The steps need the 10C.5A and 10C.5A.1 outputs.

```bash
python scripts/surface/surface_water_10c5b.py ablate
```

```bash
python scripts/surface/surface_water_10c5b.py calibrate
```

```bash
python scripts/surface/surface_water_10c5b.py evaluate
```

```bash
python scripts/surface/surface_water_10c5b.py verify
```

```bash
python scripts/surface/surface_water_10c5b.py plots
```

`ablate` takes about 1 minute; `calibrate` about 19 minutes on 7 processes.
