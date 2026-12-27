# Vehicle dynamics evidence notes (Phase 10C.6B)

Compiled 2026-12-27 from public sources. Companion to [vehicle_validation_10c6b.md](vehicle_validation_10c6b.md).

## Reading conventions

- **Read (full text)**: I extracted the PDF text locally with Ghostscript `txtwrite` or read the HTML page directly. The location in the source is given.
- **Abstract only**: only the abstract or landing page was readable.
- **Snippet only**: the value comes from a search-engine snippet or a secondary summary. I could not open the source. Do not use these values without verifying them.
- **Secondary report**: a press or magazine article that describes a primary test (for example, a JAF test reported by a Japanese car-news site). The primary page was not read.
- **Garbled**: the text extraction scrambled equation layout. I reconstructed the equation and say so in the row.
- **Derived**: I computed the value myself from cited inputs. It is **not** a measurement and is listed only in Section 4.
- Units are given as in the source. μ means tyre–road peak friction coefficient unless stated otherwise.
- Values in this file come from tests on real vehicles or tyres, from regulations, or from design standards. None of them comes from simulator output.

---

## 1. Measurement / equation table (one row per value)

Abbreviations:
- CIV = CRREL Instrumented Vehicle.
- KRC = Keweenaw Research Center, Michigan.
- FF = front-engine front-wheel drive.
- n/s = not stated.

### 1A. Snow motion resistance, snow traction and immobilisation (Topic 4)

| ID | Citation | URL | Location | What was measured / equation, value | Vehicle | Tyre | Surface | Temp | Speed | Grade | n / spread | How read | Applicability notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | Richmond, P.W. (1995) *Motion Resistance of Wheeled Vehicles in Snow*, CRREL Report 95-7 | https://rosap.ntl.bts.gov/view/dot/14081/dot_14081_DS1.pdf | p.4, eq 1 and ρf table | Sinkage `z = h(1 − ρ0/ρf)`. Theoretical final density ρf = 0.50 Mg/m³ for p_max ≤ 210 kPa, 0.55 for > 210 kPa, 0.60 for > 350 kPa, 0.65 for > 700 kPa. The CIV uses 0.50. | CIV (4×4 light truck, about 6.8 kN front and 5.5 kN rear wheel load) | Michelin LT235 XCH4 at 103 kPa and 179 kPa | Undisturbed dry seasonal snow over a packed base | Air about −5 °C (App. A, one day) | Towed at about 5 km/h | Nearly level | — | Read (full text) | Empirical. Snow depths 10–37 cm, densities 0.11–0.25 Mg/m³. |
| S2 | Richmond 1995 (as S1) | same | p.4, eq 4 | Shallow-snow resistance used in the NRMM at the time: `R_s = 68.083 (ρ0·a·w)^0.9135`. R_s is per wheel in N. ρ0·a·w is in kg/m: ρ0 is initial density, a is the tyre arc length in contact with snow, w is maximum tyre width. | Fitted to wheeled and tracked military vehicles (Richmond et al. 1990) | Military tyres and tracks | Undisturbed shallow snow | n/s | Low | Level | CR 95-1 gives r² = 0.39 for this equation (see S10) | Read | Not fitted to passenger cars. Rest of the vehicle data was "whole vehicle resistance ÷ number of wheels". |
| S3 | Richmond 1995 | same | p.4, eqs 2, 3, 5 | Leading-tyre fits: `R_s = 15.62(ρ0aw)^1.2676` (1993 CIV), `11.25(ρ0aw)^1.58` (1988–89 CIV), combined `21.313(ρ0aw)^1.1918`. The combined fit has r = 0.58 versus 0.76 for eq 3; the text calls it "r value", which may mean r². | CIV | LT235 XCH4 | Undisturbed snow 10–37 cm, 0.11–0.25 Mg/m³ | about −5 to +2 °C (App. A) | about 5 km/h | Level | Fig. 3 scatter | Read | Large scatter. Coefficients differ by year, so treat the exponent as uncertain (0.91–1.58). |
| S4 | Richmond 1995 | same | p.7, eq 6 | Stepwise regression found depth h and `4a/(πr)` the best predictors, with r² = 0.68. Wheel width and density were not significant. | CIV | same | same | — | — | — | — | Read, but eq 6 coefficients **garbled** ("66.148 … 51915 … ±490.26") | Do not use the coefficients. Use only the finding that depth and arc length dominate. |
| S5 | Richmond 1995 | same | Table 3 (front columns) | Free-rolling **leading** (front) tyre resistance coefficients R/V of about 0.046–0.18 in undisturbed snow. Negative values in the same table are driven-wheel tests. | CIV, front wheel load about 6.5–7.3 kN | LT235 XCH4 | 10–37 cm, 0.11–0.25 Mg/m³ | Winter, Jan–Feb 1993 | about 5 km/h | Level | 38 rows | Read from the extracted table row; column alignment approximate | Rolling resistance of a fresh-snow "first pass" for a light-truck tyre. |
| S6 | Richmond 1995 | same | Table 7 | First-axle R/V was 0.0241–0.0265 at 12.7–13.6 cm and 0.11 Mg/m³ (test 0126g). It was 0.0724–0.1271 at 10.8–18.6 cm and 0.23 Mg/m³ (tests 0202g/h). Averages for axles 1–4: 0.0253 / 0.0154 / 0.0094 / 0.0069 at 0.11 Mg/m³, and 0.0955 / 0.0376 / 0.0709 / 0.0152 at 0.23 Mg/m³. | CIV | same | Undisturbed snow, then repeated wheel passes | Winter | about 5 km/h | Level | 6 rows per set | Read | Snow density changes resistance about 4× at similar depth. Later wheel passes see much less resistance. |
| S7 | Richmond 1995 | same | pp.8–9, Tables 4–5 | Trailing (rear) tyre `R/V = 0.0169`, 95% CI 0.0138–0.0199, for dry snow under 0.22 m deep and under about 0.25 Mg/m³. Measured extremes run from 0.0 up to a value printed as "0.64" (probably 0.064). | CIV (rear about 5.5 kN/wheel) | same | Undisturbed snow | Winter | about 5 km/h | Level | 26 observations after outliers removed (sets 1, 2, 4, 7) | Read | Applies only to wheels that follow in a compacted rut. |
| S8 | Richmond 1995 | same | pp.9–13, Table 6, Fig. 8 | At about 36 cm, roughly the undeflected tyre radius, the CIV in front-wheel drive **became immobilised** when snow piled against the bumper. Front chains were needed to collect data. Ground clearance was 14.0 cm (torsion-bar brackets) and 19.1 cm (front differential). Vehicle sinkage was about 28 cm. Undercarriage drag was about 734 N and 770 N, which is 22% of total resistance or 1.14 × R_s. The NRMM multiplier is 1.25. Trailing-tyre R/V behind a driven tyre was 0.057–0.077. | CIV, total vertical load about 25.3 kN | LT235 XCH4, then chains | Deep snow 32–36 cm, 0.16 Mg/m³ | Winter | Steady, a few km/h (Fig. 11) | About 1.9–2.0° **downhill** | 2 tests | Read | Direct evidence that clearance and undercarriage drag cause immobilisation at about 30–36 cm for a light-truck-sized 4×4 in front-wheel drive. |
| S9 | Richmond 1995 | same | p.16, eqs 7–8 | Improved algorithm. Final density `ρf = 0.519 + 0.0023·p_max` (kPa). Eq 8, **garbled**, reconstructed as `R_s = 13.6041(ρ0·w·a)^1.26 + (0.0475·L2 + 0.0246·L3)·h_r`. L2 and L3 are half the loads on the 2nd and 3rd axles. `h_r = 1` if h ≤ 0.22 m, otherwise `h/0.22`. | Military vehicle database plus CIV | — | Undisturbed snow | — | — | — | Fig. 15 shows predicted vs. observed | Read, garbled | Verify against the PDF figure before coding. The trailing coefficients are higher than for the CIV because trailing axles of large vehicles carry more load. |
| S10 | Richmond, Shoop & Blaisdell, *Cold Regions Mobility Models*, CRREL Report 95-1 (tpub.com HTML mirror) | https://coldregionsresearch.tpub.com/CR95_01/CR95_010010.htm | "Figure 2. Vehicle traction on snow" page, eqs 2–4 | Gross traction on shallow snow: `T_gross,i = 0.851·N_i^0.823·A_i` (kN, N_i in kPa, A_i in m²), with r² = 0.97. Data from military vehicles fall within 9–16% of predicted. Resistance eq 3 (= S2) has r² = 0.39. | Wide range of wheeled and tracked military vehicles | n/s | Shallow snow | n/s | — | — | Contact pressure 10–250 kPa | Read; exponents reconstructed | Implied traction coefficient is `0.851·N^−0.177`, for example about 0.33 at 200 kPa (**derived**). Passenger-car contact pressures of about 200–250 kPa are at the top of the range. |
| S11 | CR 95-1 mirror | https://coldregionsresearch.tpub.com/CR95_01/CR95_010013.htm | "Undisturbed snow over ice" | Snow over ice deeper than 1 cm: `T_gross = 0.127·N^(0.6?)·A`. The exponent is **garbled**. At about 1 cm the snow/ice interface "would have effectively no strength". R_terrain is taken as 0. | HMMWV, HEMTT, SUSV (Fig. 7) | — | Snow over ice | — | — | — | — | Read, garbled exponent | Model for fresh snow on an icy base. |
| S12 | CR 95-1 mirror | https://coldregionsresearch.tpub.com/CR95_01/CR95_010014.htm | "Deep snow" | Deep snow is defined as sinkage > 2/3 wheel radius, or sinkage > ground clearance. Processed or packed snow is assumed ≥ 0.55 Mg/m³. Packed-snow traction is rendered as `T_gross = 0.321·N^0.97·A`. | Military | — | Deep, packed | — | — | — | — | Read; equation rendering uncertain | Gives an immobilisation criterion based on clearance. |
| S13 | CR 95-1 mirror | https://coldregionsresearch.tpub.com/CR95_01/CR95_010015.htm | Deep-snow resistance multipliers | Wheeled vehicles, ρ0 < 0.15: ×1.5 if sinkage ≥ r, and add 1.5 if sinkage ≥ clearance. ρ0 ≥ 0.15: ×1.5 if 0.666r ≤ z < r, ×2.5 if z ≥ r, and add 1.5 if z ≥ clearance. The authors say the model "will yield conservative output". | Military | — | Deep snow | — | — | — | Partly analytical, partly observation ("lacking quantitative data") | Read | Weak empirical basis, flagged by the authors themselves. |
| S14 | CR 95-1 mirror | https://coldregionsresearch.tpub.com/CR95_01/CR95_010009.htm | "Shallow snow" | Critical density 0.55 Mg/m³. Shallow snow means the pressure bulb reaches the ground and sinkage is below clearance. Sinkage guideline z ≈ 2/3 r. Inputs are depth and density only. | — | — | — | — | — | — | — | Read | Definitions only. |
| S15 | CR 95-1 mirror | https://coldregionsresearch.tpub.com/CR95_01/CR95_010023.htm | Table 3 | Internal motion resistance coefficient for wheeled vehicles: 0.0150 on superhighways, primary roads and ice; 0.0250 on secondary roads; 0.0175 or 0.0150 cross-country depending on Pfg. | Military wheeled | — | Listed surfaces | — | — | — | — | Read; table partly garbled | Hard-surface baseline for rolling resistance (see Topic 8). |
| S16 | Fujimoto, Kawashima, Kawamoto, Watabe, Murata (2023) "Assessment of the vulnerability to strandings of vehicles on compacted-snow road surfaces", *J. Japanese Soc. Snow and Ice* 85(4):223–240 | https://www.jstage.jst.go.jp/article/seppyo/85/4/85_223/_article/-char/en | Abstract | Minimum pit depth at which stranding occurs (d_sp) and maximum snow depth with no stranding (H_smax). d_sp is higher for 4WD passenger cars and for loaded vehicles, and lowest for 2-t FR trucks. d_sp rises linearly with drive-wheel outer diameter. | Passenger cars (2WD/4WD), trucks, combination vehicles | n/s in abstract | Compacted-snow test course with pits | n/s | Start from rest | n/s | n/s | **Abstract only**. The PDF downloaded, but its Japanese text could not be extracted, so no numbers are available. | Most relevant primary source on stranding depth. Numbers still need to be read from the PDF. |

### 1B. Grades, hill starts, drivetrain (Topics 1–3)

| ID | Citation | URL | Location | What was measured / value | Vehicle | Tyre | Surface | Temp | Speed | Grade | n / spread | How read | Applicability notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| G1 | JAF user test "4WDなら雪道でも安心？2WDと登坂・ブレーキ性能を比較", Feb 2018, Shibetsu, Hokkaido. Reported by Best Car Web. | https://bestcarweb.jp/feature/column/1687580 | Article body | **Climb:** on a 9% grade all four cars reached the top. On a 20% grade the two FF cars lost traction partway, and the two 4WD cars cleared it. | Suzuki Wagon R FF 790 kg; Toyota Prius FF 1,370 kg; Toyota C-HR 4WD 1,470 kg; Toyota Land Cruiser Prado 4WD 2,090 kg | New studless, all cars; sizes n/s | Compacted snow (圧雪路) | n/s | Start condition n/s | 9%, 20% | 1 run reported per car | **Secondary report** of the JAF test | Best direct evidence of a drivetrain threshold on packed snow. FF failed between 9% and 20%; 4WD passed 20%. |
| G2 | JAF user test, reported by Kuruma News (2019-04-12; photos dated 2018-12-17) | https://kuruma-news.jp/post/120311 | Article body | At about 6° (≈10.5%), from a flat run-up only summer tyres failed. From a mid-slope start, summer, all-season and spray "chain" all failed. At about 11° (≈19.4%), from a flat run-up only studless succeeded; from mid-slope nothing succeeded. On an icy slope of about 5° (≈8.7%), studless could not climb without chains. | Unnamed FF compact car | Summer; studless; all-season; summer + AutoSock; summer + spray; summer + non-metal chain | Packed snow; ice | n/s | Flat run-up vs. stop-and-start on the slope | 6°, 11°, 5° (ice) | n/s | **Secondary report** | Shows that **hill starts from rest on the slope are much harder than climbing with momentum**. Degree-to-% conversions are mine. |
| G3 | JAF user test, reported by Best Car Web (2022-12-14) | https://bestcarweb.jp/feature/column/558641 | Article body | At 12% on packed snow, summer tyres failed in every case, while chains or AutoSock fitted to summer tyres cleared a mid-slope start. At 20% on packed snow, studless cleared from a flat start but failed from a mid-slope start, and chains or socks on summer tyres failed even from a flat start. At 9% on ice, summer, studless and chains-on-summer all failed; studless plus chains cleared. | FF compact | as G2, plus chains | Packed snow 12% and 20%; ice 9% | n/s | Flat vs. mid-slope start | 12%, 20%, 9% | n/s | **Secondary report**. Probably the same JAF test as G2, so do not double-count. | On ice, a 9% grade defeats FF even on studless tyres. |
| G4 | JAF chain test (15% and 20%, about 50 m), via matome.response.jp | https://matome.response.jp/articles/1101 | — | All device types climbed 15%. Only metal diamond-pattern (亀甲型) chains climbed 20%. | n/s | Various chains and socks | Snow | n/s | n/s | 15%, 20% | n/s | **Snippet only** | Verify before use. |
| G5 | Japan Road Structure Ordinance, Art. 25 (MLIT English translation) | https://www.mlit.go.jp/road/road_e/q4_standard_3.html | Art. 25(2); Art. 21 | **Compound grade ≤ 8%** on roads in severely snowy or cold areas. The general compound-grade limits are about 10–11.5%, or 12.5% at 20–30 km/h in unavoidable cases; the mapping to design speeds is garbled. A climbing lane is considered when the grade exceeds 5%. | — | — | Design | — | — | — | — | Read (page) | Compound grade combines longitudinal grade and superelevation. It is a design limit, not a vehicle capability. |
| G6 | MLIT, tyre-chain regulation (チェーン規制) | https://www.mlit.go.jp/road/bosai/fuyumichi/tirechains.html | Page body | Chain regulation applies on **steep pass sections with past snow strandings**, during exceptional snowfall. **Studless tyres alone are not allowed**, and 4WD must also fit chains. There are 13 sections: 6 national routes and 7 expressways. No numeric grade criterion is given. | All | Chains required | Heavy snow | — | — | "Steep" (no number) | — | Read (page) | The rule is tied to stranding history on steep grades, not to a stated % threshold. |
| G7 | Iowa DOT Design Manual 2B (citing AASHTO Green Book 7th ed., 2018) | https://iowadot.gov/design-manual/chapter-2-alignments/2b-superelevation | Section 2B, Table 2B.1 | e_max is limited to **8%** in Iowa "to reduce the risk of slow moving vehicles sliding down a superelevated roadway during winter conditions". New construction uses 6%; urban usually 4%. Design f_max runs from 0.32 at 15 mph to 0.08 at 80 mph. | — | — | Design | — | — | — | — | Read | f_max is design **demand**, not measured friction supply. A cross-slope of 8% exceeds μ on wet ice, which is below 0.08 (see C1). |
| G8 | AASHTO *A Policy on Geometric Design* 1994 excerpt (Univ. Idaho mirror, now dead) | (dead link) webpages.uidaho.edu/niatt_labmanual/.../Superelevation.htm | — | About 8% superelevation is "a logical maximum to minimize slipping across a highway where snow and ice are factors". The rate cannot exceed the cross slope on which slow or stopped vehicles would slide on icy pavement. | — | — | Icy pavement | — | — | — | — | **Snippet only** (page 404) | Consistent with G7. |
| G9 | TxDOT Roadway Design Manual 4.8.1, Table 4-11 | https://www.txdot.gov/manuals/des/rdw/chapter-4--basic-design-criteria/4-8-vertical-alignment/4-8-1-grades.html | Table 4-11 | Maximum grades are about 5–12% for local and collector roads depending on terrain and speed. Urban local is 8%. Up to 15% may be used in very constrained conditions. **There is no winter provision.** | — | — | Design | — | — | — | — | Read; row-to-speed mapping garbled | AASHTO-style limits. Steeper local and last-mile streets exist in practice. |
| G10 | Caltrans / UC Davis AHMCT (2016/2018) *Evaluation of Devices for Improving Traction Control in Winter Conditions*, CA16-2732 | https://dot.ca.gov/-/media/dot-media/programs/research-innovation-system-information/documents/f0016930-ca16-2732-finalreport.pdf | pp.28–29 | California chain controls. R-1: snow tyres (mud and snow) acceptable. R-2: snow tyres acceptable only on 4WD/AWD. R-3: additional traction devices required. Studs are allowed 1 Nov – 30 Apr. Wyoming defines a chain as two side loops with ≥ 9 cross chains. Nevada requires ≥ 85% contact-patch coverage for automatic chains. | — | — | — | — | — | Not grade-based | — | Read | Chain control is tied to conditions, not to grade. |
| G11 | German StVO §3(4) | https://www.gesetze-im-internet.de/stvo_2013/__3.html | §3(4) | The speed limit with snow chains is **50 km/h**, even under the most favourable conditions. | All | Chains | — | — | — | — | — | Read | Speed penalty for chains. |
| G12 | Trafikverket, "När kommer plogbilen till din väg?" | https://www.trafikverket.se/resa-och-trafik/underhall/sa-skotervi-vagar/vintervaghallning/nar-kommer-plogbilen-till-din-vag/ | Page body | Ploughing starts at **1 cm** of snow for road classes 1–3 (2/3/4 h to complete), 2 cm for class 4 (5 h), and 3 cm for class 5 (6 h). Below −6 °C, some snow and ice may remain. | — | — | — | — | — | — | — | Read | Maintained Swedish roads rarely carry more than a few cm of loose snow; unmaintained last-mile streets can carry much more. |
| G13 | NHTSA Light Vehicle Inertial Parameter Database: Heydinger et al. (1999), SAE 1999-01-1336, "Measured Vehicle Inertial Parameters – NHTSA's Data Through November 1998" | https://www.lfs.net/attachment/44487 (copy of the SAE paper) | Database listing; 1998 MY entries | **Static front-axle share** (= 1 − a/L) and **h/L**, computed from the listed CG position, CG height and wheelbase (driver-only load). <br>FWD sedans: front share 0.586–0.639, h/L 0.19–0.23. <br>4WD SUVs: front share 0.485–0.559, h/L 0.225–0.280. <br>RWD pickups (empty): front share 0.563–0.601, so the driven rear axle carries only about 0.40–0.44; h/L 0.18–0.25. <br>FWD minivans: front share 0.555–0.612. <br>RWD vans: front share 0.538–0.550. <br>Loading to GVWR always moves the CG rearward (paper text). | 49 entries, 879–2,667 kg (some duplicates with outriggers) | OE | Static | — | — | 0 | Error bounds ±0.5% CG (VIMF) | Read; shares computed by me from the database columns (**derived ratios of measured data**) | Most useful public source for axle-share and CG-height priors. US 1998 fleet. |
| G14 | Ashok, IIT Hyderabad ME5670 lecture notes (based on Gillespie 1992) | https://people.iith.ac.in/ashok/VD/VD_L1_2_2015.pdf | "Dynamic axle loads", "Loads on grades" | Moment balance including `W·h·sinΘ`. A positive grade transfers load from the front to the rear axle. Interstate grades are "limited to 4%", primary and secondary roads to 10–12%. | — | — | — | — | — | — | — | Read; equations are images and were not extractable | Confirms the structure only. Gillespie and Wong themselves were **not read**. The equations in Section 4 are derived by me. |

### 1C. Braking, stopping distance and downhill (Topic 5)

| ID | Citation | URL | Location | What was measured / value | Vehicle | Tyre | Surface | Temp | Speed | Grade | n / spread | How read | Applicability notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B1 | Iowa DOT Design Manual 6D-1 (AASHTO SSD) | https://iowadot.gov/design-manual/chapter-6-geometric-design/6d-1-sight-distance | Eqs 6D-1_1, 6D-1_2, Example 6D-1_1 | `SSD = 1.47Vt + 1.075V²/a` (US units). On grade, `d_B = V²/(30[(a/32.2) − G])`, with a downgrade entered as a positive G that is subtracted. t = 2.5 s; a = 11.2 ft/s² (3.4 m/s²). Worked example at 60 mph on a 6% downgrade: d_B ≈ 416.9 ft, SSD ≈ 640 ft. Grades above 3% materially affect braking distance. | Design vehicle | — | Assumes a = 3.4 m/s², roughly μ ≈ 0.35 | — | — | ±G | — | Read | a = 3.4 m/s² is a comfortable dry or wet design value. It is **not achievable on snow or ice** (see B2). The method has no winter-friction adjustment. |
| B2 | JAF user test (2017), reported by Kuruma News 2020-12-21 | https://kuruma-news.jp/post/329040 | Article table | Braking from **40 km/h** to a stop. Packed snow: summer 29.9 m, studless 17.3 m, all-season 22.7 m. Ice: summer 105.4 m, studless 78.5 m, all-season 101.1 m. | n/s | Six new tyre types; three reported | Packed snow; ice (氷盤路) | n/s | 40 km/h | Level (implied) | n/s | **Secondary report** | Implied mean deceleration as μ_eff = v²/(2gd) (**derived**): packed snow 0.21 / 0.36 / 0.28; ice 0.060 / 0.080 / 0.062. |
| B3 | JAF 2018 Shibetsu test (as G1) | https://bestcarweb.jp/feature/column/1687580 | Article body | ABS stops from 40 km/h. **Level: all four cars 20–22 m** (μ_eff ≈ 0.29–0.32, derived). **9% downhill: FF 29–33 m; 4WD 35–40 m.** The Prado needed about 2× its level distance. There is no notable FF vs 4WD difference on level ground. | as G1 | New studless | Compacted snow | n/s | 40 km/h | 0% and −9% | Ranges per group | **Secondary report** | **Measured evidence that AWD/4WD does not improve braking.** The heavier 4WD cars stopped longer downhill. |
| B4 | Forkenbrock, Flick & Garrott (1999) SAE 1999-01-1287 (NHTSA ABS programme) | https://www.nhtsa.gov/sites/nhtsa.dot.gov/files/sae1999-01-1287.pdf | — | ABS stops were shorter than ABS-disabled stops on most surfaces. **On loose gravel, stopping distance increased by 27.2% on average.** The gravel was #617 crushed limestone about 5.1 cm deep. | 9 light vehicles | OE | Various, including loose gravel | n/s | n/s | Level | n/s | **Snippet only** (PDF returned 403) | Analogue for loose snow, where locked wheels can build a wedge. No snow or ice data were found from this programme. |
| B5 | Hayhoe, G. (1982) *Evaluation of Winter-driving Traction Aids*, NCHRP staff digest, as reproduced in Caltrans CA16-2732 Table 3 | Caltrans report URL (G10) | p.27, Table 3 | "Representative" coefficients for ice / snow / wet. **Locked-wheel braking:** highway tyres 0.08 / 0.15 / 0.4; steel chains (rear only) 0.19 / 0.27 / 0.4; plastic chains (rear) 0.065 / 0.27 / 0.4; studded (rear) 0.09 / 0.175 / 0.4; four-wheel drive 0.08 / 0.15 / 0.4; ABS (4-wheel) 0.08 / 0.15 / 0.4. **Traction (vehicle level):** highway 0.024 / 0.03 / 0.19; snow tyres (rear) 0.024 / 0.055 / 0.19; steel chains 0.13 / 0.17 / 0.19; plastic chains 0.011 / 0.17 / 0.19; studs 0.032 / 0.055 / 0.19; **4WD 0.064 / 0.12 / 0.37**. **Controllability:** ABS-4W and 4WD 0.16 / 0.30 / 0.8; highway 0.08 / 0.15 / 0.4. | n/s (traction values look like a RWD car) | As listed | Ice, snow, wet | n/s | n/s | n/s | n/s | Read (secondary table) | The Caltrans authors note that it gives "very little information on how the friction values are computed". Shows the expected ordering (4WD helps traction, not braking) but is 1970s technology. |
| B6 | VTI press release (2023) on VTI report "Test av åretruntdäck" (DiVA diva2:1806748) | https://via.tt.se/pressmeddelande/3383644/vti-avrader-fran-aretruntdack-inte-trafiksakra | Body | All-season tyres approved for winter: **snow braking distance 10–30% longer (mean 15%)** than the Nordic winter reference, and up to 40% for a non-approved tyre. **Ice: 25–50% longer (mean just over 30%).** Dry and wet asphalt in summer: 5–30% longer than the summer reference. | Passenger car | 14 all-season (11 winter-approved), Nordic reference, summer reference | Snow, ice, asphalt | n/s | n/s | Level | 14 tyres | Read (press release); full report **not read** | Tyre-category multipliers. |
| B7 | Hjort, M. (VTI), "Tyres and traffic safety", Nordisk Trafiksikkerhedsforum, Oct 2022 (slides) | https://nvfnorden.org/wp-content/uploads/2022/10/16-Tires-and-safety.pdf | Slides "Results from previous tyre tests" and "Allseason test Volvo XC60" | All-season vs Nordic: braking "up to 40% longer on snow, up to 50% longer on ice". European (Central-European) winter tyres were 45% longer on ice, against 53% for a tested summer tyre. On wet asphalt vs summer: Nordic up to 50% longer, all-season up to 35%. Reference ice braking friction 0.20 (BV12 rig, ice −3 °C) and 0.17 (indoor). Reference deceleration 3.6–4.4 m/s². | Volvo V60/V70 (205/55-16); Volvo XC60 | Studded new/used; Nordic new/used; European new/used; summer; all-season | Snow, ice (−3 °C), wet and dry asphalt | Ice −3 °C; asphalt +10–14 °C | Asphalt test at 80 km/h | Level | n/s | Read; tables **garbled** | Use only the stated percentages. |
| B8 | VTI report 875 (Hjort & Eriksson 2015), *Test av is- och snögrepp för slitna vinterdäck* | (VTI; SWOV record blocked) | English summary | Estimated braking distance was about **30% longer for Nordic studless** and **55% longer for European winter** tyres than for studded tyres on ice. Worn studded tyres lost 20–30% of performance, studless 10–15%. 77 tyres (27 new, 50 used). | Passenger car tyres | Studded / Nordic / European | Ice, snow | n/s | n/s | — | 77 tyres | **Snippet only** | Verify against the report. |
| B9 | VTI (1990) study, "Vinterdäcks väggrepp på is" (cited by SWOV) | https://swov.nl/en/publicatie/vinterdacks-vaggrepp-pa-road-grip-winter-ice | — | Studs can **halve braking distance on very slippery ice**. | n/s | Studded vs non-studded | Very slippery ice | n/s | n/s | — | n/s | **Snippet only** (SWOV blocked by bot check) | Old. |

### 1D. Tyre categories, chains, socks, slush, combined slip (Topics 6–7)

| ID | Citation | URL | Location | What was measured / value | Vehicle | Tyre | Surface | Temp | Speed | Grade | n / spread | How read | Applicability notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | Svendenius, J. (2007) *Validation of the Brush Model towards VTI-measurement data recorded in Arjeplog 2006*, Lund TFRT-7617 (IVSS Road Friction Estimation) | https://lup.lub.lu.se/search/files/4590032/8627412.pdf | Tables 4, 6, 7, 9 | **Longitudinal peak μ** (brake ramp to lock). Winter tyre on snow: 0.40 / 0.40 / 0.41 at 2 / 4 / 6 kN. Winter on ice: 0.10 / 0.078 / 0.081. Summer: snow 0.26, ice 0.077 (4 kN). **Studded: snow 0.51, ice 0.16.** <br>**Lateral peak μ** (±10° sweep; normal / corrected values). Winter on snow: 0.36–0.41. Winter on ice: 0.073–0.095. Summer: snow 0.296, ice 0.092–0.094. Studded: snow 0.448, ice 0.113. Winter on wet asphalt: 0.99–1.04 (lateral, from Hällered). | VTI BV12 tyre-test truck (Scania) | Winter: Continental ContiWinterContact TS810 215/55R16 (Central-European type). Summer: ContiSportContact 225/45R17. Studded: Gislaved Nordfrost 3 215/55R16. 2.5 bar. | Snow and ice at Colmis, Arjeplog | n/s | n/s | Level | Repeats per file; ice data "spread is large" | Read (full text) | Gives a **lateral/longitudinal ratio**: about 0.9–1.0 for the winter tyre on snow and ice, 0.88 for studded on snow, **0.71 for studded on ice**, and about 1.1–1.2 for summer. On snow, winter and studded tyres show **no distinct force peak**; force keeps rising with slip. |
| C2 | Ružinskas, Giessler, Gauterin, Wiese, Bogdevičius (2021) "Experimental investigation of tire performance on slush", *Eksploatacja i Niezawodność* 23(1):103–109, CC BY | https://publikationen.bibliothek.kit.edu/1000129857/105049210 | Table 1; Results §3 | Snow–water slush, ratio 5.5:1: **traction peak 0.30** (SD 0.031) at about 20% slip. Doubling the slush amount gave 0.27 (SD 0.026). **Braking peak 0.26** (SD 0.02). **Cornering peak 0.26 / 0.30** at ±4°. Crushed ice–water: 0.25, rising to **0.31** with more mixture. | Indoor drum test bench (KIT) | Asymmetric tread, 8 mm depth, Shore 56A (category not stated; the compound looks like a winter tyre, my inference) | Slush on drum | 0–1 °C | 50 km/h | — | 3–4 runs per condition | Read (full text) | Slush μ is about 0.25–0.31, and lower when the slush is deeper or contains more snow. Braking is below traction. |
| C3 | Kawato, Oyu, Sasaki (2015) "Measurement of coefficient of friction of the road surface in winter", *Jpn J. Forensic Sci. Technol.* 20(1):51–58 | https://www.jstage.jst.go.jp/article/jafst/20/1/20_680/_article/-char/en | Abstract | Slush under heavy traffic with little snow: **μ 0.35–0.40**. Melting slush: 0.40. Nearly melted, mostly water: **0.54**. Compacted-snow values are discussed qualitatively only. | Police test vehicle (n/s) | n/s | Slush, fresh snow, compacted snow (Aomori) | n/s | n/s | Includes a slope test | n/s | **Abstract only** | Field values above the drum values in C2. |
| C4 | Stiftung Warentest (23 Oct 2003) "Anfahrhilfe AutoSocks: Keine gute Wahl" | https://www.test.de/Neu-am-Markt-Anfahrhilfe-AutoSocks-Keine-gute-Wahl-1133649-0/ | Article | AutoSock on a good winter tyre reached **98% grip on snow and 70% on ice** relative to the bare winter tyre (100%). **Snow chains raise grip by about 50%** over a bare winter tyre. | n/s | Continental WinterContact TS790 195/65R15 T; also 225/45R17 | Snow, ice | n/s | n/s | n/s | n/s | Read (page) | Socks on top of a good winter tyre do not help, and on ice they hurt. The chain figure's method is not given. |
| C5 | Consumer Reports test, reported by Yahoo Autos (G. Petersen, 2 Jan 2016) | https://www.yahoo.com/news/tire-socks-alternative-snow-tires-130000231.html | Article | Distance to accelerate from **5 to 20 mph on snow**: all-season, no device 73 ft; AutoSock 58 ft; ISSE 58 ft; Michelin Easy Grip 49 ft; dedicated winter tyre 57 ft. Device speed limits are 25–30 mph. | 2012 Toyota Camry (FWD) | Michelin Premier A/S 215/60R16 | Snow | n/s | 5→20 mph | Level | n/s | Read (secondary) | Socks on **all-season** tyres give about 20–33% shorter traction distance, roughly equal to a winter tyre. |
| C6 | Caltrans CA16-2732 (as G10) | G10 URL | pp.15–16, 26–27 | The friction ellipse bounds combined Fx–Fy demand. ÖNORM V5117 certifies chains; ÖNORM V5121 (cars) and V5119 (trucks) compare devices against a reference chain on snow and ice in braking, acceleration and cornering. TÜV tested AutoSock in 2001. | — | — | — | — | — | — | — | Read | The standards were **not read**. No numbers given. |
| C7 | Blaisdell, G.L. (1983) *Driving traction on ice with all-season and mud-and-snow radial tires*, CRREL Report 83-27 | https://trid.trb.org/View/197735 | Abstract | No significant traction advantage on ice from tread design. Adhesion of the compound dominates, with a slight edge for all-season tyres. **Warmer ice generally reduced traction.** | CIV | All-season vs mud-and-snow radials (1980s) | Ice | Varied | n/s | — | n/s | **Abstract only** | Old tyre technology. Supports wet ice < cold ice. |
| C8 | Shoop & Coutermarsh (2006) SAE 2006-01-1627, and DTIC ADA471718 "Measurement of Lateral Tire Performance on Winter Surfaces" | https://saemobilus.sae.org/content/2006-01-1627/ | Abstract | **Ice:** lateral force peaks at 2–4° slip angle, then falls off significantly. **Packed snow:** reaches ≥ 90% of maximum by 7–10°. **Disaggregated snow:** approaches a maximum asymptotically near 15°. Tests at KRC, Feb 2005. | CIV / HMMWV tyres | n/s | Ice, packed snow, loose snow | n/s | n/s | — | n/s | **Abstract and snippet only** | Ice has a sharp peak, so ABS or ESC and driver control matter. Snow does not. |
| C9 | Salimi, Nassiri, Bayat, Halliday, lateral friction for winter road conditions (Can. J. Civ. Eng.), as cited in C2 | (via C2) | C2 Introduction | RT3-Curve lateral friction: ice about 55% below bare dry; light / moderate / heavy snow 69% / 75% / 81% below dry. | RT3 Curve device | n/s | Winter roads | n/s | n/s | — | n/s | Read as a **secondary citation** in C2 | Relative values only. |
| C10 | UNECE Regulation 117, Rev.4 Amend.5 (02 series Suppl. 13, in force 30 Sep 2021), §6.4.1.1 | https://www.marklines.com/statics/unece/pdf_202205/R117r4a5e_0.pdf | p.2 table | Minimum snow grip index (SG) relative to the SRTT for the "severe snow" (3PMSF) mark. **C1: 1.07 (brake-on-snow method), 1.10 (acceleration method).** C2: 1.02 (spin traction), 1.10 (acceleration). C3: 1.25 (acceleration). | — | — | Packed snow test track | Per Annex 7 | — | — | — | Read (full text) | Certification for a 3PMSF tyre needs only about 7–10% better snow grip than the summer-type reference tyre (SRTT). That is a low bar, consistent with the all-season results in B6–B7. |
| C11 | EU Tyre Labelling Regulation (EU) 2020/740, Annex I Part D | https://legislation.gov.uk/eur/2020/740/annex/I/part/4?view=plain | Part D, Part E | Severe-snow pictogram if the R117 snow-grip minimum is met. Ice grip uses "reliable, accurate and reproducible methods". **No numeric ice-grip threshold is on the page.** | — | — | — | — | — | — | — | Read | The ISO 19447 ice-grip threshold was not found. |
| C12 | CRREL SR-75 (1975?), Tyr-Trac vs chains (abstract) | https://trid.trb.org/View/29498 | Abstract | "Tyr-Trac out-performed chains in all areas"; chains are preferred in shallow snow for weight, cost and ease. | Military | Tyr-Trac vs chains | Snow | n/s | n/s | — | n/s | **Snippet only** | Not passenger cars. |
| C13 | Historical: HRB Proceedings vol. 27 paper 27-034 (1947), Iowa State | https://onlinepubs.trb.org/onlinepubs/hrbproceedings/27/27-034.pdf | — | Braking distances with tyre chains on ice were **2–4× those of bare tyres on dry concrete**. The shortest ice stops came from an ice-specific chain. A 1940s newspaper report says chains cut braking distance by 40–70%. | Cars and trucks | Chains | Ice | n/s | n/s | — | n/s | **Snippet only** (server refused connection) | Historical context only. |

### 1E. Rolling resistance (Topic 8)

| ID | Citation | URL | Location | What was measured / value | Vehicle | Tyre | Surface | Temp | Speed | Grade | n / spread | How read | Applicability notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RR1 | Regulation (EU) 2020/740, Annex I Part A | https://legislation.gov.uk/eur/2020/740/annex/I/part/1?view=plain | Part A table | Rolling-resistance coefficient classes for **C1 (passenger car)** tyres, in N/kN (×0.001 gives Crr): A ≤ 6.5; B 6.6–7.7; C 7.8–9.0; D 9.1–10.5; **E ≥ 10.6**. C2: A ≤ 5.5 … E ≥ 9.1. C3: A ≤ 4.0 … E ≥ 7.1. Measured per UNECE R117 Annex 6. | — | All C1 | Laboratory drum | Standard | 80 km/h (R117) | — | — | Read | Passenger-car Crr on a dry hard surface is about **0.0065–0.012**. Road values differ from drum values. |
| RR2 | CR 95-1 Table 3 (= S15) | S15 URL | Table 3 | Wheeled internal resistance coefficient **0.015** on primary roads and ice; 0.025 on secondary roads. | Military | — | Hard surfaces, ice | — | — | — | — | Read | Military tyres. Upper bound for cars. |
| RR3 | Richmond 1995 (= S5–S7) | S1 URL | Tables 3–7 | Snow adds R/V of about **0.017** for a trailing tyre in a rut, and **0.025–0.18** for a leading tyre in fresh snow 10–37 cm deep (strongly density dependent). These values are on top of hard-surface rolling resistance, which was subtracted. | CIV | LT235 XCH4 | Snow | Winter | about 5 km/h | Level | see S5–S7 | Read | Best quantitative snow resistance found. Light-truck tyre. |
| RR4 | Maruyama, Miura, Kimura (2017) "Impact of snow and ice on running resistance and fuel efficiency of heavy vehicle", *J. JSCE Ser. E1* 73(1):12–25 | https://www.jstage.jst.go.jp/article/jscejpe/73/1/73_12/_article/-char/en | Abstract | Coast-down running resistance is **higher on snow-covered road than on dry**. Regression on speed, IRI and snow density. | Heavy vehicle | n/s | Snow, ice | n/s | Coast-down | — | n/s | **Abstract only**, no numbers | Heavy vehicles only. |
| RR5 | Shimoda, S. (1958) "The Running Resistance of Automobiles on Road Surfaces Covered with Snow", *Trans. JSME* 24(146):738–742 | https://www.jstage.jst.go.jp/article/kikai1938/24/146/24_146_738/_article/-char/en | Abstract | Road resistance rises with snowfall on the road surface. | Automobiles | n/s | Snow | n/s | n/s | — | n/s | **Abstract only**, no numbers | The PDF exists but was not read. |

---

## 2. Per-topic summary with numeric ranges

### Topic 1: Maximum climbable grade and sustained uphill traction

- **Measured thresholds on real cars** all come from JAF tests read through secondary reports (G1–G3).
  - FF cars on new studless tyres on packed snow climb 9% but **fail at 20%**. 4WD cars on the same tyres clear 20% (G1).
  - FF on summer tyres fails on packed snow **even at about 10.5–12%** (G2, G3).
  - On **ice**, FF on studless tyres fails at **about 8.7–9%**. Studless plus chains succeeds (G2, G3).
- **Design guidance:**
  - Japan limits **compound grade to 8% in severely snowy or cold areas** (G5).
  - US guidance allows about 5–12% on local and collector roads, and up to 15% when constrained, with **no winter clause** (G9).
  - AASHTO limits **superelevation to about 8% because stopped vehicles slide on ice** (G7, G8).
  - Japanese chain regulation applies to "steep" pass sections with a stranding history, without a numeric grade (G6).
  - I found no Norwegian, Swedish, Swiss or Canadian numeric winter grade limits (see Section 3).
- **Physics** (derived, Section 4): with the NHTSA axle shares (G13) and the friction implied by the JAF stops (B2, B3), the quasi-static limits are:
  - **Packed snow, studless** (μ ≈ 0.30–0.36): FWD limit about 17–21%; AWD about 30–36%.
  - **Ice, studless** (μ ≈ 0.08): FWD limit about 5%; AWD about 8%.
  - These match the JAF pass/fail outcomes, but the agreement is only a consistency check. The tests used different cars and conditions.

### Topic 2: Hill starts from rest on slippery grades

- JAF found that **starting partway up the slope is markedly harder than climbing with a flat run-up**:
  - At about 6° (10.5%), all-season and spray devices fail a mid-slope start but pass with a run-up.
  - At about 11° (19.4%), nothing passed a mid-slope start, while studless passed with a run-up.
  - At 20%, studless passed with a run-up but not from a mid-slope start (G2, G3).
- No published measurement of start-from-rest with versus without traction control was found.
- There is no quantitative "static vs kinetic" μ for tyres on snow. The Lund data (C1) show no distinct peak on snow for winter or studded tyres: force keeps rising with slip. So a hill start depends on usable slip, not only on peak μ.

### Topic 3: FWD, RWD, AWD and 4WD

- **Axle shares (G13, measured, 1998 US fleet):**
  - FWD cars carry 59–64% of their weight on the driven front axle; h/L is about 0.19–0.23.
  - 4WD SUVs are 49–56% front; h/L 0.23–0.28.
  - **Empty RWD pickups have only about 40–44% on the driven rear axle.**
  - On a grade, load moves to the rear (G14).
- **Measured effects:**
  - 4WD climbs 20% packed snow where FF fails (G1). In the NCHRP table, 4WD gives about 2.7× (ice) and 4× (snow) the vehicle-level traction coefficient of a 2WD car on highway tyres (B5).
  - **AWD gives no braking benefit.** JAF found level stops equal (20–22 m), and on a 9% downhill the 4WD cars stopped **longer** (35–40 m vs 29–33 m) (B3). The NCHRP table shows the same locked-wheel braking for 4WD and 2WD (B5).
  - A Tyre Reviews test found AWD on all-season tyres beat FWD on winter tyres in acceleration and hill start, but FWD on winter tyres stopped about a car-length shorter. No numbers were given (Motor1 2021, URL https://www.motor1.com/news/551555/awd-fwd-snow-tire-test/, read).
- **No controlled FR (RWD) vs FF hill-climb measurement was found.**

### Topic 4: Snow resistance vs depth

- **Fresh-snow resistance for a leading tyre on a light-truck 4×4 (CRREL, measured):**
  - R/V ≈ **0.025 at 13 cm and 0.11 Mg/m³**.
  - **0.07–0.13 at 11–19 cm and 0.23 Mg/m³**.
  - Up to about **0.18** at 10–37 cm (S5, S6).
- **Trailing tyre in a rut:** about 0.017 (95% CI 0.014–0.020) when snow is under 22 cm deep (S7). It is higher in deeper snow, where snow falls back into the rut: 0.057–0.077 at 32–36 cm (S8).
- **Immobilisation:** at about 36 cm (≈ tyre radius), with ground clearance of 14–19 cm, a FWD-driven light-truck 4×4 stalled when snow piled against the bumper (S8). Undercarriage drag was about 22% of total resistance.
- **NRMM rules:** deep snow means sinkage > 2/3 r or sinkage > clearance, with resistance multipliers of 1.5–4.0 (S12, S13). The authors say these multipliers are not well supported by data.
- **Equations:**
  - NRMM resistance: R = 68.083(ρ0aw)^0.9135 (r² 0.39).
  - Sinkage: z = h(1 − ρ0/ρf).
  - Traction: T = 0.851 N^0.823 A (r² 0.97) (S2, S9, S10).
  - All were fitted to military vehicles and the CIV, **not passenger cars**.
- **Road agency:** Sweden starts ploughing at **1–3 cm** of snow (G12). The Japanese stranding study (S16) has the right design, but I read only the abstract.
- I found no direct measurement of passenger-car snow resistance vs depth.

### Topic 5: Downhill braking and stopping distance

- **AASHTO SSD:** braking term `V²/(30(a/32.2 − G))`, with a = 3.4 m/s². This roughly equals a design μ of 0.35 and is **not achievable on snow or ice** (B1).
- **JAF from 40 km/h:**
  - Packed snow: 17–30 m depending on tyre (implied μ_eff 0.21–0.36).
  - Ice: 78–105 m (implied μ_eff 0.06–0.08) (B2).
- **9% downhill on packed snow:** stopping distance rises from 20–22 m to 29–40 m. The heavier 4WD cars were worse (B3). A quasi-static `v²/(2g(μcosθ − sinθ))` with μ ≈ 0.29–0.31 predicts 29–32 m (derived), consistent with the FF cars.
- **ABS:** on loose gravel ABS lengthened stops by 27% (B4, snippet only). No snow or ice ABS-off comparison was found.
- **Tyre category multipliers:**
  - Nordic vs studded on ice: about +30% (B8, snippet only).
  - European winter vs studded on ice: about +55% (B8, snippet only).
  - All-season vs Nordic: snow +10–40%, ice +25–50% (B6, B7).
  - Summer vs studless: about +70% on packed snow and +34% on ice (B2, derived ratio).

### Topic 6: Combined longitudinal and lateral grip

- **Ratio of lateral to longitudinal peak** (C1, VTI rig):
  - Winter tyre: about 0.9–1.0 on snow and ice.
  - Studded: 0.88 on snow, **0.71 on ice**.
  - Summer: about 1.1–1.2.
  - So a circular friction envelope is a reasonable first assumption on snow. Studded tyres on ice are anisotropic.
- **Slip-angle shape:** on ice, lateral force peaks at 2–4° and then drops; on snow it saturates at 7–15° (C8).
- **Peak values:** winter tyre lateral μ is about 0.36–0.41 on snow and 0.073–0.095 on ice (C1). Slush gives about 0.26–0.30 in cornering and traction (C2).
- **Curve equation:** `e + f = V²/(gR)`, or V²/(15R) in US units (TxDOT, Iowa). The exact point-mass form `V² = gR(f + e)/(1 − fe)` is derived and was not found in a readable source. Design f_max is 0.08–0.32 (G7); it represents demand, not supply.
- Friction-ellipse concept: C6.
- Svendenius' combined-slip brush model exists (Lund thesis 2007). **Abstract only**; its combined-slip ice and snow data were "not further evaluated" in C1.

### Topic 7: Tyre categories, chains, socks, studs

- **Peak μ by tyre** (C1, VTI rig):
  - Ice: studded 0.16; Central-European winter 0.08–0.10; summer 0.077.
  - Snow: studded 0.51; winter 0.40; summer 0.26.
- **Chains:**
  - About +50% grip over a bare winter tyre (C4; method not given).
  - Locked-wheel braking with chains (NCHRP): ice 0.19 vs 0.08; snow 0.27 vs 0.15. Traction coefficient: ice 0.13 vs 0.024 (B5).
  - JAF: metal chains were the only device to climb 20% (G4, snippet only). Studless plus chains was the only setup to climb 9% ice (G3).
  - Speed limit with chains: 50 km/h in Germany (G11).
- **Socks:**
  - On a winter tyre: 98% grip on snow and 70% on ice (C4).
  - On all-season tyres: snow traction about equal to a winter tyre (C5).
- **3PMSF certification** needs SG ≥ 1.07 (braking) or ≥ 1.10 (acceleration) vs the SRTT (C10). That is a weak guarantee.
- **Studs:**
  - Up to halving braking distance on very slippery ice (B9, snippet only).
  - Nordic studless about +30% braking distance vs studded on ice (B8, snippet only).
  - No penalty on snow or wet asphalt (Trafikverket and VTI snippets).

### Topic 8: Rolling resistance

- **Passenger-car tyre Crr on hard surfaces:** 0.0065–0.0106+ (EU label classes A–E, laboratory) (RR1). Military wheeled 0.015 (RR2).
- **Snow adds** about 0.017 in a compacted rut, and **0.025–0.18 for a first pass through fresh snow 10–37 cm** (CRREL light truck, RR3).
- **Slush:** no passenger-car slush rolling-resistance number was found. Heavy-vehicle coast-down studies confirm an increase but the abstracts give no numbers (RR4, RR5).

---

## 3. Not found or not readable

- **Wong, *Theory of Ground Vehicles*; Gillespie, *Fundamentals of Vehicle Dynamics*:** **not read**. No public page showed the traction-limit or gradeability equations. The IIT lecture notes (G14) have the equations as images. The Section 4 equations are my own derivations.
- **AASHTO Green Book:** **not read** directly. The grade, superelevation and SSD material comes from state DOT manuals (Iowa, TxDOT). The 1994 superelevation quote is **snippet only**.
- **Norway N100, Sweden VGU, Swiss VSS, Canada TAC maximum-grade tables, and any winter grade clauses:** **not read / not found**. The N100 consultation tables were not opened.
- **Japan Road Structure Ordinance longitudinal-grade table:** not read; only Art. 25 (compound grade) was read.
- **CRREL reports on DTIC:** **not read** (HTTP 403). This covers CRREL 90-9 (SSM validation, traction vs density), CRREL 83-27 (ice traction, abstract only), SR 93 "Three approaches to winter traction testing", ADA471718 lateral tyre performance (abstract or snippet only), the Tyr-Trac vs chains report, and ERDC TR-20-26 (browser challenge).
- **Fujimoto et al. 2023 stranding depths:** **abstract only**. The PDF was downloaded, but its Japanese text did not extract (font encoding), so no cm values.
- **NHTSA ABS programme:** SAE 1999-01-1287 returned 403, so the 27.2% gravel figure is **snippet only**. No snow or ice ABS-on vs ABS-off data were found.
- **Hill-start tests with and without traction control:** **not found**.
- **Controlled FR vs FF hill-climb test:** **not found**. JAF FR material was qualitative only.
- **Passenger-car rolling resistance on snow or slush vs depth:** **not found**. Shimoda 1958 and Maruyama 2017 are abstract only, with no numbers.
- **VTI reports 875, 901, 1183 full text; Wallman & Åström VTI Meddelande 911A friction table:** **not read**. 1183 is known only through the VTI press release; 875 is snippet only; 911A was not found.
- **Statens vegvesen 2004 internal reports** (braking from 50 km/h, studded vs studless, ABS): **not read** (PDF did not extract).
- **Previati, Gobbi, Mastinu (2006) SAE 2006-01-0560** (winter tyres, socks and chains, longitudinal and lateral): **abstract only**, no numbers.
- **Shoop & Coutermarsh 2006/2007 lateral peak coefficients:** **abstract or snippet only**, no numbers.
- **ÖNORM V5117 / V5119 / V5121, EN 16662-1 thresholds; TÜV AutoSock 2001 report:** **not read**.
- **UNECE R117 / ISO 19447 ice-grip index threshold:** **not found** in the documents read.
- **Crash risk as a function of grade in winter:** **not found**. A Finnish source puts fatal-crash risk on "loose snow and slush" at 4.9× bare road; that figure is **snippet only** and not grade-specific.
- **TRB HRR 390 (1972) curve skid-speed paper:** **snippet only**. Its quoted speeds (61–75 mph on a 1,000-ft radius at μ = 0.1) cannot be reproduced with the point-mass formula, so do not use them.
- **HRB 1947 chain-braking paper:** **not read** (connection refused). **Snippet only.**
- **Kawato 2015 compacted-snow μ values:** **abstract only**.
- **Svendenius PhD thesis 2007 (combined-slip model):** **abstract only**.

---

## 4. Derived quantities (my calculations; not measurements)

All values below are quasi-static, ignore rolling and aerodynamic resistance, and assume peak μ is available at the driven wheels. Inputs are cited.

**Axle loads on grade θ (rigid-body statics):**
- W = weight, L = wheelbase, a = CG-to-front-axle distance, b = CG-to-rear-axle distance, h = CG height.
- `N_f = W(b·cosθ − h·sinθ)/L`
- `N_r = W(a·cosθ + h·sinθ)/L`
- The structure is consistent with G14.

**Traction-limited grade at constant speed:**
- FWD: `tanθ = μ(b/L)/(1 + μh/L)`
- RWD: `tanθ = μ(a/L)/(1 − μh/L)`
- AWD/4WD with ideal torque split: `tanθ = μ`

**Maximum grade (%)** for an FWD car (front share b/L = 0.62, h/L = 0.20), a RWD car (rear share a/L = 0.48), an empty RWD pickup (rear share 0.42) and AWD, using G13 shares:

| μ | FWD car | RWD car | RWD pickup, empty | AWD |
|---|---|---|---|---|
| 0.06 (ice, summer; B2) | 3.7 | 2.9 | 2.6 | 6 |
| 0.08 (ice, studless; B2, C1) | 4.9 | 3.9 | 3.4 | 8 |
| 0.10 | 6.1 | 4.9 | 4.3 | 10 |
| 0.16 (ice, studded; C1) | 9.6 | 7.9 | 6.9 | 16 |
| 0.20 | 11.9 | 10.0 | 8.8 | 20 |
| 0.27 (slush; C2) | 15.9 | 13.7 | 12.0 | 27 |
| 0.30 (packed snow; B3) | 17.5 | 15.3 | 13.4 | 30 |
| 0.36 (packed snow, studless; B2) | 20.8 | 18.6 | 16.3 | 36 |
| 0.40 (snow, winter; C1) | 23.0 | 20.9 | 18.3 | 40 |
| 0.51 (snow, studded; C1) | 28.7 | 27.3 | 23.9 | 51 |

**Consistency check against JAF (not a validation):**
- With μ ≈ 0.30–0.36 on packed snow, the FWD limit is about 17–21%. That matches FF failing at 20% while 4WD (limit 30–36%) passes (G1).
- With μ ≈ 0.08 on ice, the FWD limit is about 5%. That matches FF on studless tyres failing at about 8.7–9% on ice (G2, G3).
- Caveats: braking μ_eff from ABS stops is a whole-vehicle, slip-averaged value, not the driven-axle traction μ. Starting from rest on the slope reduces usable traction further (Topic 2).

**Stopping distance on grade:** `d = v²/(2g(μ·cosθ − sinθ))`. At 40 km/h on a 9% downhill:

| μ | Stopping distance |
|---|---|
| 0.31 | 28.7 m |
| 0.29 | 31.6 m |
| 0.25 | 39.5 m |
| 0.20 | 57.4 m |

JAF measured FF 29–33 m and 4WD 35–40 m (B3).

**μ_eff implied by JAF stops** (`v²/(2gd)`, 40 km/h):

| Tyre | Packed snow | Ice |
|---|---|---|
| Summer | 0.21 | 0.060 |
| Studless | 0.36 | 0.080 |
| All-season | 0.28 | 0.062 |
| Shibetsu level stops (studless) | 0.29–0.32 | — |

**Illustrative CRREL snow resistance for a car-sized wheel** (outside the fitted data):
- Inputs: r = 0.32 m, w = 0.20 m, h = 0.20 m, ρ0 = 0.15 Mg/m³, ρf = 0.50 Mg/m³.
- Sinkage z = 0.14 m; contact arc a = 0.31 m; ρ0·a·w = 9.3 kg/m.
- Eq 4 gives about 524 N per leading wheel; eq 5 gives about 306 N.
- With a wheel load of about 3.4 kN, that is a coefficient of roughly 0.09–0.15.
- This is extrapolation only. The equations were fitted to military vehicles and the CIV.
