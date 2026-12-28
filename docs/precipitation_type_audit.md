# Precipitation-type audit (before Phase 10C.5D)

Audit only:
- No production code, model, dataset or frozen artifact was changed.
- No reserved station, test label or winter 2026–27 data was accessed.

**Truth.** The present weather of routine ASOS METARs (IEM) at the 8 airports paired with the
10C.4C RWIS sites, in the 2024-25 and 2025-26 winters (December to March). These are point
reports at the airport, 7–36 km from the roads.

**Code and outputs.**
- Script: [precipitation_type_audit.py](../scripts/surface/precipitation_type_audit.py) (`fetch`, `fetch-explicit`, `audit`, `explicit`, `surface`, `plots`).
- Outputs: `data/experiments/precipitation_type_audit/`.
- Figures: `docs/figures/precipitation_type_audit/`.

## Answer in brief

**1. The 66–74 % figure in 10C.4C was mostly an evaluation error.** Its ASOS rule matched the substring `FZ|PL`.
- **What the matches were:** 194 of the 290 matched reports (67 %) were freezing **fog** (`FZFG`), not freezing rain. Most of those (142) were `-SN FZFG`, snow in freezing fog, so the model was right to call them snow.
- **Ice pellets:** no `PL` was reported at all.
- **Double counting:** each airport was also counted once per RWIS site that shares it.
- **Corrected rate:** restricted to real freezing rain (`FZRA`), the same 10C.4C data delivers **31 % (ERA5), 29 % (GFS history) and 28 % (GFS 24 h forecast) as snow**, not 72 %, 75 % and 67 %.

**2. What remains is mostly upstream.** Our code passes each provider's own rain and snowfall amounts to the surface model unchanged.
- At the airport point, over the 96 unique ASOS freezing-rain hours:
  - **ERA5:** liquid in 67 % of them, snow in 32 %, dry in 1 %.
  - **GFS history:** liquid in 47 %, snow in 16 %, dry in 38 %.
  - **GFS forecast:** liquid in 49 %, snow in 22 %, dry in 29 %.
- In 89 % of these hours the airport air temperature was at or below 0 °C.

**3. No field we ignore would have fixed the phase.**
- **Open-Meteo `weather_code`** is the only type in the data we fetch. It is derived by Open-Meteo, not by the models.
  - Only GFS/HRRR returns a freezing-rain code, from HRRR's categorical freezing rain.
  - When it does, our rain/snowfall split already delivers the water as liquid (0 cases otherwise).
  - For ERA5 and the GFS forecast it never names freezing rain.
- **NWS NDFD `weather` and `iceAccumulation`** are parsed but ignored in the live forcing. They could not be scored, because the NWS API has no history.

**4. Explicit provider types do not beat our approach, and none is reliable for freezing rain.** Over the 96 hours, the best explicit type finds 65 % of freezing-rain hours (ECMWF IFS), and 81 % of its freezing-rain hours are false alarms. "Liquid at air ≤ 0 °C" from the same model scores about the same: a higher CSI for IFS (0.19 against 0.17) and NBM (0.25 against 0.21), a lower one for HRRR (0.16 against 0.21). The explicit types scored were:
- HRRR categorical freezing rain;
- ECMWF IFS precipitation type;
- NBM type probabilities.

**5. Phase is not what limits the road model.** Rerunning the 10C.4C surface model on every freezing-rain day with three phase sources changes the modelled condition in only 2–10 % of hours. Frozen precision against the RWIS sensors stays at 0.22–0.26 and recall at 0.69–0.94 in every case. The phase sources were:
- our split;
- the provider's type;
- the airport's observed phase (an oracle).

The frozen-state error on maintained roads is the maintenance and salt problem of 10C.5C, not precipitation type.

## 1. What the providers offer

Read from provider documentation and source code, and checked with small public API probes; access-only items are marked. Sources:
- Open-Meteo source (main and an April 2025 snapshot);
- NOAA UPP post-processor source;
- ECMWF parameter database;
- NWS OpenAPI specification;
- NOAA AWS index files;
- ASOS User's Guide.

| Source | Rain / snow amounts | Explicit type | Freezing rain | Ice pellets | History for these winters |
|---|---|---|---|---|---|
| Open-Meteo `weather_code` (all models) | — | derived by Open-Meteo | from GFS/HRRR CFRZR only | never (no code 79) | yes |
| Open-Meteo GFS / HRRR | `rain`, `snowfall` from CPOFP × precip | `categorical_freezing_rain` (0/1) | yes, CFRZR | no | historical-forecast API; not previous-runs |
| Open-Meteo ERA5 | `rain` = tp − sf, `snowfall` = sf | none (`precipitation_type` returns null) | — | — | yes |
| Open-Meteo ECMWF IFS 0.25° | total only | `precipitation_type` (ECMWF ptype, 3-hourly) | code 3 (and 12) | code 8 | historical-forecast API |
| Open-Meteo NBM | total, snowfall | rain / snow / freezing rain / ice pellet probabilities | yes | yes | from 2024-10-08 |
| NWS gridpoint (NDFD) | QPF, snowfall, `iceAccumulation` (6 h) | `weather` (freezing_rain, sleet, snow, rain …) | yes | yes (sleet) | API: forecast only. AWS `noaa-ndfd-pds` archive exists, GRIB2, not decoded here |
| NWS station observations | precip last hour | `presentWeather` (METAR) | FZRA | PL | 7 days only |
| HRRR / GFS GRIB (AWS) | APCP, CPOFP, HRRR FRZR (freezing-rain accumulation) | CRAIN, CSNOW, CFRZR, CICEP | yes | yes | yes; needs a GRIB2 decoder (none installed) |
| ERA5 `ptype` (ARCO Zarr on GCS) | crr, lsrr, csfr, lssfr | ptype, ECMWF codes | code 3 | code 8 | variable present; needs a Zarr decoder; not decoded |
| ASOS METAR (truth) | p01i | FZRA from the icing sensor; UP | yes | only with an observer | IEM, yes |

**What the provider types mean physically.**
- **Open-Meteo `weather_code`.** It checks snow before rain: any hour with snowfall ≥ 0.01 cm is a snow code, however much rain falls.
  - For GFS and HRRR, `snowfall` is the model's percent-frozen fraction (CPOFP) times precipitation. CPOFP is often non-zero in freezing rain.
  - So `weather_code` turns most mixed and freezing-rain hours into snow unless CFRZR is set.
  - Our `components()` takes the amounts themselves, not the code, so it is not affected.
- **HRRR CFRZR.** It is HRRR's explicit microphysics type (Benjamin et al. 2016): liquid precipitation with 2 m temperature below 0 °C. It is, in effect, the "liquid at air ≤ 0 °C" rule computed inside the model.
- **GFS CFRZR.** It is the dominant type from four or five algorithms that vote, with ties going to freezing rain.
- **ECMWF ptype.** It is diagnosed from the IFS rain and snow fields and the temperature profile. In the IFS, freezing rain counts as rain in the rain and snow amounts, so ERA5's `tp − sf` delivers it as liquid.
- **ASOS.** ASOS reports one type per hour, with snow winning over freezing rain. Ice pellets usually appear as UP or rain.

**Not verified:**
- the contents of the NDFD archive;
- ERA5 ptype values;
- how NBM builds its probabilities. The four probabilities sum to about 100 %, so they read as conditional on precipitation.
- whether Open-Meteo's newer elevation correction of `weather_code` applies to our requests. We request raw grid-cell values (`elevation=nan`), and our split does not use `weather_code`.

## 2. Trace through our code

**Open-Meteo (live, GFS/HRRR seamless).**
- **Requested:** `precipitation, rain, showers, snowfall, weather_code` (`sources.OM_HOURLY`).
- **Parsed:** `parse_open_meteo` keeps them as:
  - `precipitation_mm`;
  - `rain_mm` = rain + showers;
  - `snowfall_cm`;
  - `precipitation_type` (`wmo_type`: 56/57/66/67 → freezing_rain, 71–77/85/86 → snow, 51–65/80–82/95+ → rain).
- **Display:** the frontend shows `type` per location (`timeline.location_series`).
- **Surface:** `reconstruction.forcing` → `components()`:
  - snow water = `snowfall_cm` × 10 / 7, Open-Meteo's own conversion;
  - liquid = `rain_mm`;
  - `freezing_rain_rate_mm_h` is set to 0;
  - `precipitation_type` is not passed, and `Forcing.window` sets it to `None`.
- **Effect:** the surface model adds rain and freezing rain into one liquid input (`simulation.py`, `rain = rainfall + freezing_rain`). Liquid on pavement below 0 °C freezes in the energy balance. **Freezing rain is therefore represented by "liquid at a cold surface", the same physics HRRR uses for CFRZR. The `weather_code` type never reaches it.**

**NWS NDFD gridpoint forecast (live, forecast hours only).**
- **Parsed:**
  - `quantitativePrecipitation`, `snowfallAmount` and `iceAccumulation` (6 h totals spread as hourly shares);
  - `weather` (`nws_types`: freezing_rain, freezing_drizzle and freezing_spray → freezing_rain; sleet and hail → mixed).
- **Display:** all are shown, including `iceMm`.
- **Surface:** `components()` caps snow water (snowfall at 10:1) at the liquid total and treats the remainder as liquid. **`iceAccumulation` and the `weather` type are ignored.**
- **Consequence:** sleet included in the snowfall amount becomes 10:1 snow. A freezing-rain forecast reaches the surface only as the liquid remainder.

**NWS station observations (live).**
- **Parsed:** `presentWeather` → `precipitation_type`, and `precipitationLastHour`.
- **Use:** displayed as the station's latest type. Not used by the surface model.

**ERA5 and GFS history via Open-Meteo (research scripts only).** Same parser and the same `components()` as Open-Meteo.

**Frozen ML model.**
- **Inputs listed:** `total_rainfall_mm`, `total_snowfall_cm` and `total_freezing_rain_mm` (`feature_schema.json`).
- **Inputs used:** none of them is among the 84 used features.
- **Live value:** the live `total_freezing_rain_mm` would always be 0, but this has no effect.
- **How type reaches it:** only through the surface states (snow and ice distances).

## 3. Why 66–74 % of "freezing-rain" hours were snow in 10C.4C

| Step | ERA5 | GFS history | GFS 24 h fc |
|---|---|---|---|
| 10C.4C "freezing" site-hours (reproduced) | 551 | 551 | 551 |
| … with the forcing wet (≥ 0.25 mm) | 391 | 357 | 365 |
| … delivered as snow (reported 71 / 74 / 66 %) | 282 (72 %) | 267 (75 %) | 246 (67 %) |
| of the wet ones, real `FZRA` | 159 | 126 | 141 |
| … delivered as snow | 50 (31 %) | 36 (29 %) | 39 (28 %) |

**Counting basis.**
- 10C.4C counted 564 site-hours; the reproduction counts 551, because its RWIS hour index is slightly different.
- The 551 site-hours come from 290 unique airport reports:
  - 96 `FZRA` (all with `-FZRA` or `FZRA`, 58 also with mist);
  - 142 snow in freezing fog;
  - 50 freezing fog without precipitation;
  - 2 unknown precipitation.

![Reproduction](figures/precipitation_type_audit/reproduce_10c4c.png)

## 4. Where the remaining error comes from

**Sample.** The 96 unique ASOS freezing-rain hours:
- 30 station-days on 17 dates;
- 5 airports: PSF, ORE, MPV, DDH, HIE. EFK, RUT and 1P1 reported none.

Intervals are 95 % day-block bootstrap. With this sample they are wide.

**Freezing-rain hours by outcome, provider at the airport point:**

| Source of error | ERA5 | GFS history | GFS 24 h fc |
|---|---|---|---|
| Provider dry in that hour | 1 | 36 | 28 |
| Provider wet, rain/snowfall split says snow | 31 | 15 | 21 |
| … of which the provider's `weather_code` says freezing rain | 0 | 0 | 0 |
| Provider liquid (the surface model can glaze it) | 64 | 45 | 47 |
| Provider air above 0 °C while wet | 7 | 8 | 18 |

| Source | Share of the 10C.4C figure | Evidence |
|---|---|---|
| **Evaluation logic** (`FZ` matched freezing fog; site double counting) | 39–46 of the 67–75 points | Section 3 |
| **Upstream providers** (phase or timing wrong) | the remaining ≈ 30 % as snow; another 1–38 % of FZRA hours dry | Table above |
| **Missing or ignored API fields** | 0 hours in history | GFS `weather_code` never says freezing when our split says snow; explicit types are no better (section 5) |
| **Our classification logic** | none measurable in the history path | `components()` passes provider amounts; the surface model gets both phases |
| **Spatial resolution** | 2–8 points | RWIS cell against the ASOS point |
| **Temporal resolution** | 9–28 points at ± 1 h | Timing table below |

**Upstream providers.** Upstream is the largest remaining component.
- **ERA5:** the phase is wrong in a third of the hours.
- **GFS:** it is mostly the timing or occurrence of the precipitation. GFS history is dry in 38 % of freezing-rain hours.

**Missing or ignored fields.**
- **Phase in historical hours:** 0 hours.
  - When `weather_code` names freezing rain, the rain field already carries the water as liquid.
  - Used as the phase source for all hours, `weather_code` is no better than our split (section 5).
- **Ignored live fields:** NDFD `iceAccumulation` and the NDFD `weather` type are ignored but cannot be scored historically.

**Our classification logic.**
- **Forcing:** none in the rain/snow split itself. `components()` uses each provider's own amounts and conversion ratio, and the surface model receives both phases rather than a majority label.
- **Evaluation:** the error was in the 10C.4C rule (`FZ|PL` matching freezing fog, and per-site double counting).
- **Live NWS path:** sleet sits inside the 10:1 snowfall and `iceAccumulation` is dropped (section 2). That is a design gap, not a measured error.

**Spatial resolution.**
- Moving the provider from the RWIS cell to the airport point changes the liquid share of freezing-rain hours by 2–8 points:
  - ERA5 0.64 → 0.67;
  - GFS history 0.67 → 0.75;
  - GFS forecast 0.68 → 0.69.
- The larger spatial uncertainty, whether the airport's freezing rain also fell on a road 7–36 km away and 100–600 m higher, cannot be measured with these data.

**Temporal resolution.** Allowing ± 1 h raises the liquid share of freezing-rain hours:

| | Exact hour | ± 1 h | ± 3 h |
|---|---|---|---|
| ERA5 | 0.67 | 0.76 | 0.88 |
| GFS history | 0.47 | 0.75 | 0.89 |
| GFS forecast | 0.49 | 0.75 | 0.85 |

The GFS `weather_code` naming freezing rain rises from 0.36 to 0.67 at ± 1 h. **For GFS, an hour of timing error is as large as the phase error.**

![Freezing-rain hours](figures/precipitation_type_audit/freezing_rain_hours.png)

**Other phases.**

| | ERA5 | GFS history | GFS forecast |
|---|---|---|---|
| Rain delivered as liquid (airport point) | 0.88 | 0.97 | 0.97 |
| Snow delivered as snow | 0.98 | 0.91 | 0.83 |

**Unknown precipitation.** ASOS reported unknown precipitation (`UP`) in 489 hours, 72 % of them at or below 0 °C. Some freezing rain or ice pellets may be hidden there: ASOS cannot report ice pellets without an observer.

## 5. Provider types against our approach

All at the airport point, against ASOS.

**Phase accuracy (liquid for rain and freezing rain, solid for snow).** Wet provider hours with a known ASOS type. Each product has its own wet hours, so compare within a row.

| Product | Hours | Our split | Provider type | Difference [95 %] |
|---|---|---|---|---|
| ERA5 (`weather_code`) | 5,970 | 0.953 | 0.935 | −0.018 [−0.026, −0.011] |
| GFS history (`weather_code`) | 2,895 | 0.926 | 0.920 | −0.007 [−0.017, +0.003] |
| GFS 24 h fc (`weather_code`) | 3,189 | 0.869 | 0.887 | +0.018 [+0.004, +0.033] |
| HRRR (CFRZR, else split) | 2,895 | — | 0.925 [0.900, 0.946] | — |
| ECMWF IFS (ptype) | 5,128 | — | 0.950 [0.935, 0.965] | — |
| NBM (most likely type) | 3,485 | — | 0.949 [0.932, 0.965] | — |

All products get phase right in 87–95 % of wet hours, and no type source is consistently better than our split.

**Freezing-rain hours named as freezing rain by the explicit types** (96 hours):

| Type | Exact hour | ± 1 h | ± 3 h | Station-days hit (of 30) | Station-days flagged |
|---|---|---|---|---|---|
| HRRR CFRZR | 0.36 | 0.67 | 0.78 | 20 | 45 |
| ECMWF IFS ptype | 0.65 | 0.73 | 0.76 | 20 | 89 |
| NBM most likely | 0.36 | 0.65 | 0.79 | 21 | 48 |

What the explicit types call the 96 freezing-rain hours:
- **HRRR:** 36 dry, 15 snow, 10 rain.
- **IFS:** 13 snow, 12 rain, 8 dry.
- **NBM:** 29 rain, 19 snow, 11 dry.

**Freezing-rain detection over all hours with a known ASOS type.**
- The false alarms of every type are mostly hours with no precipitation, or unknown precipitation, at the airport.
- 66–86 % of those false alarms are at or below 0 °C at the airport.
- So FAR partly reflects ASOS truth and timing, not only the provider.

| Product | Method | POD | FAR | CSI |
|---|---|---|---|---|
| ECMWF IFS | ptype | 0.65 | 0.81 | 0.17 |
| ECMWF IFS | liquid at air ≤ 0 °C | 0.72 | 0.79 | 0.19 |
| ERA5 | liquid at air ≤ 0 °C | 0.61 | 0.81 | 0.17 |
| NBM | most likely type | 0.36 | 0.66 | 0.21 |
| NBM | liquid at air ≤ 0 °C | 0.49 | 0.65 | 0.25 |
| HRRR / GFS history | CFRZR (= GFS `weather_code`) | 0.36 | 0.66 | 0.21 |
| HRRR / GFS history | liquid at air ≤ 0 °C | 0.39 | 0.79 | 0.16 |
| GFS 24 h fc | liquid at air ≤ 0 °C | 0.35 | 0.92 | 0.07 |
| ERA5, GFS 24 h fc | `weather_code` | 0 | — | 0 |

![Freezing-rain detection](figures/precipitation_type_audit/freezing_rain_detection.png)

**Surface model with three phase sources** (10C.4C model, no plowing). Every freezing-rain day and the day after; 1,119 site-hours with a sensor state. "Frozen" is sensor ice, snow or snow/ice.

| Product | Phase source | Condition changed | Frozen precision | Frozen recall | Mean ice mm |
|---|---|---|---|---|---|
| ERA5 | existing split | — | 0.259 | 0.904 | 1.81 |
| ERA5 | provider type | 1.6 % | 0.262 | 0.932 | 1.77 |
| ERA5 | ASOS phase (oracle) | 4.1 % | 0.263 | 0.904 | 1.98 |
| GFS history | existing split | — | 0.221 | 0.696 | 1.84 |
| GFS history | provider type | 8.7 % | 0.225 | 0.736 | 1.22 |
| GFS history | ASOS phase (oracle) | 4.5 % | 0.219 | 0.692 | 1.55 |
| GFS 24 h fc | existing split | — | 0.248 | 0.896 | 3.24 |
| GFS 24 h fc | provider type | 9.9 % | 0.252 | 0.940 | 1.93 |
| GFS 24 h fc | ASOS phase (oracle) | 6.4 % | 0.248 | 0.896 | 2.61 |

**Perfect phase does not help.** Even the airport's own observed phase leaves precision at 0.22–0.26, while the sensors report frozen in 22 % of these hours and the model in 70–80 %. Since the oracle sets the ceiling for any phase source, the explicit types were not rerun through the surface model.

![Surface variants](figures/precipitation_type_audit/surface_variants.png)

## Limitations

- **ASOS truth is a point 7–36 km from the road,** often lower.
  - ASOS identifies freezing rain with an icing sensor.
  - Ice pellets need an observer and were never reported.
  - 489 hours are unknown precipitation.
- **Only 96 freezing-rain hours** (30 station-days) in two winters, so intervals are wide.
- **No independent road-level freezing-rain observation exists.** RWIS sensors report surface states on treated roads, not falling precipitation.
- **Explicit types come from Open-Meteo's historical-forecast stitching,** the first hours of each run, not a fixed lead time.
  - The ECMWF IFS ptype is 3-hourly, filled across each block.
  - The previous-runs API returns no explicit type, so 24 h forecast skill of the explicit types is not measured.
- **Not scored:**
  - GRIB HRRR/GFS CICEP and HRRR FRZR, and ERA5 `ptype` (no decoder installed);
  - NWS NDFD types and ice accumulation (forecast-only API; the AWS archive is GRIB2).
- **The surface comparison uses the 10C.4C production-style model,** not the experimental 10C.5B/C models, to stay on the audited path.

## Recommendations for Phase 10C.5D

1. **Retire the 66–74 % figure.** The corrected figure is about 30 % of real freezing-rain hours delivered as snow, mostly upstream.
   - Fix the evaluation rule to match `FZRA` and `FZDZ` tokens, not `FZ`.
   - Count each airport hour once.
   - *Done in 10C.5D:* the 10C.4C script and report now give 31–34 % (100 airport hours).
2. **Keep the current approach: provider rain and snowfall amounts, with freezing handled by the surface energy balance.** It matches HRRR's own definition of freezing rain. No explicit type tested here is consistently better in phase accuracy or freezing-rain detection, so do not add our own type classifier either.
3. **Never derive phase from Open-Meteo `weather_code`.** Its snow-first rule hides freezing rain. Keep it for display only, and label it as Open-Meteo's derived code.
4. **In the live NWS forecast path, use `iceAccumulation` as explicit freezing-rain liquid,** and keep sleet out of 10:1 snow. This is the one place where a provider supplies a freezing-rain amount that we drop. It should be validated against NDFD archive data before it changes results.
5. **Treat precipitation timing as a first-class uncertainty.** For GFS, ± 1 h matters as much as phase. A time tolerance in evaluation, or ensembles, would show this honestly.
6. **The road-state error on maintained roads is driven by maintenance, salt and stores (10C.5B/C), not by precipitation type.** Effort there will move frozen precision; phase work will not.

## Reproduce

```bash
source .venv/bin/activate
python scripts/surface/precipitation_type_audit.py fetch
python scripts/surface/precipitation_type_audit.py fetch-explicit
python scripts/surface/precipitation_type_audit.py audit
python scripts/surface/precipitation_type_audit.py explicit
python scripts/surface/precipitation_type_audit.py surface
python scripts/surface/precipitation_type_audit.py plots
```
