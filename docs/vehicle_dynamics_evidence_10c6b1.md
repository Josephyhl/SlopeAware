# Phase 10C.6B.1 evidence notes: hill starts, drivetrain and vehicle geometry

Research notes compiled for [vehicle_dynamics_10c6b1.md](vehicle_dynamics_10c6b1.md). Public sources only; quotes are short; numbers marked as derived are our own calculations. Local scratch file names mentioned below are not part of the repository.

## Part 1. JAF winter hill-climb / hill-start tests: primary-source verification

Researched 2026-12-27. Public web only. Legend:
- **[PRIMARY-READ]**: original JAF page HTML read in full, and its result-table images downloaded and viewed.
- **[PRIMARY-VIDEO-DESC]**: the description and chapter list of JAF's official YouTube video were read. The video itself was not watched.
- **[SECONDARY]**: car-media report.
- **n/s**: not stated in the source.
- "(photo)": identified only from a photo on the JAF page, not from the text.

All four JAF tests were run at 交通科学総合研究所 (Institute of Traffic Science), Shibetsu, Hokkaido. The common index page is https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow (13 sub-tests).

None of the JAF pages states the temperature, transmission type, traction-control or ESC setting, tyre size or brand, or the friction coefficient of the slope. None of them gives a test-specific drive-axle load.

---

### T1 (G2 / G3): "雪道での登坂テスト" (snow hill-climb test by tyre type) [PRIMARY-READ]

- Page: https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/climbing-test
- Video: https://www.youtube.com/watch?v=eUt-gFHu1Mo, uploaded 2017-12-14, length 727 s [PRIMARY-VIDEO-DESC].
  - Chapters: 12% packed snow at 01:43; 20% packed snow at 06:53; 9% ice at 08:45.

**Conditions**
- **Date:** 2017-02-12 (Sun).
- **Vehicle:** text says "前輪駆動のコンパクトカー" (FWD compact car). Model n/s in the text; the photos show a Nissan Note. Mass, transmission and traction control: n/s.
- **Tyres:** all new. Six configurations:
  1. normal (summer) tyre
  2. studless
  3. all-season
  4. normal tyre + chain (a common non-metal type)
  5. normal tyre + AutoSock (textile)
  6. normal tyre + spray-on "chain"
- **Surfaces:**
  - 圧雪路 (packed snow): "雪が踏み固められた状態の路面"
  - 氷盤路 (ice, "アイスバーン")
- **Grades:** packed snow at 12% and 20%; ice at 9%. A JAF diagram gives the angles: 12% is "約6.8度" and 20% is "約11.3度". Ice 9% would be about 5.1° (JAF gives this figure on the 4WD page).
- **Slope length:** "坂道は全長50m".
- **Runs:** "テストはそれぞれ3回実施" (3 runs each). Per-run results n/s. The table gives one pass (○) or fail (×) per cell.
- **Start procedures:** two, on packed snow only.
  - (a) "平坦路から発進": start from the flat approach, then climb. Run-up length n/s.
  - (b) "坂道の途中から発進": a true hill start. The JAF diagram labels it "途中で停止し、再スタート" (stop part-way up, then restart). Stop position on the slope n/s.
  - The ice test used start (a) only, with studless and studless + chain.
- **Temperature:** n/s. **Measured time, speed or distance:** none. The result is pass or fail only.

**Results table** (image "勾配別の登坂可否（圧雪路）", transcribed; ○ = climbed, × = failed)

| Tyre | Flat start 12% | Flat start 20% | Hill start 12% | Hill start 20% |
|---|---|---|---|---|
| ① Normal (summer) | × | × | × | × |
| ② Studless | ○ | ○ | ○ | × |
| ③ All-season | ○ | × | × | × |
| ④ Normal + non-metal chain | ○ | × | ○ | × |
| ⑤ Normal + AutoSock | ○ | × | ○ | × |
| ⑥ Normal + spray chain | ○ | × | × | × |

**Ice, 9%, flat start only:** studless ×; studless + chain ○.

**Text notes**
- At 20% from the flat start, the other tyres "少し上れても、すぐにスリップ" (climbed a little, then slipped).
- With a mid-slope start at 20%, even studless tyres slipped and could not climb.

### Companion braking test, same site and vehicle setup [PRIMARY-READ]

- Page: "走れても止まれない、雪道のノーマルタイヤ", https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/normal
- **Date:** 2017-02-13 (the day after T1).
- **Method:** braking from 40 km/h with ABS active. Each value is the mean of 3 runs. The same six new tyre configurations were used on packed snow and on ice. Vehicle n/s in the text; the photos show the same grey Nissan Note as T1.

Braking distances from the chart image. The implied mean deceleration as a fraction of g is **my calculation** (v²/2gd with v = 11.11 m/s). It is not a JAF figure, and it is an ABS-braking value, not drive traction.

| Tyre | Packed snow (m) | Implied μ | Ice (m) | Implied μ |
|---|---|---|---|---|
| Normal | 29.9 | 0.21 | 105.4 | 0.060 |
| Studless | 17.3 | 0.36 | 78.5 | 0.080 |
| All-season | 22.7 | 0.28 | 101.1 | 0.062 |
| Non-metal chain | 28.4 | 0.22 | 59.0 | 0.107 |
| AutoSock | 20.1 | 0.31 | 99.2 | 0.063 |
| Spray chain | 24.1 | 0.26 | 112.8 | 0.056 |

These pair naturally with T1 as a same-site check on friction values. One example, my inference only: studless μ on ice ≈ 0.08 is below the 9% (sinθ ≈ 0.09) needed even with all four wheels driven, which is consistent with the studless × on 9% ice.

**Discrepancies with the secondary reports**
- **G2** (kuruma-news 120311, published 2019-04-12) [SECONDARY]: its "約6度と11度" and "傾斜約5度" are rounded from JAF's 6.8° (12%), 11.3° (20%) and about 5.1° (9%). The outcomes match the JAF table. G2 is reporting T1, the 2017 test.
- **G3** (bestcarweb 558641, published 2022-12-14) [SECONDARY]: grades and start modes match T1. My WebFetch summary of G3 implied that summer tyres were tested on 9% ice. JAF tested only studless and studless + chain on ice, so any claim of a summer-tyre result on ice is not supported by JAF. I did not re-check G3's exact wording.
- **Gap in G2 and G3:** neither says that all-season and spray chain succeed at 12% from the flat start but fail at 12% on a hill start. The JAF table shows this clearly.

---

### T2 (G1): "4WD なら雪道でも安心？2WD と登坂・ブレーキ性能を比較" (4WD vs 2WD on snow) [PRIMARY-READ]

- Page: https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/4wd-2wd-comparison
- Video: https://www.youtube.com/watch?v=pHbLO9u-npo, uploaded 2018-11-26, length 413 s [PRIMARY-VIDEO-DESC].

**Conditions**
- **Date:** 2018-02-14 (Wed).
- **Vehicles:** 車両重量 (vehicle mass) as printed in the JAF photo caption.

| Vehicle | Drive | Mass (JAF caption) |
|---|---|---|
| Suzuki Wagon R | 2WD (FWD) | 790 kg |
| Toyota Prius | 2WD (FWD) | 1,370 kg |
| Toyota C-HR | 4WD | 1,470 kg |
| Toyota Land Cruiser Prado | 4WD | 2,900 kg |

- **Notes on the vehicles:**
  - The text says the 2WD cars were "実験では前輪駆動車を使用" (front-wheel drive was used in the test).
  - The 4WD system type (part-time, full-time, on-demand), transmission and traction-control setting: n/s.
- **Tyres:** "各車、新品のスタッドレスタイヤを装着" (each car on new studless tyres). Size and brand n/s.
- **Surface:** packed snow. **Temperature:** n/s.
- **Hill test:** "上り坂（勾配9％と勾配20％）を上りきれるか" (can it climb the 9% and 20% upgrades?). The JAF diagram gives 9% ≈ 5.1° and 20% ≈ 11.3°.
  - **Start procedure:** the JAF diagram shows "スタート" on the flat, then "一定速度で登坂" (climb at constant speed). This is a **flat-approach climb, not a hill start**. Approach speed and run-up length n/s.
  - **Slope length:** n/s. It is probably the same 50 m test hill as T1 and T3, but that is not stated.
  - **Runs:** n/s.
- **Climb results:**

| Vehicle | 9% | 20% |
|---|---|---|
| Wagon R | ○ | × |
| Prius | ○ | × |
| C-HR | ○ | ○ |
| Prado | ○ | ○ |

  - Text: the 2WD cars slipped part-way up despite studless tyres. The 4WD cars "安定して上りきれた" (climbed stably).
- **Braking:** from 40 km/h with ABS, on the flat and on a 9% downhill. Distances from the chart; the downhill ratio is my calculation.

| Vehicle | Flat (m) | 9% down (m) | Ratio |
|---|---|---|---|
| Wagon R | 20.6 | 29.1 | 1.41 |
| Prius | 22.0 | 32.9 | 1.50 |
| C-HR | 22.0 | 35.3 | 1.60 |
| Prado | 20.0 | 39.6 | 1.98 |

  - Number of braking runs and whether the values are means: n/s.

**Discrepancies**
- **Prado mass:** the JAF caption prints **2,900 kg**, but G1 (bestcarweb 1687580) [SECONDARY] gives **2,090 kg**. The 150-series Prado's catalogue curb mass is roughly 2.0–2.4 t (my background knowledge, not verified here). JAF's 2,900 is probably a digit transposition, so treat the Prado mass as uncertain, about 2,090 kg.
- **G1's other figures** (9% all climbed; 20% FWD failed and 4WD cleared; 20–22 m flat, 29–33 m and 35–40 m downhill) match JAF.
- **G1 states no start procedure.** JAF's diagram shows a flat start with a constant-speed climb, so this is not a hill-start result.
- **Confound:** as G1 itself notes, the vehicles differ in mass, tyre size and wheelbase, so drivetrain is confounded with these.

---

### T3 (G4): "あなたのチェーンは急坂を上れますか？" (can your chains climb a steep hill?) [PRIMARY-READ]

- Page: https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/tire-chain-climbing
- Video: https://www.youtube.com/watch?v=V8vDR3fHEPk, uploaded 2019-11-26, length 232 s [PRIMARY-VIDEO-DESC].

**Conditions**
- **Date:** 2019-02-19 (Tue).
- **Vehicle:** "前輪駆動のコンパクトカー" (FWD compact). The photos show a blue Toyota Aqua (photo; model n/s in the text). Mass, transmission and traction control: n/s.
- **Tyres:** new normal (summer) tyres with chains on them. Three chain types:
  1. metal, tortoiseshell pattern (亀甲型)
  2. metal, ladder (はしご型)
  3. non-metal, urethane
- **Surface:** packed snow. **Temperature:** n/s.
- **Grades:** 15% and 20%. The JAF diagram gives "勾配 15%=約8.5度" and 20% = about 11.3°.
- **Slope length:** "坂道は全長50ｍ". The diagram marks "スタート 0m" on the flat and "ゴール 50m" on the slope, so this is a **flat start with run-up**, not a hill start. How much of the 50 m is flat is n/s.
- **Runs:** 3 per configuration, with per-run results published.

**Per-run results** (from the image; ○ = reached the top)

| Chain | 15% (runs 1/2/3) | 20% (runs 1/2/3) |
|---|---|---|
| Metal, tortoiseshell | ○ ○ ○ | ○ ○ ○ |
| Metal, ladder | ○ ○ ○ | Stopped at ~20 m / ~15 m / ~30 m |
| Non-metal, urethane | ○ ○ ○ | Stopped at ~15 m / ~10 m / ~15 m |

- **Distance reference:** whether the stopping distances are measured from the start (0 m) or from the foot of the slope is n/s. The 0–50 m diagram suggests from the start.
- **Text notes:**
  - The tortoiseshell chain made it to the top, but the tyres spun ("タイヤが空転") and the car's motion was unsettled.
  - The ladder and urethane chains began slipping as soon as they entered the slope.
  - JAF caveat: the results are one example and may vary with snow, drivetrain and tyre.

**Relation to T1:** in T1 the non-metal chain also failed 20% from the flat start, which is consistent with T3.

---

### T4 (extra, relevant to driven-axle modelling): "雪道でのタイヤチェーン、駆動輪以外に装着していませんか？" (chains fitted to the non-driven wheels) [PRIMARY-READ]

- Page: https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/tire-chain
- Related video: https://www.youtube.com/watch?v=GvaGRift-rk (not opened).

**Conditions**
- **Date:** 2018-02-15 (Thu).
- **Vehicle:** Toyota Prius (FWD), named in the text.
- **Tyres:** new normal tyres with new non-metal chains, fitted either on the front (driven) or the rear (non-driven) axle.
- **Surface:** packed snow.
- **Hill test:** 12% (JAF: about 6.8°). The diagram shows the start on the flat, then the climb. Slope length, number of runs and temperature: n/s.

**Results**
- **Chains on the front (driven) wheels:** climbed without slipping.
- **Chains on the rear (non-driven) wheels:** slipped part-way up and failed.
- **Turning test** (R = 6 m, entered at 30 km/h): chains on the rear caused large understeer.
- **Reference braking test** (40 km/h, ABS, flat): with chains on the rear, the stopping distance was about 7 m longer than with chains on the front. The exact values are in an image I did not transcribe.

---

### Other primary or near-primary sources on hill starts and stuck vehicles

1. **NILIM (Japan's national road research institute), Ikehara, Kawase and Kobayashi, "冬期道路の立ち往生車発生傾向", 土木技術資料 61-4 (2019), pp. 46–49** [PRIMARY-READ, full PDF].
   - URL: https://www.pwrc.or.jp/thesis_shouroku/thesis_pdf/1904-P046-049_ikehara.pdf
   - **Data:** MLIT "登坂不能車発生箇所データ" (sites where vehicles could not climb) on national-road-office routes, FY2011–2016, **4,578 sites**.
   - **Incidents by grade class** (count of incidents, not normalised by road length at each grade):

| Grade class | 0% | 1% | 2% | 3% | 4% | 5% | 6% | 7% | 8% |
|---|---|---|---|---|---|---|---|---|---|
| Incidents | 380 | 176 | 268 | 442 | 489 | **1,117** | 888 | 124 | 105 |

   - **Grade:** incidents peak in the 5–6% classes. JAF notes that many 0–1% cases are at intersections.
   - **Vehicle type:** large 62%, medium 22%, small (incl. passenger cars) 14%.
   - **Surface:** packed snow 72%, new or accumulated snow 14%, sherbet 8%, ice 5%.
   - **Temperature:** incidents concentrate at 0 to −4 °C.
   - **Chains:** fitted in 5% of cases, not fitted in 40%, unknown in 55%.
   - **Hokuriku interviews** (inland suburban roads, 15th–85th percentiles):
     - Grade 4–6%.
     - Slope length 200–1,000 m.
     - Curve radius 150–250 m.
     - Hourly snowfall 0–5 cm/h.
     - Temperature 0 to −4 °C.
     - Chains absent in 78% of cases.
   - The interviews describe failures to restart after stopping at signals or intersections ("赤信号で停止した場合に発進できない").
   - **Caveat:** these are field incident counts, not controlled tests. Passenger cars are not separated in the grade histogram.
2. **Kawase et al. (2020)**, 土木技術資料 follow-up (Hokkaido and Tohoku comparison).
   - URL: https://www.pwrc.or.jp/thesis_shouroku/thesis_pdf/2003-P012-015_kawase.pdf
   - NOT READ: the file exceeded the fetch size limit.
3. **Volvo UK demo, Tamworth Snowdome indoor ski slope, 3 Dec 2013** [SECONDARY: Tyrepress / Fleet News; the Volvo press release returned 403].
   - Vehicles: two Volvo V40 D2.
   - Result: on standard tyres the car struggled to reach the 5 m mark; on winter tyres it passed the 100 m marker. Snow socks on standard tyres also climbed.
   - Gradient, start procedure, number of runs and temperature: n/s. Promotional demonstration, low evidential value.
   - URLs: https://www.tyrepress.com/2013/12/tv-star-and-volvo-in-winter-tyre-demo/ and https://www.fleetnews.co.uk/news/2013/12/3/winter-tyres-improve-fleet-driver-safety-says-volvo/48958
4. **ASTM F1572**, a standard covering winter tyre tests on snow and ice that includes a "winter hill climb" procedure (per the search snippet only).
   - The sample PDF returned 404, so the grade and start procedure were not verified.
5. **PIARC Andorra 2014, paper 28**, Statens vegvesen (Norwegian Public Roads Administration): heavy-vehicle climbing trials near Vestnes, Norway.
   - URL: https://proceedings-andorra2014.piarc.org/content/actes/28_eng.pdf
   - Downloaded but not read; heavy vehicles only.
6. **Hjort (VTI), "The snow grip of heavy vehicle drive axle winter tyres"**, which computes the maximum climbable slope from measured friction. Heavy vehicles only; snippet only.
   - URL: https://hvttforum.org/wp-content/uploads/2019/11/Hjort-The-snow-grip-of-heavy-vehicle-drive-axle-winter-tyres.pdf
7. **Not found** in this pass: any VTI, Finnish (Tekniikan Maailma etc.), ADAC, Continental, Nokian or Japanese tyre-maker test reporting a passenger-car **start from rest on a measured snow or ice gradient**.
   - ADAC and magazine tests (e.g. Auto Express) report flat-road traction or acceleration distance, not a restart grade.
   - CERI (寒地土木研究所, the Civil Engineering Research Institute for Cold Region) searches surfaced μ-measurement and stuck-vehicle-detection work, but no controlled hill-start trials.

---

### Key takeaways for modelling (my interpretation)

- **T1 is the only primary source that separates a sustained climb from a hill start** under otherwise identical conditions: FWD Nissan Note, 50 m slope, packed snow, 3 runs.
  - With studless tyres, the car passed a 20% climb from a flat start but failed a 20% restart; at 12% it passed both.
  - All-season and spray chain passed 12% from a flat start but failed a 12% restart.
  - So the restart limit is lower than the run-up climb limit. A 50 m slope also lets momentum carry part of the "climb" result.
- **T2 is the only drivetrain comparison.** It is a flat-approach climb with constant speed intended; there is no hill start.
  - On studless tyres, FWD failed at 20% and 4WD passed. Both passed 9%.
  - Drivetrain is confounded with mass and vehicle type.
- **T4 confirms directly that only driven-axle traction matters for climbing** (chains on the rear of a FWD car failed 12%).
- **The T1 companion braking test gives same-site friction estimates** from ABS braking: packed-snow μ ≈ 0.21–0.36 and ice μ ≈ 0.06–0.11 by tyre. These can be used to check analytic grade limits against the T1 pass/fail outcomes.
- **Unknown in every JAF test:** transmission (presumably automatic; n/s), traction-control state, temperature, snow hardness, and the exact stop position for the hill start.


## Part 2. Starting acceleration, low-speed traction, AWD splits, vehicle geometry: source notes

Compiled 2026-12-27 for SlopeAware Phase 10C.6B.1. Each item is labelled: **[full]** read in full (or the relevant sections in full), **[abstract]** abstract or landing page only, **[snippet]** search snippet only, **[secondary]** magazine, press or third-party summary. n/s = not stated or not found. Quotes are under 15 words; everything else is paraphrased.

PDFs that could not be parsed online were converted to text locally (macOS PDFKit); the text dumps are not kept in the repository.

---

### Five findings that matter most for the model

1. **JAF 2017 separates hill starts from climbing with a run-up, on the same car and tyre.** A front-wheel-drive (FWD) compact car on new studless tyres, on compacted snow:
   - 20% grade, starting from the flat below the slope: it climbed.
   - 20% grade, starting from rest partway up: it slipped and failed.
   - 12% grade, starting from rest partway up: studless, chains and the textile sock succeeded; summer, all-season and spray-chain failed.
   - 9% ice slab, starting from the flat: studless alone failed; studless plus chains climbed.
   - Source: **[full]** https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/climbing-test
   - Run-up length, momentum, μ and temperature: n/s.
2. **JAF 2018, compacted snow, new studless tyres, two FWD cars and two 4WD cars.** All four climbed 9%. At 20% both 4WD cars climbed and both FWD cars slipped partway up. Only the Toyota Land Cruiser Prado is named; start mode n/s.
   - Source: **[full]** https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/4wd-2wd-comparison
3. **Michigan State Police (MSP) 2015, same model in both drivetrains.** Dodge Charger RWD vs AWD on packed snow, where the measured drag factor was 0.18–0.23.
   - 0–30 mph average acceleration: AWD about 2.0× RWD for the same tyre model. Tyre sizes differ between the two cars.
   - Hill starts on groomed snow, as plotted: RWD tested to 10%, AWD to 25%. No RWD chart exists above 10%.
   - Details in section 3.
4. **Normal drivers starting from rest use about 0.2–0.3 g on dry roads** (Kodsi & Muttart 2010). Measured starts on Sapporo winter roads averaged about 0.17–0.26 g. Starts on roads with lower skid numbers (snow, ice) were lower.
5. **Tyre on ice at quasi-standstill (carriage at 7 cm/s).**
   - Peak drawbar coefficient 0.16–0.21, reached at 5–10% slip.
   - It falls to 0.14–0.17 once the tyre is fully sliding, as frictional melting begins.
   - A thin water film cut the standard reference test tyre's (SRTT) peak by about 11% near 0 °C.
   - Source: Jimenez & Sandu 2020.

---

### 1. Acceleration of passenger cars starting from rest

### 1.1 Long, G. (2000). "Acceleration characteristics of starting vehicles." TRR 1737, pp. 58–70, doi:10.3141/1737-08 — [abstract]
- The full text was hosted at fdot.gov (`.../rail/publications/studies/safety/accelerationresearch.pdf`), but it now returns HTTP 404. TRID refused the connection.
- The abstract says linearly decreasing acceleration fits both vehicle capability and motorist behaviour better than constant or AASHTO piecewise-constant values.
- It says most passenger-car drivers use only part of their vehicle's maximum acceleration.
- It reports observed WB-15 truck accelerations starting 40–75% below design values.
- Secondary snippet: at the start of motion, observed car accelerations were about 15% above design.
- A snippet also gives a maximum of 1.74 m/s² (5.72 ft/s²); its context is n/s.
- Exact model parameters: n/s, because the full text could not be reached.

### 1.2 Kodsi, S. & Muttart, J. (2010). SAE 2010-01-0062, "Modeling passenger vehicle acceleration profiles … two-way-stop controlled intersections" — [full]
- URL: https://jsheld.com/uploads/Modeling-Passenger-Vehicle-Acceleration-Profiles-from-Naturalistic-Observations-and-Driver-Testing-at-Two-way-stop-Controlled-Intersections.pdf
- Conditions: 244 unaware drivers filmed at 11 two-way-stop intersections, plus 10 drivers in instrumented vehicles (39 runs). Surface and grade n/s, presumed ordinary dry pavement.

| Measure | Naturalistic (video) | Instrumented drivers |
|---|---|---|
| Initial phase, mean (SD) | 0.07 g (0.04) | 0.08 g (0.04) |
| Initial phase, duration | 0.90 ± 0.40 s | 0.90 ± 0.20 s |
| Secondary phase, mean (SD) | 0.25 g (0.06), to 3 s | 0.24 g (0.05), to 4.1 s |
| Overall mean (SD) | 0.21 g (0.06) over 3 s | 0.21 g (0.05) over 5 s |

- Instrumented profile: the peak was about 0.30 g, reached around 1.6 s after starting to move. Acceleration then fell by about 0.04–0.05 g/s.
- Only 2 naturalistic drivers averaged more than 0.34 g over the first 3 s.
- The authors cite 0.15 g as a commonly used constant "normal" value (Fricke).

### 1.3 Snare, M.C. (2002). Virginia Tech MS thesis, hdl:10919/34779 — [abstract]
- URL: https://vtechworks.lib.vt.edu/handle/10919/34779
- Typical acceleration equals maximum vehicle acceleration times a driver reduction factor.
- The reduction factor is roughly normal across drivers: mean 0.60, SD 0.08.
- Data: 13 vehicles and 20 drivers. Surface and grade n/s.

### 1.4 Tokunaga, Hagiwara, Onodera, Takahashi, Matsunaga. "Driving behavior on the winter road surface in Sapporo City." PIARC Winter Road Congress, Sapporo 2002 — [full]
- URL: https://proceedings-sapporo2002.piarc.org/en/pdf/doc_pdf/communications/III178e.pdf
- Vehicle: 1985 Toyota Vista, two-wheel drive (layout n/s). Accelerometer at the CG, sampled at 20 Hz with a 2 Hz low-pass filter.
- "Acceleration at start" is defined as peak start acceleration minus the reading at rest, which removes the grade offset.
- Pitch is not removed. The authors note the signal includes chassis pitching.
- Test period: December 1999 to February 2000, Sapporo streets.
- Grade: Miyanosawa Ave. is above 4% over most of its length. Oiwake Ave. is described as having no grade, yet the text later calls the outbound route upward-sloping.
- Surfaces: mostly thin snow or ice, slush or wet. No thick snow or ice occurred.
- Skid number is the locked-wheel value, roughly 100 × μ.

| Surface | Mean skid number (SD, n) |
|---|---|
| Wet | 71.6 (11.0, 159) |
| Slushy | 42.0 (12.4, 98) |
| Granular snow | 38.4 (7.8, 29) |
| Compacted snow | 36.2 (5.9, 27) |
| Granular snow on ice crust | 28.6 (4.1, 5) |
| Ice crust | 25.3 (8.8, 7) |

- Start acceleration, Table 4 (units g/100, i.e. hundredths of g):

| Route | Mean (SD, n) |
|---|---|
| Outbound, Oiwake | 22.85 (5.78, 25) |
| Outbound, Miyanosawa | 26.26 (7.91, 45) |
| Inbound, Miyanosawa | 17.32 (3.48, 30) |
| Inbound, Oiwake | 16.70 (4.95, 39) |

- In g: about 0.17–0.26 g mean, and about 0.12–0.34 g within ±1 SD.
- Start acceleration fell as skid number fell. It was larger uphill (outbound) than downhill.
- The per-surface regression values are only in a figure: n/s.

### 1.5 Kędziora & Waluś (2013), Springer, doi:10.1007/978-3-642-41647-7_53 — [abstract via snippet]
- Experimental acceleration and braking of a passenger car on compacted snow, with summer and winter tyres; grade effects were compensated.
- Numbers n/s (Springer returned HTTP 503).

### 1.6 Bokare & Maurya (2017), Transportation Research Procedia — not accessed
- Only the related IIT Guwahati thesis abstract was found. Different vehicle types show different acceleration/deceleration patterns, and existing models fit poorly.
- Numbers n/s; ScienceDirect returned HTTP 403.

### 1.7 Not obtained
- Wang, Dixon, Li & Ogle (2004), TRR 1883, pp. 158–166, "Normal acceleration behavior … starting from rest at all-way stop" — [abstract/snippet]. Two polynomial models are proposed; numbers n/s.
- Akçelik & Biggs (1987), Transportation Science 21(1):36–54 — [abstract]. Polynomial model judged best; passenger-car parameters n/s.
- AASHTO Green Book acceleration-from-stop table and grade corrections: n/s.
- HCM grade factor for saturation flow: not verified.

### 1.8 Winter starts measured in instrumented tests

**MSP 2015 Pursuit Rated Winter Tire Performance Evaluation — [full]**
- URL: https://www.ojp.gov/pdffiles1/nij/nlectc/250594.pdf
- Site: Keweenaw Research Center, Michigan, 27–28 January 2015. Air temperature 8–30 °F.
- Packed-snow drag factor, measured three times daily: 0.18–0.23 (vehicle dynamics area) and 0.20–0.22 (circle). Device n/s.
- Starts: full-throttle 0–30 mph, 10 runs each, with traction control (TC) on, TC off, and a rolling start (5 mph, then full throttle).

| Car, tyre | TC on (ft/s²) | TC off (ft/s²) | Rolling start (ft/s²) |
|---|---|---|---|
| RWD, Nokian | 4.91 | 5.00 | 4.73 |
| RWD, Goodyear UltraGrip | 4.73 | 5.88 | 4.66 |
| RWD, Firestone Firehawk | 3.67 | 3.72 | 3.60 |
| RWD, Firehawk PVS | 4.54 | 5.56 | 4.47 |
| AWD, Nokian | 9.99 | 9.97 | 9.56 |
| AWD, Goodyear UltraGrip | 10.30 | 10.47 | 10.63 |
| AWD, Firehawk | 7.14 | 7.37 | 7.31 |
| AWD, Firehawk PVS | 10.93 | 11.27 | 11.23 |

- In g: RWD 0.11–0.18 g; AWD 0.22–0.35 g.
- Starting from rest with TC on was not worse than the rolling start. The rolling start was slightly lower for RWD in every case.

**Auto Bild (2009) "Allradantriebe im Test" — [secondary]**
- URL: https://www.autobild.de/artikel/allradantriebe-im-test-831768.html
- 0–40 km/h on a snow-covered surface at Faistenau, Austria; AWD vehicles only, no 2WD baseline. Mean acceleration in brackets.

| Vehicle | 0–40 km/h | Mean |
|---|---|---|
| Porsche Cayenne S | 4.37 s | 0.26 g |
| VW Tiguan | 4.58 s | 0.25 g |
| Mercedes GLK 4Matic | 4.74 s | 0.24 g |
| BMW 320d xDrive | 4.91 s | 0.23 g |
| Suzuki Jimny 4WD-L | 5.61 s | 0.20 g |
| Audi Q7 | about 0.1 s behind the Jimny | n/s |

- μ and tyres n/s.

### 1.9 Breakaway or starting resistance vs rolling resistance — NOT FOUND
- No primary measurement was found showing tyre breakaway resistance exceeding rolling resistance for passenger tyres.
- ISO 28580 rolling resistance is a steady free-rolling value at 80 km/h [snippet].
- Treat breakaway resistance as **n/s**.

---

### 2. Low-speed tyre–ice and snow traction

### 2.1 Jimenez, E. & Sandu, C. (2020). "Experimental investigation of the tractive performance of pneumatic tires on ice." Tire Sci. Technol. 48(1):22–45 — [full]
- URL: https://par.nsf.gov/servlets/purl/10216180
- Rig: indoor single-wheel Terramechanics Rig at Virginia Tech. Carriage speed **7 cm/s**; slip was imposed by driving the wheel. Each slip level was held for 60 s and the result averaged over 3 runs.
- Ice: smooth, scraped and squeegeed. Ice surface −3 °C and −10 °C (the minus signs are lost in the PDF text). Lab air 9–12 °C.
- Slip-meter "static" μ of the prepared ice: 0.14–0.16.
- Peak normalized drawbar pull occurred at **5–10% slip**.
- SRTT at three inflation pressures: peak drawbar coefficient **0.16–0.21**, saturated value **0.14–0.17**. Lower pressure gave a higher peak.
- At higher slip and load, friction falls, which the authors attribute to meltwater film. At lower loads friction stayed above 0.14.
- A 2–3 mm water film near melting cut the SRTT peak by about 11%.
- Implication: at hill-start speeds, the tyre peak on clean ice is about 0.16–0.21. Spinning past about 10% slip loses roughly 10–30% of that.

### 2.2 Hayhoe & Shapley (1989). SAE 890028, "Tire force generation on ice" — [abstract/snippet]
- A sliding tyre's contact patch can reach melting point, leaving a stable water film. They model traction from this.
- Numbers n/s.

### 2.3 Easton, A.H. (1952). SAE 520213, "Traction and stability of front-, rear-, and four-wheel-drive trucks" — [abstract]
- Drawbar pull of FWD, RWD and 4WD vehicles measured on ice under static, spinning and dynamic conditions, with traction coefficients derived.
- This is the closest primary source on static vs spinning traction by drivetrain, but the numbers are n/s (paywalled).

### 2.4 Polished ice or snow at intersections
- Only a popular-science account was found: Alaska Science Forum, 1996, citing CRREL researcher Colbeck — [secondary], no numbers.
- No measurement of lower μ at intersections was found: n/s.

---

### 3. AWD/4WD torque distribution and measured effectiveness

### 3.1 System descriptions (manufacturer primary sources unless marked)

| System | Nominal F:R | Range / limits | Mechanism | Source |
|---|---|---|---|---|
| Subaru Continuous AWD (manual gearboxes) | 50:50 | Slip at one axle can send "up to 100%" to the other | Bevel centre differential + viscous LSD | Subaru US press, 2014-02-23 [full] https://media.subaru.com/pressrelease/580/1/subaru-offers-four-versions-symmetrical-all-wheel-drive ; Subaru JP 2012-02-10 [full] https://www.subaru.co.jp/en/news/archives/press/2012/12_02_10_2e.html |
| Subaru Active Torque Split (CVT) | 60:40 (JP release) | Varies in real time; "up to 100%" per US release | Electronically controlled multi-plate transfer clutch, no centre differential | same |
| Subaru VTD | 45:55 | Up to 50:50 (JP release) | Planetary centre differential + hydraulic multi-plate LSD | same |
| Subaru DCCD (WRX STI) | 41:59 | Driver-adjustable | Planetary differential + mechanical and electronic LSD | same |
| Toyota Dynamic Torque Control AWD (RAV4 2013+) and Sienna AWD | 100:0 by default | 100:0 to 50:50; AWD Lock fixes 50:50 up to about 25 mph | Electromagnetic coupling at the rear differential; RAV4 adds rear torque during acceleration | Toyota pressroom, 2015-03-02 [full] https://pressroom.toyota.com/?p=22266 |
| Toyota Dynamic Torque Vectoring AWD (RAV4 2019+) | n/s | 100:0 to 20:80 | Coupling + rear twin clutches | Toyota global launch release [snippet] https://global.toyota/en/newsroom/toyota/27541875.html |
| Honda Real Time AWD (2018+) | 60:40 when starting on the flat, chosen to match FWD weight distribution | More rear torque on detected incline, applied as soon as the throttle is pressed (not after front slip); maximum n/s | Hydraulic piston on a rear clutch | Honda global tech page [full] https://global.honda/en/tech/all_wheel_drive_system_Real_Time_AWD |
| VW 4MOTION with Haldex coupling (Gen IV, MY2004 Golf and Transporter) | Mostly front, but the coupling closes even with the 1–2 rpm axle-speed differences of normal acceleration | If one front wheel spins 100%, all driving power goes to the rear axle; four-wheel EDL brakes spinning wheels | Hydraulic multi-plate clutch; pressure relief at 100 bar; supply pressure 3.2 bar (Golf) / 3.8 bar (Transporter) | VW SSP 333 [full] https://www.vaglinks.com/Docs/SSP/VWUSA.COM_SSP_333_4Motion_With_Haldex.pdf |
| Audi quattro self-locking centre differential (longitudinal engines) | 40:60 | Up to 60% front, up to 80% rear (tech portal) | Planetary + friction discs | Audi Technology Portal [full] https://www.audi-technology-portal.de/en/drivetrain/quattro_en/self-locking-center-differential |
| BMW xDrive | 40:60 | "Up to 100%" to one axle per some BMW pages; clutch fully open or closed in about 100 ms | Electronically controlled multi-plate clutch in the transfer case | BMW press, via search [snippet/secondary]; original press URL redirects |
| Mazda i-Activ AWD | About 98% front in normal driving | Maximum rear n/s; "about 1% slip" to fully engage | Electromagnetic multi-plate clutch; 27 inputs read more than 200 times/s | WardsAuto / Mazda pieces [secondary]; JSME award paper [snippet] |
| BorgWarner GenV (Haldex V) | n/s | Capacity in Nm n/s | Electro-hydraulic wet multi-plate clutch with pre-emptive actuation | BorgWarner press [snippet] |

- Haldex Gen IV pressure source: SSP 333 is the "MY2004" coupling. The 100 bar relief and 400 rpm engagement wording both appear in the document.
- Haldex in general: a coupling, not a differential. It can transfer only as much torque as its clamping allows, and the rear axle receives its share only when an axle-speed difference exists or the clutch is pre-loaded.
- Audi conflict: Audi's 40-years press release reportedly says up to 70% front / 85% rear [snippet; page now 404]. Record both figures.
- Part-time 4WD with a locked centre: rigid 50:50 kinematic lock. No source was fetched; the standard kinematic statement is not a cited number.

### 3.2 Measured AWD vs 2WD on low-μ surfaces

**(a) MSP 2015, Dodge Charger RWD vs AWD — [full]** (conditions in section 1.8)
- AWD/RWD ratio of 0–30 mph mean acceleration, same tyre model:

| Tyre | TC on | TC off |
|---|---|---|
| Nokian | 2.03 | 1.99 |
| Goodyear | 2.18 | 1.78 |
| Firehawk | 1.95 | 1.98 |
| Firehawk PVS | 2.41 | 2.03 |

- Confounders: tyre size differs (RWD 225/60R18, AWD 245/55R18), drivers differ, and vehicle weights and axle loads are n/s.
- AWD effective acceleration on flat packed snow, **0.22–0.35 g**, exceeds the measured drag factor of 0.18–0.23. This is a warning that drag-factor or locked-wheel μ can understate winter-tyre peak traction.
- Consistency check, my own derivation with **assumed** values: RWD rear static share 0.48 and h/L 0.19, with μ equal to the AWD a/g of 0.31. Then RWD a/g = μ·(b/L)/(1 − μ·h/L) ≈ 0.158, giving an AWD/RWD ratio of about 1.97, close to the measured about 2.0. This suggests the AWD was using close to μ·W on the flat.
- **Hill start on groomed snow.** The car was driven until the drive wheels were on the measured grade, then accelerated (TC on and TC off). Testing stopped when a tyre could no longer climb. Measured with a Vericom 3000; values are chart labels in ft/s²:

| Grade | RWD (Nokian / Goodyear / Firehawk / PVS) | AWD (same order) |
|---|---|---|
| 7% | 0.90 / 1.06 / 1.00 / 0.87 | 2.16 / 2.67 / 1.80 / 2.48 |
| 10% | 1.10 / 1.42 / 0.87 / 0.00 (PVS failed) | 2.96 / 3.16 / 1.96 / 2.61 |
| 15% | no chart | 1.55 / 2.22 / 1.64 (one tyre missing, which n/s) |
| 25% | no chart | 1.38 / 1.16 / 1.06 (one missing) |

- No RWD chart above 10% suggests no RWD tyre climbed 15%. That is an inference.
- The values look like net acceleration along the slope (gravity excluded), since 25% would otherwise add about 7.8 ft/s². That is also an inference.
- If so, AWD at 25% (14.0°) needs μ ≥ (0.2425 + 0.04)/0.970 ≈ 0.29, ignoring rolling resistance in snow.
- Whether TC on/off results were averaged: n/s.

**(b) JAF 2018 — [full]** https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/4wd-2wd-comparison
- Shibetsu, Hokkaido, 2018-02-14, compacted snow, new studless tyres, 2 FWD and 2 4WD cars (only the Prado named).
- Climbing results: section 1, item 2. Start mode n/s.
- Braking from 40 km/h with ABS: flat road about 20–22 m for all four.
- 9% downhill: FWD 29–33 m, 4WD 35–40 m.
- The Prado's downhill stop was about twice its flat stop.

**(c) JAF 2017 — [full]** https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/climbing-test
- FWD compact car, 50 m slope, 3 runs each, tyres: summer, studless, all-season, non-metal chain, sock, spray.
- Results: section 1, item 1.
- Whether the "mid-slope start" followed a stop on the slope is n/s; the page only says the car started from partway up.

**(d) JAF 2019 — [full]** https://jaf.or.jp/common/safety-drive/car-learning/user-test/snow/tire-chain-climbing
- FWD compact car on summer tyres with chains, compacted snow, 50 m slope.
- 15%: all three chain types climbed.
- 20%: metal hexagonal pattern climbed (with spin); metal ladder and urethane chains failed.
- Start mode n/s.

**(e) Tyre Reviews via Road & Track/AOL, 2023 — [secondary]** https://www.aol.com/heres-proof-rwd-just-good-162700518.html
- Goodyear Arctic Center, Ivalo, Finland. Audi A4 40 TDI FWD vs BMW 320d RWD, both on Goodyear UltraGrip Performance 3; same power, similar mass.
- Hill start on 15% snow: the BMW climbed in both lanes. The Audi failed in one lane and succeeded in the other after a lane swap.
- Drag race with TC on: about equal. No numbers.

**(f) Tyre Reviews via Motor1, 2021 — [secondary]** https://www.motor1.com/news/551555/awd-fwd-snow-tire-test/
- Mini Countryman S AWD on all-season tyres vs FWD on winter tyres, on snow.
- AWD won flat and hill-start acceleration clearly; FWD stopped about one car length shorter. No numbers.

**(g) Auto Bild 2018 winter AWD test, Kühtai — [secondary]** https://www.autobild.de/artikel/allrad-autos-im-wintertest-2018-13213895.html
- Courses: mountain road 550 m at a mean 11.1%; ski slope 240 m at a mean 24.8% (deep, soft powder).
- The only FWD car, a Peugeot 3008, needed three attempts to start on a 10% section. Its mountain-road time was about twice the Audi Q5's.
- BMW X3 on the ski slope: about 48 m with full stability control; about twice as far with traction mode; about twice again with control off.
- No μ given.

**(h) Not found:** Consumer Reports 2015 AWD-in-snow numbers (paywalled), Tire Rack (blocked), and Vi Bilägare or Teknikens Värld hill tests. No primary SAE gradeability-on-snow paper with an FWD baseline was located.
- Candidate SAE papers [abstract only]: 1999-01-0743 (Visco-Lok, compact SUV, low μ) and 2008-01-1455 (grade detection for AWD torque bias on low-μ hills).

---

### 4. Vehicle geometry (static front share, h, h/L)

### 4.1 Heydinger, Bixel, Garrott, Pyne, Howe, Guenther (1999). SAE 1999-01-1336, "Measured vehicle inertial parameters — NHTSA's data through November 1998" — [full]
- URL: https://www.lfs.net/attachment/44487
- Content: 496 entries.
- CG-height error: VIMF ±0.5%; IPMD v5 ±6 mm; older IPMD versions ±19 mm to more than ±25 mm.
- Loading: 1998 NCAP vehicles were tested with a driver only. 20 were also tested at GVWR, with up to 7 occupants plus ballast and some at less than GVWR.
- All the 1998 cars, pickups and vans in the sample were 2WD; all SUVs were 4WD.
- Loading to GVWR always moved the CG rearward (a/L increased). Car SSF barely changed. Truck, van and SUV SSF fell by 0.02–0.15.
- Extraction method: the long landscape table was extracted from PDF text by script. CG rows were paired to vehicle rows and **kept only if SSF = T/(2h) recomputed within 0.01 of the listed SSF**.
- 307 of 493 rows passed, saved as `heyd_final.txt`.
- A few passing rows still look mis-paired; those outliers set the extremes of the ranges below. Medians are robust.
- Rows include repeat and different-occupancy tests, excluding outrigger runs.

| Class (drive) | n rows | Front share, median [range] | h/L, median [range] | h (m), median |
|---|---|---|---|---|
| Cars, FWD | 65 | 0.62 [0.43–0.67] | 0.203 [0.185–0.275] | 0.53 |
| Cars, RWD | 13 | 0.545 [0.42–0.58] | 0.207 [0.180–0.219] | 0.55 |
| SUVs/MPVs, 4WD (driver only) | 80 | 0.51 [0.39–0.60] | 0.265 [0.223–0.343] | 0.675 |
| SUVs/MPVs, 4WD at GVWR | 8 | 0.48 [0.435–0.53] | 0.259 [0.250–0.295] | 0.71 |
| Pickups, RWD (unladen) | 62 | 0.58 [0.45–0.63] | 0.215 [0.180–0.245] | 0.67 |
| Pickups, 4WD (unladen) | 12 | 0.58 [0.45–0.63] | 0.218 [0.195–0.249] | 0.70 |
| Vans, FWD | 25 | 0.59 [0.47–0.62] | 0.226 [0.210–0.247] | 0.65 |
| Vans, RWD | 24 | 0.55 [0.46–0.64] | 0.252 [0.209–0.325] | 0.76 |

Individual 1998 vehicles, driver only, SSF-verified:

| Vehicle | Mass | L (m) | Front share | h (m) | h/L |
|---|---|---|---|---|---|
| Honda Civic | 1144 kg | 2.621 | 0.604 | 0.513 | 0.196 |
| Dodge Neon | 1244 kg | 2.642 | 0.636 | 0.504 | 0.191 |
| Nissan Sentra | 1204 kg | — | 0.621 | 0.520 | 0.205 |
| Saturn SL | — | — | 0.598 | 0.534 | 0.206 |
| Chevrolet Lumina (FWD) | 1584 kg | — | 0.627 | 0.551 | 0.201 |
| Honda CR-V (4WD) | 1545 kg | 2.616 | 0.549 | 0.644 | 0.246 |
| Ford Explorer 4WD | 2018 kg | 2.827 | 0.542 | 0.697 | 0.247 |
| Ford Expedition 4WD | 2638 kg | 3.025 | 0.518 | 0.777 | 0.257 |
| Jeep Grand Cherokee | 1805 kg | — | 0.444 | 0.720 | 0.268 |
| Plymouth Grand Voyager (FWD) | 1899 kg | — | 0.576 | 0.659 | 0.217 |
| Chevrolet Astro (RWD) | 2031 kg | — | 0.540 | 0.736 | 0.261 |

Loaded to GVWR:

| Vehicle | Mass | Front share | h (m) | h/L |
|---|---|---|---|---|
| CR-V | 1889 kg | 0.487 | 0.654 | 0.250 |
| Explorer | 2422 kg | 0.490 | 0.735 | 0.260 |
| Expedition | 3266 kg | 0.435 | 0.838 | 0.277 |
| Astro | 2613 kg | 0.453 | 0.770 | 0.273 |

Suspect rows (SSF matched but implausible; do not use): 1998 Mazda MPV labelled F-drive with front share 0.467, 1998 Mazda Protégé at 0.515, and 1998 Chevrolet C1500 at 0.462. Unladen 1998 C1500, F150, Tahoe and Caravan rows did not pass the check.

### 4.2 Newer NHTSA CG data
- Zagorski, Heydinger et al. (2021), SAE 2021-01-0970: 448 NCAP vehicles, MY2009–2020, CG location only — [abstract]. Per-vehicle values n/s (paywalled). This is the source to buy or borrow for modern crossovers.
- A 2023 NCAP SSF report on 37 vehicles exists (regulations.gov NHTSA-2001-9663-0550) but returned HTTP 403.

### 4.3 Manufacturer weight distribution (front/rear %), modern vehicles — [full]

| Vehicle | Front/rear % | Curb weight | Other | Source |
|---|---|---|---|---|
| 2023 Honda CR-V, FWD | 58–60 / 40–42 | 3,497–3,752 lb | L 106.3 in | https://hondanews.com/en-US/honda-automobiles/releases/release-1503019bd8a757ea08267d7944234840-2023-honda-cr-v-specs-features |
| 2023 Honda CR-V, AWD | 58–59 / 41–42 | 3,616–3,926 lb | Track 63.3–64.1 in | same |
| 2024 Honda Odyssey (FWD minivan) | 55.3–55.7 / 44.3–44.7 | 4,482–4,590 lb | — | hondanews 2024 Odyssey specs [snippet] |
| 2025 Honda Pilot, AWD | 55.3–56.8 / 43.2–44.7 | — | — | hondanews 2025 Pilot specs [snippet] |
| 2025 Honda Pilot, 2WD | 56.7–57.4 / 42.6–43.3 | — | — | same |

- Modern pickups (empty vs loaded), RWD sedans and current crossover CG heights: n/s in primary sources found.

---

### Unknowns and gaps
- Full text of Long (2000), Wang et al. (2004), Akçelik & Biggs (1987), Bokare & Maurya (2017) and the AASHTO acceleration table: not accessed.
- Primary data on tyre breakaway resistance: none found.
- Easton (1952) static vs spinning drawbar numbers: paywalled.
- Measured fraction of ideal μ·W delivered by AWD on a grade: no direct primary measurement. MSP 2015 is the closest; the about 2× AWD/RWD ratio is consistent with near-ideal use on the flat (section 3.2a).
- Modern crossover CG heights: SAE 2021-01-0970 paywalled.
