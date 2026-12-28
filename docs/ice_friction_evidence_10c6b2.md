# Phase 10C.6B.2 evidence notes: ice friction, temperature, tyres, devices and ABS

Source notes behind [ice_friction_10c6b2.md](ice_friction_10c6b2.md), compiled on 2026-12-27 from public sources only.

Each source has a label:
- **[full]**: the primary document, or its relevant section, was read.
- **[secondary]**: a third party's reproduction was read; the primary was not.
- **[snippet]**: only a search-engine snippet was seen.
- **[abstract]**: only the abstract or record page was read.

Values marked "calc" or "my calc" are mean decelerations a = (v0² − v1²) / (2d), derived here from reported distances. They are not reported by the source.

Two kinds of measurement are kept apart throughout:
- **Test-rig or device friction:** single wheel, fixed slip or locked wheel.
- **Whole-vehicle performance:** ABS stopping distance, mean deceleration or acceleration.

ice-exp1 uses only whole-vehicle values.

## Part 1. Temperature, wet versus dry ice, and the JAF ice-slab tests

Unknowns are marked n/s (not stated). Decelerations marked "calc" are my own: a = (v0^2 - v1^2) / (2 d), with g = 9.81. They assume constant deceleration from the moment the brake is applied. Any brake-pressure build-up inside the reported distance biases them slightly low.

---

### 0. Access failures (could not verify; do not cite as read)

| Source | URL | Result |
|---|---|---|
| Tire Fair Trade Council (タイヤ公正取引協議会) maker ice-braking sheets with road temperatures | https://www.tftc.gr.jp/files/performance_test/00108/10.pdf (also /00086, /00109, /00092, /00027, /00032, /00028, /00083, /00046, /00158) | HTTP 404 (removed). Search snippets only (see T-table rows J4–J6). |
| JATMA snowy-area leaflet 2025 (summer vs studless index on frozen road) | https://renrakuda.mlit.go.jp/renrakuda/common/data/2025jatma_For_snowy_areas.pdf | 404. Snippet only. |
| Bridgestone studless catalogue 2024–25 | https://tire.bridgestone.co.jp/pdf/tire-catalogue2024-2025_studdless_P27-34.pdf | 404 |
| Tyre Reviews 2025 TM / UTAC friction and studded test (has an ice-temperature illustration) | https://www.tyrereviews.com/Article/2025-Friction-and-Studded-Winter-Tyre-Test.htm | 403. Snippet only. |
| Malmivuo & Luoma 2017, ETRR 9:1 | https://etrr.springeropen.com/counter/pdf/10.1007/s12544-016-0221-9.pdf | 503. Snippet only. |
| ESV 2015 paper 24ESV-000368 | https://www-nrd.nhtsa.dot.gov/departments/esv/24th/files/24ESV-000368.PDF | 403 |
| Transport Canada TALPA / ASL RCAM pages | tc.canada.ca | 403. The FAA equivalents were used instead. |
| Giessler et al. 2010 TST 38(1) 4–23; Hayhoe & Shapley SAE 890028; Eddie SAE 940724; Macnabb SAE 960959; Hunter SAE 930896; Martin & Schaefer SAE 960657; Navin SAE 960652 | publisher paywalls | Not read in primary form. Eddie, Hunter, Martin and Navin tables are reproduced in Bhoopalam 2015 [secondary] (below). |
| "Ella, Formagne & Koivula, Tyre ice friction" and "Peng, tyre-ice friction modelling" | n/a | Not found as accessible documents. Peng et al. models are only cited inside the Virginia Tech theses. |
| Wallman & Åström 2001, VTI meddelande 911A (typical friction table) | n/a | Full text not found online. Only the catalogue record was seen. |

---

### 1. JAF ice-plate (氷盤路) tests: what the primary page states

**[full] JAF user test, "雪道での夏タイヤ、スタッドレスタイヤ、オールシーズンタイヤ等の制動比較"**
https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/normal

- Site: 交通科学総合研究所, Shibetsu, Hokkaido, outdoor. Date: 13 Feb 2017.
- Tyres: 6 types, all new: summer, studless, all-season, summer with non-metal chain, summer with Auto Sock, summer with spray.
- Procedure: hard braking from 40 km/h with ABS operating; distances are the mean of 3 runs; cones every 10 m.
- **Vehicle: n/s** on the page. The Nissan Note mentioned in the brief could not be verified from the JAF page or from the secondary articles I read.
- **Ice preparation: n/s. Air temperature: n/s. Ice or road surface temperature: n/s.** The surface is only called 氷盤路 / "凍結した路面（アイスバーン）".
- The numeric distances are in a results image that could not be read as text. The text says only that the chain stopped shortest on ice, and that summer tyres needed about 1.8 times the chain's distance.

**[secondary] Distances as reported by media citing JAF** (kuruma-news 2020, https://kuruma-news.jp/post/329040):

| Tyre | Ice (氷盤路), 40→0 km/h | Mean decel (calc) |
|---|---|---|
| Summer | 105.4 m | 0.586 m/s² = 0.060 g |
| Studless | 78.5 m | 0.786 m/s² = 0.080 g |
| All-season | 101.1 m | 0.611 m/s² = 0.062 g |
| Non-metal chain | 105.4/1.8 ≈ 58.6 m (derived from the "1.8×" statement) | 0.107 g |

The same article gives compacted snow distances of 29.9 m (summer), 17.3 m (studless) and 22.7 m (all-season).

**Interpretation hint.** Studless at 0.080 g is half to two-thirds of the Nordic studless values measured at about −2 to −5 °C (sections 2 and 4). It sits close to the values that were measured near 0 °C, or on polished, conditioned ice:
- Vi Bilägare 2010 at +1 °C: Nordic friction tyre 0.073 g, Central-European winter tyre 0.057 g.
- Martin & Schaefer "Ice" class: 0.054–0.19 (locked wheel).

JAF states no temperature, so this explanation is plausible but not verified.

**JATMA test definition of 氷盤路** [full], JATMA "自動車用タイヤの制動試験方法" (2025-05-19):
https://www.jatma.or.jp/docs/safety_technology/JATMA_Braking_test_method_of_automobile_tire_2025.05.19.pdf
- The ice surface is water or melted snow that has frozen. It is allowed anywhere in a road-surface temperature window of −15 to 0 °C.
- The surface must be conditioned until braking distances stabilise.
- At least 9 runs on ice, with a CV of at most 6% after dropping the max and min.
- Air temperature and road-surface temperature are required report items.
- So a Japanese "氷盤路" result can come from anywhere in −15…0 °C. A test-to-test spread of about 2× is therefore expected unless the temperature is reported.

**Other JAF tests found** [secondary], JAF 4WD vs 2WD (Shibetsu, Feb 2018):
https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/4wd-2wd-comparison, via https://bestcarweb.jp/feature/column/1687580
- **Compacted snow, not ice.**
- Studless tyres, 40 km/h, ABS on.
- Flat-road stops of about 20–22 m.
- On a 9% downhill: FWD cars about 29–33 m; 4WD cars about 35–40 m. The Land Cruiser Prado took about 2× its flat-road distance.
- Temperatures n/s; runs n/s.
- **No JAF downhill braking test on ice was found.**

Other Japanese ice data with temperatures:
- J4 [snippet]: Toyo Winter TRANPATH TX (2017) TFTC sheet: 氷盤路, road-surface temperature −2.5 °C, 40 km/h full braking, ABS. Distances n/s in the snippet.
- J5 [snippet]: Dunlop WINTER MAXX WM01 (2012): Sumitomo Nayoro proving ground 氷盤路, air −6 to −11 °C. A separate Dunlop sheet (SV01, 2014) gives 29.3 m (previous product) vs 25.2 m; speed n/s in the snippet.
- J6 [snippet]: Bridgestone BLIZZAK SI-12 (2012): Karuizawa Kazakoshi Park Ice Arena, indoor, air 9.3 °C; 16.69 m vs 13.44 m; speed n/s (the snippet lists 20/30/40 km/h across sheets).
- TFTC sheets are tyre-maker self-tests reporting relative improvements. The source PDFs are now 404.
- [snippet] JATMA leaflet: on a frozen road at 40 km/h with ABS (195/65R15, 220 kPa, RWD 2000 cc), the summer-tyre braking-distance index is about 156 against studless = 100. JAF 2017 gives 105.4/78.5 = 134.

---

### 2. Table T: temperature-resolved data points

Columns: source and label; group (a) device/rig or (b) whole vehicle; surface and ice preparation; ice temperature; air temperature; indoor or outdoor; speed; vehicle; tyre; ABS; runs; result.

| # | Source [label] | Grp | Surface / prep | Ice T | Air T | In/Out | Speed | Vehicle | Tyre | ABS | Runs | Result |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T1 | Vi Bilägare no.14, 5 Oct 2010, test by Tuulilasi [full] https://www.vibilagare.se/public/documents/2010/10/dacktest_2010_dubbdack.pdf | b | Ice track, Continental proving ground, Arvidsjaur; prep n/s | "about −2 °C" and "+1 °C". Whether ice or air temperature is n/s ("två olika temperaturer") | see Ice T | Out (proving ground) | 30→5 km/h | n/s | Nokian Hakkapeliitta 7 studded (best); worst studded n/s; Conti VikingContact 5 (Nordic friction); Conti WinterContact TS830 (Central-European) | n/s (normal test practice: ABS) | n/s | **−2 °C:** studded 23 m (0.150 g), Nordic friction 28 m (0.123 g), CE 35 m (0.098 g). **+1 °C:** studded 26 m (0.132 g), worst studded 35 m (0.098 g), Nordic friction 47 m (0.073 g), CE "nästan 60 m" (≈0.057 g). Ratio +1/−2: studded 0.88, Nordic 0.60, CE 0.58 |
| T2 | Eddie, SAE 940724 (1994), table reproduced in Bhoopalam 2015 dissertation Table 2.4 [secondary] https://vtechworks.lib.vt.edu/server/api/core/bitstreams/d8b7c5cb-2fcd-497f-92a5-89ee1e1b93e1/content | b | Ice; prep n/s in the reproduction | −5.4 / −5.2 / −3.6 / −1.9 °C | −5.9 / −3.1 / 0.0 / +2.0 °C | n/s | n/s | n/s | snow, summer, all-season | on/off | n/s | Average decel (g): snow ON 0.20 / OFF 0.18 (ice −5.4); summer ON 0.18 / OFF 0.16 (ice −5.2); all-season ON 0.15 / OFF 0.13 (ice −3.6); **snow ON 0.13 / OFF 0.10 (ice −1.9, air +2.0)**. Same snow tyre: −1.9 °C vs −5.4 °C gives ×0.65 (ON), ×0.56 (OFF). Tyre and temperature are confounded across rows |
| T3 | Navin, Macnabb & Nicolletti, SAE 960652, reproduced in Bhoopalam Table 2.5 [secondary] (same URL) | b | Bare ice (no aggregate); prep n/s | surface −11 °C (car braking), −17 °C (truck) | −13 / −19 °C | Out (assumed; n/s) | n/s | 1993 Pontiac Grand Prix; 1985 Ford L9000 truck | n/s | n/s | n/s | Braking coefficient: car 0.10; truck 0.07. Lateral: car 0.10 at surface −31 °C |
| T4 | Tekniikan Maailma 17/2015 (English reprint; file named tm_17_2016) [full] https://wp.tekniikanmaailma.fi/wp-content/uploads/2015/07/tm_17_2016_english.pdf | b | Ice, Test World tracks (outdoor) plus an indoor hall | "different temperatures"; each result is the **average over all temperatures**; values n/s | n/s | both | 50→0 km/h | Ford Focus | 205/55R16: 12 studded, 8 Nordic studless | ABS on | several (n/s) | 40.3–64.3 m → 0.244–0.153 g (calc). Studded and studless not separable from the bar list. Ice acceleration 5→20 km/h: 3.5–7.9 s |
| T5 | TM 2008 test, quoted in VTT-CR-03364-15 (Kanner & Malmivuo 2015) [secondary] https://sarjaweb.vtt.fi/julkaisut/muut/2015/VTT-CR-03364-15.pdf | b | Ice, Test World Ivalo | n/s | n/s | n/s | 50→0 km/h | n/s | Goodride Central-European all-season vs top-5 Nordic friction vs top-5 studded | n/s | n/s | Goodride **190 m (0.052 g)**; top-5 friction mean 61.5 m (0.160 g); top-5 studded 52 m (0.189 g). VTT notes that temperatures differed between test years and can substantially change slipperiness |
| T6 | Mattias Hjort (VTI), NVF slides 2022, summarising VTI rep. 875 [full slides] https://nvfnorden.org/wp-content/uploads/2022/10/16-Tires-and-safety.pdf | b | Ice, VTI "long track", and the Test World indoor car brake test | **−3 °C** (both) | n/s | out / in | n/s | Volvo V60/V70 class, 205/55-16 | new and worn studded, Nordic, European | n/s | n/s | Reference braking friction: **0.20** (long track, −3 °C) and **0.17** (Test World indoor, −3 °C). Relative: new European studless 56% longer than new studded; worn European 77% longer |
| T7 | Vi Bilägare 2024 studded test [snippet] https://reviews.tyrereviews.com/Article/2024-Studded-Tyre-Test.htm | b | Ice | n/s | average −5.5 °C (summary: −6…−5 °C) | n/s | 25→5 km/h | n/s | 225/45R17 studded | n/s | n/s | Best 11.03 m (0.214 g); Hakkapeliitta 10 11.73 m (0.201 g) |
| T8 | Moottori friction-tyre test [snippet] https://moottori.fi/testi/moottorin-suuri-kitkarengastesti-totuus-pirelli-ice-zero-frn-menestyksen-takana/ | b | Outdoor ice tracks | n/s | −5 °C | Out | 25→5 km/h | n/s | Nordic friction | n/s | n/s | 2nd-best friction tyre 13.2 m (0.179 g) |
| T9 | Bhoopalam 2015 dissertation, own indoor rig tests [full] (URL as T2) | a | Indoor lab ice (tap water), AVDL terramechanics rig; very low speed 0.218 km/h | **−3 °C ("wet friction") vs −10 °C ("dry friction")** | n/s | In | 0.218 km/h | single wheel | SRTT treaded and buffed | n/a | n/s | Peak drawbar pull **−32% (treaded SRTT) and −42% (buffed)** at −3 °C vs −10 °C. Absolute μ not given in text (figure) |
| T10 | Jimenez 2018 dissertation, indoor rig [full] https://vtechworks.lib.vt.edu/server/api/core/bitstreams/ccfa56ea-5683-4ee4-a74d-dd89ae9bea9a/content | a | Indoor rig ice | −10 °C ("dry") vs −3 °C (water film observed) | n/s | In | low | single wheel | SRTT, winter, all-season | n/a | n/s | Drawbar pull reduced at −3 °C. The tyre ranking reverses: a winter tyre that was best on dry ice was lowest on wet ice; a directional all-season tyre was best. Figures only, no numbers in text |
| T11 | Skouvaklis et al. (rubber pads), reproduced in Bhoopalam Table 2.1 [secondary] | a | Lab linear tribometer, tap or deionised-water ice | −13 °C vs −3.5 °C | n/s | In | 0.1 m/s (−13 °C) vs 1 m/s (−3.5 °C) | n/a | rubber pads A, B | n/a | n/s | μ 0.52–0.89 at −13 °C vs 0.10–0.12 at −3.5 °C. **Load and speed also differ** (0.45 vs 0.7 kN), so the temperature effect is confounded |
| T12 | Kanazawa Univ. KAKEN 06650168 (1994) [abstract] https://kaken.nii.ac.jp/en/report/KAKENHI-PROJECT-06650168/066501681994jisseki | a | Lab rubber on ice | −10 → 0 °C | – | In | 1–30 cm/s | – | tread rubbers | – | – | Qualitative: friction "drops sharply" from −10 to 0 °C, monotonically for all rubbers. Tests run at −5 °C for reproducibility |
| T13 | NASA TR R-20, Sawyer & Kolnick 1959 [full, poor OCR] https://ntrs.nasa.gov/api/citations/19980223589/downloads/19980223589.pdf | a (aircraft wheel) | Runway ploughed on a frozen lake | surface 19 °F (−7 °C) and 32 °F (0 °C) | n/s | Out | 12–115 kt | C-123B aircraft | aircraft tyre | n/a | n/s | Mean μmax on ice was about the same at both surface temperatures (the value is illegible in the OCR, about 0.1x), with no speed dependence. **Contradicts** a strong temperature effect for that surface and device |
| T14 | NASA TP-2917, Yager et al. 1990 [full, tables partly garbled] https://ntrs.nasa.gov/api/citations/19900006586/downloads/19900006586.pdf | a + aircraft | Brunswick NAS: water sprayed at night, froze to "solid ice/glare ice"; tests at daybreak | n/s per run | glare-ice runs at 2–5 °F (−17 to −15 °C) | Out | 20–60 mph (ground vehicles) | Mu-Meter, BV-11, SFT, RFT, DBV, Tapley; B-727 / B-737 | aero / ASTM tyres | aircraft anti-skid | n/s | B-727 anti-skid decel on ice **0.10–0.12 g** (60–80 kt); ground-device glare-ice readings ≈0.15–0.21 (BV-11, Mu-Meter, regression intercepts 0.13–0.24). Fig. 71 (Tapley vs ambient temperature): solar heating has a significant effect, and temperature matters mainly near the freezing point (+5 °F of it). Table IX: "Poor" ≤0.25 device units, found on solid glare ice, ambient 5–41 °F |
| T15 | Malmivuo & Luoma 2017 ETRR 9 [snippet] https://link.springer.com/10.1007/s12544-016-0221-9 | a (field friction measurement on ice lanes) | Ice lanes polished by traffic with 0–100% studded share | ~0 °C ambient | – | Out | – | – | – | – | – | Stud benefit (roughening) was limited at −5 °C or colder and much larger at −2 to −3 °C. Main stated benefit of studs: ice grip near 0 °C |
| T16 | Traficom / Black Donuts 2019 stud study [full] https://www.traficom.fi/sites/default/files/media/regulation/Study%20on%20the%20effects%20that%20the%20decree%20on%20tyre%20studs%20has%20had%20on%20currently%20available%20studded%20tyres.pdf | b | Ylöjärvi indoor ice arena | "near the melting point" (no number) | n/s | In | braking 20→5 km/h; acceleration 5→20 km/h | VW Golf 2.0 TDI FWD | studded tyres | n/s | 5 per tyre, control-tyre corrected | Relative only (e.g. −25% studs → −5…−14% grip). States little surface friction near the melting point |
| T17 | KAKEN report, Asahikawa field braking [snippet] https://kaken.nii.ac.jp/report/KAKENHI-PROJECT-10878078/108780781999jisseki | b | Snow → ice plate formed by repeated braking (~5 mm) | snow and ice −7 to −10 °C | n/s | Out | n/s | n/s | n/s | n/s | n/s | μ from braking distance ≤0.15 ("ice value"). Snow temperature in the brake tracks rose, with partial melt-refreeze |

Device-level classification context (temperature thresholds):
- **[full] FAA AC 25-32 (2015), Table 2** https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25-32.pdf. Aircraft wheel braking coefficients assuming fully modulating anti-skid:
  - compacted snow at OAT ≤ −15 °C: 0.20 (RWYCC 4)
  - compacted snow warmer than −15 °C: 0.16 (RWYCC 3)
  - **Ice: 0.08 (RWYCC 1, "Poor")**
  - **Wet ice: RWYCC 0 "Nil", no operations.**
  - Quasi-modulating anti-skid: ×0.625. On-off anti-skid: ×0.375.
- **[full] FAA AC 91-79A Chg 1 RCAM** https://www.faa.gov/sites/faa.gov/files/about/initiatives/talpa/TALPA-Pilot-RCAM.pdf. Ice = 1. Wet ice, slush over ice, water over compacted snow, and snow over ice = 0. The temperature split exists only for compacted snow (−15 °C), not for ice.

---

### 3. Table W: wet (or near-0 °C) ice vs dry or cold ice

| # | Source [label] | Grp | Wet / warm condition | Dry / cold condition | Ratio wet/dry | Notes |
|---|---|---|---|---|---|---|
| W1 | Vi Bilägare 2010 [full] (T1) | b | +1 °C | about −2 °C | studded 0.88; Nordic friction 0.60; Central-European 0.58 | 30→5 km/h. Only 3 °C apart, but around the melting point. Ice vs air temperature n/s |
| W2 | Eddie 1994 via Bhoopalam [secondary] (T2) | b | ice −1.9 °C, air +2.0 °C | ice −5.4 °C, air −5.9 °C | 0.65 (ABS on), 0.56 (ABS off) | same snow tyre; whole-vehicle average decel |
| W3 | Bhoopalam 2015 rig [full] (T9) | a | −3 °C, "wet friction" | −10 °C, "dry friction" | 0.68 (treaded SRTT), 0.58 (buffed) | peak drawbar pull; 0.218 km/h |
| W4 | Jimenez & Sandu (already known) | a | water film | dry | 0.89 (−11%) | 7 cm/s rig |
| W5 | FAA AC 25-32 [full] | aircraft | wet ice: Nil (no value) | ice 0.08 | → 0 by definition | operational convention, not a measurement |
| W6 | Finnish classes (Katko 1993), via Fu et al., PIARC Andorra 2014 [secondary] https://proceedings-andorra2014.piarc.org/content/actes/121_eng.pdf | a (road friction classes) | "Wet ice" 0.00–0.14 | "Icy" 0.15–0.19 | – | Others: bare dry 0.45–1.00, bare wet 0.30–0.44, packed ice and snow 0.25–0.29, tightly packed snow 0.20–0.24. Device n/s (Finnish braking-friction measurement). Sweden: good ≥0.40 … poor ≤0.25 |
| W7 | Hunter SAE 930896, via Bhoopalam Table 2.2 [secondary] | b (accident-reconstruction skid tests, passenger car, no ABS) | "Wet ice" (ice with a water layer) 0.24; "sunny ice" 0.24 | "Glare ice" 0.19; "black ice" 0.32 | ≈1.26 (**opposite direction**) | Locked-wheel skids. Classification by appearance, not temperature. Shows that "wet ice" labels alone do not guarantee lower μ |
| W8 | Martin & Schaefer SAE 960657, via Bhoopalam Table 2.3 [secondary] | b (accident reconstruction) | "Snow and ice glazed at traffic light (warmth from engines)" 0.09–0.22 | "Ice" 0.054–0.19; "thick black ice" 0.12–0.26; "thin black ice" 0.17–0.49; ice with steel chains 0.12–0.18; ice with studded rear 0.092–0.16 | – | temperatures n/s |
| W9 | Statens vegvesen table in Teknisk Ukeblad 2015 [full] https://www.tu.no/artikler/sa-mye-lengre-bremselengde-far-du-pa-glatt-fore/223530 | illustrative | "Ekstremt glatt føre" 0.1 | "dårlig vinterføre" 0.2, "godt vinterføre" 0.35 | – | Assumed values for a stopping-distance illustration, **not measurements** |
| W10 | Japan Road Structure Ordinance, cited in Fujimoto et al. (CERI, 2016, MLIT 技術研究発表会) [full] https://www.mlit.go.jp/chosahokoku/h28giken/program/kadai/pdf/jusyo/3_katsu_2.pdf | design value | 氷結路面 μ = 0.15 | wet 0.35 | – | Used for stopping distance at a 50 km/h design speed. Same paper: in Finland, μ < 0.20 = frozen, slippery; ≥ 0.30 = dry or wet, not slippery |
| W11 | Hokkaido road-surface classes (13 categories), via PIARC 2014 [secondary] | a | "Very slippery ice film / ice crust / compacted snow" ≈0.15 | "Ice film, ice crust" ≈0.15–0.3 | – | Column alignment in the extracted table is garbled; treat as approximate |
| W12 | NASA TR R-20 1959 [full, OCR] (T13) | aircraft | 0 °C surface | −7 °C surface | ≈1.0 | lake ice, aircraft tyre μmax. Counter-example |
| W13 | Teconer / Aalto, PIARC 2014 (Haavasoja et al.) [full] https://proceedings-andorra2014.piarc.org/content/actes/13_eng.pdf | a (RCM411 optical, compared to a braking meter) | one freezing-rain-on-ice event with "very low friction readings" (no number) | icy, thick and hard < 0.30; icy, thin or breaking ≈ 0.35 | – | device classes only |

---

### 4. Synthesis

#### Solidly supported (multiple independent sources; whole-vehicle and rig agree)

1. **Direction.** Tyre–ice friction falls as ice temperature approaches 0 °C, and the fall is steepest above about −5 °C.
   - Whole vehicle: T1 (Vi Bilägare 2010), T2 (Eddie), T5 (VTT's caution about test years).
   - Rig and lab: T9, T10, T11, T12.
   - Mechanism: frictional melt-water film (Hayhoe & Shapley; Bhoopalam).
   - Below about −10 °C, rigs and labs report "dry" friction. Rubber stiffening can then reduce grip again (Bhoopalam §5.2.8; Giessler 2010 as reported).
   - The ordering is therefore not simply monotonic for all tyres.
2. **Magnitude near the melting point** (whole vehicle, the same tyre in a paired comparison). Going from about −2…−5 °C ice to about 0…+1 °C (or air above 0 °C):
   - Studless and summer-type tyres lose about **35–45%** of their mean ABS deceleration. Ratios 0.56–0.65: Eddie snow tyre 0.65 / 0.56; VB2010 Nordic 0.60, Central-European 0.58.
   - **Studded tyres lose much less: about 12%** (VB2010 studded 0.88). This agrees with Malmivuo & Luoma, and with Black Donuts / VTI stating that stud benefit is greatest near 0 °C.
3. **Absolute whole-vehicle ABS levels on smooth, prepared ice.**
   - At about −2…−6 °C: studded 0.15–0.24 g; Nordic studless 0.12–0.20 g; Central-European winter or all-season 0.10–0.15 g; summer about 0.16–0.18 g (Eddie only; no other summer-on-cold-ice vehicle data found).
   - Near 0 / +1 °C: Nordic studless about 0.07 g; Central-European about 0.06 g; snow tyre (Eddie) 0.13 g.
   - The JAF studless 0.080 g and summer / all-season 0.060–0.062 g therefore sit at the "near-0 °C" or polished-ice end of the evidence. They are not outliers.
   - The TM 0.15–0.24 g values are averages over several (colder) temperatures, on Nordic tyres only.
   - Expected spread between "cold Nordic test" and "warm, polished outdoor ice": about 2–3×. That matches the 1.7–2.5× discrepancy in the brief.
4. **Tyre category gaps grow as ice warms.** At −2 °C, Central-European / studded = 0.65; at +1 °C, 0.43 (VB2010). TM 2008: a Central-European all-season gave 0.052 g against 0.16–0.19 g for Nordic tyres (temperature n/s).
5. **Device and rig friction overstate vehicle ABS deceleration on ice.**
   - Device readings on glare ice are about 0.13–0.24 at −15…−17 °C (NASA TP-2917), while B-727 anti-skid deceleration was 0.10–0.12 g.
   - FAA operationally assigns 0.08 to ice and "Nil" to wet ice for aircraft.
   - So a BV12 / SFT / skid-trailer value cannot be used as a vehicle μ without a transfer factor. This is consistent with Hjort's reference values: 0.17–0.20 at −3 °C on prepared tracks.

#### Plausible but weakly supported

- **A specific temperature curve.** Only two paired whole-vehicle temperature pairs were found (Eddie; VB2010), each with 2 temperatures and unknown run counts. The VB2010 temperatures are not stated to be ice-surface temperatures.
  - A defensible correction is a factor of about **0.6 (non-studded) or about 0.88 (studded)** for "near or above 0 °C" ice, relative to about −2…−5 °C.
  - The shape between −20 and −5 °C is **not** constrained by vehicle data found here. Rig data suggest a broad plateau or slight decline at very low temperatures (rubber hardening).
  - The existing simulator shape for all-season (×0.9 at −20, ×1.0 at −5, ×0.75 at 0) has the right direction, but the 0 °C factor is milder than the paired vehicle evidence (0.56–0.65).
- **Wet-ice factor (ice with free surface water) vs cold dry ice.**
  - Paired evidence comes only from rigs (×0.58–0.89) and from the near-0 °C vehicle pairs (×0.56–0.65).
  - Classification systems (Finnish 0.00–0.14 for wet ice vs 0.15–0.19 for icy; FAA wet ice = Nil) imply wet ice is at or below about 0.7× dry ice, but they are not measurements.
  - Hunter 1993 is a counter-example: "wet ice" 0.24 > "glare ice" 0.19 by visual classification.
  - The NASA R-20 aircraft data found no 0 °C vs −7 °C difference on lake ice.
  - Evidence is insufficient for a precise wet-ice coefficient. A bounded range (about 0.55–0.9× of the dry-ice value at the same tyre) is what the data support.
- **Chains and socks.** JAF non-metal chain 0.107 g (temperature n/s). Martin & Schaefer: steel chains on ice 0.12–0.18 (locked-wheel reconstruction). No temperature-resolved chain or sock data were found.

#### Not supported or not found

- No JAF statement of ice temperature, ice preparation or vehicle for the 2017 test. No JAF downhill-on-ice braking test: the 2018 downhill test was on compacted snow.
- No CERI / 寒地土木研究所 dataset of μ vs road-surface temperature for ice plates was found. CERI's μ work uses CFT-HFN (μ = 0.0082·HFN) and image estimation.
- No primary Tekniikan Maailma per-temperature ice braking table. TM publishes averages over temperatures.
- Giessler 2010, Hayhoe & Shapley 1989, Macnabb 1996 and Eddie 1994 were not read in the original. The Eddie numbers come from a faithful-looking reproduction in a 2015 PhD dissertation.
- The Eddie abstract (0.10–0.30 g) is wider than the reproduced table (0.10–0.20 g), so the table may be a subset.

#### Data quality caveats

- 30→5 km/h and 25→5 km/h results cover low-speed segments. Ice μ is often higher at lower slip speed, so they may not transfer exactly to 40→0 or 50→0 km/h.
- Outdoor results mix solar heating (NASA TP-2917 Fig. 71) and surface polishing.
- Indoor halls are often run near the melting point (Black Donuts, Ylöjärvi) to stress studs.
- Reported "temperature" is often air temperature, not ice temperature.

## Part 2. Tyre categories, chains and socks, ABS, downhill and direction

Tyre Reviews, Tire Rack and Consumer Reports pages returned 403 or a bot wall, so their numbers are [snippet].

n/s = not stated. "My calc" marks numbers I derived myself.

How deceleration was computed (my calc): mean deceleration a = (v1² − v0²)/(2d) over the stated speed window, with g = 9.80665 m/s². The value includes the ABS ramp-up and any driver delay inside the window, so it is a *vehicle* mean ABS deceleration, not a tyre peak μ. When a test reports results relative to a reference tyre, I give ratios, and those ratios apply only inside that test.

v2 simulator rows under review, ice, μ given as (traction, braking, lateral):
- summer (0.08, 0.09, 0.06)
- all-season (0.12, 0.13, 0.10)
- all-weather (0.14, 0.15, 0.11)
- winter (0.18, 0.19, 0.15)
- studded (0.23, 0.24, 0.19)
- chains on all-season (0.26, 0.22, 0.14)
- socks on all-season (0.15, 0.14, 0.10)
- Braking assumes deceleration = g·μ.

---

### 0. New primary sources in this pass

| ID | Source | Label | URL |
|---|---|---|---|
| TUV01 | TÜV Automotive, *Testing of AutoSocks on winter roads*, report 70006115, Munich, 18 Sep 2001 (78 pp.) | [full] | https://velkoobchod.az-pneu.cz/wp-content/uploads/2016/08/TUV_report.pdf |
| VB10 | Vi Bilägare, *Däcktest 2010 dubbdäck* (web article) | [full] for the article text; the PDF table was unreachable | https://www.vibilagare.se/test/dack/dacktest-2010-dubbdack-28075 |
| JAF17N | JAF user test, *Running but not stopping: summer tyres on snow* (13 Feb 2017) | [full] for the conditions; the per-device metres are in an image, so I used the values already known (JAF 2017) | https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/normal |
| JAF17C | JAF climbing test (12 Feb 2017) | [full] | https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/climbing-test |
| JAF13 | JAF black-ice test (Jan 2013) | [full] | https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/black-ice-burn |
| JAF18 | JAF 4WD vs 2WD climbing and downhill braking (14 Feb 2018) | [full]; the exact per-car values are in images | https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/4wd-2wd-comparison ; vehicle list via https://bestcarweb.jp/feature/column/1687580 [secondary] |
| JAF18C | JAF test of chains on the wrong axle (15 Feb 2018) | [full] | https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/tire-chain |
| NHTSA05 | Forkenbrock et al., NHTSA *Light Vehicle ABS Performance Test Development* (DOT HS 809 747), Tables 4.10, 4.12–4.14 | [full] | https://web.archive.org/web/2022/https://www.nhtsa.gov/sites/nhtsa.gov/files/absperformancefinalreport.pdf |
| NHTSA99 | Forkenbrock, Flick & Garrott, NHTSA ABS Task 4 (DOT HS 808 875, Jan 1999) | [full] | https://web.archive.org/web/20220211051458/https://www.nhtsa.gov/DOT/NHTSA/NRD/Multimedia/PDFs/VRTC/ca/capubs/NHTSAabsT4FinalRpt.pdf |
| KZ22 | Kurczyński & Zuska 2022, *Analysis of the Impact of Invisible Road Icing on Selected Parameters of a Minibus Vehicle*, Sensors (PMC9781571) | [full] | https://pmc.ncbi.nlm.nih.gov/articles/PMC9781571/ |
| EDDIE94 | Eddie, SAE 940724 *Ice, ABS, and Temperature* | [abstract]; the numbers are [secondary] via KZ22 | https://saemobilus.sae.org/papers/ice-abs-temperature-940724 |
| MAC96 | Macnabb et al., SAE 960959 *Tire/Ice Friction Values* | [abstract] | https://saemobilus.sae.org/papers/tire-ice-friction-values-960959 |
| MS96 | Martin & Schaefer, SAE 960657 | [abstract] at https://saemobilus.sae.org/content/960657 ; the numbers are [secondary] via KZ22 | — |
| NAV98 | Navin, Ho & Murphy, SAE 980369 *Vehicle Braking on Steep Down Grades* | [abstract] | https://saemobilus.sae.org/papers/vehicle-braking-steep-grades-field-experiment-results-980369 |
| HJ24 | Hjort, Bruzelius, Kharrazi & Yang 2024, *A Method for Obtaining Reference Friction Values…* (Springer LNME, pp. 50–56) | [full] | https://research.chalmers.se/publication/543381/file/543381_Fulltext.pdf |
| KAR22 | Karyotakis et al., AVEC'22 (ABS braking data; studded, Nordic and EU tyres) | [full]; packed snow only, no ice table | https://web-test.research.chalmers.se/publication/534217/file/534217_Fulltext.pdf |
| TCS11 | TCS Schneekettentest 2011 (score sheet) | [full] | https://www.tcs.ch/mam/Digital-Media/PDF/Booklets/Schneekettentest-2011.pdf |
| TCS21 | TCS/ÖAMTC Schneekettentest 2021 | [full]; snow only, no ice | https://www.tcs.ch/mam/Digital-Media/PDF/Info-Sheet/schneeketten-test-2021.pdf |
| AMS12 | auto motor und sport, *Schneeketten im Test* (14 Nov 2012) | [full]; few numbers | https://www.auto-motor-und-sport.de/test/schneeketten-im-test-welches-ketten-system-ist-das-beste/ |
| ADAC-M | ÖAMTC/ADAC *Detailablauf Reifentests* (method document) | [full] | https://www.oeamtc.at/Detailablauf+Reifentests.pdf/40.111.400 |
| CAL16 | Caltrans/UC Davis AHMCT CA16-2732, Table 3 (reproduces the Hayhoe NCHRP table) | [full] for the table; the NCHRP table itself is [secondary] | (CA16-2732 PDF, previously retrieved) |
| TM15 | Tekniikan Maailma 17/2015, English edition | [full]; already known, re-split by category below | https://wp.tekniikanmaailma.fi/wp-content/uploads/2015/07/tm_17_2016_english.pdf |
| BDE19 | Black Donuts Engineering for Traficom (2019), *Effects of the stud decree on studded tyres* | [full] | https://www.traficom.fi/sites/default/files/media/regulation/Study%20on%20the%20effects%20that%20the%20decree%20on%20tyre%20studs%20has%20had%20on%20currently%20available%20studded%20tyres.pdf |
| MOOT16 | Moottori 3/2016, summer vs studded tyres on lake ice | [full] | https://www.moottori.fi/uutinen/ei-kesaa-talven-keskelle-nain-huonosti-kesarenkaat-toimivat-talvikelissa/ |
| SW03 | Stiftung Warentest, AutoSocks (23 Oct 2003) | [full]; already known | https://www.test.de/Neu-am-Markt-Anfahrhilfe-AutoSocks-Keine-gute-Wahl-1133649-0/ |

I could not get full text for these: the Tyre Reviews test pages, the Tire Rack test pages, Consumer Reports, Teknikens Värld, the Vi Bilägare PDF tables (the connection failed), the ÖNORM V5117/V5121 texts (paywalled), the Strandberg "66 drivers" paper (ResearchGate 403; SWOV bot wall), and the full text of SAE 960959/960657.

---

### 1. Whole-vehicle ice braking (ABS) by tyre category

All rows use ABS unless noted otherwise.

| # | Source / label | Conditions | Tyre (category) | Result | Mean decel (my calc) | Ratio within test |
|---|---|---|---|---|---|---|
| 1 | VB10 [full] | Outdoor, Continental track at Arvidsjaur; 205/55 R16; 30→5 km/h; "about −2 °C" and "+1 °C" (n/s whether air or ice); car, drivetrain, ABS and runs n/s | Nokian Hakkapeliitta 7 (studded) | 23 m (−2 °C) / 26 m (+1 °C) | 0.150 / 0.132 g | 1.00 |
| | | | Conti VikingContact 5 (Nordic studless) | 28 m / 47 m | 0.123 / 0.073 g | 0.82 / 0.55 |
| | | | Conti WinterContact TS 830 (Central-European) | 35 m / "nearly 60 m" | 0.098 / ~0.057 g | 0.66 / ~0.43 |
| | | | worst studded (unnamed) | — / 35 m | — / 0.098 g | — / 0.74 |
| 2 | TUV01 [full] | Indoor artificial ice, Kaufbeuren ice stadium, Sep 2000; ice surface −3.6…−1.8 °C (air 2.4–7.7 °C); 20→5 km/h by Doppler radar; full brake with ABS; 195/65 R15; axle loads ~850 F / 810 R kg; run count n/s | VW Passat (FWD): Bridgestone Blizzak LM18 (CE winter) | 13.33 m; 1.09 m/s² | 0.111 g | 1.00 |
| | | | Passat: Pirelli P6000 (summer) | 14.83 m; 0.97 m/s² | 0.099 g | 0.88 |
| | | | Mercedes C200 (RWD): Blizzak LM18 | 15.54 m; 0.93 m/s² | 0.095 g | 1.00 |
| | | | Mercedes: P6000 (summer) | 17.00 m; 0.85 m/s² | 0.087 g | 0.90 |
| 3 | JAF17N [full conditions] + known metres | Shibetsu proving ground; 氷盤路 (ice slab), 13 Feb 2017; 40→0 km/h; ABS on; mean of 3 runs; all tyres new; vehicle, drivetrain, tyre sizes and temperature n/s | summer 105.4 m; Japanese studless 78.5 m; all-season 101.1 m | — | 0.060 / 0.080 / 0.062 g | summer 0.75 and AS 0.78 of studless |
| 4 | JAF13 [full] | Shibetsu, Jan 2013; 40→0 km/h; ABS on; mean of 3 runs; vehicle and tyres n/s | ice slab 84.1 m; black ice 69.5 m; (compacted snow 20.2 m; wet 11.0 m) | — | 0.075 / 0.091 g (snow 0.31; wet 0.57) | — |
| 5 | TM15 [full] (known range, split here by grade mapping) | Ford Focus (FWD); 205/55 R16; 50→0 km/h; ABS on; average over several temperatures, outdoor plus indoor hall | 12 studded: 40.3–58.5 m | — | 0.244–0.168 g | — |
| | | | 7 Nordic non-studded: 55.6–64.2 m. Bridgestone Blizzak WS80 (Japan-made studless) has the lowest ice-braking grade (6), consistent with ≈64 m | — | 0.177–0.153 g | Nordic best / studded best = 0.72 |
| 6 | Tyre Reviews mixed-category test [snippet] | speed n/s in the snippet (another snippet mentions "35 km/h … to standstill", unverified); conditions n/s | Hakkapeliitta 9 (studded) 24.23 m; Hakkapeliitta R3 (Nordic) 26.78 m; Bridgestone WR Snowproof (CE winter) 43.25 m; worst ≈57.9 m (category n/s, "139 %" longer than best) | — | if 35→0 (my calc): 0.199 / 0.180 / 0.111 / 0.083 g | 1.00 / 0.90 / 0.56 / 0.42 |
| 7 | Vi Bilägare all-season vs winter vs Nordic vs studded, via Tyre Reviews [snippet] | 25→5 km/h; temperature n/s; size reported as 205/55 or 205/60 R16 | studded 9.9 m; Nordic 11.06 m; Conti AllSeasonContact 15.09 m; CE winter "≈3.5 m behind Nordic" (≈14.5 m) | — | 0.238 / 0.213 / 0.156 / ≈0.16 g | 1.00 / 0.90 / 0.66 / ≈0.68 |
| 8 | Tire Rack 2026 all-weather vs winter [snippet; sources conflict] | 2025 Toyota Camry (FWD); 215/55 R17; ice braking from 12 mph (19.3 km/h) to 0; "near-freezing" | winter 35.7–45.9 ft; all-weather 50.6 and 53 ft; all-season 55 and 57.7 ft | — | winter 0.105–0.135; AW 0.091–0.095; AS 0.083–0.088 g | AS / best winter ≈ 0.62–0.65; AW / best winter ≈ 0.68–0.70 |
| 9 | Tire Rack 2012 (Civic) [snippet] | 12→0 mph | studless 35.1 ft; touring AS 53.6 ft | — | 0.137 / 0.090 g | 0.65 |
| 10 | Tire Rack 2008 [snippet] | 10→0 mph | studless 21 ft 2 in; AS 39 ft 10 in | — | 0.158 / 0.084 g | 0.53 |
| 11 | Tire Rack 2026 new-winter test [snippet] | 19→0 km/h | Blizzak IcePeak 10.88 m; VikingContact 8 12.59 m | — | 0.131 / 0.113 g | — |
| 12 | Consumer Reports [snippet] | indoor rink in Connecticut; 10→0 mph | best winter ≈25–26 ft; AS 42 ft; worst >47 ft (Tahoe, 2011) | — | 0.134 / 0.080 / <0.071 g | — |
| 13 | WhatCar [snippet] | 12 mph; year and tyres n/s | winter mean 12.5 m; summer +6.5 m | — | 0.117 / 0.077 g | 0.66 |
| 14 | Tyre Reviews 2024 Nordic friction test [snippet] | 225/45 R17 | Michelin CrossClimate 2 (all-weather): "nearly twice" the best winter tyre's distance (best 10.69 m) | — | — | AW ≈ 0.5 of best Nordic |
| 15 | KZ22 [full] | Ford Transit minibus, 2070 kg kerb; summer ContiVanContact 200 205/65 R16C (≈1 mm below new tread); thin black ice on asphalt at about −1 °C; ABS, ASR and ESP on | ~52→0 km/h: 46.44 m, MFDD 2.27 m/s², peak 3.75 (8 runs) | — | 0.23 g MFDD | — |
| | | | ~31→0 km/h: 12.94 m, MFDD 2.87 m/s² (10 runs) | — | 0.29 g | — |
| 16 | EDDIE94 [secondary via KZ22] | flooded frozen track; summer tyres | ABS 1.28–1.96 m/s²; ABS off 1.47–1.57 m/s² | — | 0.13–0.20 / 0.15–0.16 g | — |
| 17 | MS96 [secondary via KZ22] | black ice; −42…−4 °C (abstract) | thick undamaged black ice 1.18–2.55 m/s²; thin, partly damaged 1.67–4.81 m/s² | — | 0.12–0.26 / 0.17–0.49 g | — |
| 18 | MOOT16 [full] | lake ice with sleet on top; +1…+2 °C; 50→5 km/h by V-Box; not a controlled test; run count n/s | Volvo V60 FWD on new summer tyres vs Hakkapeliitta 8 studded: ">15 %" longer; 1991 Volvo 940 RWD on worn summer tyres: 65 % longer | — | — | summer/studded decel ≈ 0.87 (new) and 0.61 (worn) |

Method notes:
- **ADAC/ÖAMTC/Stiftung Warentest [full method]:** ice braking with ABS, 20→5 km/h, on smooth horizontal artificial ice (Contidrom). Ice lateral force is measured against a guide rig with two load cells over 1–6° slip angle. Results are published only as grades or %-of-reference, never in metres.
- **Tuulilasi caveat [full, VB 2011 page]:** Tuulilasi brakes on ice and snow with ABS but "with the rear brakes disconnected", which lengthens distances. Its distances understate whole-vehicle deceleration.
- **EDDIE94 [abstract]:** decelerations on ice and snow ranged 0.10–0.30 g. Interface temperature dominated: the same tyre on the same surface gave "double or half" the traction on a different day. On smooth ice, summer, all-weather and winter tyres were "very similar". MAC96 [abstract]: "the term 'ice surface' is not well defined" and friction varies "by large percentages".
- **BDE19 [full]:** removing 25 % of studs cut the composite ice-grip index (braking 20→5, acceleration 5→20, circle) by 5–14 %, mean 9 %. Conditions: FWD VW Golf, indoor ice arena (Ylöjärvi) near the melting point, 5 runs per tyre with control-tyre correction.

### 2. Snow chains, textile socks and sprays on ice

| # | Source / label | Base tyre and vehicle | Ice result | Ratio |
|---|---|---|---|---|
| 1 | JAF17N [full conditions] + known metres | Chains on **summer** tyres; non-metal chain, axle n/s (JAF fits chains on the driven axle); 40→0 km/h, ABS, 3-run mean | chain 59.0 m (0.107 g); AutoSock 99.2 m (0.063 g); spray chain 112.8 m (0.056 g); summer 105.4 m (0.060 g) | chain decel 1.79× summer and 1.33× studless; sock 1.06× summer; spray 0.93× summer |
| 2 | TUV01 [full] | AutoSock on **summer** P6000, fitted on both axles for braking; ice −3.6…−1.8 °C; 20→5 km/h, ABS | Passat 10.24 m, 1.41 m/s² (0.144 g); Mercedes 12.01 m. Report gives 1.13 m/s² "new" and 1.29 m/s² "used", while the % column (138.2 / 122.8) appears swapped | sock-on-summer vs CE winter tyre: 1.33× (Passat), 1.23–1.39× (Mercedes) |
| 3 | TUV01 [full] | Same, traction 5→15 km/h; full throttle in 2nd gear; ESP off; socks on driven axle only; 830/830 kg axle loads; ice −4.2…−3.6 °C | Passat (FWD): winter 0.32, summer 0.20, sock 0.72 m/s². Mercedes (RWD): winter 0.39, summer 0.28, sock 0.60 m/s² | sock traction 3.6× summer (Passat), 2.1× (Merc); vs winter 2.3× / 1.5× |
| 4 | TUV01 [full] | Same, 16 m-diameter circle (mean of the 5 best of 10 laps) | lap time, Passat: winter 16.1 s, summer 16.3 s, sock 19.1 s. Mercedes: 18.0 / 17.3 / 17.1 s | lateral (my calc, path radius assumed 8 m): Passat 0.124 / 0.121 / 0.088 g; Mercedes 0.099 / 0.108 / 0.111 g. Socks *reduced* lateral grip on the FWD Passat (lateral force about 0.71× bare summer) |
| 5 | TUV01 / ÖNORM V5117:1996 [full] | AutoSock vs ÖNORM reference chain | acceleration 24.4 % of reference chain (pass requirement ≥ 70 %); tensile force on snow 39.6 % (requirement ≥ 70 %). Result: failed snow-chain certification in 2001; surface for the acceleration test n/s | — |
| 6 | TUV01 [full], snow | Chains and socks on **winter** tyres; snow braking 40→5 km/h | Passat: winter 2.72, +sock 2.84, +chain 2.73 m/s². Mercedes: winter 2.79, +chain 2.69 m/s² | chains on winter tyres = 0.97–1.01× winter alone in ABS braking |
| 7 | AMS12 [full; partial numbers] | Chains on **winter** tyres; vehicle n/s; full stop from 40 km/h on ice | The winter tyre alone stopped "about five metres sooner" than with chains; the article attributes this to the ABS being tuned for winter tyres | chains on winter tyres < winter tyre alone (absolute distance n/s) |
| 8 | SW03 [full] | AutoSock on **winter** tyres (ref. Conti TS 790 195/65 R15) | ice "Haftung" (grip) 70 % of the tyre alone; snow 98 % | sock on winter = 0.70× winter |
| 9 | TCS11 [full scores] | 205/55 R16; "Eis" weighted 0.1; sub-scores for ABS braking on ice and traction on ice | Classic chains: ABS-ice score 50–84 %, ice traction 62–91 %. Innovations (column order as I parsed it: RUD Hybrid, Pewag Snox, Michelin Easy Grip, AutoSock, RUD Softspike): ABS-ice 48 / 88 / 37 / 24 / 28 %; ice traction 80 / 88 / 47 / 18 / 22 %. Sprays: 18 / 0 % and 15 / 0 % | Scores are a points scale, not physical units; the mapping is n/s. Column alignment for the innovations is my parse |
| 10 | ADAC 2011 via Auto Bild [secondary] | — | grades only: steel chains "gut"–"sehr gut" on ice; Easy Grip "befriedigend"; AutoSock and RUD Soft Spike "ausreichend"; Snow Grip spray "mangelhaft" | — |
| 11 | ÖAMTC 2008 (Der Standard) [secondary] | — | textile aids on ice: "ungehindert" (unhindered) continued sliding when braking | qualitative only |
| 12 | CAL16 Table 3 (Hayhoe NCHRP) [full table / secondary origin] | Locked-wheel braking on ice; device on rear axle only | highway tyres 0.08; steel chains (rear) 0.19; plastic chains (rear) 0.065; studded (rear) 0.09. Vehicle "traction" on ice: 0.024 / 0.13 / 0.011 / 0.032 | steel chains 2.4× highway tyres in locked braking; plastic chains 0.8× |
| 13 | JAF17C [full] | FWD compact; 9 % ice slab, 50 m long; flat start; 3 runs | studless alone failed; studless + chains climbed (summer + chains not tried on ice) | — |
| 14 | JAF18C [full] | Prius (FWD), non-metal chain on summer tyres, **compacted snow**, 40→0 km/h, ABS | chains on front (driven) wheels 28.0 m; on rear 35.3 m | rear-mounted chains give 0.79× the deceleration |

Test standards:
- **ÖNORM V5117 (chains), V5119 (trucks), V5121 (non-chain devices) [secondary via CAL16 and TÜV]:** testing covers braking, acceleration and cornering on snow and ice, compared with a reference V5117 chain. The only numeric threshold I found is "≥ 70 % of the reference chain" for acceleration and tensile force, from the 1996 edition quoted in TUV01. Ice-specific thresholds and test temperatures are n/s.
- **CAL16:** these standards do not set an absolute μ, and no US agency has one.

### 3. ABS on ice: efficiency and ABS vs locked wheels

| Source | Surface | Result |
|---|---|---|
| NHTSA05 Table 4.10 [full] | Wet basalt tiles (an ice surrogate; nominal PFC 0.2, trailer PFC at 40–20 km/h 0.28–0.33); 5 light vehicles × 2 loads | ABS decel 0.195–0.271 g. ABS decel / trailer peak μ = 0.65–0.92 (mean ≈ 0.80; my calc from 10 values) |
| NHTSA05 Table 4.13 [full] | Same, ABS vs all four wheels locked | ABS / locked = 0.77–1.21. A locked skid beat ABS in 8 of 10 conditions. Basalt slide/peak = 0.81 (Table 4.14), so a locked wheel used about 81 % of peak, more than ABS in most cases. Wet Jennite slide/peak = 0.45 and wet concrete 0.67 |
| NHTSA05 [full] | Recommendation | Compare ABS against the 4-wheels-locked deceleration, which it calls the likely emergency outcome "on ice", where nominal PFC is 0.25 |
| NHTSA99 [full] | 9 vehicles, 18 stopping situations; no ice surface tested | ABS stops were shorter on most surfaces; loose gravel was the exception (longer) |
| HJ24 [full] | VTI BV12 rig vs Volvo XC60; Northern Sweden snow and ice | Snow (>40 tyres): mean ABS friction ≈ **0.85 × slip-curve peak**. Ice: slip curves show "a quite marked peak at low brake slip", so ABS friction was estimated from the 5–55 % slip-window integral, which is below the peak (the ratio is n/s). The studded tyre beat the Nordic and EU tyres on all ice except frosted ice, where all tyres had very high friction. Wheel load ±50 % had a "very small effect". Testing 30 vs 50 km/h showed no clear difference |
| EDDIE94 [abstract] | Flooded frozen track | ABS "slight advantage" in deceleration in most conditions; never lost directional control with ABS on; often lost it with ABS off |
| KZ22 [full] | Black ice at −1 °C, ABS on | Rise time to maximum deceleration 1.35 s on ice vs 0.48 s dry at 50 km/h. MFDD/peak = 2.27/3.75 = 0.61, so a large share of the stop happens before full deceleration |
| CAL16 / Hayhoe [secondary] | Ice | Braking μ is the same 0.08 with or without 4-wheel ABS; ABS doubles "controllability" (0.16 vs 0.08) |

**Implication:** ideal ABS deceleration = g·μ_peak is optimistic by about 15–35 % even before any μ error:
- ABS/peak ≈ 0.85 on snow (HJ24).
- ABS/peak ≈ 0.65–0.92 on a low-μ surrogate (NHTSA05).
- Ice slip curves are sharper than snow ones (HJ24).

### 4. Downhill braking (no measured icy-downhill test found)

| Source | Conditions | Level | 9 % downhill | Ratio | Implied μ_eff (my calc) |
|---|---|---|---|---|---|
| JAF18 [full] (vehicles from Best Car [secondary]) | Shibetsu, 14 Feb 2018; **compacted snow**; new studless tyres; 40→0 km/h; ABS; runs and temperature n/s. Wagon R FWD 790 kg; Prius FWD 1370 kg; C-HR 4WD 1470 kg; Land Cruiser Prado 4WD 2090 kg | all four 20–22 m (0.29–0.31 g) | 2WD 29–33 m; 4WD 35–40 m; Prado "about 2×" level | 2WD 1.4–1.6; 4WD 1.7–1.9; Prado ≈2.0 | grade-only physics with μ = 0.30 predicts 30.1 m (ratio 1.43). 2WD implies μ 0.28–0.31 (consistent). 4WD implies 0.25–0.27, and the Prado ≈0.24, i.e. 10–20 % below level |
| NAV98 [abstract] | Dry and wet asphalt; 1, 7, 13, 21 and 28 % grades; car and utility vehicle; ABS on/off | — | — | mean drag factor showed a "non-linear decreasing relationship" with downgrade | n/s |

I found no stopping-distance test on a measured icy downgrade. Searches covered Japanese (凍結 下り坂 制動), Swedish/Finnish and English sources.

### 5. Traction vs braking, and lateral vs longitudinal, for the same tyre on ice

| Source | Traction (vehicle level) | Braking (vehicle level) | Lateral | Notes |
|---|---|---|---|---|
| TUV01 [full] | Passat FWD: winter 0.032 g, summer 0.021 g. Mercedes RWD: 0.040 g / 0.029 g (5→15 km/h, full throttle, no ESP) | 0.111 / 0.099 g; 0.095 / 0.087 g | circle ≈0.12 g (Passat), ≈0.10–0.11 g (Merc) (my calc, r = 8 m) | Vehicle traction/braking = 0.21–0.42. Traction tests used 50/50 axle load, so driven-tyre traction μ ≈ 0.064 (Passat winter) and 0.080 (Merc winter), giving traction μ / braking decel ≈ 0.58–0.85. Full-throttle wheelspin with no TC biases traction low. Lateral/braking ≈ 1.05–1.2 |
| TM15 [full] (known) | Focus FWD, 5→20 km/h: studded 0.069–0.121 g; Nordic 0.054–0.063 g | 0.168–0.244 g; 0.153–0.177 g | lap times only | Vehicle traction/braking ≈ 0.35–0.5. With ≈60 % front load (n/s), tyre traction/braking ≈ 0.6–0.8 |
| KZ22 [full] | black ice: peak 3.18 m/s²; mean 0→50 km/h 1.30 m/s² (0.13 g); drivetrain n/s; ASR on | MFDD 2.27 m/s², peak 3.75 | 2.65 / 2.30 m/s² (left/right; 0.27 / 0.23 g) in steady circle at 11–14 km/h | peak traction/peak braking 0.85; mean traction/MFDD 0.57; lateral/MFDD 1.0–1.17 |
| CAL16 Hayhoe [secondary] | RWD vehicle traction: highway tyres 0.024; studded 0.032; steel chains 0.13; 4WD 0.064 | locked 0.08 / 0.09 / 0.19 / 0.08 | "controllability" = braking value | 4WD traction 0.8× braking; RWD traction about 0.3× (rear-axle share × efficiency) |
| VB all-season test [snippet] | studded 5→25 km/h 4.55 s → 0.124 g (table alignment uncertain) | 0.238 g | n/s | ratio ≈0.52 at vehicle level |
| Tire Rack 2026 [snippet] | Bridgestone WeatherPeak (all-weather) 0→20 km/h 6.17 s → 0.092 g (FWD Camry) | AW 0.091–0.095 g | n/s | vehicle traction ≈ braking. A FWD car would then imply tyre traction μ > braking decel. Single snippet value; unverified |

---

### Synthesis: how each simulator row compares with the evidence

Main finding: across independent whole-vehicle tests, mean ABS ice deceleration falls in these bands:
- summer, all-season, all-weather and Central-European winter: **0.06–0.11 g** on smooth or near-0 °C ice.
- Nordic and Japanese studless: **0.07–0.21 g**, typically 0.12–0.15.
- studded: **0.13–0.24 g**, typically 0.15–0.20.

Below about −2 °C and on rough ice, values rise toward the upper ends. On thin black ice over asphalt, or rough ice, summer tyres reached 0.13–0.29 g (KZ22, EDDIE94, MS96). Ice temperature and roughness dominate tyre type (EDDIE94, MAC96, VB10).

| Simulator row | Braking μ in sim | Evidence (vehicle mean ABS decel, g) | Verdict |
|---|---|---|---|
| summer | 0.09 | JAF 0.060; TÜV 0.087–0.099; WhatCar 0.077; Tyre Reviews "worst" ≈0.083; but thin black ice 0.23 (KZ22) | **Roughly supported** for cold artificial ice. **1.5× too high** for JAF near-0 °C ice slab. Too low for thin black ice on textured asphalt |
| all-season | 0.13 | JAF 0.062; Tire Rack 0.083–0.090; CR 0.071–0.080; Tire Rack 2008 0.084; one outlier 0.156 (VB, 25→5) | **Contradicted: 1.4–2.1× too high** |
| all-weather | 0.15 | Tire Rack 2026 0.091–0.095; CrossClimate 2 ≈0.5× best Nordic | **Contradicted: ≈1.6× too high.** Relative to all-season it is supported (+5–10 %) |
| winter (CE winter) | 0.19 | TÜV 0.095–0.111; VB10 0.098 (−2 °C) and 0.057 (+1 °C); Tyre Reviews 0.111; VB snippet ≈0.16 | **Contradicted: 1.2–3.3×, typically ≈1.8×** |
| winter (if meant as Nordic or Japanese studless) | 0.19 | JAF studless 0.080; Tire Rack 0.105–0.158; CR 0.129; VB10 0.123 / 0.073; TM15 0.153–0.177; Tyre Reviews 0.180; VB snippet 0.213 | **Too high by 1.0–2.6×, typically ≈1.4×.** The sim has no separate CE/Nordic split, yet within one test Nordic beats CE by 1.25–1.6× |
| studded | 0.24 | VB10 0.150 / 0.132; TM15 0.168–0.244; Tyre Reviews 0.199; VB snippet 0.238 | **Upper bound only**, typically 1.2–1.6× too high. Studded is the least temperature-sensitive (VB10: −12 % from −2 to +1 °C, against −40 % for Nordic and CE) |
| chains on all-season | braking 0.22 | JAF chain on summer 0.107 g (1.8× summer); Hayhoe locked steel chains 0.19 (2.4× highway tyres) but plastic 0.065. On winter tyres, chains *lengthen* ABS ice stops (AMS12) and are neutral on snow (TÜV, 0.97–1.01×) | Absolute value **contradicted (≈2× too high vs JAF)**. Ordering chains > winter tyre is **contradicted** for ABS braking when the base is a winter tyre. A multiplier of about 1.8× over the base summer/all-season tyre is **supported only for summer/AS bases**. For metal chains it is plausible; non-metal and plastic chains vary (0.8–1.8×) |
| socks on all-season | (0.15, 0.14, 0.10) | Braking on summer base: JAF 1.06×; TÜV 1.23–1.39× (cold artificial ice). On winter base: 0.70× (SW03). Traction on summer base 2.1–3.6× (TÜV). Lateral on summer base 0.71–1.03× (TÜV). Scores and grades: ice ABS 24 % vs chains 50–84 % (TCS11), "ausreichend" (ADAC). ÖAMTC: sliding continues | Braking multiplier ≈1.05–1.4× the base is **supported** (sim +8 %); absolute value too high, as for all-season. Traction gain is **under-modelled** in the sim (+25 % vs measured +100–260 %). Lateral should not exceed the base tyre (sim keeps it at +0 % vs all-season: OK). On a winter base, socks *reduce* ice grip (untested in the sim) |
| traction vs braking | traction ≈ braking −0.01 (chains: traction > braking) | Tyre-level traction ≈ 0.6–0.85 × braking (TÜV, TM15; inferred via axle-load share). Hayhoe chains: vehicle traction 0.13 vs braking 0.19 | **Weakly contradicted:** traction μ is probably 15–40 % below braking μ on ice. Chain traction > braking is **untested or contradicted** (Hayhoe shows chain traction below braking at vehicle level) |
| lateral vs braking | lateral ≈ 0.67–0.80 × braking | Steady low-speed circle vs straight ABS: 1.0–1.2 (TÜV, KZ22). ADAC measures lateral at 1–6° slip angle; Shoop & Coutermarsh: lateral peak at 2–4° | **Contradicted for steady cornering:** lateral is about equal to or above mean ABS longitudinal deceleration. Caveats: the circle radius is my assumption, and the circles were run at low speed with ESC |
| ABS efficiency | ideal (a = g·μ) | ABS/peak 0.85 on snow (HJ24); 0.65–0.92 on wet basalt (NHTSA05); 4-wheel lock ≥ ABS in 8/10 basalt cases; slow ramp on ice (MFDD/peak 0.61, KZ22) | **Contradicted:** apply an efficiency of about 0.75–0.90, plus a ramp or reaction allowance |
| downhill | grade physics only | Compacted snow at 9 %: 2WD matches grade physics (ratio 1.4–1.6 vs 1.43 predicted); heavy 4WD 1.7–2.0 (μ_eff −10 to −20 %). No ice data | Grade physics is **supported** for light 2WD. An extra mass or 4WD penalty is **suggested** (n = 2 vehicles, not isolated from tyre size). **Untested on ice** |

**JAF 2017 cross-check (ice slab, 40→0 km/h, ABS).** Sim braking μ divided by JAF mean decel:

| Row | Sim μ | JAF decel (g) | Ratio |
|---|---|---|---|
| summer | 0.09 | 0.060 | 1.5 |
| all-season | 0.13 | 0.062 | 2.1 |
| winter vs Japanese studless | 0.19 | 0.080 | 2.4 |
| chains | 0.22 | 0.107 | 2.1 |
| socks | 0.14 | 0.063 | 2.2 |

These match the reported 1.7–2.5× overestimate. JAF's ice slab is at the slippery end: JAF 2013 measured 0.075 g on its ice slab and 0.091 g on its black ice.

**Relative ordering (braking decel / studded or best tyre in the same test):**
- **Sim:** summer 0.38; all-season 0.54; all-weather 0.63; winter 0.79.
- **Evidence:**
  - Central-European winter: 0.43–0.68 (VB10, Tyre Reviews, VB-AS).
  - Nordic: 0.55–0.90, with the low end at +1 °C.
  - All-season: 0.53–0.78 relative to the best studless (Tire Rack, CR, JAF, VB-AS).
  - Summer: 0.42 (Tyre Reviews worst; the category is my inference), 0.75 (JAF vs studless), 0.88–0.90 (TÜV vs CE winter on cold artificial ice).
- **Reading:** the sim's ordering is reasonable, but it under-represents the temperature effect. Near 0 °C, studless/studded ratios collapse to about 0.4–0.55, while on cold artificial ice summer, CE and all-season tyres converge (TÜV 0.88–0.90; EDDIE94 "very similar").

**Evidence gaps (n/s, not guessed):**
- Ice temperature is missing for JAF 2013 and 2017, Tire Rack and Consumer Reports.
- No measured downhill ice stop exists.
- No tested chain or sock lateral μ on ice besides TÜV's sock circle.
- No ÖNORM ice thresholds.
- No Japanese studless tyre in a Nordic test with ice temperature, apart from the TM15 Blizzak WS80 (≈64 m, near the bottom).
- No full-text ice ABS-vs-locked dataset on real ice (EDDIE94 and MAC96 are abstract-only).
