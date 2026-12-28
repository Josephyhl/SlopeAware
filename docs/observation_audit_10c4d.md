# Observation quality audit and calibration framework (Phase 10C.4D)

Phase 10C.4C found large disagreements between the surface model and road weather information
system (RWIS) sensors. This phase does not change the model. It asks how far the sensors can be
trusted, what they can and cannot test, how the existing error breaks down, and how a future
calibration must be set up so that its result means something.

**Nothing in production was changed:**
- the simulator, its parameters and the models;
- the datasets and the reserved ML test labels;
- no training data was generated.

**Script:** `scripts/surface/observation_audit_10c4d.py`, with subcommands history, audit, errors and
plots. It reuses the observations and surface runs cached by `scripts/surface/external_validation_10c4c.py`.

**What was downloaded:** only surface codes and temperatures for earlier winters at the same 15
stations, for the history audit. No observation from any other station, or from winter
2026–27, was downloaded.

**Where things are:**
- tables: `data/experiments/observation_audit_10c4d/` (gitignored);
- figures: `docs/figures/observation_audit_10c4d/`.

## Answers

1. **Which observations are reliable enough for calibration?**
   - **Pavement temperature, yes,** at 13 of the 15 stations.
     - Hourly coverage is 82–98%. There are no stuck values (no run of identical readings for 6 hours) and no out-of-range values.
     - The pavement-minus-air relation has had no trend in any winter archived since 2019–20.
     - Exclusions: MA013 (30% coverage); VT026 in 2025–26 (17%); VT022 in 2024–25 (an 8.6-day gap).
   - **Vermont surface codes:** good enough to evaluate dry against wet and frozen against bare, but not for fitting parameters (point 3).
   - **New Hampshire surface codes:** not usable.
   - **The three Massachusetts stations:** report no surface code.
2. **Can these sensors evaluate ice detection?** No.
   - Vermont never reports Ice (MADIS code 6), and reported Frost on only 21 hours in two winters.
   - New Hampshire's "Ice" behaves like wet pavement. It appears in 33% of precipitating hours, and in 9% of dry, sunny hours with pavement above +5 °C.
   - No station reports the MADIS "Black Ice Warning" code, and no vendor defines a black-ice class.
   - Only "a frozen contaminant is present" can be tested, and only in Vermont.
3. **How much error may come from sensor classification?** Enough to change precision several-fold, but not enough to explain the overprediction.
   - Reading Vermont's ambiguous codes differently moves the ERA5 model's frozen precision from 0.06 to 0.32 and F1 from 0.11 to 0.48.
   - The choice of weather provider moves precision only from 0.15 to 0.16.
   - Field studies report 10–23% disagreement for optical sensors. Embedded pucks under traffic recognised slush, snow or ice in 0 of 129 checks.
   - Even the most generous reading (every "Snow/Ice Watch" hour counted as frozen) gives 23% observed frozen against 69% predicted. **The overprediction is real; the absolute precision and recall values are uncertain.**
4. **Which physical process should be improved first?** The daytime solar part of the surface energy balance.
   - In daytime the model is *worse* than simply using the air temperature: MAE 4.15 against 3.71 °C (ERA5), and 4.05 against 3.14 °C with observed air.
   - At night it is better: 2.17 against 2.47 °C.
   - Observed daytime pavement is about 3 °C above air; the model puts it about 6 °C above.
   - Daytime hours carry 57% of all absolute temperature error.
   - Pavement temperature is the one reliable calibration target, so this process can actually be calibrated.
   - Second priority: removal of surface water after precipitation (evaporation and drainage) and its refreezing. 62% of Vermont false alarms come 6 h or more after precipitation, and in 27% of the hours the sensor reports Dry, the model has ice.
5. **What independent evidence is still missing?**
   - Any surface observation on unmaintained, town or private roads.
   - New Hampshire's real code table.
   - Station metadata: sensor model, lane position, install dates.
   - Camera or observer checks of the Vermont codes.
   - Treatment and plow logs, friction measurements, and vehicle outcomes.
   - Observations not yet inspected: winter 2026–27 and the holdout stations.

## 1. Station quality inventory

Full table: `station_inventory.csv`. Hourly coverage below is over 1 December to 31 March of
both winters.

| Site | Road | Class | Setting | Elev. (m) | Winter service | State | Pavement | Air | Notes |
|---|---|---|---|---|---|---|---|---|---|
| VT022 | VT 105, Jay | state route | mountain access | 582 | not found | 82% | 85% | 85% | 8.6-day gap in 2024–25 |
| VT023 | VT 11, Winhall | state route | mountain access | 679 | not found | 90% | 91% | 91% | "Wet Below Freezing" in 2021–23 |
| VT014 | VT 9, Woodford | state route | mountain pass | 664 | VT tier 2 | 96% | 97% | 98% | |
| VT021 | VT 103, Mount Holly | state route | mountain access | 462 | VT tier 2 | 97% | 97% | 98% | |
| VT018 | US 2, Cabot | US route | rural upland | 401 | not found | 91% | 91% | 95% | |
| VT001 | I-89, Brookfield | Interstate | highway summit | 492 | VT tier 1 | 97% | 98% | 98% | |
| VT026 | I-89, Waterbury | Interstate | valley highway | 285 | VT tier 1 | 58% | 58% | 97% | pavement 17% in 2025–26 |
| NHFN1 | I-93, Franconia Notch | Interstate | mountain pass | 539 | NH plow level 1 | 95% | 95% | 99% | codes inconsistent |
| NHFNS | I-93 S, Franconia Notch | Interstate | mountain pass | 582 | NH plow level 1 | 94% | 94% | 99% | codes inconsistent |
| NHLRV | NH 112, Lost River | state route | mountain pass | 555 | NH plow level 3 | 93% | 94% | 99% | codes inconsistent |
| 001NH | I-93 Exit 33, Lincoln | Interstate | mountain access | 368 | NH plow level 1 | 95% | 95% | 99% | codes inconsistent |
| 005NH | US 3, Lancaster | US route | rural upland | 437 | NH plow level 2 | 96% | 95% | 0% | no air or dew point |
| MA012 | US 20, Hancock | US route | upland highway | 402 | not found | none | 92% | 88% | |
| MA013 | MA 2, French King Bridge | state route | bridge | 95 | not found | none | 30% | 72% | no pavement data in 2024–25 |
| MA014 | I-91, Deerfield | Interstate | valley highway | 72 | not found | none | 82% | 95% | |

**Jurisdiction and service level**
- Every site is a state highway: VTrans, NHDOT or MassDOT.
- **New Hampshire plow levels** come from the public NHDOT plow-route layer (`PLOW_LEVEL`). They range from 1 (the highest level of service) to 4 (roads under 1,000 vehicles a day).
- **Vermont tiers** come from a 2020 report on the VTrans corridor priorities: I-89 and I-91 are top tier; Routes 4, 9 and 103 are second tier. Tiers for VT 105, VT 11 and US 2 were not found.

**Sensor technology**
- No state publishes a per-station sensor model.
- **Vermont:** the network is Vaisala (2023 VTrans briefing to the legislature). A 2019 University of Vermont (UVM) report found surface state at only 7 stations.
  - Values: dry, wet, moist, icy, slushy, snowy, iceWarn and iceWatch.
  - Grip was computed at 27 stations, which suggests optical sensors, though the model is not confirmed.
- **New Hampshire:** started with SSI equipment and now runs Vaisala and Lufft processors (2019 Aurora survey).
- **Massachusetts:** the vendor of the fixed stations is not published.
- Only one pavement sensor reports at each station (`tfs1` is always empty).

**Reporting and faults**
- Reporting interval: 15 minutes in Vermont and New Hampshire, 5 minutes in Massachusetts.
- No station has a 6-hour run of identical pavement readings, and none has out-of-range values.
- Jumps of more than 5 °C within 20 minutes occur 0.3–3.4 times per 1,000 reports at New Hampshire stations, against at most 0.8 in Vermont and 0.13 in Massachusetts.
- Hourly matching takes the nearest report within 20 minutes. That lowers Massachusetts pavement coverage (for example MA014 at 82%, against 99.7% of hours with a raw report), but it does not bias the values.

**Historical consistency** (`history.csv`, winters 2019–20 to 2025–26)
- **Gaps:**
  - IEM has no Vermont or New Hampshire RWIS archive for 2020–21.
  - New Hampshire has no surface codes in 2019–20; IEM began ingesting MADIS road state on 2 December 2020.
- **Vocabularies have been stable since 2021–22.**
  - Vermont has always used Dry, Moist, Wet, Slush, Frost, Snow/Ice Watch and Snow/Ice Warning. VT023 also used "Wet Below Freezing" in 2021–23.
  - New Hampshire has never reported Dry in any winter.
  - The three Massachusetts stations have never reported a surface code.
- **Frozen codes with pavement above +3 °C:**
  - New Hampshire: 6–31% of frozen-code reports in every winter (median 13%).
  - Vermont: at most 0.6%.
- **Pavement minus air temperature:** the median stays within about ±0.8 °C of each station's usual value from winter to winter (0–2.5 °C), with no trend. This shows no sensor drift or relocation.

**MADIS quality control**
- IEM copies the MADIS code labels verbatim and does not read MADIS quality-control flags.
- The documented MADIS range is 0–17, so MADIS's validity check rejects Vermont's Slush (code 18). In one sampled MADIS file, all 6 Slush reports were flagged as failing.
- **Neither source's quality flags can be used blindly.**

## 2. Why Vermont never reports ice, and what is wrong in New Hampshire

### Vermont: a coarser vocabulary, not an absence of ice

- **Codes used.** Since at least 2019 Vermont has used MADIS codes 1, 2, 4, 7, 9, 10 and 18, plus 12 at VT023. It never used 6 (Ice) or 8 (Snow).
- **Missing translation.** The Vaisala outputs listed for Vermont include icy, slushy and snowy. MADIS publishes no table showing how a provider's codes are mapped into its own; Vermont's icy and snowy states most likely end up in "Snow/Ice Warning" or "Slush". This is inferred, not documented.
- **The codes Vermont does use behave physically.** Its frozen codes:
  - appear in 0.0% of hours with air above +5 °C, and never with pavement above +3 °C;
  - peak during precipitation;
  - fall as pavement warms (`code_plausibility.png`).
  - Dry dominates on dry, sunny days (92%) and dry nights (64%).
- **Conclusion:** missing "Ice" is an unsupported category. It must not be scored as "no ice". Vermont supports frozen against bare and dry against wet, but not ice against snow.

### New Hampshire: codes inconsistent with physics

![Frozen codes against air temperature, and codes under the same conditions](figures/observation_audit_10c4d/code_plausibility.png)

Under the same conditions the two networks report:

| Condition (hours VT / NH) | Vermont | New Hampshire |
|---|---|---|
| Precipitating (8,321 / 4,715) | Wet 39%, Watch 36%, Slush 9%, Dry 7% | Ice 33%, Watch 32%, Warning 12%, Wet+chem 10% |
| More than 3 days dry, sunny, pavement > +5 °C (392 / 319) | Dry 92%, Wet 6% | Wet 67%, Wet+chem 24%, Ice 9% |
| More than 3 days dry, night, pavement < −5 °C (811 / 1,306) | Dry 64%, Watch 17%, Wet 7% | Wet 47%, Wet+chem 18%, Warning 13%, Ice 9% |

**Further evidence**
- In New Hampshire, frozen codes cover 35% of hours with air above +5 °C, and 86% of hours with rain at the nearest airport.
- A separate check of July 2025 New Hampshire data found "Ice" at pavement temperatures of 50–88 °F, and "Wet" on about 90–97% of hours at every one of 24 stations.
- That check was made outside this audit's winters, for code decoding only.

**Interpretation and decision**
- The pattern fits an offset in New Hampshire's translation into the MADIS table. True dry appears as "Wet", and wet pavement appears as "Ice".
- The real table is not published, and the winter codes cannot be decoded reliably.
- **New Hampshire surface codes are excluded from every primary metric and from calibration.** They are reported only as "unverified". New Hampshire pavement and air temperatures are unaffected and remain usable.

### Massachusetts

The three Massachusetts stations used report no surface code. That is a property of these sites,
not of the network: about 11 of 37 Massachusetts stations report surface state in IEM's current
feed. The 10C.4C report has been corrected accordingly.

## 3. Ground-truth definitions and harmonisation

Original codes are kept in every table (`code`, `madis_code`). The harmonised class and
evaluation group are added alongside them (`harmonisation.csv`).

| Class | Definition | Source | What the sensor does | Codes here |
|---|---|---|---|---|
| Dry | No moisture over the sensor | NTCIP 1204 v04 `pavementSensorSurfaceCondition` | measured (water film) | VT Dry (MADIS 1); NH never |
| Moist | Film 0.01–0.2 mm. Older: thin or spotty moisture above 0 °C | NTCIP / EN 15518-3; Montana DOT glossary | measured | VT, NH Moist (2) |
| Wet | Film 0.2–2.0 mm. Older: continuous film above 0 °C | as above | measured | Wet (4); Wet Above Freezing (11) not used |
| Chemically wet / moist | Film mixed with de-icer. Older: enough chemical to prevent freezing | NTCIP; Montana DOT | inferred (conductivity → freezing point) | NH only (3, 5) |
| Wet below freezing | Liquid film below 0 °C | MADIS 12 | inferred | VT023 2021–23 |
| Snow-covered | Snow on the sensor; no thickness threshold. Optical sensors report a 0–10 mm layer | NTCIP; Vaisala DSC111 | inferred | Snow (8): NH, 9 reports |
| Slush | Snow–water mixture (AMS Glossary) | NTCIP v04 | inferred | VT Slush (18), rejected by MADIS range QC |
| Ice | "Ice or black ice is detected" | NTCIP | inferred | NH Ice (6), inconsistent; VT never |
| Frost | Moisture at or below 0 °C with pavement at or below the dew point | Montana DOT | inferred; needs dew point | VT Frost (7), 21 hours |
| Snow/ice warning | Continuous ice–water film with too little chemical; reported only during precipitation | Montana DOT | inferred | Snow/Ice Warning (10) |
| Snow/ice watch | Thin or spotty moisture at or below 0 °C without precipitation | Montana DOT | alert, not a state | Snow/Ice Watch (9) |
| Black ice | No vendor class (Vaisala DRS511/DSC111, Lufft IRS31Pro/NIRS31). NTCIP has a separate black-ice signal. MADIS 16 is a warning | NTCIP; vendor datasheets | not observable here | never reported |
| Unknown | No report, error, other, missing, or a class the network does not support | — | — | per network |

**Evaluation groups**
- **bare_dry:** Dry.
- **bare_liquid:** moist, wet, chemically wet or moist, wet below freezing, absorption, dew.
- **frozen:** snow, slush, frost, ice, snow/ice warning.
- **alert:** snow/ice watch, black ice warning. Excluded from the primary target.
- **unknown:** excluded.

A class a network never reports is marked unsupported, never negative.

**Measured, inferred and ambiguous**
- **Measured:**
  - Pavement temperature: Pt100 elements or thermistors at 0–6 cm, ±0.1–0.3 °C by specification. Optical sensors are ±0.8 °C.
  - Water film on a passive or optical sensor.
- **Inferred:** chemical presence and freezing point, from conductivity. Phase (ice, snow, slush or frost) is decided by the station's algorithm from film, temperature and conductivity. The decision is gated on the precipitation sensor: Snow/Ice Warning and Chemically Wet appear only during precipitation, and Watch and Frost only without it.
- **Ambiguous:** Snow/Ice Watch (a risk alert), Snow/Ice Warning (snow or ice), Slush (code 18, outside MADIS's documented range) and wet below freezing.
- **Every label describes one spot about 20 cm wide in one wheel track,** not the road.

## 4. Representativeness

**What the stations represent**
- All 15 stations are on maintained state highways: 6 Interstates, 3 US routes and 6 state routes. Most are top or second service level.
- Under Vermont's "safe roads at safe speeds" policy, pavement returns to bare after a storm on a corridor-priority schedule. New Hampshire targets 1.5- to 3.5-hour plow cycles by traffic class.
- FHWA siting guidance places "local" stations at known cold spots, bridges and shaded sections, and warns that their observations "may be pessimistic" for the wider road.
  - Pavement sensors sit near the inside wheel track of the travel lane, where traffic and chemicals act most.
  - The guidance notes that lane centres can be up to about 1 °C warmer.
- Station elevations are 72–679 m; mountain destination roads go higher.
- Only MA013 is on a bridge, and it has no surface code.

**What they do not represent**
- In nine White Mountain destination towns (Lincoln, Woodstock, Franconia, Bethlehem, Lancaster, Conway, Bartlett, Jackson, Waterville Valley), the NHDOT plow-route layer gives road length by maintainer:

  | Maintainer | Share of road length |
  |---|---|
  | NHDOT | 30% |
  | Town | 35% |
  | Private | 24% |
  | Federal | 6% |
  | Not maintained | 5% |

  The total is 879 road miles. Divided highways are counted once per direction, which, if anything, overstates the state share. RWIS stations sit only on the state 30%.
- Vermont town roads are class 1–4.
  - Whether a class 2 or 3 road is plowed is a selectboard decision.
  - Class 4 roads have no winter duty.
  - VTrans notes that towns often use more salt than the state, so town roads can be barer after storms. The bias therefore runs both ways.
- No standard for private driveways was found in any of the three states.
- Common rock salt stops working below a pavement temperature of about −9 °C (15 °F), so treated and untreated roads converge in deep cold.
- No public study compares surface condition on low-volume, private or untreated roads with state highways.

**Selection bias, in summary**
- The validation sample is maintained, chemically treated, mostly high-volume pavement.
- It is measured at sites chosen for icing interest, at one wheel-track spot.
- Its observed snow and ice frequency is a lower bound for untreated roads and an unknown proxy for town roads.

**Decision**
- RWIS comparisons validate the model only as a model of maintained state highways. On these roads the default "none" maintenance scenario (no plowing, no salt) is the wrong comparison, and the plow scenarios barely change the result.
- The unmaintained-road assumptions that the app uses for driveways and private roads remain research assumptions with no observational support.
- Agreement or disagreement on state highways must not be carried over to driveways.

## 5. Baseline error decomposition

**Method**
- **Rows and targets:** every site-hour of both winters, with the unchanged model runs from 10C.4C.
  - Temperature uses all 15 stations.
  - Frozen against bare uses Vermont only, with the alert codes excluded. New Hampshire is shown separately as unverified.
- **Intervals:** 95% bootstrap intervals resample whole storm cycles shared by all stations. A cycle is a regional precipitation episode plus the dry spell after it, starting at the first precipitating hour after 24 dry hours. There are 37 cycles, with a median length of 4.2 days.
- **Station macro averages** use stations with at least 100 hours.
- **Correlation matters a great deal.** For MAE the interval half-width is ±0.18 °C, against ±0.02 °C if hours were treated as independent. For precision it is ±0.03, against ±0.005. Effective sample sizes are about 1–3% of the hour counts.

**Overall** (ERA5 forcing, no maintenance)

| Target | n (h) | Metric | Pooled (95% CI) | Station macro average (95% CI) |
|---|---|---|---|---|
| Pavement temperature, 15 stations | 75,151 | MAE | 2.93 °C (2.77–3.12) | 2.92 (2.76–3.10) |
| | | bias | +0.89 °C (+0.62 to +1.28) | |
| Frozen vs bare, Vermont | 30,368 | precision | 0.15 (0.11–0.18) | |
| | | recall | 0.92 (0.87–0.95) | |
| | | F1 | 0.26 (0.20–0.30) | 0.27 (0.21–0.31) |
| | | balanced accuracy | 0.65 (0.63–0.69) | 0.66 |
| Frozen vs bare, NH (unverified) | 24,561 | precision / recall | 0.32 / 0.78 | |
| | | balanced accuracy | 0.53 (0.50–0.56) | |

**By provider**
- Temperature MAE: ERA5 2.93, GFS history 2.93, GFS 24 h forecast 2.71, observed air 2.64 °C.
- Frozen F1: 0.25–0.27, with overlapping intervals.
- **Both winters are alike:** MAE 2.92 and 2.94 °C, and the same bias.

![Bias by day/night and air temperature; Vermont frozen detection by time since precipitation](figures/observation_audit_10c4d/error_decomposition.png)

**Temperature** (`errors_temperature.csv`)
- **Day and night:**
  - Day: MAE 4.03 °C, bias +2.70 (+2.35 to +3.15).
  - Night: MAE 2.15 °C, bias −0.39.
- **By air temperature:**
  - Above +5 °C: bias +3.68.
  - 2–5 °C: bias +2.49.
  - Below −15 °C: bias −1.68 (the model is too cold under deep cold, likely from the missing downward longwave).
- **By time since precipitation:** MAE rises from 2.28 °C during precipitation to 3.46 at 1–3 days. Dry spells are sunny.
- **By observed surface:** bias is +1.60 on observed Dry pavement and +0.53 under observed frozen codes.
- **By station:** MAE 2.48 (VT001) to 3.52 (VT022). VT022 and NHLRV have biases above +2 °C.
- **By maintenance evidence:** the New Hampshire chemical flag changes nothing (bias +0.10 vs +0.25). Vermont and Massachusetts, which report no treatment, have bias +1.29.

**Frozen against bare, Vermont** (`errors_frozen.csv`)
- **Time since precipitation:** precision falls from 0.33 during precipitation to 0.05 at 1–3 days. Recall stays above 0.8.
- **Air temperature:** precision is 0.06 at 0–2 °C and 0.14–0.19 below −5 °C. Balanced accuracy is 0.52–0.57 below −5 °C, where the model calls almost everything frozen.
- **Where the false alarms are** (`attribution.csv`):
  - 16,681 false-alarm hours against 2,890 hits and 248 misses.
  - Timing: 15% during precipitation, 23% at 1–6 h, 34% at 6–24 h, 29% after more than a day.
  - Sensor state at the time: Dry 49%, Wet 43%, Moist 8%.
  - Model state at the time: mixed 60%, ice 33%.
  - 64% are at night.
- **Where the misses are:** 79% are Slush codes, and the model shows wet pavement in 84% of them.

**Classification sensitivity** (`ambiguity.csv`; ERA5, Vermont)

| Reading of the codes | Observed frozen | Precision (95% CI) | Recall | F1 | Balanced accuracy |
|---|---|---|---|---|---|
| Watch excluded (primary) | 10.3% | 0.148 (0.114–0.175) | 0.92 | 0.26 | 0.65 |
| Watch counted as frozen | 23.2% | 0.319 (0.265–0.366) | 0.95 | 0.48 | 0.67 |
| Watch counted as bare | 8.9% | 0.118 (0.093–0.136) | 0.92 | 0.21 | 0.63 |
| Slush counted as bare | 3.8% | 0.056 (0.038–0.073) | 0.96 | 0.11 | 0.66 |
| NH as reported (unverified) | 30.3% | 0.317 | 0.78 | 0.45 | 0.53 |

**Most of Vermont's frozen hours (64%) are Slush,** the code MADIS rejects. Precision is therefore
more sensitive to the reading of two codes than to any modelling choice. Balanced accuracy is the
most stable summary (0.63–0.67).

**Confusion matrix** (`confusion_era5.csv`): Vermont Dry hours are modelled as dry 7%, wet 36%,
ice 27%, mixed 26% and fresh snow 2%.

## 6. Benchmarks

**Baseline definitions** (fixed in advance, not tuned)
- **Air threshold:** frozen if air ≤ 0 °C. As a temperature baseline, pavement = air.
- **Precipitation rule:** frozen if at least 0.2 cm of snowfall in the past 12 hours and air ≤ 0 °C.
- **Persistence:** the last valid sensor observation at or before t − lag. This is available operationally, since RWIS reports within minutes.

**Shared hours**
- Every method is scored on the same hours: those where all methods and the target exist.
- Coverage of each method on its own is in the CSVs (`coverage`).
- **Temperature:** 59,247 of 77,563 hours.
- **Vermont frozen:** 25,374 of 31,439 hours. The observed frozen rate there is 9.2%, against 10.3% over all hours; the loss comes from missing RWIS air temperature at VT022 and VT026.

![Baselines on identical cohorts](figures/observation_audit_10c4d/baselines.png)

| Method | Pavement MAE °C (95% CI) | Day MAE | Night MAE | Frozen F1, VT | Balanced acc., VT |
|---|---|---|---|---|---|
| Surface model, ERA5 | 2.99 (2.83–3.20) | 4.15 | 2.17 | 0.23 | 0.66 (0.63–0.70) |
| Surface model, GFS history | 2.96 | 4.50 | 1.88 | 0.24 | 0.67 |
| Surface model, GFS 24 h forecast | 2.75 | 3.59 | 2.16 | 0.23 | 0.65 |
| Surface model, observed air | 2.66 | 4.05 | 1.68 | 0.24 | 0.67 |
| Surface model, ERA5, plowed 3 h | 3.02 | 4.23 | 2.17 | 0.24 | 0.66 |
| Air temperature, ERA5 | 2.98 (2.80–3.23) | 3.71 | 2.47 | 0.20 | 0.60 |
| Air temperature, GFS | 2.74 | 3.75 | 2.02 | 0.20 | 0.60 |
| Air temperature, observed | **2.23** (2.02–2.53) | **3.14** | 1.58 | 0.20 | 0.61 |
| Precipitation rule, ERA5 | — | — | — | **0.33** | **0.69** (0.67–0.74) |
| Precipitation rule, GFS | — | — | — | 0.31 | 0.64 |
| Persistence 1 h | 0.95 | 1.50 | 0.56 | 0.72 | 0.84 |
| Persistence 3 h | 2.29 | 3.43 | 1.49 | 0.52 | 0.75 |
| Persistence 24 h | 3.65 | 3.73 | 3.60 | 0.25 | 0.59 |

**What the benchmarks show**
- The surface model does not beat raw air temperature as a pavement-temperature estimate (2.99 against 2.98 °C with ERA5). With observed air it is clearly worse (2.66 against 2.23 °C). All of the deficit is in daytime.
- For frozen against bare, the model beats the air threshold (balanced accuracy 0.66 against 0.60) but not the precipitation rule (0.69, F1 0.33 against 0.23).
- Sensor persistence wins at 1 h and 3 h lead. At 24 h it falls to the model's level for frozen states, and below the model for temperature.
- **Any future surface model must be reported against these baselines on identical hours.** The 24 h forecast should be compared with 24 h persistence.

## 7. Calibration experiment protocol

| Partition | Data | Status | Use |
|---|---|---|---|
| D: development | 2024–25 and 2025–26, the 15 stations | fully inspected in 10C.4C/D | diagnosis, code checks, debugging. Never reported as a test |
| C: calibration | 2019–20, 2021–22, 2022–23 and 2023–24, the same 15 stations (2020–21 has no archive) | code frequencies and temperature medians seen in this audit; no model comparison yet | parameter fitting with grouped cross-validation |
| S: spatial check | holdout stations below, same calibration winters | never downloaded | spatial transfer check only. Shares storms with C, so it is not independent in time |
| E: confirmation | winter 2026–27 (1 Dec 2026 to 31 Mar 2027) at the 15 stations and the holdout stations | never downloaded | one final scoring after the protocol, code and parameters are frozen |

**Calibration rules**
1. **One process at a time, in priority order** (section 9). Parameters must stay within physically plausible ranges: solar absorptivity and snow albedo, sky longwave, ground heat flux, evaporation rate and retained water. No change outside the process under test.
2. **Pavement temperature is the fitting target.**
   - Stations: the 13 Vermont, New Hampshire and Massachusetts stations with at least 70% pavement coverage in a winter.
   - Vermont frozen-against-bare codes are a secondary check only, never fitted.
   - New Hampshire codes are not used.
3. **Cross-validation:**
   - Leave one winter out, nested with leave one station out.
   - Folds never split a storm cycle.
   - The objective is pooled MAE, with station macro MAE and day/night bias reported for every candidate.
4. **Forcing:**
   - Retrospective fitting uses ERA5 or GFS history.
   - Forecast claims use the previous-runs 24 h forecast only.
   - Observed RWIS air is allowed only in a clearly labelled "observed air" diagnostic.
   - The 72-hour spin-up uses only forcing before the scored hour.
5. **No look at E.**
   - Before scoring, E may be checked only for eligibility: code vocabulary and coverage, against fixed thresholds (pavement coverage ≥ 70%, codes inside the MADIS table, network semantics consistent).
   - Then it is scored once.
   - The git commit, parameter values and this protocol are recorded before the first E download.

**Leakage controls**
- **Temporal:** winters are separated by at least eight months, so no storm crosses a winter split. Within-winter splits are not allowed for confirmation.
- **Spatial:** holdout stations within 10 km of a D/C station move with that station rather than counting as independent: VT032 (2.5 km from VT001), 002NH (4.2 km from NHFN1), VT037 (8.0 km), VT040 (8.2 km) and VT025 (9.3 km).
- **Future weather:** no reanalysis or observation after the scored hour enters a forecast evaluation.
- **Persistence baselines** use observations at or before t − lag only.

**Pre-registered metrics for E**
- **Temperature:** pavement MAE, bias and RMSE, overall, day/night and by air-temperature band.
- **Freeze and thaw:** 0 °C crossing match rate and timing within 6 hours.
- **Frozen against bare, Vermont-type networks:**
  - precision, recall, F1 and balanced accuracy;
  - watch excluded as the primary reading, with the four sensitivity readings alongside.
- **Uncertainty and comparison:**
  - storm-cycle bootstrap intervals and station macro averages;
  - every baseline of section 6 on identical hours;
  - paired block-bootstrap differences against the air-temperature and precipitation baselines.
- **Success criterion:** a calibrated model counts as an improvement only if its paired MAE difference against air temperature is below zero with 95% confidence, both by day and by night, and its balanced accuracy does not fall below the precipitation rule.

## 8. Independent evaluation design

**Holdout stations** (`holdout_candidates.csv`: online stations never downloaded; metadata only)

| Group | Stations |
|---|---|
| Vermont mountain | VT028 Route 17, Buels Gore (721 m); VT035 Route 4, Mendon Mountain (652 m); VT038 Route 302, Topsham (565 m); VT033 I-91 Sheffield (516 m); VT039 Route 5A, Westmore (377 m) |
| Vermont valley and Interstate | VT003 Berlin, VT004 Bethel, VT015–VT020 I-91, VT024 and VT029 I-89, and others: 32 stations in all |
| New Hampshire (temperature only) | NHSFD Springfield I-89, NHLTN Littleton I-93, NHWOD Woodstock I-93 and 17 others |
| Massachusetts (temperature, plus states where reported) | 34 stations |

**Why this design**
- **Primary confirmation:** winter 2026–27 at the five Vermont mountain holdout stations and the 15 development stations. The holdout stations are at least 20 km from any development station.
  - These observations are separated in time from everything inspected.
  - The holdout stations are also separated in space.
- **Secondary confirmation:** the remaining Vermont stations, in elevation strata, so that mountain results are not carried over to valleys.
- **If the protocol is not frozen before scoring starts,** confirmation moves to winter 2027–28. Earlier winters must not be relabelled as "untouched".
- **Winters 2024–25 and 2025–26 have been inspected** in 10C.4C and here. They are development data and must never be described as external test data.

## 9. Prioritised surface-model research recommendations

1. **Daytime shortwave heating.**
   - What to change: absorbed solar radiation on snow-covered, wet and bare pavement (snow albedo, effective absorptivity), together with the heat stored in the pavement.
   - Evidence: daytime bias +2.7 °C; worse than raw air by day; 57% of absolute error.
   - Target: RWIS pavement temperature, the most reliable observation.
   - Caution: embedded sensors can themselves read up to several °C warm in strong sun. That would make the true model bias larger, not smaller.
2. **Removal of surface water after precipitation.** Evaporation, drainage and runoff of the retained water, and its refreezing.
   - Evidence: 62% of Vermont false alarms come 6 h or more after precipitation; 27% of sensor-Dry hours are modelled as ice; wet persistence was already shown in 10C.4C.
   - Target: Vermont dry-against-wet codes (directly measured water film). The secondary target is frozen against bare.
3. **Night-time longwave exchange.**
   - Evidence: the model is too cold below −15 °C (bias −1.7); with observed air it is +0.56 °C at night; radiative cooling was missed in 10C.4C.
4. **Maintenance as a separate, observed scenario,** not physics.
   - Plow and salt effects should be represented only when treatment is known.
   - The current plow scenarios do not clear the model's ice ("mixed" and "ice" persist).
   - No public storm-level treatment log exists; one needs a records request to VTrans, NHDOT or MassDOT.
5. **Observation work before any state calibration:**
   - obtain New Hampshire's code table from NHDOT or MADIS;
   - obtain per-station sensor metadata (model, lane, bridge or road, install date);
   - check the Vermont codes against camera snapshots.
   - Until then, fit no surface-state parameter.
6. **Not testable with current data:** black ice, ice against snow, untreated and private roads, friction, and vehicle outcomes. Claims about these stay labelled as scenario outputs.

## Limitations of this audit

- **Station metadata** (plow levels, tiers, sensor vendors) comes from public documents, some of them old or seen only as excerpts. Several state DOT pages refused automated access.
- **The New Hampshire diagnosis** rests on physical behaviour and an independent summer check, not on a published code table.
- **The audit looked at earlier winters** (code frequencies and temperature medians) for the history check. Those winters are therefore "lightly inspected" calibration data, not untouched data.
- **Precipitation timing** uses the nearest airport, 7–36 km away, in a valley.
- **Storm cycles are regional.** With 37 cycles, intervals are themselves uncertain at the 95% level.

## Sources

- **Codes and standards:**
  - MADIS road-state code table: [notes](https://madis.ncep.noaa.gov/sfc_notes.shtml), [RWIS variable list](https://madis-data.ncep.noaa.gov/doc/sfc_rwis_variable_list.txt), [RWIS QC](https://madis.ncep.noaa.gov/madis_rwis_qc.shtml)
  - IEM ingest: [to_iemaccess.py](https://github.com/akrherz/iem/blob/main/scripts/ingestors/madis/to_iemaccess.py)
  - NTCIP 1204: [v03.08](https://www.ntcip.org/wp-content/uploads/2018/11/NTCIP1204v0308r3withErrata.pdf), [v04.26b](https://www.ntcip.org/file/2022/04/NTCIP-1204v0426b-2021_AsPublished.pdf)
  - [Montana DOT RWIS glossary](https://mdt.mt.gov/travinfo/atms-glossary.aspx)
  - [Synoptic road-surface codes](https://docs.synopticdata.com/services/road-surface-condition-codes)
- **Sensors:** Vaisala [DRS511](https://docs.vaisala.com/api/khub/documents/keu~F6LhWFfM9qIWoY1UOw/content) and [DSC111](https://docs.vaisala.com/api/khub/documents/KMzUDV7viC11zUmteWasAg/content); Lufft [IRS31Pro](https://cdn.hach.com/1XMCM0ZF/at/q7qsj4mnnjphps4fsrmkh7nc/Lufft_Intelligent_Passive_Road_Sensor_IRS31Pro-UMB.pdf) and [NIRS31](https://cdn.shopify.com/s/files/1/1720/0143/files/137857-NIRS31_Manual_V7.pdf)
- **Sensor accuracy:**
  - [WTI Bozeman Pass evaluation, 2005](https://westerntransportationinstitute.org/wp-content/uploads/2016/08/426218_Final_Report.pdf)
  - [NCHRP Web-Only 87](https://www.intrans.iastate.edu/wp-content/uploads/2019/05/nchrp_w87.pdf)
  - [Aurora DSC111 evaluation](https://rosap.ntl.bts.gov/view/dot/88141/dot_88141_DS1.pdf)
  - [Slovenian sensor comparison (SIRWEC)](https://sirwec.org/wp-content/uploads/2022/04/Quebec-D-27.pdf)
  - [Swedish Transport Administration 2012:207](https://www.diva-portal.org/smash/get/diva2:1363817/FULLTEXT01.pdf)
- **Networks:**
  - [UVM report 19-003 on Vermont RWIS](https://tetcoalition.org/wp-content/uploads/2019/11/VT-2019.pdf)
  - [VTrans briefing, 2023](https://legislature.vermont.gov/Documents/2024/WorkGroups/Senate%20Transportation/Agency%20of%20Transportation/W~Ryan%20Knapp~VTrans%20Transportation%20Management%20Center%20and%20Intelligent%20Transportation%20Technology~2-17-2023.pdf)
  - [Aurora DOT survey, 2019](https://www.intrans.iastate.edu/wp-content/uploads/sites/3/2020/01/Task-4-Tech-Memo-DOT-Survey-Summary-draft-20191223.docx)
  - [MassDOT snow and ice report, 2022](https://walkmass.org/wp-content/uploads/2023/01/2022-12-21_MassDOT-2022-Snow-Ice-ESPR_Executive-Summary.pdf)
- **Maintenance:**
  - VTrans [snow and ice FAQ, 2015](https://legislature.vermont.gov/Documents/2016/WorkGroups/House%20Government%20Operations/Agency%20of%20Transportation/W~Scott%20Rogers~Agency%20of%20Transportation-Snow%20and%20Ice%20Control~1-20-2015.pdf) and [corridor priority map](https://maps.vtrans.vermont.gov/Maps/DistrictMaps/HighwayCorridorPriorityMap_2012.pdf)
  - [VTDigger on corridor tiers, 2020](https://vtdigger.org/2020/01/28/vtrans-tweaks-priorities-for-plowing-sanding-certain-roads/)
  - [19 V.S.A. §302](https://legislature.vermont.gov/statutes/section/19/003/00302) and [§310](https://legislature.vermont.gov/statutes/section/19/003/00310)
  - [NHDOT plow-route levels](https://maps.dot.nh.gov/arcgis_server/rest/services/Maintenance/NHDOT_MAINTENANCE_Plow_Routes_Levels/MapServer/34)
  - [NH RSA 229:5](https://gc.nh.gov/rsa/html/XX/229/229-5.htm)
  - [MassDOT snow and ice report, 2019–20](https://eeaonline.eea.state.ma.us/EEA/emepa/mepadocs/2020/122320em/pn/MassDOT%20Snow%20%20Ice%20Program%202019-20%20Annual%20Report-Final.pdf)
  - [MGL c.40 §6C](https://malegislature.gov/Laws/GeneralLaws/PartI/TitleVII/Chapter40/Section6C)
- **Siting:** [FHWA RWIS ESS siting guidelines](https://rosap.ntl.bts.gov/view/dot/3290/dot_3290_DS1.pdf)

## Reproduction

```bash
source .venv/bin/activate
python scripts/surface/external_validation_10c4c.py fetch    # if the 10C.4C cache is missing
python scripts/surface/external_validation_10c4c.py match
python scripts/surface/external_validation_10c4c.py surface
python scripts/surface/observation_audit_10c4d.py history
python scripts/surface/observation_audit_10c4d.py audit
python scripts/surface/observation_audit_10c4d.py errors     # about 10 s; --boot 1000 by default
python scripts/surface/observation_audit_10c4d.py plots
```
