# Phase 10C.2.2: Unpaved road friction evidence

Status: research prototype. The new registry rows are literature-anchored scenario values used
in synthetic mode. They are not calibrations for tyre categories, and nothing here was
compared with real driving. The frozen V1 registry (`fixture:phase6a-v1`), the frozen models and
the original datasets are unchanged.

## 1. Starting point

- Every V1 row is a synthetic fixture.
- Unpaved coverage in V1 is limited to:
  - gravel dry, wet and ice for all-season tyres;
  - gravel and dirt fresh snow for four tyre categories.
- 23.7% of the refined pilot (2,372 of 10,000 configurations) is unresolved, mostly because dry
  gravel, compacted and dirt sections have no row for the tyre in question (1,504 of the
  unresolved reasons).
- The simulator needs all three directions (traction, braking, lateral) for a section. One
  missing direction leaves the configuration unresolved.

## 2. Sources read

I read every source below in its original PDF, except where the table says otherwise. Values
derived from a source's printed data are marked as derived.

| Key | Source | Pages | Quantity | Conditions | Used for |
|---|---|---|---|---|---|
| `proctor_parker_2019` | Proctor-Parker & Stopforth, *Experimental skid analysis of a vehicle on a gravel road*, SATC 2019 ([pdf](https://www.satc.org.za/archive19/assets/3b_09.pdf)) | 3–7, Table 1 | Full-stop mean deceleration (drag factor f = v²/254d), ABS on/off; drag sled 0.52 | Dry, well-compacted sandy gravel; VW Polo; ContiPremiumContact 7.7 mm and Goodyear Assurance 2.9 mm; 40/60/80 km/h; one run per cell | Dry `compacted` braking (derived for summer tyres, extrapolated otherwise); `gravel`/`fine_gravel` central and upper (extrapolated) |
| `ibrahim_2013` | Ibrahim & Abdullah, Eng. & Tech. Journal 31(A)10, 2013 ([pdf](https://pdfs.semanticscholar.org/c2e6/988f36ad1169e3dc5e23b3afd7392a45e440.pdf)) | 1863–1865 | Full-stop distance at 100 km/h: 54.1 m (no ABS), 60.2 m (ABS) | Dry level earth road; Hyundai Elantra 2011, 1,350 kg; stock tyres, category not stated | Dry `dirt` braking (extrapolated: tyre category not stated) |
| `noon_1994_via_cenek` | Noon (1994), as reproduced in Cenek, Jamieson & McLarin, Safer Roads Conference ([pdf](https://saferroadsconference.com/wp-content/uploads/2016/05/Peter-Cenek-Frictional-Characteristics-Roadside-Grass-Types.pdf)) | 2, Table 1 | Slide-to-stop locked-wheel average, "gravel and dirt road 0.35" | Handbook value; original not read | Lower bound for loose `gravel`/`fine_gravel` only |
| `ivss_rfe2_2010` | Andersson et al., *Road Friction Estimation part II*, IVSS 2004:17750, Volvo/VTI, 2010 ([pdf](https://fudinfo.trafikverket.se/fudinfoexternwebb/Publikationer/Publikationer_001101_001200/Publikation_001109/IVSS_RFEII_Slutrapport.pdf)) | 18–20, Table 1, Fig. 9 | Reference peak µ, longitudinal and lateral, per tyre type | Winter test-track packed snow and ice; Volvo S80 / SAAB 9-3; winter, studded, summer tyres; speed and temperature not stated | Packed snow and ice on fully covered unpaved roads (extrapolated: substrate) |
| `vti_911a_2001` | Wallman & Åström, VTI meddelande 911A, 2001 ([pdf](https://www.diva-portal.org/smash/get/diva2:673366/FULLTEXT01.pdf)) | 37 | Skiddometer friction number at 17% slip (BV11, SFT) | Road-condition ranges: packed snow 0.20–0.30, black ice 0.15–0.30, wet black ice 0.05–0.10 | Plausibility check only; no row |

Sources I looked at but did not use:

- Lund thesis (Andersson 2006). Its gravel µmax ≈ 0.5–0.6 is a detector level quoted from Wong's
  textbook, not a measurement.
- IVSS BV12 gravel measurements for winter, summer and studded tyres. They exist (Fig. 9), but
  no values are published.
- TRID 677751, a New Zealand study of unsealed-road stopping distances. Its abstract reports
  friction that does not change with speed, but the record timed out and the full text was not
  read.
- FHWA, US DOT, TRB and Transport Canada. I found no unpaved friction measurements from these
  bodies. Their friction reports concern paved skid resistance.

### How each source quantity was treated

- **Skid numbers and fixed-slip numbers** (VTI 911A) are device-specific. They are not
  tyre-category coefficients, so they never set a row.
- **Locked-wheel averages** (Noon) are sliding values. They are used only as a lower bound.
- **Full-stop mean decelerations** (SATC, Ibrahim) include brake build-up time. They are treated
  as braking coefficients that understate peak friction. On gravel, locked wheels stopped
  shorter than ABS (0.61–0.64 against 0.45–0.53 with new tyres), so both regimes bound the
  braking band.
- **SATC check:** the 27 Table 1 runs give a mean drag factor of 0.483, which reproduces the
  paper's reported 0.48. Smooth (illegal) tyres and the 50% deflation runs are excluded from the
  band, because tread depth and pressure are not vehicle parameters here.
- **IVSS reference values** are the only tyre-resolved, direction-resolved winter numbers found.

## 3. Evidence tiers

Every value is assigned to exactly one tier:

- **Measured:** printed in the source as a raw observation. Examples: stopping distances, the
  SATC drag sled 0.52, the IVSS reference µ on test-track snow and ice.
- **Derived:** pure arithmetic on measured data for the same material, condition, direction and
  identified tyre category, within the tested range. Example: f = v²/254d from printed distances.
- **Extrapolated:** any transfer to a direction, tyre category, material, substrate or band
  width that the source did not test.

A registry row takes the tier of its weakest step.

| Material | Condition | Tyres | Direction | lo / c / hi | Tier | Steps outside the evidence |
|---|---|---|---|---|---|---|
| compacted | dry | summer | braking | 0.43 / 0.52 / 0.64 | **derived** | none. SATC Table 1, new and 38% tread runs; c = measured drag sled 0.52; initial speeds 40–80 km/h, and full stops cover 0–80 km/h as averages |
| compacted | dry | all_season | braking | same | extrapolated | tyre (Goodyear Assurance category not stated) |
| dirt | dry | summer, all_season | braking | 0.65 / 0.69 / 0.73 | extrapolated | tyre (Ibrahim: category not stated). Values derived from 54.1 m and 60.2 m stops from 100 km/h |
| gravel, fine_gravel | dry | summer, all_season | braking | 0.35 / 0.52 / 0.64 | extrapolated | material (compacted → loose); lower bound from a secondary handbook value (Noon 0.35); tyre |
| compacted, dirt, gravel, fine_gravel | dry | summer, all_season | traction | = braking | extrapolated | direction (longitudinal symmetry assumed) |
| same | dry | summer, all_season | lateral | braking × [0.8, 0.9, 1.0] | extrapolated | direction (ratio from IVSS dry-asphalt lat/long values) |
| gravel, compacted, fine_gravel, dirt | packed snow | winter / studded_winter / summer | braking, lateral | c = 0.35/0.40, 0.40/0.45, 0.18/0.25 (long/lat); ±30% | extrapolated | substrate (test track → unpaved, full cover only); band convention |
| same | ice | winter | braking, lateral | c = 0.12 / 0.16; ±30% | extrapolated | substrate; band convention |
| same | packed snow, ice | as above | traction | = longitudinal | extrapolated | direction; substrate; band |

Each row's `notes` field names its extrapolation steps. `parameter_source` is
`literature_derived` or `literature_extrapolated`; `source_reference` holds the source keys.
Of the 72 rows, one is derived and 71 are extrapolated.

### Kept unresolved under both policies

These combinations have no evidence, and supporting them would need a further transfer:

- Winter, studded and all-weather tyres on any dry or wet unpaved surface.
- Wet gravel, compacted and dirt. The V1 all-season fixture row for gravel is kept.
- Sand and ground in every condition.
- Fresh snow and slush on compacted and fine gravel.
- Ice with studded, all-weather or all-season tyres, beyond the V1 all-season gravel fixture.
- Packed snow with all-weather or all-season tyres.
- Chains and socks on unpaved surfaces.
- Dry unpaved surfaces above the highest tested initial speed.
- Evidence-only friction mode. All rows have `calibration_status="synthetic"`, so the strict
  mode returns nothing for them.

## 4. Implementation

`src/slopeaware/friction/evidence.py` defines:

- `SOURCES`, the provenance records;
- `unpaved_rows(tiers)`, which builds the literature rows;
- `registry(version)`, which returns one of the registries below.

| Registry | Contents | Use |
|---|---|---|
| `v1` | the frozen fixture tuple, identical object | **production default**, unchanged |
| `unpaved-v2-evidence` | V1 + derived rows only (1 row) | evidence-only policy |
| `unpaved-v2` | V1 − 3 replaced fixture rows (dry gravel, all-season) + 72 rows | experimental extrapolation policy |
| `unpaved-v2-lower` / `-upper` | `unpaved-v2` with each literature row pinned to its bound | sensitivity only |

- `dataset.generation.run_one` reads `cfg.get("friction_registry", "v1")`. No existing config
  sets the key, so fingerprints, the API, the frontend and the frozen models still use V1.
- No vehicle parameter was added.
- A test pins `registry() is REGISTRY` and the `"v1"` default in `run_one`.

## 5. Matched experiments

`scripts/physics/unpaved_friction_experiments.py` works as follows:

1. Rebuilds the refined pilot plan from the cached screening. The run aborts unless every
   simulation seed equals the saved manifest.
2. Selects the 3,312 of 10,000 configurations that touch an unpaved section or were not eligible.
   No new row applies to any other configuration.
3. Reruns them under each registry with identical seeds.
4. Reruns the 256 newly resolved configurations at the lower and upper bounds.
5. Replays the Phase 10A Vermont routes offline.

Runtime and outputs:

- 150 s per registry on 6 workers; 8 min in total, plus 4 min for the evidence-only pass.
- Outputs are in `data/experiments/unpaved_friction/`: `summary.json`, `pilot_runs.csv`,
  `vermont_runs.csv` and `evidence_rows.csv`.
- No test split exists in the refined pilot, and large_v1 test labels were not touched.

**Reproduction.** Rerunning V1 matches the stored pilot exactly on all 3,312 configurations:
quality 100%, maximum rate difference 0.0.

### Eligibility by policy (all 10,000 configurations)

| Policy | Eligible | Partial | Unresolved | Unresolved share | Recovered of the 2,372 V1-unresolved | Lost |
|---|---|---|---|---|---|---|
| V1 (production) | 7,207 | 418 | 2,372 | 23.7% | – | – |
| Evidence-only (`unpaved-v2-evidence`) | 7,207 | 418 | 2,372 | 23.7% | **0 (0.0%)** | 0 |
| Experimental extrapolation (`unpaved-v2`) | 7,428 | 453 | 2,116 | 21.2% | **256 (10.8%)**: 152 eligible, 104 partial | 0 |

Three configurations failed under every registry (the known lanes=0 windows).

**Evidence-only gives no gain.** It is identical to V1 in every quality and every rate, for
this reason:

- The only extrapolation-free row is dry compacted braking for summer tyres.
- The simulator needs a traction and a lateral coefficient for every section.
- No unpaved traction or lateral measurement was found.

**Every gain depends on extrapolation.** All 256 recovered configurations rely on at least one
extrapolated step:

- 172 use winter tyres on ice, mixed or packed-snow sections. They depend on the transfer from
  test-track snow and ice to unpaved roads.
- 84 use all-season or summer tyres on dry sections. They depend on the transfers of traction
  and lateral friction from braking.
- Some of the 84 also depend on the transfers to loose gravel and to tyre categories.

### Coverage by material and tyre (affected configurations, unresolved count)

| Material | n | V1 | Evidence-only | Extrapolation |
|---|---|---|---|---|
| gravel | 1,354 | 746 | 746 | 689 |
| dirt | 471 | 349 | 349 | 287 |
| asphalt_dirt | 385 | 303 | 303 | 250 |
| compacted | 350 | 350 | 350 | 304 |
| asphalt_gravel | 336 | 270 | 270 | 251 |
| asphalt (unpaved pieces or devices) | 267 | 205 | 205 | 187 |
| ground | 105 | 105 | 105 | 105 |
| fine_gravel | 25 | 25 | 25 | 24 |
| sand | 16 | 16 | 16 | 16 |

| Tyre | V1 | Extrapolation |
|---|---|---|
| winter | 697 | 525 |
| all_season | 392 | 315 |
| summer | 29 | 22 |
| all_weather | 627 | 627 |
| studded_winter | 627 | 627 |

Real and synthetic sources fell by similar amounts: 1,205 → 1,082 and 1,167 → 1,034.

**Remaining reasons** (unresolved configurations, extrapolation policy):

| Reason | Configurations (V1 count in brackets) |
|---|---|
| dry, unsupported combination | 1,323 (1,516) |
| unsupported dominant contact | 705 (838) |
| ice | 420 (626) |
| wet | 146 (146) |
| fresh snow | 96 (96) |
| devices | 69 (69) |
| slush | 4 (4) |

The largest remaining block is all-weather and studded tyres on dry unpaved surfaces. The IVSS
BV12 gravel measurements for these tyres exist but are unpublished. Obtaining them from VTI
would address it directly, without extrapolating.

### Exceedance changes and mixed surfaces

- 937 configurations were resolved under both V1 and the extrapolation policy. 101 of them
  changed.
- Mean route exceedance over all 937 rose from 0.344 to 0.377. Among the 101 that changed, the
  mean absolute change was 0.31.
- **95 of the 101 contain mixed-contact sections, and 89 were "partial" under V1.**
  - In V1, Monte Carlo trials that drew an unsupported contact (e.g. ice with winter tyres on
    gravel) were not evaluable. The reported rate was therefore conditional on drawing a
    supported contact.
  - The extrapolation policy supplies low ice and snow coefficients for those trials, and the
    rate rises.
  - So this change mostly removes a conditioning bias from V1. It is not a new physical effect,
    and it inherits all the uncertainty of the substrate extrapolation.
- 6 configurations changed only because the dry all-season gravel fixture was replaced. Their
  mean change was +0.02, range −0.08 to +0.12.
- "Unsupported dominant contact" rows fell from 1,250 to 1,152 in total, and from 838 to 705
  among the unresolved. Of the 1,505 configurations with a mixed section, 839 remain unresolved
  under the extrapolation policy.

### Sensitivity to friction uncertainty

All 256 newly resolved configurations were rerun with every literature row pinned to its lower
or upper bound, on the same seeds.

| Run | Mean route exceedance |
|---|---|
| Lower bound | 0.664 |
| Central (sampled band) | 0.577 |
| Upper bound | 0.481 |

- The mean lower-minus-upper spread is 0.18. It exceeds 0.1 in 21% of configurations.
- Ordering was monotone (lower bound ≥ upper bound) in 100% of configurations.
- 73% of the newly resolved configurations show some exceedance. They are dominated by ice
  and mixed winter cases.
- The band width therefore matters as much as the change from V1 to v2. The ±30% snow and ice
  band is a convention, not a measured dispersion.

### Lincoln Gap and rural Vermont (Phase 10A replay, 7 vehicles, 1,000 trials, identical seeds)

| Route | Window–maintenance pairs (with unpaved) | Resolved V1 | Evidence-only | Extrapolation | Unpaved runs resolved (V1 → extrapolation) |
|---|---|---|---|---|---|
| Lincoln Gap | 40 (15, compacted, mean share 69%) | 35.7% | 35.7% | 39.3% | 0 → 10 of 105 |
| App Gap | 35 (0) | 71.4% | 71.4% | 71.4% | – |
| Stowe | 35 (0) | 61.2% | 61.2% | 61.2% | – |

- Every Lincoln Gap unpaved run has mixed-contact sections, and a third also have wet
  sections.
- The 10 recovered runs are winter tyres without devices on mixed sections. The extrapolation
  policy now supplies their ice and packed-snow contacts, so they depend on the substrate
  extrapolation.
- Every other Lincoln Gap unpaved run remains unresolved:
  - wet compacted has no row;
  - summer, all-season, all-weather and studded tyres have no ice contact;
  - devices are unsupported.
- Lincoln Gap's mean simulated exceedance rose from 0.36 to 0.42, because the newly resolved
  runs are high-exceedance cases.
- App Gap and Stowe have no unpaved sections and are unchanged.
- Context: the unpaved section of Lincoln Gap Road is normally closed to through traffic in
  winter. This is an external fact and was not checked by the replay.

## 6. Conclusions and limitations

**Policy.** Production stays on V1. `unpaved-v2` is an experimental extrapolation policy and
must be labelled as such wherever it is used. Its coefficients are not validated physical
parameters.

**Evidence.**
- The published, readable evidence for unpaved friction is thin. It amounts to:
  - two single-site braking studies on dry surfaces, with one or two non-winter tyres each;
  - handbook values;
  - winter test-track measurements without unpaved substrates.
- No traction or lateral measurement on an unpaved surface was found.

**Gains.**
- The evidence-only policy recovers 0% of the unresolved population.
- The extrapolation policy recovers 10.8% (unresolved share 23.7% → 21.2%), all of it through
  extrapolation.

**Effect on V1 rates.** The largest effect is on configurations V1 already resolved through mixed
contacts. Their V1 rates were conditional on supported draws, and they move by about 0.3 when the
missing contacts are supplied.

**Unread sources.** The New Zealand unsealed-road study (TRID 677751) and the original
Noon/Wong tables were not read. Values attributed to them are secondary and are used only as
bounds or context.

**Next steps (not done here).**
- Request the VTI BV12 gravel data, which covers winter, studded and summer tyres.
- Read the full NZ unsealed-road report.
- Add a measured lateral or traction source for dry gravel before considering any change to the
  production registry.
