# Phase 10C.6A: tyre–surface friction validation and label sensitivity

This phase checks the friction assumptions that most affect the synthetic labels, and measures how much the labels would move under simple, evidence-supported corrections. The labels are route-level synthetic constraint-exceedance rates. They are not accident probabilities and not validated safety advice.

**Unchanged:**
- production models, the app, frozen artifacts, existing datasets;
- the frozen label definitions;
- reserved test data: only `v2_dynamic_50k` train and validation files were read.

No model was retrained and no dataset was regenerated.

**Code and outputs.**
- Candidates (experimental only): [label_candidates.py](../src/slopeaware/experimental/label_candidates.py). Nothing in production imports it, and a test checks this.
- Script: [label_sensitivity_10c6a.py](../scripts/physics/label_sensitivity_10c6a.py) (`sample`, `run`, `analyse`, `plots`, `evidence`).
- Tests: [test_label_candidates_10c6a.py](../tests/test_label_candidates_10c6a.py).
- Outputs: `data/experiments/label_sensitivity_10c6a/`.
- Figures: `docs/figures/label_sensitivity_10c6a/`.

## Summary

1. **Wet ice is the material problem.**
   - The frozen labels draw half the trials of a water-on-ice section from the *wet-pavement* row. That makes wet ice about half as dangerous as dry ice.
   - Every source found says the opposite: wet ice is as slippery as dry ice, or worse.
   - Using the ice row instead:
     - changes 13 % of eligible 50k routes (about 4,800);
     - moves about 770 routes into the high category;
     - moves no route down;
     - on routes that have wet ice, adds +0.25 to the route rate on average.
2. **Slush:** use its own row.
   - The slush row agrees with the two published slush values.
   - The change is large where slush occurs (+0.15 on those routes) but rare: 288 eligible routes, 0.45 % of the set.
3. **Fresh over packed snow, and packed snow missing from the 50k: do not fix through compaction.**
   - Both exist only if compaction is switched on, so neither affects the current 50k labels.
   - Turning on compaction (2 %/h) changes 26 % of routes in both directions with almost no net effect. Most of the change comes from shallower snow (clearance, hill start), not friction.
   - It also makes 5.6 % of eligible routes ineligible, because there is no packed-snow row for unpaved roads.
   - The compaction rate has no evidence behind it.
4. **The friction registry mostly sits at the level of car ABS braking averages.**
   - Packed snow is conservative: below every measurement.
   - Ice for "winter" fits Nordic studless tyres, but is about twice the measured Central-European winter tyre. Studded lateral grip on ice is optimistic.
   - These are documented, not changed: each cell rests on one or two studies.

**Decision.** A new label version (v3) is justified for wet ice. The slush row should go into the same version. Regenerating the labels of the affected routes is justified, but has **not** been done. Compaction and the fresh-over-packed rule are not recommended for v3. See section 6.

## 1. Friction evidence

The literature was read from public sources only. Full notes, with citations, URLs, test conditions and how each value was read: [friction_evidence_10c6a.md](friction_evidence_10c6a.md). The curated comparison is `data/experiments/label_sensitivity_10c6a/evidence.csv` (34 rows).

Sources that carry numbers:

| Key | Source | What | Read |
|---|---|---|---|
| SV | Svendenius 2007, Lund TFRT-7617 (IVSS RFE, VTI BV12 truck, Arjeplog / Hallered) | peak μ, braking and lateral separately; CE winter, summer, studded; snow, ice, wet, dry | full text |
| TM | Tekniikan Maailma 17/2015 (20 Nordic studless and studded tyres, Ford Focus) | ABS braking distance → mean deceleration; acceleration times | full text |
| BG | Bogdevičius et al. 2019, *Transport Problems* 14(1) (KIT drum) | traction in 4 cm slush, winter tyre, one run | full text |
| JS | Jimenez & Sandu 2020, *Tire Sci. Technol.* 48(1) | ice traction, dry vs water film, 7 cm/s rig | full text |
| KW | Kawato et al. 2015, *Jpn J Forensic Sci Technol* 20(1) | slush road tests | abstract |
| VTI 980 | Sjögren et al. 2020 | wet road friction numbers, maintenance friction classes | full text |
| HJ | Hjort et al. 2024 (Chalmers / VTI) | measuring-device bias on snow and ice; tyre ranking | partly |
| ED, MC, TR, VTI 875/901/1183 | Eddie 1994 (SAE 940724); Macnabb 1996 (SAE 960959); Tire Rack; VTI reports | ranges and rankings only | abstract or snippet |

Not found: absolute wet-ice μ for car tyres at road speed; any measurement of loose snow on packed snow; all-weather (3PMSF) tyre values; peak *traction* μ for car tyres at road speed. Several key sources were blocked or offline (Wallman & Åström 2001, IVSS RFE II, CRREL, FAA RCAM, Tyre Reviews).

### Two kinds of measurement

**Tyre peak μ (rig).** A test truck or drum measures one tyre to its friction peak. On dry and wet asphalt it reaches 1.0–1.16.

**Car mean ABS deceleration.** A real car's average deceleration under ABS. It is a lower bound on peak μ, and is what a driver actually gets. Dry: 0.64–0.79 g. Wet: 0.57–0.69 g.

The registry's dry and wet values (0.50–0.88) sit at the car level, well below the rig peaks. That is a reasonable choice for vehicle labels, but it should be stated.

### Braking, traction and lateral are not interchangeable

- **Snow:** lateral ≈ braking for the CE winter tyre (0.38 vs 0.40). Studded lateral is about 10 % below its braking (0.45 vs 0.51). Summer lateral is slightly above its braking (0.30 vs 0.26).
- **Ice:** studded lateral is about 30 % below studded braking (0.11 vs 0.16). For the other tyres the two are about equal.
- **Traction:**
  - Car acceleration on ice and snow (0.05–0.15 g) is far below braking. That is a vehicle limit (front-axle load, traction control), not a lower tyre μ.
  - The only tyre-level traction values are a slow rig (0.16–0.21 on ice) and one drum run in slush (0.30).
  - Registry traction values therefore have no direct support. They sit between the registry's braking and lateral values, which is not contradicted by anything found.

### Registry against evidence

![Registry bands against measurements](figures/label_sensitivity_10c6a/evidence_vs_registry.png)

| Condition | Registry (braking; winter / studded / summer / all-season) | Evidence | Verdict |
|---|---|---|---|
| Dry | 0.76 / 0.71 / 0.88 / 0.83 | car 0.64–0.79 g; rig lateral 1.04–1.16 | at car level |
| Wet | 0.58 / 0.50 / 0.64 / 0.61 | car 0.57–0.69 g; rig 0.98–1.05; studded ≈ Nordic on wet (VTI 901, snippet) | at car level. Studded 0.50 is below every studded tyre tested, and below the registry's own winter value |
| Packed snow | 0.35 / 0.39 / 0.17 / 0.26 | rig 0.40 / 0.46–0.51 / 0.25–0.29; car 0.47–0.49 g | below all evidence (conservative). The evidence is from hard test-track snow |
| Fresh (loose) snow | 0.42 / 0.41 / 0.20 / 0.32 | no numbers; qualitative only (extra drag, snow tyres best) | no test possible |
| Ice | 0.19 / 0.24 / 0.09 / 0.13 | Nordic car 0.15–0.24 g; CE rig 0.07–0.11; studded rig 0.16, car 0.17–0.24 g; summer rig 0.06–0.09; all-season ≈0.08 g (snippet) | winter fits Nordic, about 2× CE. Studded at the top of the range. All-season possibly high |
| Ice, lateral | 0.15 / 0.19 / 0.06 / 0.10 | CE 0.06–0.13; studded 0.10–0.14; summer 0.08–0.10 | studded optimistic. Summer slightly low |
| Slush | 0.37 / 0.36 / 0.24 / 0.34 | road 0.35–0.40 (abstract); drum traction 0.30 (winter) | consistent. Summer below, plausible |
| Wet ice | none (half ice, half wet) | qualitative: wet ice ≤ dry ice in every source; −11 % with a water film at −3 °C (slow rig); traction halves or doubles with temperature near 0 °C | **contradicted** |

Uncertainty:
- most cells rest on one rig study with 2–9 runs, or one car test;
- test temperatures are mostly not reported;
- "winter" mixes two tyre families whose ice grip differs by about 2×;
- nothing found supports or refutes the ±30 % registry bands. The measured spread between tyres of one category is of that order on ice (TM-1: 0.15–0.24) and much smaller on snow (0.47–0.49).

## 2. Classification alternatives

Each candidate is one field of `Candidate` and replaces one definition. `Candidate()` is the frozen logic exactly.

| Issue (10C.5D) | Frozen | Candidate | Evidence |
|---|---|---|---|
| L1 wet ice | ice + water → equal draw of ice row and wet row | ice row only, × factor; no wet contact. Factor 1.0 recommended; 0.5 as a stress bound | direction supported, size unknown. All-season tyres already get × 0.75 at 0 °C from the ice curve |
| L2 slush | equal draw of wet and fresh-snow rows | slush row where one exists, else unchanged | slush row consistent with KW and BG |
| L3 fresh over packed | equal draw of fresh and packed rows | single packed contact | no measurement. Packed is the lower, more cautious row |
| L4 packed snow absent | compaction 0 | compaction 2 %/h (the library default) | no evidence for any rate |

Rejected as unsupported or out of scope:
- a separate wet-ice coefficient per tyre;
- ice-thickness or water-depth dependence;
- slush depth;
- snow density;
- salt and sand chemistry.

## 3. Paired sensitivity method

**Sample.** The plan was a stratified random sample of the 50k plan, seed 2036, rebuilt read-only:

| Stratum (route has) | Routes in 50k | Sampled |
|---|---|---|
| wet ice (icy section with water ≥ 0.01 mm) | 9,652 | 1,500 |
| slush (no wet ice) | 403 | 403 (all) |
| snow or mixed (neither) | 19,253 | 1,500 |
| other | 20,692 | 300 |

**Runs.** Each route is rerun through the unchanged label path (`generation.run_one`), with the same scenario and `simulation_seed`, once per variant: 3,703 routes × 8 variants = 29,624 runs, about 0.27 s each.

**Check.** The frozen variant reproduces all 3,022 stored train and validation labels it covers exactly (maximum difference 0.0).

**Estimates.**
- Weights are N / n per stratum.
- Metrics use routes eligible under both variants. Their weights sum to about 36,400 routes; the 50k holds 36,969 eligible routes.
- Intervals are a 400-draw stratified bootstrap.

**Risk categories** are the app's severity bands: low < 0.25, moderate 0.25–0.45, high ≥ 0.45. "High-risk underestimation" is the share of routes that the frozen label puts below high and the candidate puts in high. Frozen split of eligible routes: 53 % low, 7 % moderate, 40 % high.

## 4. Results

Route exceedance rate, eligible 50k routes (weighted):

| Variant | Mean signed | Mean abs | Median abs | P95 abs | Routes changed | Into high | Out of high |
|---|---|---|---|---|---|---|---|
| wet ice: ice row | +0.045 (0.042–0.048) | 0.045 | 0 | 0.48 | 13.2 % ≈ 4,800 (4,570–5,050) | 2.1 % ≈ 770 (640–910) | 0 |
| wet ice: ice row × 0.5 | +0.077 | 0.077 | 0 | 0.51 | 15.9 % ≈ 5,800 | 5.7 % ≈ 2,080 | 0 |
| slush: slush row | +0.001 | 0.001 | 0 | 0 | 0.45 % ≈ 160 | 0.14 % ≈ 50 (40–65) | 0 |
| compaction 2 %/h | +0.001 (−0.001–0.003) | 0.020 | 0 | 0.13 | 26 % ≈ 8,800 | 1.1 % ≈ 350 | ≈ 860 |
| compaction + packed contact | +0.010 | 0.028 | 0 | 0.18 | 26 % ≈ 8,800 | 2.2 % ≈ 740 | ≈ 850 |
| joint (ice row) | +0.057 (0.053–0.062) | 0.075 | 0 | 0.49 | 37 % ≈ 12,400 | 4.0 % ≈ 1,350 | ≈ 850 |
| joint (ice row × 0.5) | +0.091 | 0.108 | 0 | 0.52 | 40 % ≈ 13,400 | 7.3 % ≈ 2,450 | ≈ 850 |

The joint variants combine wet ice, the slush row, compaction and the packed contact. Medians are 0 because most routes have none of the affected sections.

![Label changes](figures/label_sensitivity_10c6a/label_changes.png)

![Paired labels](figures/label_sensitivity_10c6a/paired_scatter.png)

**Wet ice.** On routes with wet ice:
- mean +0.25, median absolute change 0.24;
- 73 % of routes change;
- 17 % move up a category, and 12 % move into high;
- no route goes down.

The paired plot shows why. With half the trials on wet pavement, the frozen rate is close to half the ice-row rate.

| Constraint | Mean signed change |
|---|---|
| traction | +0.034 |
| cornering | +0.030 |
| braking | +0.019 |
| hill start | +0.013 |
| clearance | 0 |

**Slush.** On slush routes:
- mean +0.15, median absolute change 0.02;
- 56 % change, and 18 % move into high.

**Compaction.**
- Labels move both ways: 3.8 % go down a category and 2.0 % go up.
- The main effects come from snow depth, not friction: clearance −0.013, hill start −0.006, traction −0.005.
- 245 sampled routes, mostly gravel and dirt (weighted 5.6 % of eligible routes), become `partial`. Compacted snow on unpaved roads has no packed-snow row, so the contact is unsupported (10C.5D L9).
- Adding the single packed contact on top makes the change slightly positive (+0.010).

**By tyre**, on wet-ice routes, ice row:

| Tyre | Mean signed | Routes changed | Into high |
|---|---|---|---|
| summer | +0.33 | 87 % | 8 % |
| all-season | +0.32 | 86 % | 15 % |
| all-weather | +0.22 | 66 % | 9 % |
| winter | +0.21 | 65 % | 13 % |
| studded | +0.15 | 59 % | 13 % |

On slush routes, the slush row adds +0.21 for studded, +0.20 summer, +0.13 all-weather, +0.12 all-season and +0.12 winter.

![Change by tyre](figures/label_sensitivity_10c6a/change_by_tire.png)

## 5. Uncertainty and limitations

- **Wet ice.** The size of the correction is the weakest number here.
  - Factor 1.0 assumes wet ice equals dry ice. The only measured reduction is −11 % on a slow rig, and temperature near 0 °C can halve or double traction.
  - The 0.5 variant bounds the label change: about 2,080 routes into high, instead of 770.
- **Sampling.** Bootstrap intervals cover sampling only, not the friction values or the scenario design.
- **Weighted counts.** They estimate the 50k; they were not counted route by route.
- **Model, not observation.** All labels are model outputs from synthetic scenarios; no route was observed. Evidence values are from test tracks and labs, mostly Nordic, with unreported temperatures.
- **Registry values were not varied.** Section 1 lists the cells that disagree with the evidence. The effect of changing them was not run.
- **Compaction.** Only one rate was tested. Packed snow on unpaved roads has no row, so the compaction results exclude 5.6 % of routes.
- **Rare states.** Fresh snow over packed snow, and slush on roads without a slush row, could not be tested against any measurement.

## 6. Recommendations for label v3

Recommended, as one new label version:

1. **Wet ice → ice row, no wet contact (factor 1.0).** Keep the condition name "mixed", so features and metadata stay as they are; change only the contact rule.
2. **Slush → slush row** where one exists. Unpaved slush keeps the wet / fresh-snow draw until an unpaved slush row exists.
3. **Version the rule**, as `contact.wet_ice` and `contact.slush` in the dataset config, so v2 labels stay reproducible.

Not recommended for v3:

4. **Compaction and the fresh-over-packed rule.** There is no evidence for a rate, the label effect has no net direction, and it needs unpaved packed-snow rows first. Evaluate packed snow as explicit surface scenarios, which the unchanged label path already supports (10C.5D).
5. **Registry recalibration.** Flag, do not change yet:
   - studded lateral on ice (0.19 vs 0.10–0.14 measured);
   - studded wet braking (0.50, below all studded tyres tested);
   - "winter" on ice (Nordic-level, about 2× CE);
   - packed snow (conservative).

   Each cell rests on one or two studies. A recalibration should be its own versioned registry, run through this harness first.

**Regeneration.**
- Under v3, only routes with wet-ice or slush sections change labels: about 10,000 of 50,000. Features are unchanged.
- A new labelled dataset with a new version name is justified. It must sit beside the frozen v2 50k, never overwrite it, and be followed by retraining and re-evaluation.
- Not done in this phase, pending a decision.
