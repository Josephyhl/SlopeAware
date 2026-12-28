# Addendum to the pavement calibration protocol (Phase 10C.5A.1)

Frozen on 2026-12-27, before any new formulation, terrain term or initialisation option was
compared with observations. It extends `pavement_calibration_protocol_10c5a.md`, whose data,
stations, partitions, eligibility, cohort rule, metrics, folds, bounds and bootstrap all still
apply.

## Inputs added

**Terrain**
- Source: USGS 3DEP 1 arc-second DEM (public Cloud-Optimized GeoTIFFs).
- Horizon elevation angle every 5° of azimuth, sampled from 90 m to 20 km, with earth-curvature
  correction.
- The road point is the station coordinate from the IEM station table.
- Sky-view factor of a horizontal surface: SVF = mean of cos²(horizon).
- Only terrain is represented. No trees, buildings or snowbanks.

**Radiation**
- ERA5 direct and diffuse horizontal shortwave from the Open-Meteo archive, 1 September to
  1 April, for the same 13 stations and six winters.

**Climatology**
- ERA5 daily mean air temperature, 1 January 2009 to 31 August 2019, so that no evaluated
  winter contributes to it.

**Observed strata, used for evaluation only**
- RWIS air and dew point.
- ASOS sky cover: clear means no BKN, OVC or VV layer at the nearest ASOS, 7–36 km away.
  Available for the development winters only.
- Vermont surface codes, grouped as dry, wet or frozen.

## Candidate physics (fixed in advance)

1. **Clear-sky emissivity**, each with the Unsworth and Monteith (1975) cloud term:
   - Brutsaert (1975), the 10C.5A choice;
   - Prata (1996);
   - Dilley and O'Brien (1998).
2. **Terrain.**
   - Direct beam is set to zero while the sun is below the horizon at its azimuth; it is
     evaluated at six sub-steps per hour, weighted by the cosine of the zenith angle.
   - Diffuse shortwave is multiplied by SVF.
   - Incoming longwave = SVF · sky + (1 − SVF) · σ T_air⁴ (terrain at air temperature,
     emissivity 1).

## Selection rules (calibration winters only)

- **Literature parameters only.** Every comparison in this section uses the literature
  parameters (no refit).
- **Longwave formulation.** Adopt the one with the lowest calibration-winter MAE. It replaces
  Brutsaert only if the paired interval of the difference excludes zero.
- **Terrain.** Adopt it if it lowers calibration-winter MAE with a paired interval excluding
  zero.
- **Refit.** The adopted model is then refitted with the 10C.5A folds and bounds. Bounds are
  not widened. Profiles beyond the bounds are computed only as a diagnostic.
- **Calibrated versus literature.** The calibrated version is preferred over the literature
  one by the 10C.5A rule: lower development MAE, with an interval excluding zero.

## Thermal initialisation

**Histories.** 24 hours, 72 hours, 7, 14, 30 and 92 days (the Open-Meteo `past_days` limit),
and the full season from 1 September.

**Starting profiles** for the short histories:
- uniform at the first available air temperature;
- uniform at the mean air temperature of the available history;
- a climatological profile: the annual harmonic of the 2009–2019 daily means, damped and lagged
  with depth by the conduction solution for the column's diffusivity.

**Cached states.** The full-season profile from 1, 3, 7, 14 or 30 days earlier is used as is,
followed by the 72-hour history.

**Rules**
- Every option uses only weather before the evaluated day.
- **Outcomes measured:**
  - warm-up error: mean and 95th percentile of |T − T_full| over the evaluated day;
  - MAE against observations;
  - runtime.
- **Minimum required history:** the shortest history whose mean warm-up error is below 0.1 K
  and whose development MAE differs from the full season by an interval that includes zero.

## Additional metrics

- **False freezing detections:** predicted ≤ 0 °C while observed > 0 °C, as a rate per 1,000
  observed-unfrozen hours.
- **Freeze and thaw timing:** hits within 1, 3 and 6 hours.

## Hypothetical scenarios (reported separately, never adopted)

- **Uniform extra surface heat flux** of 5, 10 and 20 W/m², standing in for traffic and other
  anthropogenic heat. No road-specific value is claimed.
- **Uniform reduction of sky view** by 0.1 and 0.2, standing in for trees. No road-specific
  value is claimed.
- **Implied missing flux:** the night flux needed to remove the remaining night bias, derived
  from the model's own sensitivity.

## Deviations

None at freezing.

After freezing, one comparison was added to the evaluation. It is analysis only; no selection
changed. On the calibration winters, the candidate is also compared with the 10C.5A model's
own out-of-fold predictions, not only with 10C.5A's all-winter fit, which is in-sample there.
