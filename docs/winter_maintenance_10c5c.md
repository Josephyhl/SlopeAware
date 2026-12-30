# Winter maintenance and road salt (Phase 10C.5C)

Experimental research. None of this is used by the 50k dataset or the ML models; since
[Phase 13.9](treated_roads_13_9.md) the app's simulator uses it for treated roads. Treatment schedules are **assumptions**: no plow or salt record exists for any station.
Observations are the RWIS pavement temperatures and the Vermont surface codes. The frozen ML
model predicts route-level synthetic constraint exceedance. Nothing here is an accident
probability or a validated safety recommendation.

Protocol: [winter_maintenance_protocol_10c5c.md](winter_maintenance_protocol_10c5c.md), frozen
before any scenario was scored. Code:
- [winter_maintenance.py](../src/slopeaware/surface/winter_maintenance.py)
- the `treatment=` hook in [pavement_v2.py](../src/slopeaware/surface/pavement_v2.py)
- [winter_maintenance_10c5c.py](../scripts/surface/winter_maintenance_10c5c.py)
- [test_winter_maintenance.py](../tests/test_winter_maintenance.py)

## Summary

**1. Surface classes improve.** Explicit plowing and salting improve the surface-class reconstruction on both partitions. Against the 10C.5B baseline (M0), the central plow-and-salt scenario M3 on development winters:
- **False frozen alarms:** cut from 0.60 to 0.28 of Vermont bare hours. Difference −0.32 [−0.39, −0.26].
- **Frozen/bare balanced accuracy:** raised from 0.68 to 0.74, +0.06 [0.03, 0.09].
- **Wet/dry balanced accuracy:** raised from 0.68 to 0.75, +0.07 [0.03, 0.11].
- **Post-storm recovery:** agreement within 3 h rose from 0.10 to 0.39, +0.29 [0.21, 0.36].
- **Freeze/thaw timing:** transitions within 3 h rose from 0.63 to 0.83.

**2. Temperature is the cost.**
- **Calibration winters:** MAE is better, −0.054 [−0.142, +0.007], so the pre-registered rule R1 passes.
- **Development winters:** MAE is slightly worse, +0.027 [−0.006, +0.057], and fails the +0.02 °C neutral bound, so development does not confirm R1.

**3. The temperature cost is a real process exposing an old bias.** Salt keeps water liquid below 0 °C. In the 10C.5B model, that liquid evaporates, while snow and ice do not sublimate, so brine adds latent cooling on top of the existing cold bias. With evaporation switched off, salting no longer hurts the MAE (post-hoc diagnostic).

**4. Explicit maintenance removes nearly all of the 30-day store penalty, but not quite enough to pass R2.** On development winters:

| | MAE penalty | False-frozen penalty |
|---|---|---|
| Without maintenance (M0) | +0.24 °C | +0.18 |
| With M3 | +0.016 °C [0.011, 0.022] | +0.017 [−0.001, 0.040] |

The pre-registered bounds (+0.02 °C and +0.01) are narrowly missed on both partitions, so 72-hour truncation stays. Plowing alone removes the temperature penalty entirely (+0.000 °C), because the penalty was accumulated snow.

**5. Schedule parameters are not identifiable from these data.** Across the 4 × 4 frequency–delay grid, every metric moves by ≤ 0.012, an order of magnitude less than the M3-against-M0 effect, and fold argmins disagree. The outcome is instead driven by two treatment parameters with weak or no published values:
- the snow left after a plow pass (Spearman 0.84 with false alarms);
- the wet-road salt loss rate (0.42).

No schedule or parameter was fitted.

**6. Unmaintained roads are untested.** The conclusions above concern maintained state highways only. No station sits on a private or unmaintained road, so M0 there remains untested (R5).

![Scenarios](figures/winter_maintenance_10c5c/scenarios.png)

## Literature and official sources

Values were read from the sources, not from memory.
- **Not reachable:** VTrans, NHDOT, MassDOT and TRB pages refused automated fetches. No attempt was made to bypass this.
- **Snippet only:** the one value taken from a search snippet is marked below.

**Freezing point.**
- **NaCl table:** CRC Handbook (86th ed., 2005), concentrative properties table, via the Wikipedia sodium chloride data page. Values run from −0.59 °C at 1 % and −6.56 °C at 10 % to −21.1 °C at the 23.3 % eutectic.
- **Solubility:** 26.28 % at 0 °C (CRC).
- **Eutectics** (FHWA-RD-95-202 Appendix A):
  - NaCl −21 °C;
  - CaCl₂ −51 °C;
  - MgCl₂ −33 °C.
- **Deliquescence of saturated NaCl:** 75.5 % RH at 0 °C (Greenspan 1977, J. Res. NBS 81A).
- **Melt per pound of salt** (MassDOT 2022 ESPR): about 46 lb of ice at 30 °F and 8.6 lb at 20 °F. The model's liquidus equilibrium gives about 52 and 9 for the same temperatures, a consistency check rather than a fit.

**Application rates.**
- **FHWA-RD-95-202** (Ketcham et al. 1996, Appendix C, Tables 8–12): 28–110 kg/lane-km (100–400 lb/lane-mile). Chemicals are not recommended below −10 °C.
- **Clear Roads CR15-01** (2019): dry NaCl 160–300 lb/lane-mile by temperature band; not recommended below 15 °F.
- **MassDOT 2022 ESPR:**
  - 240 lb/lane-mile per application;
  - pretreatment 20–50 gal/lane-mile of 23 % brine (45–112 lb of salt).

**Cycle times.**
- **NHDOT** [snippet]: 1.5 h (Type 1-A) to 3.5 h (Type 3), planned for ≤ 1 in/h snowfall.
- **VTrans:**
  - FAQ: routes average about 2 h round trip, and roads are not bare until after the storm;
  - Report 2013-12: modelled route times 1.6–4.3 h;
  - 2012 corridor priority map: full-width bare pavement as soon as practical after the storm on top-tier corridors, by the next working day lower down.
- **VTI notat 33A-2005** (model assumptions): 1 h call-out, 2 h salting pass.

**Effectiveness limit.** NaCl is ineffective below about 15 °F (−9.4 °C): FHWA Appendix B, MassDOT and VTrans testimony.

**Residual salt.**
- **Blomqvist and Gustafsson (2004):** RS = S·exp(−k·PCE), with k = 0.15–0.20 per 1,000 private-car equivalents on dry to moist roads.
- **Blomqvist et al. (2011):** wet-road salt is gone after a few hundred vehicles, against thousands on a moist road.
- **TRL CPR726 (Evans 2010):** 60–94 % of the spread reached the lanes; 49 % lost at 12 h in dry weather.
- **Michigan DOT (via secondary sources):** about 30 % bounce and scatter.
- **VTI road-water model:** wet above 50 g/m² of water.
- **Measured salt against RWIS:** a badly installed salinity sensor read only 18 % of the salt measured by hand (PIARC 2014), so RWIS salinity would itself need auditing.

**Mechanical removal.**
- FHWA §2.3 and §4.1.3: bonded pack needs chemicals at the interface, and plowing alone suffices only for cold, unbonded snow.
- **No primary or official source gives the snow left after a pass.**

**Heat of solution.** NaCl's +3.87 kJ/mol (66 kJ/kg) is about 1 kJ/m² per typical dose, so it is neglected.

## Model (winter-maintenance-v1)

**Events.**
- Plow passes and dry salt arrive as hourly forcing.
- A pass removes snow above a residual (fresh snow first) and leaves bonded ice.

**Salt in the road water.**
- A fixed share of each dose is scattered at once.
- The rest dissolves in the road water, up to saturation.

**Phase change.** The top-node phase change is solved as an equilibrium: the net freeze or melt
brings the surface to the liquidus temperature of the brine that remains.
- Salt on snow or ice melts it until the brine is diluted to the surface temperature. The latent heat comes from the pavement, so salting cools the surface (an observed effect).
- Freezing concentrates the brine and stops at its liquidus.
- Below the eutectic nothing changes.

**Brine evaporation.** The brine's water activity, taken from the same table through ice–brine
equilibrium, lowers its evaporation.

**Salt losses.**
- traffic: wet and dry first-order rates;
- runoff: carries the dissolved share.

**Checks.**
- **Balances:** water and salt close to round-off on full Vermont seasons; the energy residual is below 10⁻³ J/m².
- **Zero-salt identity:** with no events the model reproduces 10C.5B bit for bit.
- **Time step:** at the production 10-minute step, error against a 1-minute run is 0.043 K mean temperature, 0.19 g/m² salt and 99.4 % frozen-state agreement. Convergence is first order, as for the untreated model.
- **Runtime:** 0.53 s per station-winter, against 0.28 s without maintenance.

## Scenarios: assumptions, not observations

**Trigger.** One causal rule at every station, from ERA5 only:
- treatment starts after snow ≥ 0.1 mm/h, or any precipitation at ≤ 1 °C air;
- passes every 2 h while the storm is known to be active, from 1 h after detection, plus a cleanup pass;
- 200 lb/lane-mile (15.4 g/m²) of salt with each pass above −9.4 °C.

**Grid and samples.**
- frequency 2–6 h and delay 0–6 h on a grid;
- dose 100 and 400 lb;
- low and high values of the four treatment parameters;
- 48 joint Latin hypercube draws.

**Anti-icing (M4)** assumes a perfect 6-hour forecast. **Nothing was inferred from road class or
the sensor record.**

**Assumption diagnostic.**
- The central schedule implies 33 t of salt per lane-mile per four-month winter (range 16–43), with about 480 passes.
- No verified state total per lane-mile could be obtained to compare against. This looks heavy, because the trigger counts light snow hours (≥ 0.1 mm/h), whereas FHWA describes traditional deicing as starting after accumulation.
- The dose sensitivity below shows outcomes change little with it.

## Results

Intervals are paired storm-block bootstrap 95 %.

**Temperature** covers 13 stations. **Surface** covers the Vermont codes (6 stations).

### Main scenarios

**Development winters, 2024-25 and 2025-26:**

| | MAE °C | ΔMAE | Night bias | False frozen | Frozen BA | Frozen recall | Wet BA | Liquid ≤ 0 °C kept liquid |
|---|---|---|---|---|---|---|---|---|
| M0 none (10C.5B) | 2.138 | — | −1.59 | 0.602 | 0.677 | 0.956 | 0.683 | 0.016 |
| M1 plow | 2.087 | −0.052 [−0.086, −0.021] | −1.48 | 0.543 | 0.695 | 0.934 | 0.697 | 0.040 |
| M2 salt | 2.274 | +0.135 [0.100, 0.172] | −1.82 | 0.438 | 0.714 | 0.867 | 0.721 | 0.077 |
| M3 plow + salt | 2.165 | +0.027 [−0.006, 0.057] | −1.70 | 0.282 | 0.735 | 0.753 | 0.749 | 0.123 |
| M4 + anti-icing | 2.166 | +0.028 [−0.005, 0.057] | −1.70 | 0.278 | 0.737 | 0.751 | 0.750 | 0.130 |

**Calibration winters, 2019-20 and 2021-24, unfitted:**

| | MAE °C | ΔMAE | False frozen | Frozen BA | Wet BA |
|---|---|---|---|---|---|
| M0 | 2.109 | — | 0.520 | 0.702 | 0.669 |
| M1 | 1.977 | −0.132 [−0.218, −0.075] | 0.434 | 0.737 | 0.693 |
| M2 | 2.230 | +0.120 [0.094, 0.149] | 0.371 | 0.741 | 0.720 |
| M3 | 2.056 | −0.054 [−0.142, 0.007] | 0.238 | 0.773 | 0.737 |
| M4 | 2.057 | −0.053 [−0.141, 0.008] | 0.230 | 0.774 | 0.738 |

**False frozen alarms.** All differences against M0 are negative with intervals excluding 0, for
every scenario on both partitions. Frozen and wet balanced accuracy gains all exclude 0.

**R1 (M3 against M0):**
- **Calibration:** met. Alarms −0.28 [−0.33, −0.24]; frozen BA +0.07 [0.04, 0.10]; MAE upper bound +0.007.
- **Development:** surface gains confirmed; temperature bound missed (+0.057 > +0.02).
- **Other scenarios:** M1 passes on both partitions. M2 fails on temperature on both. M4 behaves like M3.

**Trade-off.** Frozen recall falls from 0.96 to 0.75, because brine now keeps some genuinely
frozen hours liquid. Frozen precision rises from 0.16 to 0.24, so the net is clearly positive,
but **a maintained-road model would miss a quarter of the observed frozen hours.** Anti-icing (M4)
adds almost nothing on top of M3.

**By state** (development MAE, M0 → M3):
- Vermont 1.92 → 1.97;
- New Hampshire 2.48 → 2.48;
- Massachusetts 1.92 → 1.95.

Calibration improves in all three.

### Why salt costs temperature (post-hoc diagnostic, no decision)

Development winters, salting only:

| Setup | MAE | Bias | Night bias |
|---|---|---|---|
| M0 | 2.138 | −1.07 | −1.59 |
| M2 | 2.274 | −1.28 | −1.82 |
| M2 without brine water activity | 2.338 | −1.36 | −1.92 |
| M0 without evaporation | 2.153 | −0.82 | −1.47 |
| M2 without evaporation | 2.141 | −0.74 | −1.45 |

The salt penalty disappears when evaporation is off. Brine keeps water liquid below 0 °C, and the
10C.5B model evaporates liquid but does not sublimate snow or ice. So salting converts
non-evaporating snow into evaporating brine. The resulting latent cooling falls on a model that
is already about 1 K too cold.

The cooling is real physics, but its size depends on the moisture transfer coefficient, which
10C.5B took from the sensible-heat coefficient (Lewis analogy) without a drying-rate check below
0 °C. This is the same masking pattern 10C.5B found with the permanent water film.

### Post-storm recovery

**Events:** 311 Vermont snow storms in the development winters. A storm ends after 6 h without
treatment-triggering precipitation and needs ≥ 1 mm of snow water in the 24 h before.

**Observed recovery is fast:** the sensor is bare within 1 h of the storm end in 59 % of storms
and within 10 h in 95 %.

| | Bare within 72 h | Agreement within 3 h | Δ against M0 |
|---|---|---|---|
| M0 | 0.30 | 0.10 [0.05, 0.17] | — |
| M1 | 0.49 | 0.20 | +0.09 [0.05, 0.14] |
| M2 | 0.51 | 0.26 | +0.16 [0.10, 0.22] |
| M3 | 0.81 | 0.39 [0.28, 0.49] | +0.29 [0.21, 0.36] |

- **Storms frozen at the end (57):** M3 reaches 0.23 within 3 h, against 0.05 for M0.
- **Time to dry** (215 storms): agreement within 3 h rises from 0.18 to 0.42.
- **Calibration winters:** same pattern; M3 agreement +0.30 [0.23, 0.37].

**Recovery is still too slow, mostly from residual snow:**
- In 0.19 of storms M3 has not recovered within the window.
- The plow leaves 0.5 mm SWE. With the 0.01 mm frozen threshold, that keeps the surface "frozen" until salt or sun removes it.
- The residual is the parameter with no published value.

![Recovery](figures/winter_maintenance_10c5c/post_storm_recovery.png)

### Freezing, timing and time since precipitation

**Freeze/thaw timing.** Within 3 h of observed transitions:

| | Development | Calibration |
|---|---|---|
| M0 | 0.63 | 0.63 |
| M1 | 0.77 | 0.79 |
| M3 | 0.83 | 0.83 |

Within 1 h: 0.46 → 0.66 (development).

**Night freezing.** M3 against M0, development:
- false freezes per 1,000 above-zero night hours: 315 → 282;
- recall unchanged (0.99);
- night bias −1.59 → −1.70 (the evaporation effect above).

**False frozen alarms by time since precipitation.** The alarms long after precipitation, which
10C.5B attributed to unplowed snow and salt, are mostly gone.

| | 0–1 h | 6–12 h | 24–48 h | 48–72 h |
|---|---|---|---|---|
| M0 | 0.65 | 0.70 | 0.59 | 0.55 |
| M3 | 0.45 | 0.39 | 0.16 | 0.07 |

**Wet/dry balance by time since precipitation.** M3 now under-predicts wetness far from storms:
0.07 modelled against 0.18 observed at 48–72 h. It over-predicts close to them: 0.82 against 0.73
at 1–3 h.

**Attribution of the remaining M3 alarms** (6,983 hours, against 14,887 for M0):

| Cause | M3 share | M0 hours | M3 hours |
|---|---|---|---|
| Sensor liquid at ≤ 0 °C with the model frozen | 68 % | 7,528 | 4,753 |
| Ice from refrozen water | 17 % | | 1,178 |
| Within 6 h of precipitation | 11 % | | |
| Persistent snow | 4 % | 4,854 | 287 |

**Plowing resolves persistent snow. Liquid below freezing is only partly resolved:** M3 keeps just
12 % of sensor-liquid hours at ≤ 0 °C liquid. Either real roads carry more salt or brine than the
assumed schedule leaves, or the cold bias freezes the brine. The data cannot separate the two.

![Attribution](figures/winter_maintenance_10c5c/false_alarm_attribution.png)

### Store history: 72 hours against 30 days

Surface stores started 72 h, 7 d or 30 d before each day (column start 30 d in all cases).

**Development winters:**

| | MAE 72 h | 7 d | 30 d | False frozen 72 h | 7 d | 30 d |
|---|---|---|---|---|---|---|
| M0 | 2.138 | 2.228 | 2.381 | 0.602 | 0.692 | 0.779 |
| M1 | 2.087 | 2.086 | 2.087 | 0.543 | 0.590 | 0.612 |
| M3 | 2.165 | 2.175 | 2.181 | 0.282 | 0.304 | 0.299 |

**30 d minus 72 h, R2 bounds** (≤ +0.02 °C MAE and ≤ +0.01 false frozen):

| | Development MAE | Development false frozen | Calibration MAE | Calibration false frozen |
|---|---|---|---|---|
| M0 | +0.242 [0.179, 0.308] | +0.177 [0.111, 0.247] | +0.206 | +0.143 |
| M1 | −0.000 [−0.004, 0.003] | +0.069 [0.025, 0.128] | +0.001 | +0.015 [0.007, 0.027] |
| M3 | +0.016 [0.011, 0.022] | +0.017 [−0.001, 0.040] | +0.011 [0.007, 0.014] | +0.001 [−0.014, 0.015] |

**R2 fails for M3.**
- **Development:** both upper bounds miss, MAE narrowly (0.022).
- **Calibration:** the MAE bound passes; the false-frozen bound misses (0.015).

The interpretation is nonetheless clear. **Most of the artificial-truncation effect was
unplowed snow accumulating.**
- Explicit plowing removes the whole temperature penalty.
- Salt removes most of the alarm penalty.
- The residue (+0.02) is mainly refrozen ice and residual snow that a long history accumulates without any mechanism removing ice.

Until ice removal and a defensible residual are modelled, 72-hour stores stay the recommended
setting.

![Store history](figures/winter_maintenance_10c5c/store_history.png)

### Parameter uncertainty and identifiability

**Frequency and delay.** Across 2–6 h frequencies and 0–6 h delays, the development false-alarm
rate spans 0.273–0.286, frozen BA 0.730–0.744 and MAE 2.162–2.166. Against M0 (0.602, 0.677,
2.138) the grid is flat.

**Per calibration fold** (8 folds), on the training pairs:
- **MAE:** the argmin is always 6 h delay with 2 h passes, but the metric range over the grid is only 0.012 °C, against a 0.15 °C M3-against-M0 interval width.
- **False frozen rate and frozen BA:** argmins split 4/4 between two cells, with ranges of 0.011 and 0.005.

By the pre-registered rule **no schedule parameter is identifiable.** None was fitted.

**Dose.** Between 100 and 400 lb, false alarms move 0.276 → 0.262 and recall 0.75 → 0.72; MAE is
unchanged.

**Treatment parameters** (development, low → high, one at a time):

| Parameter | Range | False frozen | Frozen recall |
|---|---|---|---|
| Residual snow | 0.1–2 mm | 0.21 → 0.39 | 0.64 → 0.84 |
| Wet-road salt loss | 0.05–1.5 /h | 0.18 → 0.35 | 0.62 → 0.80 |
| Scatter | 0.06–0.45 | 0.280 → 0.279 | |
| Dry loss | 0.005–0.06 /h | 0.28 → 0.29 | |

**Joint sample** (48 draws). The development false-frozen rate ranges 0.16–0.46, all far below
M0's 0.60. Frozen BA ranges 0.70–0.74 and MAE 2.15–2.18.

**Spearman rank correlations with false alarms:**

| Parameter | Development | Calibration |
|---|---|---|
| Residual snow | 0.84 | 0.74 |
| Wet-loss rate | 0.42 | 0.56 |
| Everything else | ≤ 0.23 | ≤ 0.23 |

**What this means.**
- **Qualitative conclusions are robust to every assumption tried:** maintenance halves the alarms and lifts both balanced accuracies.
- **The size of the effect is not robust:** it is set by the snow left after a pass and by how fast traffic removes salt from a wet road. Neither has a published value for these roads.
- **These parameters trade alarms against recall almost one for one,** so sensor outcomes could not pin them down without simply relabelling the threshold. Fitting them would be fitting the schedule by another name.

![Samples](figures/winter_maintenance_10c5c/assumption_samples.png)
![Frequency and delay](figures/winter_maintenance_10c5c/frequency_delay.png)

### Example storm

**VT022, snow ending 2026-01-11 12:00 UTC:**
- **M0** accumulates 11–14 mm of snow and ice and stays frozen for days.
- **M3** keeps the road at 1–2 mm, with a short liquid spell, and tracks the sensor's frozen-to-wet-to-dry sequence more closely.
- **Daytime peak:** M3 overshoots by 3 K once the road is cleared and the sun returns, while M0 sits at 0 °C under its snow.

![Example](figures/winter_maintenance_10c5c/example_storm.png)

## Maintained highways against private and unmaintained roads

**All 13 stations are on maintained state highways.** Every comparison above is about maintained
roads. It supports using an explicit maintenance scenario there, and shows that the 10C.5B model
(M0) is the wrong model for them: over all stations it predicts a frozen surface in 69 % of
development hours, while only 11 % of coded Vermont hours are frozen.

**For private driveways, unmaintained roads and many last-mile destinations,** M0 (no maintenance)
is the physically appropriate scenario, but **no observation here can test it.**
- **M0's errors at maintained stations are no evidence either way.** Its alarms are largely maintenance the model does not know about.
- **Its predictions are still not validated for those roads,** even though they are physically plausible there.

**On the same weather, the scenarios differ greatly.** Frozen surface is predicted in 69 % of
development hours under M0 and 43 % under M3. Any route product would have to state which
maintenance assumption it uses for each road, rather than infer it from road class.

## Limitations

**Schedules.**
- **Schedules are invented.** No AVL, plow or salt log was used. The same rule at every station ignores route priority, staffing, overnight reduced service (NHDOT), low-salt zones (VTrans) and storm-specific decisions.
- **The implied salt total (33 t/lane-mile per winter) was not checked** against a verified state figure.

**Physics.**
- **No published value for the snow left after plowing.** It is the most influential assumption.
- **Instantaneous brine equilibrium overstates salt kinetics at cold temperatures.** Dissolution and melt are not rate-limited.
- **The heat of solution is neglected.**
- **Brine has a single salt type;** no MgCl₂ or CaCl₂ prewetting and no abrasives.
- **Plowing does not remove bonded ice,** and nothing models ice scraping or traffic wear of ice. This is why long histories still accumulate a little ice.
- **Traffic losses use fixed hourly rates.** No traffic counts are used.
- **Salt is assumed to land in the sensor's lane.** RWIS salinity readings were not used and may themselves be unreliable (PIARC 2014).

**Surface classes.**
- **The frozen class threshold (0.01 mm) is unchanged from production.** With a 0.5 mm residual it makes the frozen class sticky.
- The trade-off between residual and threshold is not identifiable from the codes.

**Coverage.**
- **Surface evidence is Vermont only** (6 stations, 2 development winters).
- Temperature covers 13 stations.

**Diagnostic status.** The salt-cooling diagnostic is post-hoc and only explains the temperature
change. It was not used in any decision.

## Recommendations for the next phase

1. **Pair evaporation with sublimation, and check the moisture coefficient against drying below 0 °C,** before any maintained-road model is adopted. The development temperature cost of salting comes from this asymmetry, not from the salt chemistry.
2. **Address the remaining cold bias at night** (−1.6 to −1.7 K) independently. Both 10C.5B and 10C.5C show processes that look right making temperature worse by exposing it.
3. **Seek real treatment evidence before any calibration of maintenance:**
   - VTrans or NHDOT AVL and material-use logs;
   - public plow-tracker archives;
   - RWIS salinity with an audit.
   - Only with logs could residual snow and wet-road loss be estimated without fitting schedules to outcomes.
4. **Find a primary source, or measurements, for the snow left after a plow pass, and revisit the frozen threshold together with it.** It matters more than frequency, delay or dose.
5. **Model ice removal by traffic and scraping.** Then retest whether explicit maintenance makes 72-hour truncation unnecessary; the current residue is small.
6. **Keep maintained and unmaintained roads as separate, explicitly labelled scenarios** in any later route product, and look for any observation of an unmaintained road (a private or seasonal-road sensor or camera) before claiming anything about last-mile access.

## Reproduce

```bash
source .venv/bin/activate
python scripts/surface/winter_maintenance_10c5c.py scenarios
python scripts/surface/winter_maintenance_10c5c.py history
python scripts/surface/winter_maintenance_10c5c.py uncertainty
python scripts/surface/winter_maintenance_10c5c.py evaluate
python scripts/surface/winter_maintenance_10c5c.py diagnose
python scripts/surface/winter_maintenance_10c5c.py verify
python scripts/surface/winter_maintenance_10c5c.py plots
python -m pytest -q tests/test_winter_maintenance.py
```

Outputs are in `data/experiments/winter_maintenance_10c5c/` and figures in
`docs/figures/winter_maintenance_10c5c/`.
