# Phase 10C.6D: final physics and dataset readiness

Experimental and not used by production, the app or any existing dataset.

Every simulator number here is model output from synthetic scenarios, not an observation. Labels are synthetic constraint-exceedance rates, not accident probabilities or validated safety recommendations.

Not done: production defaults, frozen artifacts (`artifacts/releases/v1.0`, `artifacts/models`), existing datasets and reserved test data are unchanged. No ML model was retrained. The 100k dataset was not generated. Only train and validation rows and windows were used.

## 1. Summary

**Configuration.** `phys-exp2` fixes the 10C.6C blockers without new physics research. It is phys-exp1 plus:
- `ice-exp1.1`: all-season and all-weather ice levels from paired same-session ratios to winter tyres;
- `snow-exp2`: fresh-snow density scenarios at constant snow water equivalent;
- `map-exp1`: labelled material mappings, kept apart from measured rows;
- `sig-exp1`: traffic signals as potential stops in the label only.

It has its own versioned generator (`igen-1`) and feature version `7D`. phys-exp1, production defaults and the live default are unchanged.

**Pilot.** A stratified 4,077-configuration subset of the 50k plan. The rows are identical to the 50k rows (0 differ). Weights restore the 50k population.

| | v2 (50k) | phys-exp1 (10C.6C) | phys-exp2 |
|---|---|---|---|
| eligible | 72.8 % | 75.9 % | **95.6 %** |
| unresolved | 22.7 % | 19.0 % | 3.6 % |
| mean route rate, eligible | 0.343 | 0.441 | 0.457 |

Paired against phys-exp1 on routes eligible in both, phys-exp2 changes the rate by **+0.015** (95 % CI 0.010–0.020). Almost all of that comes from ice-exp1.1 (+0.016). Material mapping adds **+20 points of eligibility** and leaves the already-eligible labels unchanged (+0.0001).

**Each blocker:**
1. **Tyres.** All-weather and all-season no longer beat winter tyres on ice (controlled ice cells: 54 → 0). On pilot ice routes:
   - winter 0.560, summer 0.579, all-weather 0.657, all-season 0.658, studded 0.423;
   - phys-exp1 had all-weather 0.581 against winter 0.540.

   No ranking was imposed. All-season and all-weather now fall slightly below summer, inside overlapping bands; this is stated, not fixed (Section 2).
2. **Materials.** Driveway eligibility goes from 54 % to 94 %, private 45 → 96 %, unpaved 21 → 93 %, gravel 39 → 95 %, mountain access 64 → 96 %. 21 % of configurations use a mapped row, and every one is tagged. Wet unpaved, sand and paving stones stay unsupported.
3. **Snow density.** Enters drag, sinkage and the evidence domain. At constant SWE the linear drag does not change, so labels barely move (+0.0001). Light snow lowers the eligibility of light-snow routes by 4.6 points, because trials pass the evidence domain and become unknown.
4. **Consistency.**
   - One ownership rule for training and live (live default unchanged).
   - Signal positions recovered for every interior signal.
   - Signals raise the rate on signal routes by +0.038 (+0.060 where a signal stopped the vehicle; 380 routes).
   - 7D adds fresh/packed depth and signal features. All 108 7C columns equal the 50k's in every pilot row.
5. **Readiness.** 26.6 configurations/s on 7 workers, 2.3 GiB peak, 23 MB of tables per 4k rows. **100k ≈ 1.1–1.5 h and about 2 GiB with batch checkpoints.**

**Ready to generate the 100k**, after two decisions that are not physics (Section 9):
1. whether to switch on snow compaction in both reconstructions, without which the packed-snow store and feature are always 0;
2. whether to accept the summer ≈ all-season ice overlap as stated.

## 2. Tyre consistency on ice (`ice-exp1.1`)

**Problem (10C.6C).** ice-exp1 recalibrated winter (0.19 → 0.117) and summer from absolute cold-ice decelerations, but left all-season (0.13) and all-weather (0.15) at their v2 levels. Both then sat above winter, so all-weather beat studless winter tyres on ice in 54 of 320 controlled ice cells by more than 0.02.

**Method: paired ratios, not a ranking.** Absolute decelerations from different sessions are not comparable (ice temperature, polish, vehicle, ABS). Only same-session comparisons are used: for each test, the all-season or all-weather stopping performance relative to a winter tyre in the same test. ice-exp1.1 sets:
- central = ice-exp1 winter central (0.117) × the median paired ratio;
- band = winter × the lowest and highest ratio, at least ±30 %;
- where qualitative sources report parity with winter (all-weather), the upper end reaches the winter central.

Nothing else is changed: summer, winter and studded keep their ice-exp1 values. Chains and socks keep their v2 ratio to the all-season row, so they move with it.

| Category | Paired same-session ratio to winter (decel.) | Source [type] |
|---|---|---|
| all-season | 0.78 | JAF 2017 ice slab, vs studless [full] |
| all-season | 0.73–0.98 (mid 0.84) | Vi Bilägare, vs Nordic and central-European winter [snippet] |
| all-season | 0.61–0.84 (mid 0.71) | Tire Rack 2026, 12 mph [snippet] |
| all-season | 0.65 | Tire Rack 2012, Civic [snippet] |
| all-season | 0.53 | Tire Rack 2008 [snippet] |
| all-season | 0.60 | Consumer Reports rink, vs best winter [snippet] |
| all-season | 0.33 | Tekniikan Maailma 2008 via VTT, CE all-season vs Nordic [secondary] |
| all-weather | 0.67–0.90 (mid 0.78) | Tire Rack 2026, 12 mph, studless references [snippet] |
| all-weather | 0.50 | Tyre Reviews 2024 Nordic test, vs best [snippet] |
| all-weather | parity (no numbers) | Eddie SAE 940724 "very similar" [abstract]; Tyre Reviews 2024 SUV and 2026 Michelin tests [snippet] |

Asphalt ice braking (central, band):

| Tyre | v2 | ice-exp1 | ice-exp1.1 |
|---|---|---|---|
| summer | 0.09 | 0.099 (0.069–0.18) | unchanged |
| all-season | 0.13 | 0.13 (v2) | **0.076 (0.039–0.115)** |
| all-weather | 0.15 | 0.15 (v2) | **0.075 (0.052–0.117)** |
| winter | 0.19 | 0.117 (0.082–0.20) | unchanged |
| studded | 0.24 | 0.201 | unchanged |
| all-season + chains | 0.22 | 0.22 | 0.129 (0.090–0.167) |
| all-season + socks | 0.14 | 0.14 | 0.082 (0.057–0.106) |

The scaled device rows agree with the device evidence that ice-exp1 left unused: non-metal chain 0.107 g (JAF 2017) and steel chains 0.12–0.18 (Martin & Schaefer SAE 960657, [secondary]); sock on a summer tyre about 1.06× summer (JAF) and on a winter tyre 0.70× winter (Stiftung Warentest 2003).

**Controlled check** (`tyre_controlled.csv`; 8 vehicles × 7 tyres × 7 surfaces × 10 grade/stop/curve cases, 400 trials, phys-exp1 against phys-exp1 with ice-exp1.1):

| Ice cells (320 per tyre pair) | phys-exp1 | phys-exp1 + ice-exp1.1 |
|---|---|---|
| all-weather better than winter by > 0.02 | 54 | **0** |
| all-season better than winter by > 0.02 | 8 | **0** |
| all-season worse than summer by > 0.02 | 3 | 72 |

Mean route exceedance on cold ice (−10 °C): winter 0.665, all-weather 0.646 → 0.815, all-season 0.705 → 0.830, summer 0.718. Non-ice surfaces are identical.

**What remains unresolved.** All-season (0.076) and all-weather (0.075) now sit slightly below summer (0.099), which is not an evidence-backed ranking:
- the bands overlap widely (summer 0.069–0.18, all-season 0.039–0.115);
- the only paired summer source, JAF 2017, puts summer at 0.75× studless, about the same as all-season (0.78×);
- summer comes from three absolute points (TÜV 2001 indoor ice 0.087–0.099, Eddie 0.18), while all-season comes from paired ratios. Several of those ratios are against the *best* winter tyre in a consumer test, which biases them low.

No ranking was imposed. Before the 100k run, either accept this (within-band) or treat summer through the same paired-ratio route. JAF alone gives 0.75 × 0.117 = 0.088; TÜV traction gives 0.63–0.72 × winter. That still leaves summer at or above all-season, so no available evidence removes it cleanly. Section 9 lists it as a stated limitation.

Assumption to state: the near-freezing ratios are taken to hold at the cold-ice level. Vi Bilägare 2010 suggests the gap between categories grows as the ice warms.

## 3. Road material coverage (`map-exp1`)

**Coverage before** (`unpaved-v2-evidence`, the 50k registry). Asphalt covers every condition and tyre. Compacted has only dry summer and all-season rows, dirt only fresh snow, and gravel dry, wet and ice for all-season only, plus fresh snow. Concrete, ground, fine gravel, sand and paving stones have no rows. In the 50k:
- compacted, concrete, fine_gravel, ground, paving_stones and sand were 0 % eligible;
- dirt was 16.5 % eligible and gravel 37.5 %.

**Mapping, kept apart from direct rows.** `slopeaware.experimental.material_map` adds rows only for combinations the registry lacks. A measured or v1 row is never replaced (tested). Every added row has:
- `parameter_source = "mapped_<kind>"`;
- `source_reference` naming the row it came from;
- a note beginning `ASSUMPTION (<kind>)`;
- calibration status `synthetic`.

Each section records which kinds its lookup used, and the dataset stores `mapped_distance_ratio` and `mapped_kinds` per configuration.

| Kind | Rows | Basis | Assumption flagged |
|---|---|---|---|
| `cover` | snow, slush and ice on gravel, compacted, fine gravel, dirt and ground ← asphalt row of the same tyre, device, direction | IVSS RFE2 2010 reference values are given by surface condition, not substrate | continuous cover; the substrate does not change the contact |
| `tyre_transfer` | dry gravel, compacted, fine gravel, dirt, ground for every tyre ← measured dry unpaved bands | full-stop tests (Proctor & Parker 2019, Ibrahim 2013, Noon 1994 via Cenek) do not identify the tyre category | traction = braking; lateral = braking × 0.8–1.0 |
| `equivalent` | ground → dirt | OSM: surface=ground is the natural soil surface | ground taken as dirt |
| `paved` | concrete ← asphalt (all conditions) | dry peak 0.8–0.9 for both; wet concrete 0.8 vs asphalt 0.5–0.7 (Wong 2008 [secondary]) | conservative on wet |

**Left unsupported, with a reason:**
- wet unpaved: no measurements;
- dry unpaved with chains or socks: no measurements;
- sand: no vehicle friction or resistance evidence;
- paving stones: no evidence, and their wet behaviour differs from asphalt.

None of these is silently substituted. A route that uses them stays partial or unresolved, as before.

Coverage after (`material_coverage.csv`; 21 tyre × device × direction combinations per cell):

| Material | dry | wet | fresh snow | packed snow | slush | ice |
|---|---|---|---|---|---|---|
| asphalt | 15 direct | 15 direct | 21 direct | 21 direct | 21 direct | 21 direct |
| concrete | 15 mapped | 15 mapped | 21 mapped | 21 mapped | 21 mapped | 21 mapped |
| compacted | 1 lit. + 14 mapped | none | 21 mapped | 21 mapped | 21 mapped | 21 mapped |
| gravel | 3 v1 + 12 mapped | 3 v1 | 12 v1 + 9 mapped | 21 mapped | 21 mapped | 3 v1 + 18 mapped |
| fine gravel, ground | 15 mapped | none | 21 mapped | 21 mapped | 21 mapped | 21 mapped |
| dirt | 15 mapped | none | 12 v1 + 9 mapped | 21 mapped | 21 mapped | 21 mapped |
| sand, paving stones | none | none | none | none | none | none |

On dry and wet roads, the 6 device combinations are unsupported everywhere, asphalt included (v1).

**Pilot effect** (weighted, `by_group.csv`):

| Material | v2 eligible | phys-exp1 | phys-exp2 |
|---|---|---|---|
| asphalt | 96 % | 97 % | 98 % |
| gravel | 39 % | 40 % | 91 % |
| dirt | 13 % | 15 % | 93 % |
| compacted | 0 % | 11 % | 89 % |
| ground | 0 % | 0 % | 96 % |
| asphalt_dirt / asphalt_gravel | 19 % / 42 % | 56 % / 67 % | 86 % / 96 % |
| concrete, fine gravel | 0 % (16 rows) | 0 % | 100 % |
| sand | 0 % (2 rows) | 0 % | 0 % |

- 21 % of weighted configurations use at least one mapped row (mean mapped share of the route 0.76 when used). By kind: tyre transfer 12 %, cover 11 %, ground equivalence 0.9 %, concrete 0.5 %.
- On routes eligible both with and without mapping, labels do not change (+0.0001). So the mapping only extends coverage; it does not move existing labels.
- Remaining unsupported reasons (phys-exp2, weighted): wet traction (wet unpaved) 6.1 %, fresh-snow traction 1.2 %, dry traction (devices on dry roads) 0.6 %, dominant contact 0.5 %.

## 4. Snow density (`snow-exp2`)

**Scenarios.** Each configuration draws one fresh-snow density class from its simulation seed:

| Class | kg/m³ | Prior weight | Evidence |
|---|---|---|---|
| light | 60–100 | 0.35 | new snowfall: Judson & Doesken 2000 site means 72–103, Helfricht 2018 event means 70–110 |
| typical | 100–150 | 0.40 | settled new snow; CRREL drag sets 110–230 |
| dense | 150–300 | 0.25 | lightly compacted 150–250 (JSSI); top of the snow-exp1 domain (300) |
| packed | 430–490 | (packed store) | road-packed snow, mean 460; drag constant and density-independent (snow-exp1, CRREL R = 0 at ≥ 550) |

The prior weights are an assumption. The ranges are evidence-based. Draws are deterministic, and the class and value are stored as `snow_density_class` and `snow_density_kg_m3`.

**How density enters.** The surface model's snow water equivalent (SWE) is kept, and the loose depth becomes SWE / density. Density then changes:
- the drag k·h·ρ/100, which is constant in the linear range, as it should be;
- the tyre sinkage z = h(1 − ρ/ρ_f);
- the NRMM multipliers (density ≥ 150 vs < 150);
- underbody contact;
- the evidence-domain edge (depth ≤ 37 cm, density ≤ 300 kg/m³).

No settling, metamorphism or wind packing is modelled.

`density_table.csv` (drag lower bound per unit weight, sedan, clearance 140 mm):

| SWE | 60 | 80 | 100 | 125 | 150 | 200 | 300 kg/m³ |
|---|---|---|---|---|---|---|---|
| 10 mm | 0.022 | 0.018 | 0.018 | 0.018 | 0.018 | 0.018 | 0.018 |
| 20 mm | 0.041* | 0.043 | 0.043 | 0.036 | 0.036 | 0.036 | 0.036 |
| 30 mm | 0.041* | 0.057 | 0.065 | 0.065 | 0.054 | 0.054 | 0.054 |

\* Light snow is deeper than the 37 cm domain at this SWE. The value is the domain-edge lower bound, and the trial is unknown unless that bound already fails. The drop at 150 kg/m³ is the NRMM multiplier step, a known property of the snow-exp1 rules.

**Live inference.** Density is not observed live, and the ML model gets no density feature. Training labels are therefore marginal over the class prior, which is the right target when density is unknown. If a physics-mode live estimate is wanted, it can fan out over the three classes as it does over maintenance scenarios (`density_draw` is deterministic per seed).

**Pilot effect** (snow-exp2 alone against phys-exp1):
- class shares light 40 %, typical 37 %, dense 23 %;
- mean rate change on snow routes: light +0.003, typical −0.001, dense −0.003;
- overall +0.0001 (CI −0.0001 to 0.0004).

Density matters little at this level for two reasons. Drag depends on SWE in the linear range, and drag is rarely the deciding constraint in the pilot's snow depths. Light snow does lower the eligibility of light-snow routes by 4.6 points: deeper loose snow passes the 37 cm evidence domain, so trials become unknown rather than silently in range. This is the intended behaviour.

**Packed snow is structurally absent.** The dataset path (`generation.initial_states`) and live reconstruction (`surface.reconstruction.TRAINING`) both run with `hourly_compaction_fraction = 0`, the v1.0 training convention. The packed store therefore never fills, in the pilot or live. The new packed-depth feature is consistent between training and live, but it is always 0. Making it informative means switching on compaction in **both** reconstructions (a new reconstruction version). That is a production-default change, so it was not made here; it is a decision for Section 9.

## 5. Training and live-inference consistency

### 5.1 Private roads and driveways (`roads/access.py`)

Training (real windows) marks a way private when `access` is private, no or customers, when `service=driveway`, or when `highway=track`. Live inference took ownership from the VTrans responsibility only. An OSM driveway without a VTrans centreline was therefore `private` in training but `unknown` live, and `private_ratio` is a deployment feature.

- `osm_private(tags, highway)` is now the single rule. `dataset.real_roads.describe` uses it, and the output is identical (tested over 28 tag and highway combinations).
- Live, `access.ownership(row, policy)` serves both `pipeline.model._interval` and `route_attributes.surface_profile`:
  - `"vtrans"` (default, unchanged) is what the frozen v1.0 model is deployed with;
  - `"osm"` is the training rule, and a test checks that it equals the dataset classification.
- Switch `OWNERSHIP_POLICY` to `"osm"` together with the first model trained on the new dataset. Switching it under v1.0 would change that model's live inputs.
- Maintenance responsibility still comes from VTrans.

### 5.2 Traffic signals as potential stops (`experimental/signals.py`, `sig-exp1`)

Real windows stored only a count of signals.

**Recovering positions.** Signal positions were recovered from the OSM extracts (`signal_positions.json`): signal nodes within 3 m of the window polyline, projected to distance.
- 306 windows (306 distinct geometries) have signals; 249 match their stored count exactly.
- The other 57 are short by exactly the signals at a window end (56 of 58). Those are excluded, as stop signs are (positions strictly inside the route).
- Every interior signal was recovered.
- 269 geometries keep at least one interior signal. In the 50k plan, 1,068 of 25,500 real rows (4.2 %) have one.

The sidecar is keyed by geometry hash. Window ids repeat across the four window folders (6,607 windows, 6,176 ids), so an id-keyed lookup attached signals to the wrong window in a first pilot run, which was discarded and re-run.

**Label.** Each signal is a stop with probability 0.5 per configuration (an assumption: no phase timing data). The draw comes from the simulation seed and is stored as `active_signal_stops`.
- Only the label simulation sees these stops.
- Features, local features and kinematics keep the stop-sign surface, because live inference cannot know the phase.

**Live.** `Window.info["signal_positions_m"]` is added, using the same interior rule.

**Effect.**
- The stratified pilot holds only 36 configurations with an interior signal: change −0.038, CI −0.13 to +0.03, too few to read.
- A targeted check on 400 train/validation 50k rows with signals (`signal_check.json`; phys-exp1 against +sig, 380 eligible in both):
  - mean change **+0.038**, and +0.060 where at least one signal stopped the vehicle (64 % of rows);
  - 30 routes rise and 16 fall by more than 0.02.
  - The falls are routes where the stop lowers speed before a following curve or descent, which is the known driver-model effect.
- A 100k dataset should oversample signal routes (4 % of real rows) if signals are to be learned.

### 5.3 Fresh and packed snow export, feature version 7D

`feature_version = "7D"` is 7C (108 columns) plus 4:
- `estimated_fresh_snow_depth_cm` and `estimated_packed_snow_depth_cm`, which sum to `estimated_snow_depth_cm`;
- `traffic_signal_count`;
- `max_uphill_grade_at_signal_pct`.

`dataset.features.extract_7d` is the one extractor for training and live. The four names are registered in the deployment allowlist. `SCHEMA` (88) and `FULL_SCHEMA` (108) are unchanged.

### 5.4 Availability of every proposed feature at inference

| Feature group | Training source | Live source | Available live |
|---|---|---|---|
| 88 v1.0 inputs, 20 spatial 7C | `dataset.features.extract` | same function on live windows | yes (unchanged; tested by `test_window_features_equal_the_training_extractor`) |
| `estimated_fresh_snow_depth_cm`, `estimated_packed_snow_depth_cm` | surface reconstruction per interval | live reconstruction, same parameters | yes. Packed is always 0 in both (no compaction) |
| `traffic_signal_count`, `max_uphill_grade_at_signal_pct` | `signal_positions` (OSM sidecar) | `Window.info["signal_positions_m"]` from OSM controls | yes; NaN grade when there is no signal |
| vehicle categories, speed | plan row | user input | yes |
| `vehicle_mass_kg`, `ground_clearance_mm` | NaN unless reported | NaN unless reported | as before |
| snow density class, active signals, mapped share, module names | metadata only | not observed | **not features**, by design |

Checks:
- In the pilot, all 108 7C columns equal the 50k features in all 4,077 rows.
- `traffic_signal_count` matches the stored positions in every row, and fresh + packed equals total depth exactly.
- `tests/test_dataset_readiness_10c6d.py` runs the offline live pipeline (FakeClient) and checks that `extract_7d` returns all 112 columns for every window and scenario.

## 6. Versioned integrated generator (`dataset/integrated_generation.py`, `igen-1`)

- **Config.** `configs/experimental/dataset_phys_exp2_pilot.json` contains the base config, physics, feature version, signal sidecar, screening caches and an optional subset. Unknown keys are rejected.
- **Plan.** The production expandable plan of the base config is used. The dataset name and seeds are kept, so every row equals the 50k row with the same id: 0 of 4,077 differ (checked).
- **Subset (pilots).** A deterministic quota per (road stratum, environment stratum) cell, with priority strata first. Each row carries `pilot_weight` = cell size / kept.
- **Screening.** The production screening runs. Its cache is reused from the 20k and 50k folders, read-only, so identical rows give identical decisions.
- **Signals.** `signal_positions` is set per row: real windows from the sidecar; synthetic roads have none.
- **Run.** `integrated.run_one` runs per row in a spawn process pool, with batch checkpoints that are fingerprinted, checksummed and resumable. The production writer is used, with the integrated metadata columns added.
- **Manifest.** Records the fingerprint, plan hash, generator version, git commit and dirty flag, plus per-run timing and memory.
- **Reproducibility.** The fingerprint covers everything that defines a row (not paths or batch size). A changed plan or configuration in an existing folder is refused.

`phys-exp2` = label rules v3-exp1, dyn-exp1, ice-exp1.1, snow-exp2, snow traction v2, map-exp1, sig-exp1. phys-exp1 is unchanged.

## 7. Pilot (4,077 configurations)

**Design.**
- Quota of 35 per (road stratum, environment stratum) cell for 9 priority strata, and 12 for the rest:
  - priority strata: mountain_access, hairpin, climb, long_climb, driveway, private, unpaved, gravel, uphill_stop;
  - result: 4,077 rows (3,688 train, 389 validation), weights = cell size / kept.
- The generator wrote the phys-exp2 dataset (`pilot/`).
- The same rows were re-run under phys-exp1 and under phys-exp1 with each single change (`compare_runs.csv`).
- v2 labels and quality are the stored 50k values.

**Comparison with Phase 10C.6C.** On this sample, phys-exp1 against v2 gives:
- rate +0.077 (CI 0.064–0.091), against +0.062 in 10C.6C;
- eligibility 72.8 → 75.9 %, against 73.9 → 77.2 %.

The 10C.6C results reproduce within sampling differences.

| Change alone vs phys-exp1 | Eligible share | Rate (both eligible) | 95 % CI | Routes changed > 0.05 |
|---|---|---|---|---|
| ice-exp1.1 | +0.1 pt | **+0.016** | 0.011–0.020 | 4.6 % |
| snow-exp2 | −0.3 pt | +0.0001 | −0.0001–0.0004 | 0.1 % |
| map-exp1 | **+20.0 pt** | +0.0001 | 0.000–0.0005 | 0.1 % |
| sig-exp1 | 0 | −0.001 | −0.004–0.001 | 0.5 % |
| phys-exp2 (all) | **+19.7 pt** | **+0.015** | 0.010–0.020 | 5.3 % |

**Eligibility by road stratum** (`eligibility_strata.png`): every stratum is at or above 90 % (residential 90 %, rural 91 %, driveway 94 %). The previous floor was unpaved at 21 %.

**Label distribution** (phys-exp2, weighted):
- ineligible 4.4 %, none 35.9 %, low 2.8 %, moderate 13.5 %, high 13.2 %, severe 30.2 %;
- phys-exp1: ineligible 24.1 %, severe 23.1 %.

Rates are bimodal: 41 % of eligible routes are below 0.1 and 32 % are at or above 0.9. Mean rate: train 0.449, validation 0.534. The splits differ in stratum and region composition, so evaluate per split and with weights.

**Ice routes by tyre** (mean rate):

| Tyre | v2 | phys-exp1 | phys-exp2 |
|---|---|---|---|
| studded | 0.304 | 0.453 | 0.423 |
| winter | 0.282 | 0.540 | 0.560 |
| summer | 0.423 | 0.571 | 0.579 |
| all-weather | 0.393 | **0.581** | 0.657 |
| all-season | 0.428 | 0.606 | 0.658 |

## 8. Runtime, memory and storage

| | Pilot (4,077) | 100k estimate |
|---|---|---|
| Throughput | 26.6 configurations/s on 7 workers (0.24 s CPU each; production 50k: 22.5/s on 6 workers, the same per worker) | ≈ 63 min of Monte Carlo, plus screening of new rows; **≈ 1.1–1.5 h** |
| Plan build | 22 s (screening served from cache) | a few minutes; new rows need screening |
| Peak memory | worker tree 2.26 GiB, parent 0.53 GiB | worker tree ≈ 2.3 GiB; parent ≈ 1.5 GiB (50k parent 0.75 GiB) |
| Storage | 94 MB (71 MB batch checkpoints, 23 MB tables) | ≈ 0.55 GB tables, ≈ 2.2 GiB with checkpoints (50k folder: 812 MB) |
| Failures | 0 | — |

The pilot mix over-weights unpaved and priority strata, so the per-row time may differ slightly for the 100k mix. The 50k per-worker rate is the same.

## 9. Readiness for the 100k dataset

**Decisions recorded after review (2026-12-27):** automatic snow compaction stays disabled, so packed depth remains 0 in training and live. The current tyre coefficients (ice-exp1.1) are kept, with the summer / all-season overlap documented as uncertainty. The 100k generation is paused.

**Verdict: ready**, with phys-exp2, `igen-1` and feature version 7D. The three 10C.6C blockers are resolved or explicitly bounded. The generator is reproducible: it rebuilds the 50k rows exactly, checkpoints, and refuses a changed configuration.

**Decisions before running (not physics research):**

| # | Decision | Options |
|---|---|---|
| 1 | Packed snow is never produced (compaction off in both reconstructions) | (a) accept, and drop or ignore the packed feature; (b) turn on compaction in a new reconstruction version used by both training and live (changes v1.0 live inputs, so only with a new model) |
| 2 | All-season / all-weather slightly below summer on ice (overlapping bands) | (a) accept and state it; (b) derive summer by paired ratio too (≈ 0.088, still above all-season) |
| 3 | Live ownership policy | switch `OWNERSHIP_POLICY` to `"osm"` when a model trained on this dataset is deployed |
| 4 | Sampling | grow train via the expandable plan; oversample signal routes (4 % of real rows), unpaved with wet conditions (still unsupported) and deep snow |

**Remaining unsupported conditions** (stay ineligible or partial, never silently substituted):
- wet unpaved roads (6.1 % of weighted configurations have wet unpaved traction unsupported);
- traction devices on dry roads;
- sand and paving stones;
- loose snow deeper than 37 cm or denser than 300 kg/m³ (lower bound only);
- snow beyond 14 cm past ground clearance.

**What the 100k must store:** module names, `physics`, density class and value, active signal stops, mapped share and kinds, pilot weight (when sampled), and the manifest fingerprint and commit. The generator already writes all of these.

## 10. Limitations

- Every label is synthetic. ice-exp1.1 ratios are partly from search snippets of consumer tests ([snippet]) that could not be fetched in full, and several are relative to the best winter tyre in a test.
- Mapped rows are assumptions, not measurements. Cover rows assume continuous snow or ice over the substrate. Tyre transfer assumes the measured dry unpaved values hold for every tyre category.
- Density priors are assumed weights over evidence-based ranges. SWE is held constant, and no settling is modelled.
- The 0.5 signal-stop probability is an assumption. There are no phase data, and turning movements are not modelled.
- Packed snow is absent from training and live reconstruction.
- The pilot is stratified; population figures rely on the weights. The signal effect needed a separate targeted sample.

## 11. Figures

- `docs/figures/dataset_readiness_10c6d/ice_tyre_bands.png`: cold-ice braking by tyre: v2, ice-exp1, ice-exp1.1.
- `docs/figures/dataset_readiness_10c6d/eligibility_strata.png`: eligibility by road stratum: v2, phys-exp1, phys-exp2.
- `docs/figures/dataset_readiness_10c6d/changes_vs_phys_exp1.png`: each change alone against phys-exp1.

## 12. Reproduce

```bash
python scripts/physics/dataset_readiness_10c6d.py tyres --workers 7
python scripts/physics/dataset_readiness_10c6d.py materials
python scripts/physics/dataset_readiness_10c6d.py density
python scripts/physics/dataset_readiness_10c6d.py signals
python scripts/physics/dataset_readiness_10c6d.py pilot --workers 7
python scripts/physics/dataset_readiness_10c6d.py compare --workers 7
python scripts/physics/dataset_readiness_10c6d.py report
python scripts/physics/dataset_readiness_10c6d.py plots
```

Outputs: `data/experiments/dataset_readiness_10c6d/` (ignored), with the pilot dataset in `pilot/`.
