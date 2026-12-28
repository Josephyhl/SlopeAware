# Phase 10C.6B.3 evidence: deep snow resistance and vehicle immobilisation

Source notes for [deep_snow_10c6b3.md](deep_snow_10c6b3.md). Public sources only, read in December 2026.

**Labels:**
- **[full]**: the primary text was read.
- **[abstract]**, **[snippet]**: only the abstract or a search snippet was read.
- **[secondary]**: a third party reproduces the numbers.
- **calc**: arithmetic done in this phase from the source numbers.
- **n/s**: not stated in the source.

Whole-vehicle measurements are kept separate from single-wheel, rig and aircraft results.

## R. Snow motion resistance

**R1. Richmond, P.W. (1995). Motion resistance of wheeled vehicles in snow. CRREL Report 95-7. [full]**

- **Set-up.** The CRREL Instrumented Vehicle (CIV) is a 4×4 light truck:
  - weight 25.3 kN (about 2.58 t), with wheel loads of about 6.8 kN front and 5.5 kN rear;
  - LT tyres, radius about 0.375 m, width about 0.26 m, inflated to 179 kPa;
  - minimum ground clearance 14.0 cm (torsion-bar brackets) and 19.1 cm (front differential).
- **Method.** The truck was towed at 2–9 km/h with the hubs unlocked. Load-cell hubs measured each wheel. Hard-surface rolling resistance was subtracted, so the values are snow-only increments.
- **Snow.** Natural dry snow, 10–37 cm deep, with densities of 0.11–0.25 Mg/m³. No data above 0.25 Mg/m³.
- **Leading (front) and trailing (rear) wheel resistance / load (Tables 3 and 7):**

  | Snow | Front | Rear |
  |---|---|---|
  | 12.7–16.7 cm, 110 kg/m³ (set 7) | 0.024–0.033 | 0.015–0.029 |
  | 13.4–18.6 cm, 160–170 kg/m³ (sets 1–2) | 0.046–0.082 | 0.009–0.031 |
  | 18–21.1 cm, 220 kg/m³ (set 3) | 0.067–0.116 | 0.000–0.010 |
  | 20.5–22.2 cm, 220 kg/m³ (set 4) | 0.057–0.072 | 0.016–0.028 |
  | 10.8–18.6 cm, 230 kg/m³ ("possibly crusty", set 9) | 0.072–0.127 | 0.021–0.064 |
  | 12.7 cm, 110 kg/m³, multi-pass (Table 7) | 0.0253 | 0.0154 |
  | 15 cm, 230 kg/m³, multi-pass (Table 7) | 0.0955 | 0.0376 |
  | 32.4–36 cm, 160 kg/m³ (set 5, deep) | 0.166–0.182 | 0.064–0.090 |

  At similar depth, the first-axle coefficient is about 3.8 times higher at 0.23 Mg/m³ than at 0.11 Mg/m³ (calc).
- **Sinkage.** z = h(1 − ρ0/ρf), with final density ρf = 0.50 Mg/m³ for contact pressures up to 210 kPa (0.55 above). The revised eq 7 was validated only to about 21 cm of sinkage. In set 5 the measured sinkage was 27–31 cm, which is 0.82–0.86 of the depth. The equation gives 0.68 of the depth (calc).
- **Deep snow (set 5).**
  - The snow was "about equal to the undeflected radius of the tires".
  - Driven in front-wheel drive without chains, the truck "became immobilized when the snow piled up in front of the bumper".
  - With front chains in 32–34 cm, the net force without gravity was −135 N and −67 N. The truck moved only because of a 1.9° downhill slope (about 850 N of gravity assist).
  - The estimated undercarriage drag was 734–770 N, about 0.03 of the weight. That is 22 % of the total resistance, or 1.14 × the tyre snow resistance. A CRREL mobility model uses 1.25.
  - The report states that undercarriage drag "will be the primary cause of immobilization on level surfaces".
  - No test was made with four-wheel drive engaged.
- **Whole-vehicle measured values used in this phase (calc).** The front and rear coefficients are averaged with load weights of 0.552 and 0.448. Set 5 adds the undercarriage drag of 0.0298. The ranges are:
  - set 7: 0.020–0.031;
  - set 9: 0.049–0.099;
  - set 5: 0.150–0.171.
- **Implied traction in deep snow (calc, approximate).** In the chained runs the front-axle net traction was about 0.08–0.09 of the axle load. With the towed front-wheel resistance added back, gross traction comes to about 0.22–0.26 of the axle load.

**R2. Richmond, Shoop and Blaisdell (1995). Cold regions mobility models. CRREL Report 95-1 (the NRMM/CAMMS winter module). [full]**

- **Inputs.** The model uses only snow depth and density.
- **Snow types.**
  - Shallow snow means sinkage is below ground clearance and the pressure bulb reaches a firm base.
  - Packed or disturbed snow means at least 0.55 Mg/m³, after about 4 passes. For packed snow the terrain resistance is 0 for all vehicles.
- **Deep-snow multipliers on resistance (wheeled vehicles).**
  - ρ0 < 0.15 Mg/m³: × 1.5 once sinkage reaches the wheel radius.
  - ρ0 ≥ 0.15 Mg/m³: × 1.5 once sinkage reaches 2/3 of the radius, and × 2.5 once it reaches the radius.
  - In both cases, + 1.5 once sinkage reaches ground clearance.
  - The authors describe these multipliers as judgement "from analytical considerations and our collective observations", not as fitted data.
- **Traction.**
  - Shallow-snow gross traction is 0.851·N^−0.177, about 0.33–0.38 at 100–200 kPa (calc). It has no depth or density term.
  - Deep-snow traction is assumed equal to shallow; the reduction is "unknown".
  - Packed snow gives about 0.28; snow over ice about 0.17 (calc).

**R3. Maruyama, Miura and Kimura (2017). Impact of snow and ice on running resistance and fuel efficiency of heavy vehicle. J. JSCE E1 73(1):12–25. [full]**

- **Set-up.** Coast-down tests of a 25 t truck on 12 artificial snow and ice surfaces at the CERI Tomakomai test road.
- **Snow-only increment over dry road, per unit weight (calc):**

  | Surface | Density (g/cm³) | At crawl | At 30–50 km/h |
  |---|---|---|---|
  | Packed or icy | 0.45–0.85 | 0.001–0.006 | 0.002–0.010 |
  | Loose granular snow, 10–15 cm | 0.30 | 0.004 | 0.015–0.035 |

  The loose surface "could make the test vehicle stuck".
- **Transfer to cars.** Heavy-truck resistance per unit weight does not transfer directly to cars.

**R4. van Es (1999). A method for predicting the rolling resistance of aircraft tires in dry snow. NLR-TP-99240. [full; aircraft]**

- **Model.** Compaction drag is linear in depth and independent of speed. It peaks near 350–420 kg/m³, then falls as the snow approaches its final density.
- **Fit to CRREL.** Applied to the CIV tyre, it reproduces the shallow CRREL data within about ±30 %. It under-predicts by about 30 % at depth ≈ tyre radius, where bulldozing sets in (calc).
- **Car tyre approximation.** About 0.029 × (h/10 cm) × (ρ0/100) per leading wheel for ρ0 ≤ 300 kg/m³ (calc).

**R5. Horrigan and Bates (1995). CRREL SR 95-23. [full]**

The most difficult snow for vehicle mobility is "in the range around 0.3–0.4 g/cm³", and above 0.5 g/cm³ there is "little or no vehicle sinkage".

## D. Density

- **Fresh snow.**
  - Judson and Doesken (2000) [abstract]: daily densities of 10–257 kg/m³; site means of 72–103.
  - Helfricht et al. (2018), HESS 22:2655 [full]: hourly mean of 68 kg/m³; event and daily means in the literature of 70–110.
- **Settled and wind-deposited snow.**
  - Japanese Society of Snow and Ice classes (via R3): lightly compacted 150–250 kg/m³, compacted 250–500.
  - CRREL SR 95-23: wind-deposited snow is commonly above 0.3 g/cm³.
- **Traffic-compacted snow.**
  - One wheel pass compacts 0.12–0.25 Mg/m³ snow to 0.30–0.575 in the rut (R1, Table 1). The critical density is 0.50–0.55.
  - Japanese road-packed snow measured 430–489 kg/m³, mean 460 (F1).

## F. Starting, pits and stranding

**F1. Fujimoto, Kawashima, Kawamoto, Watabe and Murata (2023). Seppyo 85(4):223–240. [full]**

Starting from rest, on the flat, with the drive wheels in a pit dug into compacted snow of 460 kg/m³. The pit depth that strands each vehicle:

| Vehicle | Stranding pit depth |
|---|---|
| FR 2 t truck | 33 mm (unloaded), 52 mm (loaded) |
| FWD compact car | 70 mm (unloaded), 82 mm (loaded) |
| Heavy truck | 63–90 mm |
| AWD car | never stranded; at a 130 mm pit the underbody touched the snow |

The authors propose keeping compacted snow below about 30 mm.

**F2. Fujimoto et al. (2021), Seppyo 83(5) [full], and KAKEN 20K05043 [full].** Warm tyres parked on compacted snow sank 77–91 mm in 70–120 min. Three wheel-spin revolutions dug 72 mm. Sliding friction fell from 0.35 to 0.11.

**F3. Fujimoto et al. (2025). Seppyo 87(1):3–22. [full]**

- On a 3° uphill, a 4.2 t RWD truck stranded at 31 mm (studless or all-season tyres).
- Summer tyres could not move at 0 mm.
- Ladder chains raised the stranding depth to 90–110 mm.

**F4. CERI drift test (pamphlet, 2013). [secondary]** A small passenger car could start in a 15 cm drift and could hardly move in 20 cm. Vehicle, density and number of runs are n/s. The primary report (Kaneko et al. 2012) was not obtained.

**F5. MLIT tyre study group (2021). [full; expert statements]** Travel is difficult once new snow reaches the lower edge of the bumper, even with winter tyres or chains.

**F6. Stranding records from Japan. [full]**

- **Iida and Otsuka (2024), MLIT Hokuriku.** Of 1,548 stranding reports, 57–63 % occurred with 1–3 cm of road snow.
- **Kawashima, Niigata University event database (calc).** 508 events were stuck on compacted snow, 46 on new snow or drifts, and 35 on ice.
- **NILIM (2018).** Compacted snow made up 63 % of road conditions in stuck events.

## M. Maintained roads

| Country | Standard | Residual snow allowed |
|---|---|---|
| Sweden | Trafikverket SBV 2025 [full] | Classes 1–3: ploughing starts at 1 cm of loose snow, and lanes must be snow- and ice-free 2–4 h after snowfall (above −6 °C). Classes 4–5: start at 2 or 3 cm (6 cm at night); after 5–6 h, at most 2–3 cm of loose snow and at most 2 cm of packed snow plus ice. 1 cm of slush counts as 2 cm of loose snow. |
| Finland | Väylävirasto ohje 35/2023 and 2024 presentation [full] | Maximum loose snow during snowfall: 4 cm (Ise, Is, Ib, Ic), 8 cm (II), 10 cm (III). Half that for slush. Requirements are suspended in heavy snowfall (≥ 10 cm in 4 h). Classes II and III (68 % of the network) are mostly covered with packed snow. |
| Canada | PIARC Snow and Ice Databook 2014, via a CERI summary [secondary] | 2 cm on highways, 8 cm on regional roads |

## T. Traction on snow (context; not changed in this phase)

- **ASTM F1805 task-force report (2019) [full].** Qualification windows for the all-season reference tyre:

  | Surface | Traction coefficient |
  |---|---|
  | Soft pack (new snow) | 0.17–0.22 |
  | Medium pack | 0.23–0.41 |
  | Medium-hard pack | 0.25–0.38 |
  | Hard pack | 0.15–0.23 |
  | Ice | 0.06–0.14 |

- **Primary data not found.** There is no primary data on tyre type in deep loose snow.

## Access failures and gaps

**Not accessible:**
- DTIC returned 403 for every CRREL PDF, including CR 90-9, CR 90-13 and Richmond's 1993 slope paper.
- TRB/TRID refused connections.
- VTI DiVA is bot-protected (reports 971A and 531).
- The Trafikverket "Effektsamband" winter chapter returned 404.
- The SAE papers are paywalled.
- The CERI primary drift report was not found.

**Not found anywhere:**
- a measured resistance of a passenger car or crossover in 20–50 cm of loose snow;
- any road-vehicle resistance data above 0.25 Mg/m³ of loose snow, or above 37 cm of depth;
- any four-wheel-drive deep-snow test;
- measured breakaway resistance in loose snow;
- go/no-go tests on grades in loose snow.
