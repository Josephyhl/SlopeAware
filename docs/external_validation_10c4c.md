# External validation against real winter road observations (Phase 10C.4C)

Earlier phases established two things. The simulator is numerically correct (10C.4A), and the
ML surrogate reproduces it (10C.4B). This phase asks whether SlopeAware agrees with the real
world, and where public observations can settle that at all.

**Only public observations are compared.** Each is matched hour by hour to the unchanged
production code:
- road weather information system (RWIS) pavement sensors;
- airport (ASOS) weather stations;
- cooperative-observer (COOP) snow depths.

**Nothing in production was changed:**
- the simulator, its surface parameters and the models;
- the datasets and the reserved test labels;
- no training data was generated.

**Script:** `scripts/surface/external_validation_10c4c.py`, with subcommands fetch, match, surface,
analyse and plots.

**Where things are:**
- raw downloads: `data/raw/external_10c4c/` (about 71 MB, gitignored);
- tables: `data/experiments/external_validation_10c4c/`;
- figures: `docs/figures/external_validation_10c4c/`.

## Answers

1. **Which parts of SlopeAware agree with real observations?** The weather inputs and the
   timing of pavement freezing and thawing.
   - **Air temperature** at the road: the GFS model history the app uses has MAE 1.3 °C; ERA5
     1.8 °C.
   - **Ground snow** (not road snow): ERA5 detects snow cover at 98% recall and 92% precision
     against COOP observers.
   - **Whether the pavement is at or below 0 °C:** 75% of hours observed against 71% modelled.
   - **Freezing and thawing:** about 82% of observed 0 °C crossings are matched within 6 hours.
     Freezing comes a median of 2 hours late; thawing is on time.
   - **Pavement temperature** has MAE 2.6–2.9 °C, with a typical night error of about 2 °C.
2. **Which road conditions are systematically misrepresented?** Maintained roads, sunny days and
   freezing rain.
   - **Snow and ice are greatly overpredicted on maintained highways.** The model says snow or
     ice in 69% of hours, the sensors in 19%. Precision is 0.23.
     - Without salt chemistry, chemically wet pavement below −1 °C becomes ice (91% of
       hours).
     - The plowing scenarios do not change this.
     - Without evaporation, roads stay wet for days.
   - **Daytime pavement is about 3 °C too warm.** Sunshine warms the modelled surface 5–6 °C
     above the air, against 2.4 °C observed.
     - Under snow the model still absorbs sunshine as bare asphalt does.
     - So 22% of sunny snow-covered hours with air below −5 °C sit at the 0 °C melting point,
       against 2% observed.
   - **Freezing rain reaches the surface model as snow** in 31–34% of freezing-rain hours,
     because the weather inputs split precipitation only into rain and snow. *Corrected in
     10C.5D:* the first version reported 66–74%, because its rule also counted freezing fog
     (`FZFG`) as freezing rain and counted shared airports once per RWIS site
     ([precipitation-type audit](precipitation_type_audit.md)).
   - **Night-time radiative cooling below air temperature is missed.** It occurs in 15% of
     observed night hours and in under 4% of modelled ones.
3. **Can black ice and snow-covered roads be detected reliably?** No.
   - **Black ice:** recall 0.11 and precision 0.05 against sensor ice or frost. The observed
     "Ice" class comes almost entirely from New Hampshire sensors; Vermont's never report it.
     It cannot be independently confirmed.
   - **Snow or ice in general:** the model catches 82% of sensor-reported hours, but with
     precision 0.23 (0.15 in Vermont). Its frozen calls are mostly false alarms on treated
     roads.
4. **Which assumptions need empirical calibration?**
   - The surface energy balance: solar absorptivity, snow albedo, longwave exchange, ground
     heat flux and evaporation.
   - The maintenance and salt effect.
   - The rain–snow–freezing-rain partition of the weather inputs.
   - The friction bands per condition. No public data in New England measures these directly.
   - The driver and vehicle behaviour (10C.4A).
5. **Which claims are scientifically defensible today?**
   - SlopeAware reconstructs when the road surface is likely below freezing to within about
     2 hours.
   - It reconstructs the weather inputs to within 1–2 °C.
   - Its exceedance rates are internally consistent model outputs for stated scenarios.

   Not defensible:
   - any claim about whether a real road is snow-covered or icy at a given hour;
   - any claim about whether a real vehicle can get through;
   - any probability of an outcome.
6. **What additional data is needed for real accessibility validation?**
   - **Surface:** co-located observations of road surface state, ice or water film thickness
     and friction (mobile MARWIS or RCM411-type sensors, or a grip tester) on the mountain
     routes, with plow and salt logs.
   - **Vehicles:** instrumented-vehicle traction and hill-start trials, or connected-vehicle
     slip data, recording vehicle, tyres, grade, speed and outcome (stalled, spun, stopped).
   - **Accessibility:** passage records at known closures or chain checkpoints.

## 1. Data availability inventory

| Source | What it gives | Access and licence | New England coverage | Used |
|---|---|---|---|---|
| RWIS via the Iowa Environmental Mesonet (IEM) mirror of NOAA MADIS. [IEM download page](https://mesonet.agron.iastate.edu/request/rwis/fe.phtml); [MADIS RWIS](https://madis.ncep.noaa.gov/madis_rwis.shtml) | Air temperature, dew point, humidity, wind, pavement temperature `tfs0–3`, sensor surface state `tfs*_text` and subsurface temperature, every 10–20 min. No precipitation amount, friction, ice thickness or water film. | Free, no account. IEM material is public domain ([IEM disclaimer](https://mesonet.agron.iastate.edu/disclaimer.php)). MADIS lists RWIS as "No restrictions". | 41 Vermont, 30 New Hampshire, 19 Maine and 40 Massachusetts stations, from 2006 to the present. Maine has mostly ended since 2020–2025. The three Massachusetts sites used report no surface state (some other Massachusetts stations do; see Phase 10C.4D). | **yes**, 15 sites |
| ASOS via IEM ([asos.py](https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py)) | Hourly METAR: air temperature, precipitation (`p01i`), present weather codes (FZRA, SN, RA, …) and cloud. | Public domain (NOAA/FAA). Same data as NCEI ISD/LCD. | 11 Vermont, 13 New Hampshire and 26 Massachusetts stations, at airports in valleys | **yes**, precipitation and phase |
| COOP daily via IEM ([daily API](https://mesonet.agron.iastate.edu/api/1/daily.json)); also GHCN-Daily at NCEI | Observer snowfall and ground snow depth, once a day | Public domain | Dense. Jay Peak COOP is 5 km from the VT 105 RWIS | **yes**, ground snow only |
| Open-Meteo: ERA5 archive, historical forecast API and [previous runs API](https://open-meteo.com/en/docs/previous-runs-api) | The app's weather inputs: reanalysis, GFS model history, and forecasts made 24 h before the valid time | Free non-commercial use, CC BY 4.0, under 10,000 calls a day ([terms](https://open-meteo.com/en/terms)) | Global | **yes** |
| Synoptic Data API | The same RWIS, with documented [surface condition codes](https://docs.synopticdata.com/services/road-surface-condition-codes) | Needs a registered token | Same as MADIS | no: registration, and adds nothing to MADIS |
| FHWA Weather Data Environment ([WxDE](https://wxde.fhwa.dot.gov/)); the Clarus archive was ported to MADIS | RWIS and connected-vehicle weather | Map and subscription; FHWA calls it a research tool | Same as MADIS | no |
| VTrans plow tracker ([plowtrucks.vtrans.vermont.gov](https://plowtrucks.vtrans.vermont.gov/)) | Live plow positions with a look-back of about 1 h | Public viewer, no archive | Vermont | **not available historically** |
| NH, ME and MA DOT plow, salt and road-condition logs | — | No public archive found | — | **not available** |
| Iowa DOT AVL Direct ([catalog.data.gov](https://catalog.data.gov/dataset/avl-direct)) | Plow AVL, CSV | Public | Iowa only | no: outside the domain |
| ROSA P "slippery roadway" dataset ([dot/88403](https://rosap.ntl.bts.gov/view/dot/88403)) | MARWIS surface state, ice percentage, water film and estimated friction; Grip Tester grip number | Public domain | Oklahoma state highways (SH 177, 51, 33) | no: outside the domain, and friction rather than vehicle outcomes |
| Seasonal and event road closures (Vermont 511, gap roads such as VT 108 Smugglers' Notch and Lincoln Gap Road) | Closure status | Public, mostly live | Vermont and New Hampshire | no: closures are policy decisions, not measured exceedance |
| Crash records with police-reported surface condition | Surface condition at crash sites | Public, state portals | Vermont and others | no: sampled only where crashes occur |
| Vehicle traction experiments (CRREL; e.g. Shoop et al. 1996, [SAE 960652](https://saemobilus.sae.org/papers/vehicle-traction-experiments-snow-ice-960652); [DTIC ADA276484](https://apps.dtic.mil/sti/pdfs/ADA276484.pdf)) | Measured traction, braking and lateral coefficients on test tracks | Paper or report, not open datasets; SAE is paywalled | Test tracks, not public roads | qualitative only (section 6) |

No public source in New England measures, at a given place and time, any of these:
- road friction;
- ice or water film thickness;
- road snow depth (as distinct from ground snow);
- maintenance actions;
- whether a vehicle got through.

RWIS is the only public, archived, road-surface observation. It is a point sensor in one lane,
usually on a maintained state highway, and its surface state is a vendor classification, not a
measurement of friction.

**RWIS surface-state definitions.** These are vendor categories, documented by state DOTs such as
[Montana DOT](https://mdt.mt.gov/travinfo/atms-glossary.aspx):

| Sensor state | Meaning (vendor definition) | Grouped here as |
|---|---|---|
| Snow/Ice Watch | thin or spotty moisture at or below 0 °C, reported without precipitation | **watch**: excluded, or counted as frozen in a sensitivity check |
| Snow/Ice Warning | continuous film of ice and water at or below 0 °C, too little chemical to stop freezing | frozen |
| Frost | moisture at or below 0 °C with pavement at or below the dew point | ice |
| Ice | reported as ice; New Hampshire sensors only | ice |
| Slush | slush | snow |
| Snow | snow | snow |
| Wet, Moist | liquid water | wet |
| Wet or Moist "and chemically treated" | liquid water with de-icing chemical | wet (treated); New Hampshire only |
| Dry | dry; Vermont sensors only | dry |

The two networks use **different vocabularies**:

| | New Hampshire sensors | Vermont sensors |
|---|---|---|
| "Dry" | never reported | reported |
| "Ice" | 10–31% of hours | never reported (20 frost reports in total) |
| Chemically treated states | reported | never reported |

So sensor states measure different things in different states. Results are reported by network
as well as pooled.

## 2. Validation design

| Level | Question | Ground truth | Can it be validated? |
|---|---|---|---|
| **A. Weather inputs** | Are the app's forcings right at the road? | RWIS air temperature at the road; ASOS precipitation and phase at airports 7–36 km away; COOP ground snow depth | **Yes**, for temperature, precipitation occurrence and phase, and ground snow. Amounts only roughly, because airport gauges undercatch snow. |
| **B. Reconstructed surface** | Pavement temperature, freeze and thaw timing, snow/ice/wet/dry state | RWIS pavement temperature and sensor surface state | **Partly.** Temperature and timing are measured. State is a vendor classification at one point. Snow depth, ice thickness and water film on the road are not observed. |
| **C. Vehicle accessibility and exceedance** | Would a given vehicle exceed traction, braking or lateral limits? | none public | **No** (section 6) |

**Sites.** Fifteen RWIS stations were chosen for mountain passes and destination access roads:

| Group | Stations |
|---|---|
| Vermont mountain access and passes | VT 105 Jay (582 m), VT 11 Winhall (679 m), VT 9 Woodford (664 m), VT 103 Mount Holly (462 m) |
| Vermont upland, summit and valley | US 2 Cabot, I-89 Brookfield summit, I-89 Waterbury |
| New Hampshire mountain passes and access | I-93 Franconia Notch (539 and 582 m), NH 112 Lost River (555 m), Lincoln (the western gateway of the Kancamagus Highway) |
| Other New Hampshire | US 3 Lancaster |
| Massachusetts | US 20 Hancock, the MA 2 French King Bridge, and I-91 Deerfield 9 km away |

`sites.csv` lists the coordinates, the grid-cell elevations, the ASOS and COOP stations paired
with each site, and their distances.

**Period.** The winters of 2024–25 and 2025–26, 1 December to 31 March: 90,030 site-hours.

**Matching.**
- RWIS reports are matched to the nearest report within ±20 minutes of each hour.
- Routine ASOS reports (about :53) are assigned to the hour they end.
- Model values are hour-ending, as in the app.
- COOP morning snow depth is compared with the gridded snow depth at 12 UTC.

**Forcings.** Each forcing is the raw grid cell, without downscaling, exactly as the app requests
it.

| Name | What it is | Kind |
|---|---|---|
| `era5` | ERA5 reanalysis, as in past-event analyses (`real_surface.py`) | Retrospective reconstruction. It assimilates observations, including some from after a given hour within its analysis window. |
| `gfs` | GFS-seamless model history, which the live app uses (`past_days`) | Effectively an analysis: the first hours of successive runs, stitched together. |
| `fc24` | Each hour's value from the GFS run issued 24 h earlier (`_previous_day1`) | **Genuine historical forecast:** every input was available 24 h ahead. |
| `obsair` | ERA5 with the air temperature replaced by the RWIS observation | Diagnostic oracle. It separates pavement-model error from weather error and is not a prediction. |

**Surface runs.** The production reconstruction runs unchanged, for each site, forcing and day:
- `surface.reconstruction.scenarios`, with the training parameters (no compaction, 10-minute
  steps);
- a dry start 72 h before each day, as in `pipeline.weather.HISTORY_H`;
- the day's 24 hours are scored.

The scenarios are no maintenance, and a plow pass 1, 3, 6 or 12 h earlier.

The model never sees an observation, except air temperature in `obsair`. Every state uses
forcing up to its own hour (no-leakage check, 10C.4A).

## 3. Level A: weather inputs

### Air temperature

`weather_air_temperature.csv`; hourly, against the RWIS air temperature at the road.

| Forcing | Hours | MAE | RMSE | Bias | 95th-percentile error |
|---|---|---|---|---|---|
| ERA5 | 78,857 | 1.83 °C | 2.41 | −0.79 | 5.0 |
| GFS model history (live app) | 78,857 | 1.31 °C | 1.78 | −0.56 | 3.7 |
| GFS 24 h forecast | 78,857 | 2.17 °C | 2.75 | −1.05 | 5.5 |

- The forcings are **cold at mountain passes**, mostly because of grid elevation:
  - Franconia Notch: GFS cells sit 250–295 m above the road;
  - Lincoln: the ERA5 cell sits 331 m above the road, giving a −2.7 °C bias, or −0.5 °C after a
    −6.5 K/km lapse correction.

  After that correction most site biases are within about ±1 °C.
- Valley sites in cold-air pools, such as Waterbury, stay 1.2–1.3 °C too cold after correction.

![Air temperature bias](figures/external_validation_10c4c/air_temperature_bias.png)

### Precipitation and phase

Tables: `weather_precip_occurrence.csv`, `weather_precip_phase.csv` and
`weather_daily_precip.csv`.

**Occurrence** against the paired ASOS. A wet hour is at least 0.25 mm, or a reported
precipitation code. Each airport hour counts once, with the forcing at the first RWIS site
that uses that airport (48,016 airport-hours; corrected in 10C.5D, which removed shared-airport
double counting).

| Forcing | POD | False-alarm ratio | CSI |
|---|---|---|---|
| ERA5 | 0.47 | 0.24 | 0.41 |
| GFS history | 0.43 | 0.20 | 0.39 |
| GFS 24 h forecast | 0.50 | 0.36 | 0.39 |

The airports are 7–36 km from the roads, which limits this comparison.

**Phase:**
- **Freezing rain.** The forcings have no freezing-rain variable. The surface model receives
  freezing rain as liquid only if the forcing calls it rain.
  - Of 100 ASOS freezing-rain hours (`FZRA` or `FZDZ`), ERA5 had precipitation in 91. It
    delivered **34% as snow**; GFS delivered 31% and the forecast 31%.
  - The forcing air temperature was below 0 °C in 87% of those hours, so most freezing rain
    does reach the surface model as liquid on a cold road.
  - *Corrected in 10C.5D.* The first version reported 564 hours and 66–74% as snow. Its rule
    matched the substring `FZ`, so snow in freezing fog (`-SN FZFG`) counted as freezing rain,
    and airports shared by several RWIS sites were counted once per site. See the
    [precipitation-type audit](precipitation_type_audit.md).
- **Rain** reports were delivered as snow 12% of the time (ERA5); **snow** reports as rain
  2.7%.

**Daily totals:**
- On complete ASOS days, ERA5 has 1.8× the gauge total (MAE 1.5 mm), GFS 1.8× and the
  forecast 2.5×.
- Heated tipping-bucket ASOS gauges undercatch snow, so this ratio is **not** evidence of model
  overestimation. Amounts cannot be validated with these gauges.

### Ground snow depth

`weather_ground_snow.csv`. This compares against COOP observers, within 30 km and 200 m of
elevation. It is **ground** snow, and is kept separate from road snow, which is not observed
anywhere.

| Forcing | Days | MAE | Bias | Snow cover ≥ 2.5 cm: precision | Recall |
|---|---|---|---|---|---|
| ERA5 | 2,784 | 10.6 cm | +4.6 cm | 0.92 | 0.98 |
| GFS history | 2,784 | 13.7 cm | −11.2 cm | 0.98 | 0.78 |

## 4. Level B: reconstructed road surface

### Pavement temperature

`surface_temperature.csv`: model surface temperature against RWIS pavement temperature, no
maintenance.

| Forcing | Hours | MAE | RMSE | Bias | Day bias | Night bias | Night MAE |
|---|---|---|---|---|---|---|---|
| ERA5 | 75,151 | 2.93 °C | 3.92 | +0.89 | +2.59 | −0.50 | 2.12 |
| GFS history | 75,151 | 2.93 | 4.08 | +1.54 | +3.43 | −0.01 | 1.84 |
| GFS 24 h forecast | 73,079 | 2.71 | 3.61 | +0.44 | +1.64 | −0.56 | 2.10 |
| ERA5 + observed air | 62,423 | 2.64 | 3.77 | +1.73 | +3.27 | +0.47 | 1.61 |

- **Even with the observed air temperature, the slab model has MAE 2.6 °C.** That error is the
  pavement model's own, not the weather's. At night it falls to 1.6 °C, and 1.4 °C under
  overcast skies.
- **Daytime warming is too strong:**
  - modelled surface minus air: +5.2 to +6.4 °C;
  - observed pavement minus air: +2.4 °C.
- **Freezing state:** the share of hours with pavement at or below 0 °C is close, 74.8%
  observed against 70.8% (ERA5).
- **The 24 h forecast scores no worse** than the retrospective forcings on pavement
  temperature, because its daytime warm bias is smaller.

![Pavement temperature](figures/external_validation_10c4c/pavement_temperature.png)

### Freezing onset and thawing

`surface_crossings.csv`: 0 °C crossings of pavement temperature.

| Forcing | Observed freezes | Matched within 6 h | Median lag | Mean absolute lag | Observed thaws | Matched | Median lag | Mean absolute lag |
|---|---|---|---|---|---|---|---|---|
| ERA5 | 1,663 | 83% | +2 h | 2.4 h | 1,686 | 82% | 0 h | 1.3 h |
| GFS history | 1,663 | 80% | +2 h | 2.3 h | 1,686 | 81% | 0 h | 1.4 h |
| GFS 24 h forecast | 1,606 | 72% | +1 h | 1.9 h | 1,628 | 71% | 0 h | 1.5 h |

The model freezes about 2 h late: its slab lags the observed evening cooling.

### Surface state

`surface_states.csv` and `surface_confusion.csv`. "Frozen" in the model means fresh snow,
packed snow, ice, slush or mixed.

| Target (ERA5, no maintenance) | Hours | Observed rate | Model rate | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| Snow or ice (watch excluded) | 54,929 | 19.3% | 68.8% | 0.23 | 0.82 | 0.36 |
| Snow or ice (watch counted frozen) | 62,914 | 29.5% | 72.4% | 0.36 | 0.88 | 0.51 |
| Vermont sensors, snow or ice | 30,368 | 10.3% | 64.4% | 0.15 | 0.92 | 0.26 |
| New Hampshire sensors, snow or ice | 24,561 | 30.3% | 74.2% | 0.32 | 0.78 | 0.45 |
| Ice or frost vs model bare ice | 54,929 | 10.5% | 22.0% | 0.05 | 0.11 | 0.07 |
| Ice or frost vs any model frozen state | 54,929 | 10.5% | 68.8% | 0.11 | 0.72 | 0.19 |
| Wet vs dry, unfrozen hours (Vermont) | 27,230 | 46.8% wet | 32.6% | 0.41 | 0.29 | 0.34 |

- **Other forcings change little.** GFS gives F1 0.35, the forecast 0.35 and observed air
  0.35.
- **Neither do the plowing scenarios:** F1 stays at 0.36 for 1, 3, 6 and 12 h.
- **The model's frozen calls follow the forcing temperature, not the road.**
  - Sensors on dry pavement see the model's "mixed" (water plus ice or snow) or "ice" in 53%
    of hours.
  - Sensors reporting wet see it in 63%.

![Surface states](figures/external_validation_10c4c/surface_states.png)

## 5. Physical assumptions

`assumptions.csv`. Each line is measured against the RWIS sensors with the production
parameters unchanged.

| Assumption (10C.4A) | Evidence | Effect |
|---|---|---|
| **Air temperature drives the pavement; no longwave or ground heat flux** | Pavement more than 1 °C below air in 15% of observed night hours (10.9% on clear calm nights) against 3.8% (2.3%) modelled with observed air. Yet on average observed pavement is **warmer** than air at night (+0.75 °C, and +1.7 °C on clear calm nights), which points to ground heat. The model is +1.3 and +1.6 °C. | The cold events behind frost and black ice are missed, while ground heat is partly offset by the slab lag. Daytime solar warming is about twice the observed value. |
| **Solar absorptivity 0.55, even under snow** | Sunny (> 100 W/m²) snow-covered hours with air below −5 °C: the model is at the 0 °C melting point in 22% of them (observed air) against 2% of observed pavement readings. Warm bias +2.7 °C. | Spurious midday melt, then refreezing into ice. This feeds the frozen-state overprediction. *Not in the 10C.4A inventory.* |
| **No bridge-specific behaviour** | French King Bridge against Deerfield, 9 km apart, over 1,760 shared hours. Night pavement difference −0.03 °C; share at or below 0 °C 73% on the bridge against 71% on the road. The bridge sensor has only 30% coverage, and its placement on the deck is not documented. | **No measurable bridge effect at this pair.** Inconclusive; the assumption is untested, not confirmed. |
| **No evaporation; 0.5 mm water retained** | Pavement above 1 °C, after precipitation ends. 0–3 h: observed wet 61%, model 86%. 24–48 h: observed 39%, model 95%. 48–72 h: observed 46%, model 97%. | Roads stay wet in the model. Any later frost turns them to ice. |
| **No packed snow** (compaction 0) | Sensors do not distinguish packed snow: "Snow" was reported twice and "Slush" 1,985 times. | **Cannot be evaluated.** |
| **No salt chemistry** | 5,953 hours of sensor "chemically treated" wet or moist pavement below −1 °C. The model calls 91% of them frozen and 5.5% wet. | The main reason for frozen false alarms on treated highways. |
| **Unknown maintenance** (plow scenarios only) | In hours the sensor reports dry or wet, the model still has snow or ice in 66% (no maintenance), 64% (plowed 3 h before) and 64% (12 h before). | Plowing without salt leaves the model's ice. The scenarios do not span real maintenance. |

![Pavement minus air](figures/external_validation_10c4c/pavement_minus_air.png)

![Wet persistence](figures/external_validation_10c4c/wet_persistence.png)

### Historical case studies

`events.csv`. The windows were chosen from `event_candidates.csv`, using the northern sites:

| Event | How it was chosen |
|---|---|
| Heavy snowfall | the most ASOS snow hours |
| Freezing rain | the most freezing-rain hours |
| Rain then flash freeze | the December 2024 event already used in `real_surface.py` |
| Freeze-thaw, clear cold nights, dry cold days | dry spells: no precipitation reports, and ERA5 under 0.02 mm/h |

The table covers all 15 sites; the figures show Jay, Franconia Notch and Woodford.

| Event (UTC) | Pavement MAE (ERA5) | Bias | Observed frozen | Model frozen | Frozen recall | Precision |
|---|---|---|---|---|---|---|
| Heavy snowfall, 15–18 Feb 2025 | 2.4 °C | +1.1 | 31% | 99% | 0.99 | 0.31 |
| Rain then flash freeze, 11–14 Dec 2024 | 2.3 | +0.3 | 32% | 80% | 0.81 | 0.33 |
| Freezing rain, 28–30 Dec 2025 | 2.0 | +0.9 | 40% | 96% | 0.96 | 0.40 |
| Freeze-thaw, 13–16 Mar 2025 | 4.2 | +2.1 | 0% | 35% | — | 0 |
| Clear cold nights, 2–4 Feb 2026 | 3.9 | +2.1 | 5% | 14% | 0.22 | 0.07 |
| Dry cold days, 21–24 Jan 2025 | 4.1 | −0.6 | 13% | 100% | 1.00 | 0.13 |

**Storms:** all frozen observations are caught, but the model keeps the road frozen after the
sensors report it treated and wet.

**Dry cold spells:** the model keeps the snow from earlier storms for the whole spell, because
nothing removes snow below 0 °C. The sensors report the road clear.

**Freeze-thaw days:** the model also misplaces daytime warming. It is too warm in sun and
re-freezes water that has in reality drained or evaporated.

![Heavy snowfall](figures/external_validation_10c4c/event_heavy_snowfall.png)

![Freezing rain](figures/external_validation_10c4c/event_freezing_rain.png)

The other four events are in the same folder:
- `event_rain_then_flash_freeze.png`;
- `event_freeze-thaw.png`;
- `event_clear_cold_nights.png`;
- `event_dry_cold_days.png`.

## 6. Level C: real-world outcomes

| Claim | Evidence available | Kind | Verdict |
|---|---|---|---|
| Friction per surface condition and tyre (±30% bands) | Shoop et al. (1996, CRREL, SAE 960652). Midsize cars on packed snow at −6 °C: traction about 0.20, braking 0.35, lateral 0.38 (abstract). The model's all-season packed-snow values are 0.24, 0.26 and 0.21. | Direct measurement, but on test tracks, with different tyres and conditions; paywalled | **Not validated.** One published comparison puts model braking and lateral friction on packed snow lower than measured, and traction close. |
| Friction on real roads in this region | none public. Mobile MARWIS and Grip Tester data exist only for Oklahoma (ROSA P dot/88403), and MARWIS friction is itself an estimate from optical film measurements. | Indirect proxy | **Not validated** |
| Uphill start and climb success by vehicle, tyre and grade | none public | — | **Cannot be validated** |
| Route-level exceedance rates | none: closures are policy, and crashes are rare, under-reported and sampled by traffic | Indirect, biased | **Cannot be validated.** Do not use closures or crashes as labels. |
| Vehicle ranking (which configuration is more exposed) | Same | — | **Cannot be validated** beyond physical plausibility (10C.4A) |

These claims **cannot be made** today:
- that a road is passable;
- that a specific vehicle will make a climb;
- any probability that applies to a real trip.

The frozen v1.0 model and the V2 surrogate predict **synthetic constraint exceedance under the
simulator's assumptions**. They do not predict accident probability or passability.

## 7. Limitations of this validation

- **RWIS represents maintained state highways and interstates, not the access roads that matter
  most.** No RWIS sits on unmaintained gap roads or private resort roads. Agreement or
  disagreement there is unknown.
- **The sensor is a point in one lane.** Its surface state is a vendor classification whose
  vocabulary differs between networks. New Hampshire "Ice" cannot be checked independently, and
  Vermont sensors cannot report ice. No site had a second pavement sensor, so sensor noise could
  not be estimated.
- **Precipitation comes from airport gauges 7–36 km away,** which undercatch snow.
- **Only two winters and 15 sites.**
  - Sites share weather systems, so hours are not independent.
  - The case studies are illustrations, not a sample.
  - Pooled precision and recall have no confidence intervals, because the hours are strongly
    autocorrelated. Read the results as effect sizes.
- **Maintenance is unknown.** The model's no-maintenance and plow scenarios are compared with
  roads that were plowed and salted, so disagreement is partly expected by design. It still shows
  that the scenarios do not span reality.

## 8. Recommendations

1. **Do not present surface states as observations or forecasts of road condition.** Present
   them as "untreated-road scenario" states, and say so in the app.
2. **For a future, versioned surface model**, calibrate against these RWIS series. They are
   public and two winters long. Calibrate:
   - longwave exchange and ground heat flux;
   - snow albedo (no solar melting under snow below freezing);
   - evaporation;
   - a salt freezing-point depression with plow and salt schedules.

   Hold out sites, not hours.
3. **Use the GFS model history** (MAE 1.3 °C) or a lapse-rate-corrected ERA5 for mountain
   passes. Report the grid-cell elevation offset.
4. **Treat freezing rain explicitly.** Use the ASOS or NWS precipitation type rather than the
   rain/snow split. *Superseded by the
   [precipitation-type audit](precipitation_type_audit.md):* no provider type tested beats the
   rain/snow split, and phase is not what limits the surface model.
5. **For accessibility validation**, obtain co-located friction and surface measurements, and
   plow and salt logs, through a VTrans or NHDOT data request. Run instrumented hill-start and
   climb trials on the development routes.

## Reproduction

```bash
python scripts/surface/external_validation_10c4c.py fetch     # ~200 public requests, cached in data/raw/external_10c4c
python scripts/surface/external_validation_10c4c.py match
python scripts/surface/external_validation_10c4c.py surface   # ~10 min on 7 workers
python scripts/surface/external_validation_10c4c.py analyse
python scripts/surface/external_validation_10c4c.py plots
```

Downloads use the User-Agent "SlopeAware/0.1 (winter road accessibility research prototype)".
