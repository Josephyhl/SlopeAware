# Phase 10C.6B.3: deep snow resistance and vehicle immobilisation

Phase 10C.6B reported that a crossover in 35 cm of snow gets a route rate of only 0.01, where a comparable light truck was immobilised. It blamed the low rate on deep-snow trials being excluded. This phase looks into that claim and corrects what the evidence supports, in a separately versioned experimental model, **snow-exp1**. It covers:
- snow resistance at different depths;
- ground clearance and underbody drag;
- light, dense and packed snow;
- immobilisation and high-centering;
- the handling of Monte Carlo trials the model cannot resolve.

**What this phase does not change:** production code, defaults, the app, datasets, frozen artifacts and reserved test data. No dataset was regenerated and no model was retrained.

All simulator values below are model outputs from synthetic scenarios, not observations. Labels are synthetic constraint-exceedance rates, not accident probabilities.

**Files:**
- Model: `src/slopeaware/experimental/snow_resistance.py`
- Config: `configs/experimental/snow_resistance_exp1.json` (the 50k config plus `snow_resistance: snow-exp1`)
- Script: [deep_snow_10c6b3.py](../scripts/physics/deep_snow_10c6b3.py), with subcommands `curves`, `evidence`, `immobilise`, `grid`, `maintenance`, `pilot`, `report` and `plots`
- Tests: [test_snow_resistance_10c6b3.py](../tests/test_snow_resistance_10c6b3.py) (11 tests)
- Source notes: [deep_snow_evidence_10c6b3.md](deep_snow_evidence_10c6b3.md)
- Outputs: `data/experiments/deep_snow_10c6b3/` (git-ignored)
- Figures: `docs/figures/deep_snow_10c6b3/`

## Summary

**1. The exclusion bias is real, but it is not what drove the 0.01.**
- **How v2 drops trials.** The depth draw is 1 ± 0.2 times the nominal depth. When a draw goes above 40 cm, the snow coefficient is NaN and the trial is unknown. `targets()` then drops every trial with an unknown interval, even one that has already failed somewhere else.
- **The audit case.** For the crossover (AWD, winter tyres, 35 cm of 100 kg/m³ snow, level road), 11 % of trials were dropped. The reported 0.008 is the rate among the other 89 %. Its quality was "partial", but the figure was quoted as if it were a rate.
- **What the evidence says about that case.** It does not support a much higher rate:
  - The immobilised light truck was in 2WD, without chains, in denser snow (160 kg/m³).
  - No four-wheel-drive deep-snow test exists.
  - The measured resistance of light snow is less than v2 assumes.
- **Where the problem actually lies.** Three things are wrong, and none of them is the 0.01 itself:
  - (a) Unresolved trials disappear silently.
  - (b) v2 has no density, so dense snow at the same depth gets the same drag.
  - (c) The traction the simulator gives in deep snow is about twice what the one deep-snow immobilisation test implies. Section 4 has the numbers.

**2. What snow-exp1 changes.** Only the snow drag and the trial bookkeeping change. Each component can be switched off separately.

| Component | snow-exp1 | v2 |
|---|---|---|
| Loose (fresh-store) snow drag | k·(h/10 cm)·(ρ/100 kg/m³), k = 0.018 ± 35 % | 0.02·(h/10 cm) ± 25 %, no density |
| Tyre sinkage | z = h(1 − ρ/ρf), ρf = 450–550 kg/m³ | none: compares depth itself with clearance |
| Deep-snow multiplier | NRMM wheeled rule: × 1.5 at z ≥ 2/3 r (ρ ≥ 150), × 2.5 (or × 1.5 below 150) at z ≥ r | none |
| Underbody | + 14–25 % of the drag once z > clearance (CRREL measured 1.14; CAMMS uses 1.25) | 0.1·(h/clearance − 1) ± 30 % |
| Packed (traffic-compacted) store | constant 0.001–0.010, not scaled with depth | 0.015·(h/10 cm) ± 25 % |
| Evidence domain | loose depth ≤ 37 cm, ρ ≤ 300 kg/m³, z − clearance ≤ 14 cm | depth ≤ 40 cm |
| Outside the domain | drag at the domain edge is a lower bound. A trial that fails at that bound is a physical failure; otherwise it is unknown. | NaN, so unknown |
| Trial rule | a trial with a confirmed exceedance counts as known | dropped if any interval is unknown |

Further details:
- Tyre radii come from typical tyre sizes for each class (0.311–0.401 m).
- Draws reuse the v2 uniforms, so v2 and snow-exp1 runs of one scenario are paired.
- Deeper snow than clearance is not a failure by itself. It adds drag. A vehicle fails only when its traction can no longer cover grade, rolling and snow drag.
- No snowpack evolution was added.

**3. Accuracy against the CRREL light-truck towing sets (Figure 2).**
- **Overall fit.** On the eight measured sets, the snow-exp1 range overlaps the measured range on 7. The median model-to-measured ratio is 1.10, with a range of 0.73–1.86. For v2 it is 1.27 (0.46–2.09).
- **Dense sets.** The dense sets (230 kg/m³) improve from 0.47–0.53 × (v2) to 0.82–0.89 ×.
- **Deep set.** The deep set (34 cm, 160 kg/m³) is under-predicted at the central value (0.73 ×), though inside the range. Computed sinkage (0.68 h) is below the measured sinkage (0.82–0.86 h), so the NRMM threshold is just missed. With a loaded tyre radius (0.345 m) the ratio is 1.10.
- **Caveats.**
  - These sets also set k, so this is a consistency check, not an independent test.
  - No passenger-car resistance data exist.
  - Packed snow: snow-exp1 uses 0.001–0.010 against 0.001–0.006 measured at crawl speed. v2 uses 0.015 per 10 cm.

**4. Immobilisation.**
- **Light snow (100 kg/m³).** With the registry's snow traction, no vehicle class, drivetrain or tyre combination is immobilised on the level before the evidence edge (35–37 cm). v2 immobilises a sedan or hatchback with FWD and all-season tyres at 28.5–29.5 cm. Most of that comes from the v2 underbody term: at 35 cm it is 0.094 for a crossover and 0.15 for a sedan, 3–5 times the measured 0.03.
- **Dense snow (250 kg/m³).** On the level, 26 of 72 combinations fail before the edge:
  - FWD or RWD sedans and hatchbacks on all-season tyres at 31.5 cm;
  - FWD or RWD vans at 34.5 cm;
  - FWD or RWD crossovers at 36.5 cm.
  - No AWD vehicle fails before 37 cm.
- **Grades.** With all-season tyres, a FWD sedan's climbable grade in 30 cm of snow (central values, closed form) is:
  - light snow: 10.3 % (v2: −0.6 %);
  - dense snow: 0.7 %.
- **CRREL replica.** A light truck in FWD with chains, in 34 cm of 160 kg/m³ snow, was immobilised on the level.
  - With the registry's chained traction (0.48), the level margin comes out positive: +0.09 to +0.18 with snow-exp1 drag, +0.04 with v2 drag.
  - With the traction the test implies (about 0.22 of axle load), the snow-exp1 margin brackets zero (−0.06 to +0.04), as measured.
  - So the remaining under-prediction of immobilisation is on the traction side: the registry's fresh-snow traction (all-season 0.30, chains 0.48) is above ASTM soft-pack values (0.17–0.22) and the CRREL-implied value.
  - With traction scaled to the ASTM soft-pack level, summer tyres in light snow fail on the level at 30 cm, and 56 of 72 dense-snow combinations fail. Traction was not changed in this phase.
  - **Revised in Phase 10C.6B.4** ([snow_traction_10c6b4.md](snow_traction_10c6b4.md), Section 11):
    - The CRREL hub forces are net traction of the chained tyres at steady speed, 1.9° downhill. They are a lower bound, not a limit.
    - The immobilisation happened without chains, at about 36 cm.
    - ASTM soft pack is a slip-averaged spin value. Measured gross traction in loose snow is 0.32–0.45.
    - Traction is not shown to be optimistic. The open error is resistance near the clearance and multiplier thresholds, together with snow density.
- **High-centering** is not modelled as a separate failure. Evidence:
  - CRREL measured 0.03 of weight of undercarriage drag while the truck kept moving at a sinkage 1.5–2 times its clearance.
  - The AWD car of Fujimoto (2023) touched its underbody without stranding.
  - The only high-centering evidence is qualitative ("difficult once snow reaches the bumper").
  - Underbody contact therefore adds drag. Beyond 14 cm of excess sinkage the result is unsupported.

**5. Unsupported trials and eligibility.**
- **Monte Carlo grid at 35–50 cm** (432 scenarios per run; Figure 5):

  | Run | Scenarios with a finite rate | Eligible |
  |---|---|---|
  | v2 | 324 | 0 |
  | snow-exp1, light | 400 | 101 |
  | snow-exp1, dense | 431 | 208 |

- **Interpretation.** Under snow-exp1, unresolved trials are reported as an upper bound, not hidden. For the audit crossover at 35 cm the rate is 0.000, but the upper bound is 0.315 and the quality is "partial".
- **The known-exceedance rule** changes nothing in single-condition scenarios. On mixed real routes it matters (point 6).

**6. Paired pilot.** 230 snowy 50k train/validation routes, stratified by estimated depth and maintenance, all qualities. Each route was run under seven version combinations.

- **Integrity checks.** v2 is identical to production on 230/230. Stored labels are reproduced exactly. Features are unchanged in every combination.
- **Change in route rate, routes with a finite rate in both runs (211), stratum-weighted:**

  | Pair | Mean change | Mean absolute change | Share up / down | Eligible routes (v2 → exp) |
  |---|---|---|---|---|
  | trial rule only vs v2 | +0.010 | 0.010 | 4 % / 0 % | 156 → 166 |
  | drag only vs v2 | −0.022 | 0.024 | 12 % / 40 % | 156 → 149 |
  | snow-exp1 vs v2 | −0.011 | 0.031 | 14 % / 39 % | 156 → 167 |
  | v3-exp1 + dyn-exp1 + ice-exp1 + snow-exp1 vs the same without snow-exp1 | −0.004 | 0.033 | 14 % / 37 % | 156 → 169 |

- **By depth band.** snow-exp1 lowers route rates in deep bands: −0.03 at 15–25 cm, −0.14 at 25–35 cm and −0.10 at 35 cm or more. The cause is the smaller underbody term for the 50k fresh store, which always has a density of 100 kg/m³. Shallow bands change by about +0.01 or less.
- **Unresolved routes.** snow-exp1 brings 7 of 19 unresolved v2 routes back to a finite rate. Of the 30 routes at 35 cm or more, 8 become eligible (9 with all four versions; v2: 0).
- **Clearance exposure** falls by 0.11, because contact is now judged by sinkage, not depth.

**7. Maintained against unmaintained roads** (residual depths from the Finnish and Swedish standards):
- **Maintained scenarios.** These are at most 4 or 10 cm of loose snow during snowfall, or 2 cm of loose plus 2 cm of packed snow after the action time. All maintained scenarios are eligible, and v2 and snow-exp1 differ by at most 0.01.
- **Unmaintained roads.** Results diverge from 20 cm. Mean route rates for a FWD sedan, over all-season and winter tyres and grades of 0–15 %:

  | Snow | snow-exp1 | v2 |
  |---|---|---|
  | 30 cm | 0.25 | 0.71 |
  | 40 cm | 0.46 | 0.88 |
  | 50 cm | finite only where the lower bound already fails | unresolved |

- **Packed residual.** The packed-snow residual case is driven by the lower packed-snow traction, not by drag. This matches the Japanese stranding records: 57–63 % of strandings happened at 1–3 cm of road snow, and most were on compacted snow.

## 1. Code paths and the exclusion bias

- **`monte_carlo._snow_draws`** calls `estimate_snow` per trial and interval. The coefficient is NaN when the scaled depth exceeds `max_depth_cm` (40).
- **`interval_states`** turns a NaN margin into UNKNOWN for traction, braking, combined and no-finite-stop.
- **`aggregation`** marks the route unknown if any interval is unknown.
- **`targets()`** keeps a trial only if it is applicable and not unknown. A trial that exceeded on a shallow interval but is unknown on a deep one is therefore dropped, which biases the rate down.
- **`confirmed_case_rate`** already counts such trials, but the dataset label uses the per-category rates.
- **Clearance** is a separate exposure target. It never enters the route rate.

snow-exp1 patches three functions for one simulation, through a context manager like dyn-exp1 and ice-exp1:
- `_snow_draws` returns a masked array. Unsupported entries hold the lower-bound drag.
- `operating_balance` is wrapped so that a masked outcome is kept only when the lower bound already decides it:
  - a negative traction margin;
  - a combined utilisation above 1 with non-negative demand;
  - a positive deceleration, which means a stop is possible.
- `interval_states` is wrapped so that a required deceleration above a lower-bound deceleration is unknown, not exceeded.
- With `trial_rule = known_exceedance`, `targets()` clears the unknown flag of a trial that has exceeded in that category.

The rule needs drag to be monotone in depth inside the domain. A test checks this.

## 2. Resistance curves (Figure 1)

Central snow drag per unit weight (`curves.csv`):

| Depth | Sedan (clearance 14 cm), light: exp1 / v2 | Sedan, dense: exp1 | Crossover (18 cm), light: exp1 / v2 | Crossover, dense: exp1 |
|---|---|---|---|---|
| 10 cm | 0.018 / 0.020 | 0.045 | 0.018 / 0.020 | 0.045 |
| 20 cm | 0.043 / 0.083 | 0.090 | 0.036 / 0.051 | 0.090 |
| 30 cm | 0.065 / 0.174 | 0.161 | 0.065 / 0.127 | 0.135 |
| 35 cm | 0.075 / 0.220 | 0.188 | 0.075 / 0.164 | 0.158 |
| 40–50 cm | lower bound 0.075 | lower bound 0.199 | lower bound 0.080 | lower bound 0.199 |

- **v2 has no density input.** It gives dense snow the light-snow value at the same depth. Its packed store grows with depth: 0.11–0.16 at 30 cm.
- **Where the evidence ends.** snow-exp1 support ends at 35–37 cm for light snow, depending on the vehicle's clearance, and at 37 cm for dense snow. It ends at 1 cm for wet or very dense loose snow above 300 kg/m³, for which no road-vehicle data exist.
- **SWE-only drag in the linear range.** Settling at constant SWE leaves the drag unchanged and lowers the sinkage. So the 50k fixed fresh density of 100 kg/m³ matters only through clearance contact and the deep-snow multipliers.

## 3. Clearance sensitivity (Figure 4)

The table gives the snow drag for crossover tyre geometry over a range of clearances (`clearance.csv`):

| Snow, depth | 120 mm | 150 mm | 180 mm | 220 mm | 260 mm |
|---|---|---|---|---|---|
| light 25 cm, exp1 | 0.054 | 0.054 | 0.054 | 0.045 | 0.045 |
| light 25 cm, v2 | 0.158 | 0.117 | 0.089 | 0.064 | 0.050 |
| light 35 cm, exp1 | 0.070* | 0.075 | 0.075 | 0.075 | 0.075 |
| light 35 cm, v2 | 0.262 | 0.203 | 0.164 | 0.129 | 0.105 |
| dense 25 cm, exp1 | 0.134 | 0.112 | 0.112 | 0.112 | 0.112 |
| dense 35 cm, exp1 | 0.188 | 0.188 | 0.158 | 0.158 | 0.158 |

\* A lower bound: the excess sinkage is beyond 14 cm.

- **v2.** Clearance is the dominant input in v2: 35 cm of snow costs 2.5 times more at a clearance of 120 mm than at 260 mm.
- **snow-exp1.** Clearance moves the drag by at most 25 %, which is the measured undercarriage share, and only when sinkage exceeds it. Dense snow sinks less (0.5 h against 0.8 h), so contact comes later.

## 4. Immobilisation (Figure 3)

Level immobilisation depth (`immobilise_level.csv`) uses central closed forms: margin = μ·η − 0.012 − drag. η is the v2 driven-axle share: 0.6 for 2WD, 0.8 for AWD.

| Vehicle, drivetrain (all-season) | Light: v2 | Light: exp1 | Dense: exp1 |
|---|---|---|---|
| sedan FWD | 29.5 cm | none before 35.5 cm (edge) | 31.5 cm |
| hatchback FWD | 28.5 cm | none before 34.5 cm | 31.5 cm |
| crossover FWD | 35.5 cm | none before 37.5 cm | 36.5 cm |
| crossover AWD | none to 40 cm | none before 37.5 cm | none before 37.5 cm |
| van FWD | 34.0 cm | none before 37.5 cm | 34.5 cm |
| SUV and pickup, any | none to 40 cm | none before 37.5 cm | none before 37.5 cm |

- **"None before X".** The level margin stays positive up to the evidence edge X. Beyond X the result is unsupported, not safe.
- **Uncertainty.** The Monte Carlo grid adds the uncertainty. At 35 cm of dense snow, the crossover AWD with winter tyres has a route rate of 0.025 on the level and 0.35 at 10 % (snow-exp1), against 0.008 and 0.24 under v2.
- **Traction sensitivity.** The table below scales all snow traction to the ASTM soft-pack level (0.20 / 0.30). It counts the vehicle, drivetrain and tyre combinations immobilised on the level before the edge:

  | Traction | Light snow | Dense snow |
  |---|---|---|
  | registry | 0 of 72 | 26 of 72 |
  | ASTM soft-pack level | 12 of 72 (all on summer tyres, at 30 cm) | 56 of 72 |

- **Evidence for immobilisation depth relative to clearance:**
  - 1.0–1.4 for a small car starting in dense drift snow (CERI, from a pamphlet);
  - 1.9–2.6 for the 2WD light truck moving in 160 kg/m³ snow (CRREL);
  - no data for AWD.

  snow-exp1 does not reproduce the first two, because the registry's traction is high.

## 5. Monte Carlo grid (Figure 5)

**Design:**
- 6 vehicle and drivetrain pairs: sedan FWD, crossover FWD and AWD, SUV 4WD, pickup RWD, van FWD.
- 3 tyres: all-season, winter, and all-season with chains.
- 11 depths (0–50 cm) and 6 grades (0–30 %).
- Light and dense snow.
- Runs: v2, the trial rule alone and snow-exp1 for light snow; v2 and snow-exp1 for dense snow.
- 5,940 labels of 400 draws each (`grid.csv`).

**Results:**
- **Up to 30 cm.** All runs are fully covered.
- **Depth 0.** Chains on a bare road are unsupported, as in v2.
- **35–50 cm.** v2 has no eligible scenario. snow-exp1 has eligible scenarios wherever the lower-bound failure is decisive: 23 % for light snow and 48 % for dense snow. The rest are partial or unresolved, with explicit upper bounds.
- **Trial rule.** The trial rule alone does not change single-condition scenarios, because every interval of a uniform route shares one draw.

## 6. Maintenance scenarios

**Design.** 576 cells:
- events of 5–50 cm;
- 4 maintenance scenarios (unmaintained, low-volume during snowfall, main road during snowfall, low-volume after the action time);
- 3 vehicles, 2 tyres and grades of 0–15 % (`maintenance.csv`).

**Results.** These are the summary points 7.

**Not modelled.**
- Plough timing.
- The suspension of the standards in heavy snowfall (at least 10 cm in 4 h).
- Ruts and pits. Fujimoto's compacted-snow pit stranding happens at pits only 3–12 cm deep. It is a starting-from-rest traction failure that none of the versions models.

## 7. Paired pilot (Figure 6)

**Sample.** Train and validation routes with estimated snow depth of at least 2 cm. Strata are 5 depth bands × maintained/unmaintained, with 25 routes per stratum where available. Stratum sizes are 3063, 2645, 1122, 2808, 494, 2198, 137, 585, 5 and 25; the band of 35 cm or more has only 30 routes. Weights are stratum size over sample size.

**Combinations** (label rules, dynamics, ice, snow):
- v2
- trial rule only (`snow-exp1-trials`)
- drag only (`snow-exp1-drag`)
- drag + trial rule without lower bounds (`snow-exp1-unbounded`)
- snow-exp1
- v3-exp1 + dyn-exp1 + ice-exp1
- v3-exp1 + dyn-exp1 + ice-exp1 + snow-exp1

**Integrity.** v2 reproduces production byte for byte on 230 routes and the stored labels exactly. Features are identical in all seven combinations.

**Quality (counts):**

| Combination | Eligible | Partial | Unresolved |
|---|---|---|---|
| v2 | 156 | 55 | 19 |
| trial rule | 166 | 52 | 12 |
| drag only | 149 | 62 | 19 |
| snow-exp1 | 167 | 51 | 12 |
| all four experimental versions | 169 | 49 | 12 |

The stratum-weighted eligible share rises from 0.789 to 0.809, or to 0.817 with all four versions.

- **Drag alone loses eligibility.** Its evidence edge (37 cm) is below the v2 cap (40 cm), so without lower bounds more trials are unknown.
- **The lower bound recovers it.** It turns unknowns into decisive failures where the bound already fails.
- **The trial rule** recovers routes whose unknowns are not snow-related, such as unsupported contacts on other intervals. It therefore affects shallow-snow routes too: +0.011 at 2–8 cm.

## 8. Remaining limitations

1. **Traction in deep snow is the main open error.** Revised in Phase 10C.6B.4: measured loose-snow gross traction does not support this. See [snow_traction_10c6b4.md](snow_traction_10c6b4.md), Section 11.
   - The registry's fresh-snow traction is constant with depth: all-season 0.30, winter 0.40, chains 0.48.
   - The ASTM soft-pack window (0.17–0.22) and the CRREL immobilisation (about 0.22–0.26 with chains) both point lower.
   - Until it is revised, snow-exp1 under-predicts immobilisation in deep snow, especially for 2WD.
   - Recommended next step: a snow-traction phase like ice-exp1.
2. **No passenger-car resistance data.** All loose-snow coefficients come from one light truck (CRREL), plus a compaction model checked against it.
   - Car tyres are narrower and carry less load; the per-weight effect is about equal (van Es calc).
   - The density scaling rests on 110–250 kg/m³ data.
   - Wet and very dense loose snow is unsupported.
3. **Deep-snow multiplier.** It is the NRMM judgement rule, not a fit. Its threshold depends on computed sinkage, which runs below the measured sinkage at 34 cm. The only deep set is under-predicted by 27 % at central values.
4. **No speed dependence.** Displacement drag in loose snow grows with speed (Maruyama: 0.015–0.035 at 30–50 km/h). snow-exp1, like v2, uses crawl-speed compaction.
5. **Starting from rest.**
   - Breakaway resistance is not measured, so the start factor stays 1.
   - Pit and rut stranding on compacted snow (Fujimoto) is not modelled.
   - Hill starts use the same drag.
6. **Packed snow.** The v2 packed store (300 kg/m³) is treated as traffic-compacted snow, with a constant drag. Its depth has no effect on drag or clearance. Ruts and pits are not represented.
7. **50k snow states always use 100 kg/m³ fresh snow.** Deep accumulations are therefore always "light". Dense or wind-drifted snow appears only in the controlled scenarios.
8. **Single-route sinkage.** Snow ahead of the bumper (bow wave) is represented only through the measured undercarriage share.
9. **Pilot size.** The pilot covers 230 routes, with only 30 in the band of 35 cm or more. Its numbers are indicative.

## Figures

1. `resistance_curves.png`: drag against depth for a sedan and a crossover, for light, dense and packed snow; snow-exp1 against v2.
2. `evidence_civ.png`: model against the CRREL measured whole-vehicle drag.
3. `immobilisation.png`: climbable grade against depth, all-season tyres, light and dense snow.
4. `clearance_sensitivity.png`: drag against clearance at 15, 25 and 35 cm.
5. `grid_eligibility.png`: Monte Carlo coverage and eligible share against depth.
6. `pilot.png`: paired pilot change in route rate and coverage, by depth band.
