# Phase 10C.5D: surface model final audit

Scope is kept small. SlopeAware asks whether a vehicle can use a winter road, so this audit checks the surface states and how they reach the vehicle physics. It does not add weather, snowpack or thermal processes.

**Unchanged:**
- production models, the app, existing datasets and frozen artifacts;
- reserved test data;
- labels: only the training and validation metadata of `v2_dynamic_50k` were read, never labels or diagnostics.

**Code and outputs.**
- Script: [surface_audit_10c5d.py](../scripts/surface/surface_audit_10c5d.py) (`classify`, `reach`, `vehicle`, `dataset`, `plots`).
- Tests: [test_surface_audit_10c5d.py](../tests/test_surface_audit_10c5d.py).
- Outputs: `data/experiments/surface_audit_10c5d/`.
- Figures: `docs/figures/surface_audit_10c5d/`.

All states below are explicit synthetic scenarios, and all coefficients are the uncalibrated registry values used for the 50k labels.

## Summary

1. **Precipitation evaluation fixed.**
   - The 10C.4C rule now matches `FZRA`/`FZDZ` tokens, not the substring `FZ`, and counts each airport hour once.
   - The 10C.4C report, the README and the precipitation audit now say freezing rain reaches the surface model as snow in **31–34 %** of 100 airport freezing-rain hours, not 66–74 % of 564.
   - Surface results are unchanged; only weather-level tables moved.
2. **The six conditions are distinguished correctly as defined.** Three definitions bias the labels, and changing any of them needs a new label version:
   - fresh snow over packed snow is "mixed";
   - water on ice is "mixed", and is labelled half as dangerous as dry ice;
   - slush is sampled as half wet pavement, half fresh snow, so the slush friction row is never used.
3. **Snow depth and ice thickness:**
   - **Snow depth** changes rolling resistance and clearance, but not friction.
   - **Ice thickness** changes nothing once the layer exceeds 0.011 mm.
   - **Maintenance:** plowing lowers snow resistance but never friction, and salting and sanding have no physical effect.
4. **Packed snow never appears in the 50k set** because compaction is disabled (`hourly_compaction_fraction = 0`). With compaction on, it still would not appear: fresh and packed snow together classify as "mixed". Packed snow can be evaluated directly as an explicit surface state through the unchanged label path, without modelling compaction.
5. **One implementation bug fixed, metadata only.** Under the mixture policy, slush sections were still flagged `unsupported`. This affects 24 eligible 50k routes; no label changes.

**Ready for 10C.6A**, with the label-version items below handed over as explicit decisions.

## 1. Precipitation evaluation fix (10C.4C)

[external_validation_10c4c.py](../scripts/surface/external_validation_10c4c.py):
- `asos_type` tokenizes present weather. Freezing fog and mist are not precipitation.
- `one_site_per_airport` keeps the first RWIS site per airport for the occurrence, phase and daily-total tables.
- `match`, `analyse` and `plots` were rerun.

| Table | Before | After |
|---|---|---|
| Freezing-rain airport hours | 564 (site-hours, incl. freezing fog) | 100 |
| Delivered as snow, ERA5 / GFS / forecast | 71 / 74 / 66 % | 34 / 31 / 31 % |
| Occurrence CSI, ERA5 / GFS / forecast | 0.41 / 0.37 / 0.38 | 0.41 / 0.39 / 0.39 |
| Daily total ratio | 1.7 / 1.6 / 2.3 | 1.8 / 1.8 / 2.5 |
| Surface temperature, states, crossings, events | — | unchanged (only the event label `obs_types` lost spurious "freezing") |

## 2. Condition classification

`surface.classification.classify` marks a store present at 0.01 mm water equivalent. That is 0.1 mm of fresh snow, 0.03 mm of packed snow, 0.011 mm of ice, or 0.01 mm of water.

| Stores present | Condition | Strict μ (all-season, asphalt) | Mixture contacts (50k labels) |
|---|---|---|---|
| none | dry | 0.80 | — |
| water | wet | 0.58 | — |
| fresh | fresh_snow | 0.30 | — |
| packed | packed_snow | 0.24 | — |
| ice | ice | 0.10–0.12 (temperature curve) | — |
| water + fresh or packed | slush | 0.32 | wet 0.58 / snow 0.24–0.30, mean 0.37–0.44 |
| fresh + packed | **mixed** | none | 0.27 |
| water + ice | **mixed** | none | ice / wet, mean 0.34 |
| snow + ice | mixed | none | 0.17–0.21 |

**Correct as implemented and as documented:**
- every combination maps to one condition;
- unknown stores give "unknown";
- the strict lookup refuses "mixed".

**Definitions that matter for accessibility (label version):**
- **Fresh over packed snow is "mixed"** with an equal contact draw, so a fully snow-covered road is never "packed_snow".
- **Wet ice** (ice plus at least 0.01 mm of water) is "mixed", and half of its trials use wet-pavement friction. Physically, wet ice is the lowest-friction state.
  - On the test road it scores 0.52 against 1.00 for dry ice (figure below).
  - In the 50k set, 9,652 routes (6,647 eligible) have at least one wet-ice section.
- **Slush** under `synthetic_mixture` draws wet or fresh-snow contacts, not the slush row.
  - All-season route rate: 0.44 under the mixture against 0.76 with the slush row.
  - Slush is only 0.6 % of 50k sections.

## 3. What the simulator can produce

Explicit 48-hour sequences, run with the 50k parameters and with the default parameters, which use 2 %/h compaction (`reachability.csv`):

| Sequence | 50k parameters | With compaction |
|---|---|---|
| Cold snowfall | dry > fresh_snow | dry > mixed (fresh + packed) |
| Snow, thaw, refreeze | fresh_snow > slush > wet > mixed > ice | mixed > slush > wet > mixed > ice |
| Rain on a cold road | dry > ice > mixed (wet ice while raining) > ice | same |
| Rain then flash freeze | dry > wet > mixed > ice | same |
| Wet snow at −1 °C | dry > mixed (snow + ice) | same |
| Snowfall, then 7 cold days | fresh_snow | mixed; 0.21 cm fresh still left |
| Plowed at 8 h | fresh_snow, 1.2 cm | mixed |
| Plowed and salted / sanded | identical to plowed (salt tracked, no effect) | identical |

**All six conditions are reachable except packed_snow.**
- Pure packed snow needs the fresh store to decay below 0.01 mm by compaction alone.
- That takes 194–376 h for 0.5–20 mm of snow water, and any new snowfall resets it.

## 4. Surface to vehicle connections

Sedan, front-wheel drive, all-season tyres, asphalt, 8 % grade, 30 km/h (`vehicle_sweeps.csv`):

| Input | Friction | Rolling and snow resistance | Clearance | Effect on climbing |
|---|---|---|---|---|
| Fresh snow 1 → 14 cm | 0.30, constant | 0.014 → 0.040 | 130 → 0 mm | max grade 16.6 → 14.0 % |
| Fresh snow 20 / 30 cm | 0.30 | 0.095 / 0.186 (underbody) | −60 / −160 mm | 8.5 % / none |
| Packed snow 1 → 14 cm | 0.24, constant | 0.014 → 0.033 | as fresh | 13.1 → 11.1 % |
| Ice 0.011 → 10 mm | 0.12, constant | 0.012 | 140 mm | 6.0 %, constant |
| Water 0.01 → 3 mm | 0.58, constant | 0.012 | 140 mm | 33.6 %, constant |

**Maintenance** (`maintenance_effects.csv`):
- Plowing 6 cm to 1.2 cm leaves the road "fresh_snow" at μ 0.30, because 20 % of the fresh snow remains.
- It raises the maximum grade by only 1 point and restores 48 mm of clearance.
- Salt is added to a mass store that nothing reads. Sanding does nothing.
- "Unknown" maintenance timing simulates as none.

![Snow depth and the vehicle](figures/surface_audit_10c5d/snow_depth_vehicle.png)

**Label Monte Carlo on one explicit road.** These runs use the 50k settings (`route_runs.csv`):
- synthetic-depth snow resistance;
- the evidence registry;
- equal mixture;
- the typical driver;
- 2,000 trials.

![Route rate by condition](figures/surface_audit_10c5d/route_by_condition.png)

**Connections verified as correct:**
- friction is looked up per condition, tyre and material;
- snow resistance adds to grade and rolling resistance for traction, and helps braking;
- clearance is checked against the total snow depth;
- unknown states and unsupported combinations stay unresolved rather than defaulting.

These match the 10C.4A force-balance verification.

**Missing or questionable connections**, all known label definitions, so changing any of them needs a new label version:

| # | Connection | Current behaviour | Direction of bias |
|---|---|---|---|
| L1 | Wet ice | equal ice / wet contacts | strongly non-conservative |
| L2 | Slush under the mixture | wet / snow contacts; slush row unused | non-conservative |
| L3 | Fresh over packed snow | "mixed", equal contacts | small |
| L4 | Layer thickness to friction | presence only: 0.1 mm of snow or 0.011 mm of ice counts as full cover | conservative for traces |
| L5 | Plow residue | 20 % of fresh snow remains, so friction is never restored | conservative |
| L6 | Salt and sand | no effect on the surface or on friction | conservative |
| L7 | Ice temperature dependence | only for all-season tyres on asphalt | inconsistent across tyres |
| L8 | Compaction | off in 50k, so no packed snow from weather | packed snow only via explicit states |
| L9 | Unpaved winter rows | the evidence registry lacks packed snow on gravel, and ice for winter tyres on gravel | unresolved rows, not wrong labels |

The effective-rolling table (`SYNTHETIC_CRR`) lacks ice on unpaved roads and "mixed". No dataset configuration uses effective rolling, so this reaches no label.

## 5. Bug fixed

`dataset.generation.unsupported_reasons` (new helper; `run_one` uses it).
- **Before:** under `synthetic_mixture`, the strict-lookup failure of a slush section was reported as unsupported, although the labels use its contacts.
- **Fix:** slush is now excluded together with "mixed".
- **Impact:** in the existing 50k metadata, 24 eligible routes carry a spurious `unsupported = True`. Labels, features and quality are unaffected, and the dataset was not regenerated.

## 6. Readiness for Phase 10C.6A (tire and surface friction validation)

| Requirement | Status |
|---|---|
| Stable condition taxonomy and classifier | ready; pinned by tests |
| Every condition, including packed snow, evaluable through the label path | ready, as explicit states (`surface_audit_10c5d.route_runs`) |
| Friction rows with provenance per condition, tyre, material and direction | ready: asphalt complete; unpaved winter rows partial (L9) |
| Precipitation inputs and evaluation | ready; fixed here |
| Decisions that change labels | handed over: L1–L7. Validate first, then change them together in one new label version |

**Recommended order for 10C.6A:**
1. Validate the per-condition μ bands, packed snow and ice first, against the tyre-test literature already cited (VTI, IVSS, Shoop), using explicit states.
2. Decide L1 and L2 from that evidence. They change labels the most.
3. Only then consider L4 to L6 as depth- or treatment-dependent friction.
