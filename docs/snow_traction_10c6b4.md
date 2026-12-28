# Phase 10C.6B.4: snow traction validation

Experimental and not used by production, the app or any dataset.

Every simulator number here is model output from synthetic scenarios, not an observation. Labels are synthetic constraint-exceedance rates, not accident probabilities.

Not done: production, frozen artifacts (`artifacts/releases/v1.0`, `artifacts/models`), existing datasets and reserved test data are unchanged. No ML model was retrained and no dataset was generated.

The sources and their measurement conditions are in [snow_traction_evidence_10c6b4.md](snow_traction_evidence_10c6b4.md).

## 1. Summary

**Question.** Are the registry's fresh-snow traction coefficients overly optimistic?

**Answer: not for the case they represent.** The model treats traction as gross tyre traction, with snow drag subtracted separately. On that reading, the evidence does not show the coefficients are optimistic.

- **Loose snow on a firm base, all-season tyres.**
  - The registry's all-season fresh-snow value is 0.30, band 0.21–0.39.
  - Direct measurements in undisturbed snow 2–31 cm deep give gross peak traction of 0.32–0.45 (CRREL 90-9 and 90-13).
  - On a thin loose layer over packed snow, the measured value is 0.29.
  - The registry central therefore sits at or slightly below the direct measurements.
- **Independent vehicle go/no-go outcomes agree.** Slope climbs in 10–15 cm of light snow imply 0.31–0.36 and 0.25–0.31 under the model's own drag; the registry central is 0.30.
- **The large uncertainty is the metric, not the level.**
  - Spin-averaged and high-slip values on soft or loose snow are 0.17–0.22: the ASTM F1805 soft-pack window and the CRREL 93-9 SAE high-slip value.
  - That is 0.58 times peak.
  - This reflects how the tyre is operated (wheelspin), not a wrong peak level.
- **Fresh above packed is not a general rule.**
  - Groomed pack (0.30–0.33) measures about the same as undisturbed snow.
  - Hard or polished pack (0.15–0.23) and soft new snow measure lower.
  - The registry's packed values (all-season 0.24, winter 0.36) agree with hard-pack and JAF hill-start bounds.
- **Snow over ice is much lower** (0.14–0.22). The mixed-surface contact policy already draws the ice contact for these routes.
- **Tyre ratios.** Five of six registry fresh-snow ratios are inside the measured ranges. Two exceptions:
  - The sock/all-season ratio is above the measured range in both conditions: 1.37 and 1.46 against 1.00–1.26.
  - On packed snow, winter/all-season (1.50) and chains/all-season (1.83) are slightly above their ranges.
- **No corrected model.** No measurement supports a single corrected fresh-snow level, and modern winter, all-weather, summer and studded tyres have no loose-snow data. So no corrected coefficients were introduced.
- **Sensitivity variants instead.** Three variants change only traction rows: `trac-sens-low`, `trac-sens-high` and `trac-sens-socks`. They are sensitivity bounds, not calibrations.
- **Pilot result.** In the paired pilot on snowy 50k routes, the traction metric moves the route exceedance rate by −0.04 to +0.19 (weighted mean, v2 physics). That is far more than snow density does in the controlled scenarios.
- **Correction to Phase 10C.6B.3.** That phase said traction is the main remaining error. The claim compared the registry with slip-averaged soft-pack values and with a CRREL net steady-speed value that is only a lower bound. Section 9 revises it.
- **Snow density.** It should become an explicit input for resistance and sinkage in the next dataset. It is not needed for traction (Section 8).

## 2. What the registry holds

- **Provenance.**
  - All snow rows are `parameter_source=synthetic`, `fixture:phase6a-v1`, "Uncalibrated generic tire".
  - Each direction (traction, braking, lateral) has its own row and a ±30 % band.
  - The 50k registry is `unpaved-v2-evidence`.
- **How traction is used.**
  - The label path subtracts snow drag separately: v2 `synthetic_depth`, or snow-exp1 in Phase 10C.6B.3.
  - So the traction coefficient is read as gross traction of the driven tyres.
  - In v2, utilisation η (0.6/0.8) scales it. Under dyn-exp1, the driven-axle load does.

| Asphalt, central | summer | all-season | all-weather | winter | studded | AS + chains | AS + socks |
|---|---|---|---|---|---|---|---|
| fresh_snow traction | 0.19 | 0.30 | 0.36 | 0.40 | 0.38 | 0.48 | 0.41 |
| packed_snow traction | 0.15 | 0.24 | 0.30 | 0.36 | 0.37 | 0.44 | 0.35 |

- **How "fresh" arises in 50k.**
  - A fresh-only route has loose snow on pavement with no packed or ice store. That is "loose on firm base" below.
  - Packed snow appears only inside mixed sections.
  - The fixed fresh density is 100 kg/m³ and packed is 300.

## 3. Measurement conditions

Measurements are kept apart by three things:

- **Surface.**
  - loose snow on a firm base;
  - a thin loose layer over pack;
  - soft, medium and hard pack (ASTM CTI hardness classes);
  - groomed pack;
  - packed road;
  - loose snow over ice.
- **Metric.**
  - gross peak: the upper readings plus measured resistance;
  - net peak: drawbar or hub force;
  - slip-averaged: ASTM F1805 mean over a slip range, Giessler 10–40 %;
  - high-slip: SAE mean at 3.2–24 km/h slip velocity;
  - implied: a bound from a go/no-go outcome or drawbar result, solved under the model's own drag and dyn-exp1 axle loads.
- **Direction.** Only driving traction is used. Braking and lateral values are not converted to traction.
  - At tyre level, snow traction and braking peaks are similar in magnitude.
  - At vehicle level, two-wheel-drive acceleration is only 0.29–0.58 of ABS deceleration. The gap comes from the driven-axle share and traction control, not from a lower tyre coefficient.

**Soft-pack values are not transferred to loose snow.** ASTM soft pack (CTI 50–70) is a groomed test surface, and its value is a spin-traction mean over a slip range. Loose snow has its own direct measurements (CRREL 90-9, 90-13 and 93-9), so those are used.

![Evidence](figures/snow_traction_10c6b4/evidence.png)

## 4. Evidence against the registry

### Levels (`registry_vs_evidence.csv`)

| Registry row | Central (band) | Direct peak or implied evidence | Verdict |
|---|---|---|---|
| fresh, all-season | 0.30 (0.21–0.39) | E1 0.32–0.45, E2 0.32–0.34 (loose on firm, gross peak); E5 0.29 (thin loose layer) | slightly below E1/E2, above E5; band overlaps all |
| fresh, winter / all-weather / studded / summer | 0.40 / 0.36 / 0.38 / 0.19 | none in loose snow; medium pack: winter reference tyre 0.29–0.44 (slip-averaged, snippet) | no direct test; ratios below |
| fresh, chains / socks | 0.48 / 0.41 | no tyre-level device coefficient | ratios below |
| packed, all-season | 0.24 (0.17–0.31) | E4 groomed pack 0.30–0.33 (gross peak); E18 JAF 12 % restart failed (< about 0.23–0.29); E9 hard pack 0.15–0.23 (slip-averaged) | between groomed and hard pack |
| packed, winter / studded | 0.36 / 0.37 | E17 JAF studless 0.23–0.38; E11 Giessler 0.34–0.42 (slip-averaged, hard pack) | inside |

Other surfaces and metrics:

- **Net peak in undisturbed snow** is 0.22–0.23 (E3). It is 0.10 below gross because of resistance.
- **High-slip on a thin loose layer** is 0.18 (E6).
- **ASTM soft pack** is 0.17–0.22 (E7).
- **Snow over ice** is 0.14–0.22 (E13).

### Ratios (`ratios.csv`)

| Ratio | Registry fresh / packed | Measured | Inside? |
|---|---|---|---|
| winter / all-season | 1.33 / 1.50 | 1.21–1.48 | fresh yes, packed slightly above |
| all-weather / winter | 0.90 / 0.83 | 0.82–0.98 | yes |
| summer / winter | 0.48 / 0.42 | 0.32–0.62 | yes |
| studded / winter | 0.95 / 1.03 | about 1.0 | yes |
| chains / all-season | 1.60 / 1.83 | 1.0–1.7 | fresh yes, packed above |
| socks / all-season | 1.37 / 1.46 | 1.00–1.26 | no, above |

- **Socks.** Socks on all-season tyres measured 1.26 (Consumer Reports, snippet). On winter tyres they measured 1.05–1.15 (TÜV), and they come out about equal to a winter tyre. The registry's fresh-snow sock value (0.41) is above its winter tyre (0.40).
- **Chains.** A single "chains" row hides a 1.0–3× spread. In 21 cm of fresh snow:
  - cable chains give 1.0–1.2 of bare net traction and link chains 3.1 (CRREL SR 86-7);
  - the registry's chain row converts to a net ratio of 1.8 there under snow-exp1 drag (`chains.json`).

![Ratios](figures/snow_traction_10c6b4/ratios.png)

## 5. Depth and density

- **Gross traction shows no depth or density trend.** CRREL 90-9 pooled 27 loose-snow tests (CIV, HMMWV and 5-ton truck) at 2–31 cm and 60–290 kg/m³:
  - mean gross traction 0.35 at ≤ 12 cm and 0.36 at 17–31 cm;
  - correlation with depth +0.06 and with density +0.02.
  - The CRREL 95-1 traction equation has no depth term. It predicted HMMWV traction to within 5–15 %, better than the older depth- and density-dependent model.
- **Net traction does fall with depth**, through resistance. On the six CIV sites below (CRREL 90-9 Table 1), the correlation of net traction with depth is −0.96.

| Site | Depth (cm) | Density | Measured gross | Measured resistance | snow-exp1 drag | v2 drag |
|---|---|---|---|---|---|---|
| 21 Jan | 3.5 | 60 | 0.36 | 0.014 | 0.004 | 0.007 |
| 22 Jan | 7 | 160 | 0.38 | 0.005 | 0.020 | 0.014 |
| 23 Jan a | 12 | 75 | 0.33 | 0.019 | 0.016 | 0.024 |
| 23 Jan b | 10 | 75 | 0.32 | 0.010 | 0.013 | 0.020 |
| 10 Feb | 31 | 220 | 0.37 | 0.164 | 0.147 | 0.183 |
| 12 Feb | 22 | 230 | 0.36 | 0.115 | 0.091 | 0.101 |

- **This is an independent check of snow-exp1 drag.** The data are not the CRREL 95-7 calibration set, though they come from the same vehicle, laboratory and method. snow-exp1 is within 0.025 at every site.
- **Model net traction is conservative.** With the registry's 0.30, model net traction (0.15–0.30) is 0.02–0.10 below measured net (0.21–0.38).
- **Second-order effects.**
  - Denser, crusted or wet snow adds 0–15 % for bare tyres (CRREL SR 86-7); wet 510 kg/m³ snow gave 0.43–0.49 (CRREL 90-13).
  - A thin light layer near 0 °C lowers traction: 0.29 gross against 0.32 for a dense thin layer (CRREL 93-9).
  - These are within the ±30 % band.

## 6. Independent vehicle experiments

Method:

- Each outcome is turned into a traction interval under the model's own snow-exp1 drag and dyn-exp1 axle loads.
- Standing starts use the dyn-exp1 starting acceleration, 0.3 m/s².

Results are in `independent.csv`.

| Case | Reuse | Implied gross traction | Registry central (band) |
|---|---|---|---|
| Richmond 1993 HMMWV 4×4, 10–15 cm of 80 kg/m³, 25 % go / 30 % no-go | independent | 0.31–0.36 | fresh AS 0.30 (0.21–0.39) |
| Richmond 1993 LAV25 8×8, same snow, 19 % go / 25 % no-go | independent | 0.25–0.31 | 0.30 |
| Richmond 1993 HEMTT 8×8, packed 560 kg/m³, 19 % go / 25 % no-go | independent | 0.24–0.30 | packed AS 0.24 (0.17–0.31) |
| Bernhardsson 1993 VW T3, 30 cm soft snow, 4×4 reserve 0.20 W, 4×2 zero | independent | 0.32 at 200 kg/m³ (4×2 outcome consistent); 0.28 at 100 kg/m³ (4×2 outcome inconsistent) | 0.30 |
| CRREL 95-7 set 5, FWD, bare, immobilised on the level, 34 cm of 160 kg/m³ | **reused** (snow-exp1 calibration) | < 0.23 at central drag; < 0.32 at the top of the drag band (< 0.50 at 36 cm) | 0.30 |
| CRREL 95-7 set 5, front chains, moved 1.9° downhill at steady speed | **reused** | ≥ 0.17 (steady speed: a lower bound) | chains 0.48 |
| JAF 2017 FWD restarts on packed snow, studless / all-season / summer | **reused** (10C.6B) | 0.29–0.43 / < 0.29 / < 0.29 | 0.36 / 0.24 / 0.15 |

- **Bernhardsson density.** The density was not reported. At 200 kg/m³, one traction value (0.32) reproduces both the 4×4 reserve and the 4×2 immobility. At 100 kg/m³, snow-exp1 drag (0.065) is too low for the 4×2 to stall. This is a resistance or density question, not a traction one.
- **Bernhardsson chains.** With chains, the reserves imply chained gross traction of 0.54 (4×2) and at least 0.58 (4×4, engine-limited). Both are above the registry's 0.48.
- **Calibration reuse.**
  - CRREL 95-7 set 5 calibrated the snow-exp1 underbody drag.
  - JAF 2017 was compiled for dyn-exp1 in 10C.6B.
  - CRREL 90-9 and 90-13 traction data fitted the CRREL 95-1 equation that Richmond 1993 used for its predictions. The go/no-go outcomes themselves are measurements, and this project's model did not use those data before this phase.
- **Not replicated.** The Norwegian truck climbs (Vaa & Brandli 2014) and the MLIT 2015 runs are outside the simulator's vehicle classes or lack a stated grade. They are listed as evidence only.

![Independent](figures/snow_traction_10c6b4/independent.png)

## 7. Sensitivity variants (`slopeaware.experimental.snow_traction`)

| Variant | Change | Basis |
|---|---|---|
| `v2` | none | frozen registry |
| `trac-sens-low` | every fresh-snow traction row × 0.581 (= 0.18 / 0.31) | CRREL 93-9 high-slip / peak net traction on a thin loose layer. All-season becomes 0.174, inside the ASTM soft-pack window 0.17–0.22, which is consistent with but not used for this value. Represents wheelspin operation. |
| `trac-sens-high` | every fresh-snow traction row × 1.167 (= 0.35 / 0.30) | median CRREL gross peak of all-season tyres in undisturbed snow (17 values) over the registry all-season central |
| `trac-sens-socks` | sock rows = base tyre × 1.26 (fresh 0.38, packed 0.30) | Consumer Reports socks / all-season (snippet) |

How the variants are applied:

- Bands scale with their central. Braking, lateral, ice, wet, dry and packed traction rows are unchanged, except packed socks in `trac-sens-socks`.
- `extend(physics, name)` wraps the registry lookup of the label physics and composes with `ice-exp1`; `applied(name)` is its with-block form (Phase 11D, [physics_architecture_11d.md](physics_architecture_11d.md)).
- `run_one` composes label rules, dynamics, ice, snow drag and traction.
- The config is `configs/experimental/snow_traction_sens.json` (`trac-sens-low`, status "experimental sensitivity").

## 8. Controlled scenarios

**Closed-form scenarios** (`scenarios.csv`, `restart_grades.png`). Steepest restart grade under dyn-exp1 with snow-exp1 drag, light snow (100 kg/m³):

| Vehicle | Tyre | 5 cm: low / central / high | 20 cm: low / central / high | Packed |
|---|---|---|---|---|
| sedan FWD | all-season | 5.3 / 12.5 / 15.2 % | 2.1 / 9.3 / 12.1 % | 9.5 % |
| sedan FWD | winter | 8.7 / 17.9 / 21.4 % | 5.4 / 14.8 / 18.3 % | 16.1 % |
| crossover AWD | all-season | 12.2 / 24.7 / 29.7 % | 9.5 / 22.1 / 27.0 % | 19.1 % |
| pickup RWD | all-season | 2.4 / 8.2 / 10.5 % | none / 5.3 / 7.6 % | 5.7 % |

- **Packed restarts match JAF.** Sedan FWD restarts on packed snow are summer 4.3 %, all-season 9.5 % and winter 16.1 %. JAF observed: summer and all-season fail 12 %; studless passes 12 % and fails 20 %. This evidence was reused, so it is not independent.

![Restart grades](figures/snow_traction_10c6b4/restart_grades.png)

**Density against traction** (`density.csv`).

- Raising density from 100 to 250 kg/m³ lowers the restart grade by 1.1–1.3 points at 5 cm and 5.4–5.8 points at 25 cm.
- The traction range from `trac-sens-low` to `trac-sens-high` moves it by 10–22 points at every depth.

![Density](figures/snow_traction_10c6b4/density.png)

**Monte Carlo grid** (`grid.csv`): 576 labels, all eligible.

- **Setup:**
  - sedan FWD, crossover AWD and pickup RWD;
  - five tyre/device cases;
  - 5 and 15 cm;
  - 0, 8 and 15 %;
  - one stop at 150 m;
  - v2 physics and v3-exp1 + dyn-exp1 + snow-exp1.
- **Mean route exceedance:**

  | Physics | v2 traction | trac-sens-low | trac-sens-high |
  |---|---|---|---|
  | v2 | 0.13 | 0.38 | 0.08 |
  | experimental | 0.23 | 0.51 | 0.16 |

- **Socks only:** `trac-sens-socks` raises it from 0.03 to 0.05 (v2 physics) and from 0.13 to 0.17 (experimental).
- **Which rates move:** hill-start and traction rates move. Braking, no-finite-stop and combined downhill outcomes do not.

## 9. Paired pilot

**Sample.**

- 210 snowy 50k train/validation routes with at least 1 cm of estimated snow (seed 20365).
- 15 routes per cell: fresh-only or mixed surface × tyre type, plus chains and socks.
- Weights are cell populations.

**Integrity checks.**

- v2 is identical to production on 210/210 routes and to the stored labels (maximum difference 0).
- Features are unchanged in every combination (210/210).
- `trac-sens-socks` is identical to v2 on all 180 non-sock routes.
- Quality is unchanged by the traction variants under v2 physics. Under experimental physics, 4 partial routes become eligible with `trac-sens-low`, because confirmed exceedances count as known.

**Results** (`pilot_summary.json`, `pilot_by_group.csv`).

| Pair | Routes | Weighted base | Weighted mean change | Share up / down |
|---|---|---|---|---|
| trac-sens-low vs v2 | 187 | 0.433 | +0.186 | 0.65 / 0 |
| trac-sens-high vs v2 | 187 | 0.433 | −0.042 | 0 / 0.51 |
| trac-sens-socks vs v2 (sock routes) | 26 | 0.424 | +0.016 | 0.38 / 0 |
| v3+dyn+ice+snow + low vs without | 196 | 0.461 | +0.152 | 0.54 / 0 |
| v3+dyn+ice+snow + high vs without | 196 | 0.461 | −0.032 | 0 / 0.37 |

- **Rates.** The change is in traction and combined rates; hill-start rates move by +0.04 / −0.01.
- **By surface.** Fresh routes move more than mixed routes (+0.20 against +0.15, unweighted) because mixed routes also draw ice and wet contacts.
- **Asymmetry.** The band is asymmetric: the measured peak sits only 17 % above the registry, while the high-slip metric is 42 % below it.

![Pilot](figures/snow_traction_10c6b4/pilot.png)

## 10. Snow density as a model input

**Recommendation:** make density, or a snow-type class (fresh, settled, wind-packed, wet), an explicit per-section input in the next dataset, used by resistance and sinkage only.

- **Not for traction.** Measured gross traction is independent of density at 60–290 kg/m³. Traction test standards classify snow by hardness (CTI), not density. A surface-state class is better supported for traction: loose depth over a base type, plus hardness.
- **For resistance and sinkage.**
  - Drag at a fixed depth rises 3–4 times per doubling of density (CRREL 95-7).
  - Sinkage and the clearance contact depend on density.
  - The Bernhardsson case cannot be reproduced without it.
  - The 50k fixed density of 100 kg/m³ is the light end of the measured range.
- **What it would take.** The weather and surface model must carry a density per store. The 50k dataset does not, so this needs a new dataset; this phase did not generate one.

## 11. Revision of the Phase 10C.6B.3 conclusion

Phase 10C.6B.3 concluded: "Main remaining error: traction". It said registry snow traction is above ASTM soft-pack values and above a CRREL deep-snow value of about 0.22. The new evidence changes that conclusion.

- **ASTM soft pack is the wrong comparison.** It is a spin-traction mean on a groomed soft surface, not peak traction in loose snow.
- **The CRREL set-5 value is a lower bound.** The hub forces are net traction of chained tyres at steady speed: what was needed, not the maximum.
- **The immobilisation hinges on drag.** Under central snow-exp1 drag, the immobilisation needs gross traction below 0.23, but measured gross for this tyre class at 22–31 cm is 0.36–0.41. Near 36 cm, the top of the snow-exp1 drag band (the NRMM multiplier step at two-thirds-radius sinkage) reproduces the immobilisation with any traction up to 0.50.
- **Revised conclusion.** The remaining deep-snow error is in resistance near the clearance and multiplier thresholds, and in snow density. Driven-wheel slip-sinkage is not modelled. Peak traction is not the main error.
- **What survives.** The finding that traction metric choice dominates label uncertainty still stands, as the `trac-sens-low` results show.

## 12. Not supported by the evidence

- any measured passenger-tyre traction in loose snow deeper than a few centimetres, or any depth or density trend of gross traction;
- loose-snow traction of modern winter, all-weather, summer or studded tyres; only ratios on packed or medium-pack snow exist;
- a tyre-level chain or sock coefficient; sock data in loose snow; a stud benefit in snow;
- passenger-car go/no-go on grades in loose snow of stated depth and density;
- anything above about 36 cm or warmer than −1 °C, where test windows stop at −4 / −2 °C;
- a constant hill-start / rolling traction ratio: one heavy-truck study gives 0.8–0.9.

## 13. Reproduce

```bash
python scripts/physics/snow_traction_10c6b4.py evidence
python scripts/physics/snow_traction_10c6b4.py scenarios
python scripts/physics/snow_traction_10c6b4.py independent
python scripts/physics/snow_traction_10c6b4.py density
python scripts/physics/snow_traction_10c6b4.py grid --workers 7
python scripts/physics/snow_traction_10c6b4.py pilot --workers 7
python scripts/physics/snow_traction_10c6b4.py report
python scripts/physics/snow_traction_10c6b4.py plots
```

- Outputs go to `data/experiments/snow_traction_10c6b4/` (git-ignored) and figures to `docs/figures/snow_traction_10c6b4/`.
- Tests are in `tests/test_snow_traction_10c6b4.py`.
