# Protocol: winter maintenance and road salt (Phase 10C.5C)

Frozen on 2026-12-27, before any scenario below was scored. It extends the 10C.5A, 10C.5A.1
and 10C.5B protocols. Their partitions, reserved stations and winter, grouped folds and paired
storm-block bootstrap (2,000 draws, seed 0) all still apply. Before freezing, the model was
only run mechanically on two Vermont station-winters to check that outputs were finite, with
no comparison against any observation.

## Baseline

The final 10C.5B model **D_drainage**:
- the 10C.5A.1 parameters (Prata sky, terrain, column, albedo 0.25, h0 13.4, h_wind 1.80);
- evaporation and overflow drainage above 0.5 mm;
- 72-hour surface stores and a 30-day climatological column start.

It is scenario **M0**. No parameter of the baseline is refitted in this phase.

## Observations and assumptions

| Item | Kind | Source |
|---|---|---|
| Pavement temperature, 13 RWIS stations | observation | IEM, audited in 10C.4D |
| Vermont surface codes (dry, liquid, frozen) | observation | IEM, harmonised in 10C.4D |
| Precipitation, air, dew point, wind, cloud, radiation | reanalysis | ERA5 via Open-Meteo |
| Whether, when and how often a road was plowed or salted | **assumption** | scenario rule below |
| Salt dose per pass, pass interval, response delay | **assumption** within published practice | FHWA, Clear Roads, MassDOT, VTrans, NHDOT |
| Residual snow after a pass | **assumption**, no published value found | — |
| Salt scatter and traffic losses | **assumption** within published measurements | Blomqvist, TRL, Michigan DOT |
| NaCl freezing points, eutectic, solubility | physical data | CRC Handbook, FHWA-RD-95-202 |

**What we do not know.**
- No treatment log, AVL record or salt-use record exists for any station.
- All stations sit on state highways (VTrans, NHDOT, MassDOT), so they are maintained roads. Nothing in the data says how any particular storm was handled at any of them.
- Treatment events are never inferred from road classification, maintenance priority or the sensor record. One rule is applied identically at every station.

## Physics (winter-maintenance-v1, `src/slopeaware/surface/winter_maintenance.py`)

**Events.** Events arrive as hourly forcing at the start of the hour:
- `plow`: a pass;
- `salt_g_m2`: dry NaCl applied.

**Plowing.** A pass removes snow above a residual (fresh snow first, then packed). Ice and
water stay. Removed snow leaves the water balance as an explicit `plowed` flux.

**Salt.**
- **Scatter:** a fixed share of each dose is lost at once (bounce and blow-off).
- **Where the rest goes:** it is stored on the road and dissolves in the liquid water, up to saturation (26.28 % at 0 °C).
- **Freezing point:** the brine freezes at the NaCl liquidus temperature of its mass fraction, taken from the CRC table and capped at the eutectic (23.3 %, −21.1 °C). With no liquid water, salt in contact with snow or ice acts at the eutectic.

**Phase change.**
- **Without salt:** unchanged from 10C.5B.
- **With salt:** the net freeze or melt in a step brings the provisional top-node temperature to the freezing point of the brine left behind (bisection, monotone).
  - Melting by salt draws its latent heat from the surface, so the surface cools.
  - Freezing concentrates the brine and stops at its liquidus.
  - Nothing melts below the eutectic.

**Water activity.** The brine's water activity follows from the same table, through the ice–brine
equilibrium: ln a = L_f/R · (1/273.15 − 1/T_f). It lowers evaporation from salty water.
- Dilute: it agrees with ideal Raoult to within 0.001.
- At saturation: 0.80, against 0.755 measured by Greenspan (1977).

**Salt losses.** Traffic removes salt at a first-order rate:
- wet rate when liquid exceeds 0.05 mm (the VTI wet threshold);
- dry rate otherwise.

Runoff carries the dissolved share in proportion to the water it removes. The heat of solution
(+66 kJ/kg, about 1 kJ/m² per dose) is neglected.

**Mass balances.**
- Water: precipitation + dew = evaporation + sublimation + runoff + plowed + storage.
- Salt: applied = scattered + traffic + washed + storage.

Both close to round-off, and every scenario run reports them.

## Scenario rule (the same at every station)

**Trigger.**
- An ERA5 hour triggers treatment if snow water is at least 0.1 mm, or if total precipitation is at least 0.1 mm while air is at or below 1 °C.
- A storm is active from its first triggering hour until `gap_h` = 3 hours pass without one.

**Passes.**
- Passes begin `delay_h` hours after the first triggering hour ends, and repeat every `period_h` hours while the storm is known to be active.
- A cleanup pass follows the detected end.
- Everything uses weather only up to the previous hour.

**Salt.**
- Every pass carries salt, unless the last ERA5 air temperature is below `min_air_c`.
- Anti-icing places a dry-equivalent dose `lead_h` = 6 h before onset. This needs a perfect forecast, so M4 is an upper bound for pretreatment and is labelled as such.

**Central setting, chosen a priori from documents** (1 lane-mile = 5,886.4 m²; 200 lb/lane-mile = 15.4 g/m²):

| Parameter | Central | Range | Basis |
|---|---|---|---|
| period_h | 2 h | 2–6 h | VTrans: routes about 2 h round trip; NHDOT cycles 1.5–3.5 h by road type; VTI model 6 h |
| delay_h | 1 h | 0–6 h | VTI: 1 h call-out; FHWA: traditional deicing after accumulation |
| dose | 200 lb/lane-mile | 100–400 | FHWA Tables 8–12 (28–110 kg/lane-km); Clear Roads CR15-01 160–300 lb; MassDOT 240 lb |
| min_air_c | −9.4 °C (15 °F) | −12.2 to −6.7 °C | FHWA App. B; MassDOT; VTrans testimony |
| anti-icing | 80 lb dry equivalent | — | MassDOT 20–50 gal/lane-mile of 23 % brine = 45–112 lb |
| residual snow | 0.5 mm SWE | 0.1–2.0 | none published; wide range |
| scatter | 0.25 | 0.06–0.45 | TRL CPR726 60–94 % landed; Michigan DOT about 30 % (9–45 % by speed) |
| traffic loss, wet | 0.3 /h | 0.05–1.5 | Blomqvist et al. 2011: wet-road salt gone after a few hundred vehicles |
| traffic loss, dry | 0.02 /h | 0.005–0.06 | Blomqvist and Gustafsson 2004: k 0.15–0.20 per 1,000 PCE; TRL 49 % in 12 h |

## Scenarios

| Name | Plow | Salt | Notes |
|---|---|---|---|
| M0_none | no | no | 10C.5B D; also the only model of a private or unmaintained road |
| M1_plow | central | no | |
| M2_salt | no | central | |
| M3_plow_salt | central | central | the primary maintained-highway scenario |
| M4_anti_icing | central | central + anti-icing | perfect-forecast upper bound |

**Frequency and delay grid (on M3).**
- period ∈ {2, 3, 4, 6} h × delay ∈ {0, 1, 3, 6} h.
- Separately, dose ∈ {100, 400} lb at the central setting.

**One at a time.** The low and high values of residual snow, scatter, wet loss and dry loss,
each on M3.

**Joint sample.** 48 Latin hypercube draws (seed 0) over period, delay, dose, min_air_c and the
four treatment parameters, on M3.

**Store history.** M0, M1 and M3 with surface stores started 72 h, 7 days and 30 days before
each predicted day (column start 30 days, as in 10C.5B).

## Metrics

Computed on both partitions. Development is reported as the evaluation; calibration is a
second, independent check, because nothing is fitted.

**Frozen and bare (Vermont codes):**
- false frozen-alarm rate on observed bare hours;
- frozen precision, recall, F1 and balanced accuracy.

**Wet and dry (Vermont bare hours):** balanced accuracy, accuracy, and modelled and observed wet share.

**Liquid below freezing:** among Vermont liquid-coded hours with pavement at or below 0 °C, the share the model keeps liquid.

**Post-storm recovery (Vermont).**
- **Event:** the end of a snow storm, meaning the last triggering hour followed by 6 hours without one, with at least 1 mm of snow water in the 24 h before.
- **Recovery time:** hours from the event to the first of two consecutive bare hours (and, separately, dry hours), in the sensor and in the model.
- **Censoring:** at the next triggering hour or 72 h.
- **Scores:** agreement within 1, 3 and 6 h, and the share recovered in the window. Reported for all storms and for storms whose sensor is frozen just after the end.

**Temperature (13 stations).** MAE, bias, day and night MAE and bias, and the −3 to 3 °C band MAE.

**Night freezing.** Night-time bias, freezing precision and recall, and false freezes per 1,000 observed above-zero hours.

**Freeze/thaw timing.** Within 1, 3 and 6 h of observed transitions (10C.5A.1 definition).

**Breakdowns.**
- time-since-precipitation bins and the 10C.5B false-alarm attribution;
- results by state and winter.

**Intervals.** All intervals are 95 % paired storm-block bootstrap.

## Decision rules

**R1. Maintenance improves reconstruction on maintained highways** if M3 central, against M0,
meets all three conditions on the calibration winters:
- false frozen-alarm rate lower, with the upper bound below 0;
- frozen balanced accuracy not significantly worse (upper bound ≥ 0);
- temperature MAE upper bound ≤ +0.02 °C.

Development is reported with the same test as confirmation. M1, M2 and M4 are scored with the
same test, to attribute the effect, but none of them is adopted on that basis.

**R2. Maintenance removes the need for store truncation** if, with M3, 30-day stores are not
worse than 72-hour stores on both partitions:
- temperature MAE upper bound ≤ +0.02 °C;
- false frozen-alarm upper bound ≤ +0.01.

The same comparison is reported for M0 and M1.

**R3. No fitting of schedules.** No grid point, sample or one-at-a-time value is adopted, whatever its score. The central setting stays the reported scenario.

**R4. Identifiability (diagnostic only).** On each of the 8 calibration folds' training pairs, the metric surfaces over the frequency–delay grid are computed for MAE, false frozen rate, frozen BA and wet BA. We report:
- the modal argmin and its share of folds;
- the number of distinct argmins;
- the median range of each metric across the grid;
- Spearman correlations between each sampled parameter and each metric, on both partitions.

A schedule parameter counts as **identifiable** only if the same grid cell is the argmin in at
least 6 of 8 folds and the metric range across the grid exceeds the width of the
M3-against-M0 interval. Even an identifiable parameter is not fitted (R3).

**R5. Road classes kept apart.**
- **Maintained state highways:** conclusions come from M1–M4 against the sensors.
- **Private and unmaintained roads** (including last-mile destinations): M0 is the model. No observation in this study can test it, because no station sits on an unmaintained road. Its errors at maintained stations are not evidence about unmaintained roads in either direction.

## Checks

- Unit tests:
  - table, eutectic and water activity;
  - brine equilibrium and salt melting with cooling;
  - no melting below the eutectic;
  - zero-salt identity with 10C.5B;
  - plow residual;
  - salt losses;
  - water, salt and energy balances;
  - time-step convergence;
  - schedule causality and the anti-icing lead.
- Full-season mass balances on real Vermont forcing.
- Time-step convergence on real forcing; runtime.
- Everything else as listed in the 10C.5B checks.

## Unchanged

Production, the 50k dataset, ML models, frozen artifacts, reserved test labels, the five reserved
stations and winter 2026–27 are untouched. No training data, frontend feature, commit or push.

## Deviations

None at freezing. Later changes:

1. **Added a post-hoc diagnostic** (`diagnose`): salting only, with evaporation or the brine
   water activity switched off, to explain the temperature change. It is not part of any rule.
2. **Fixed a bug in the night-freezing table.** Bias and MAE had been NaN where a prediction was
   missing; those hours are now dropped. No decision used this table.
3. **Added a time-step convergence and runtime check on real forcing** alongside the mass
   balances, as in 10C.5B.
