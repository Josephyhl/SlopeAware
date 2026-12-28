# Dataset V2 design

This is a design for a second training dataset that targets the gaps found in
[Phase 10C.1](model_diagnostics_10c1.md).

**Status.** A 10,000-configuration pilot was generated and evaluated in
[Phase 10C.2](v2_pilot_10c2.md). The full 100,000 dataset has not been generated. The pilot
changed three parts of this plan:
- surface targets need acceptance sampling on the realized surface state;
- the per-cell window cap must rise;
- the multi-scale window features can be dropped.

Cost figures measured on the pilot are in that report and replace the estimates below.
[Phase 10C.2.1](v2_refined_10c21.md) implemented the first two changes and measured the
revised generator; its readiness assessment and 100,000 cost estimate supersede the ones below.
Labels would still come from the Monte Carlo simulator, so a model trained on V2 still predicts
synthetic constraint exceedance, not real-world risk. [Phase 10C.2.2](unpaved_friction_10c22.md)
reviewed the unpaved friction evidence. Only an experimental extrapolation registry
recovers unresolved configurations (23.7% → 21.2%). The evidence-only policy recovers none.

## Composition: 100,000 configurations

| Part | Configurations | Source |
|---|---|---|
| A. Synthetic roads | 50,000 | `large_v1` generator with the changes below |
| B. Real road windows | 50,000 | About 4,000 windows (about 6,400 km) of OSM geometry and USGS 3DEP elevation, with simulated weather, maintenance and surface |

Each road receives about 12 configurations (vehicles, tires, speeds, maintenance scenarios),
as in `large_v1`.

**Generator changes for part A**, each tied to a measured gap:

| Gap measured on real windows | Change |
|---|---|
| 85% of training roads have stops; most real windows have none | Stop count 0 on 50% of roads, then 1–4 |
| 2 turns at the median vs 6; > 6 turns on 9% vs 50% | Multi-curve chains of 2–12 arcs, S-bends, hairpins |
| No radius under 15 m; 11% of real windows have one | Junction turns of 8–15 m with a 10–20 m approach |
| Width is always known, 3–8 m | Widths 3–15 m, and unknown on 30% of roads (the same imputation as inference) |
| Length up to 2 km, median 1.1 km | Lengths 0.5–2 km, uniform over windows of 1–1.95 km |
| Grades on ice cap at 20% | Grades to 25% |
| Ice with surface ≥ −1 °C: 8.5% vs 42%; partial: 0.8% vs 17% | Weather sampled to put 30% of icy roads within 1.5 °C of freezing, with thin (0.2–0.8 mm) refrozen ice and water films |
| Partial ice covers 7.5% vs 19% | Ice patches of 2–50% of length, placed at random, on grades or on curves |
| Freeze–thaw | Weather histories with a melt and refreeze inside the 48 h spin-up |
| Exact arcs only | 50% of roads rendered as polylines with 7–60 m vertex spacing and smoothed like real routes |
| Steady speed 5–40 km/h | 5–90 km/h, keeping the simulator's steady-speed assumption; junction turns only at ≤ 20 km/h |

**Part B.**
- **Roads.** Windows are drawn from OSM roads in snowy regions: secondary, tertiary,
  unclassified and residential classes, mountain passes over-sampled.
- **Inputs.** They go through the same resampling, smoothing and 1,950 m window cut as Live mode.
- **Weather and surface.** Each window gets a weather history drawn from the region's climate,
  not from an observed date.
- **Unsupported physics.** Sections of unknown material, or material without friction
  parameters, are excluded from labels and recorded, never filled with defaults.

**Route-level labels.** 2,000 real routes of 3–20 km would get a full-route simulation in addition
to their window labels. That makes it possible to calibrate how window estimates combine into a
route value, and to test that calibration.

## Splits

Splits are geographic, not random:
- **Regions.** Each region is a cluster of about 50 km or a river basin. Regions are assigned
  70/15/15 to train, validation and test.
- **Buffer.** A 10 km buffer is dropped between regions in different splits.
- **Whole roads.** A road and all its windows stay in one split. Synthetic part A is split by
  road and seeded independently.
- **Development set.** Every route used so far is development data, excluded from train and
  test, and used only for diagnostics like those in 10C.1. That covers:
  - the five Phase 10A routes (Stowe, App Gap, Boston, Kancamagus, Lincoln Gap);
  - the Stowe study area;
  - the live App Gap route;
  - northern Vermont, the White Mountains and Boston, with buffers.
- **Test labels.** As with `large_v1`, test labels stay sealed until a final model is frozen.

## Cost on an M1 Pro, 16 GB

All estimates are extrapolated from `large_v1`, not measured on V2:
- **Labelling.** `large_v1` produced 17.2 configurations per second on 4 workers (30,000 in
  29 min), about 0.23 core-seconds each. V2 roads are longer and more varied, so allow about
  0.28 core-seconds.

| Item | Estimate | Basis |
|---|---|---|
| Labelling | about 7.8 core-hours: 78 min on 6 performance cores, 1.9 h on 4 workers | 100,000 × 0.28 s |
| Route-level labels | about 1 h on 6 workers | 2,000 routes × 2 s at 2,000 trials, full-route |
| Elevation data | about 3.5 GB transient, deleted after profiles are built | 0.54 MB per km in the current cache × 6,400 km |
| OSM data | about 0.3 GB of cached responses | Phase 10A caches scaled |
| Profiles and geometry | about 40 MB | 5 m resampled profiles |
| Dataset on disk | about 1.8 GB | `large_v1`: 538 MB for 30,000 configurations |
| Peak memory | under 3 GB with batches streamed to Parquet; 6–7 GB if kept in memory | `large_v1` parent 1.73 GB plus 139 MB per worker |

**Downloads.** Part B needs bulk OSM and elevation downloads. Those require the user's permission
and polite rate limits: about 1–2 h at the current request pacing.

## Acceptance checks before retraining

1. Audit coverage: for each joint condition in `audit_joint.csv`, the training share is at least
   the real development share, and no real development window lies outside the training range
   except for documented applicability limits.
2. Feature parity re-run with `scripts/models/model_diagnostics.py`: the same results as 10C.1.
3. Validation is reported separately for synthetic roads, real windows and real routes. Route
   intervals are calibrated on validation regions and checked on development routes before any
   interval is shown in the app.
