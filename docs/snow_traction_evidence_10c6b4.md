# Phase 10C.6B.4: snow traction evidence

These are the sources used in [snow_traction_10c6b4.md](snow_traction_10c6b4.md).

**Tags.**
- **Quality:** [full] means the primary text or tables were read; [snippet] means only a search summary or abstract was available.
- **Reuse:**
  - *new*: not used in earlier phases;
  - *10C.6B*: compiled for the vehicle-dynamics phases;
  - *snow-exp1*: used to calibrate the Phase 10C.6B.3 drag model.
- **"calc":** arithmetic done in this phase, not a reported value.

**Metric labels.** All values are driving traction divided by normal force.
- **gross:** net force plus the measured motion resistance;
- **net:** drawbar or hub force;
- **slip-avg:** mean over a slip window;
- **high-slip:** SAE mean at 3.2–24 km/h slip velocity.

## A. Loose and packed snow, instrumented vehicles (CRREL)

### A1. CRREL 90-9: Blaisdell, Richmond, Shoop, Green & Alger (1990), "Wheels and tracks in snow: validation study of the CRREL shallow snow mobility model" [full, new]

- **Source:** DTIC ADA230102, https://archive.org/details/DTIC_ADA230102
- **Site and vehicle:**
  - Keweenaw Research Center, Michigan, Jan–Feb 1988; undisturbed natural snow, −2 to −16 °C.
  - CIV (1977 Jeep Cherokee), front wheels on load cells, Goodyear Tiempo P225/75R15 all-season.
  - Front wheels driven, rear wheels braked to hold 8 km/h; traction is the upper 15 % of readings, so gross = net + measured resistance.
- **CIV gross traction / W (Table 1), at 170–179 kPa / 103 kPa:**
  - 2–5 cm, 60 kg/m³: 0.36 / 0.35
  - 7 cm, 160 kg/m³: 0.38 / 0.37
  - 10–12 cm, 75 kg/m³: 0.32–0.33 / 0.33–0.35
  - 22 cm, 230 kg/m³: 0.36 / 0.45
  - 31 cm, 220 kg/m³: 0.37 / 0.41
  - 5 cm, 550 kg/m³: 0.46 / 0.43
  - External resistance ranges from 0.005–0.05 at ≤ 12 cm up to 0.12–0.19 at 22–31 cm.
- **Other vehicles:** HMMWV 0.28–0.42; M923 5-ton 0.31–0.36.
- **Pooled loose-snow tests (calc):** n = 27, mean gross 0.35 at ≤ 12 cm and 0.36 at 17–31 cm; correlation with depth +0.06, with density +0.02.
- **Model performance:** the CRREL 95-1 gross-traction equation, which has no depth term, predicted HMMWV traction to within 5–15 %.

### A2. CRREL 90-13: Richmond, Blaisdell & Green (1990), "Wheels and tracks in snow: second validation study" [full, new]

- **Source:** DTIC ADA232866, https://archive.org/details/DTIC_ADA232866
- **Vehicle:** CIV on Michelin XCH4 LT all-season M+S, same method as A1. Values below are calc from the Table 4 forces.

| Surface | Gross | Net | Resistance |
|---|---|---|---|
| Undisturbed snow, 10–20 cm, 150 kg/m³ | 0.32–0.34 | 0.22–0.23 | 0.11 |
| Groomed pack, 6 cm, 560 kg/m³ | 0.30–0.33 | 0.28 | — |
| Wet snow, 510 kg/m³ | 0.43–0.49 | — | — |

- **Buffed treadless tyre:** better on packed snow (0.40), worse on undisturbed snow (0.28).
- **Military vehicles on undisturbed snow over ice:** HMMWV 0.22, HEMTT 0.15–0.19, against 0.33–0.41 over packed snow or frozen ground.

### A3. CRREL 93-9: Shoop (1993), "Three approaches to winter traction testing" [full, new]

- **Source:** DTIC ADA276484, https://archive.org/details/DTIC_ADA276484
- **Tyre:** LT235/75R15 all-season, 6.2 kN, 180 kPa.

**"Snow road": 2.5 cm of 250 kg/m³ loose snow over pack, snow at −1 °C (net traction):**

| Metric | Value |
|---|---|
| maximum | 0.31 |
| average peak | 0.26 |
| 12 % slip | 0.25 |
| SAE high-slip | 0.18 |
| gross average peak | 0.29 |

**2 cm of 590 kg/m³ over pack (net):**

| Metric | Value |
|---|---|
| maximum | 0.36 |
| average peak | 0.32 |
| SAE high-slip | 0.30 |

- **Smooth ice under 2 cm of light snow:** 0.14 maximum.
- **Authors' explanation:** the lower snow-road values come from "lower snow density and higher temperature".
- **Ratio used:** high-slip / maximum = 0.58 on the loose layer is the `trac-sens-low` factor.

### A4. CRREL SR 86-7: Rogers & Liston (1986), "Performance of highway and all-season radial tires and traction aids on ice and in snow" [full, new]

- **Source:** DTIC ADA168872, https://archive.org/details/DTIC_ADA168872
- **Setup:** CIV, P205/75R15, net low-slip traction (MUA) on virgin snow over frozen ground.
- **19–23 cm, 165 kg/m³:**
  - bare all-season ≈ highway radial (88–102 %);
  - cable chains 99–117 %;
  - link chain 306 %.
- **Denser, crusted snow (13 cm, 260 kg/m³):**
  - link chain 475 %;
  - reinforced link 214 %.
- **Net vs gross:** ratios of net values exaggerate the gross ratio.

### A5. CRREL 95-7: Richmond (1995), deep-snow set 5 [full; reused, snow-exp1 calibration]

- **Source:** https://rosap.ntl.bts.gov/view/dot/14081
- **Setup:**
  - CIV in FWD with front chains, 32–36 cm of 160 kg/m³ snow.
  - Moved at steady speed 1.9° downhill.
  - Hub net traction 0.08–0.09 of front-axle load (calc). This is net traction at steady speed, so it is a lower bound on capacity.
- **Bare tyres:** without chains the vehicle was immobilised at about 36 cm. No force data were recorded for that event.

## B. Slope and drawbar outcomes

### B1. Richmond (1993), "Predicting vehicle mobility on snow-covered slopes", CRREL SR 93-17 pp. 20–28 [full, new]

- **Source:** DTIC ADA271546, https://archive.org/details/DTIC_ADA271546
- **Setup:**
  - Go/no-go from standing starts on Keweenaw Research Center slopes with a packed-snow base.
  - Snow density was measured in an adjacent area.
- **Light snow, 10–15 cm, 80 kg/m³:**
  - HMMWV: 25 % go, 30 % no-go.
  - LAV25: 19 % go, 25 % no-go.
- **Packed, 5 cm, 560 kg/m³:**
  - HEMTT: 19 % go, 25 % no-go.
- **Deep snow, 30–60 cm, 230 kg/m³:** no wheeled vehicle climbed 25 %.
- **Momentum:** a running start is worth about 2.5°.

### B2. Bernhardsson (1993), "The influences of adjustable tire pressure (CTIS) and anti skid devices when driving in snow", CRREL SR 93-17 pp. 125–133 [full, new]

- **Source:** same volume as B1, Fig. 9.
- **Setup:**
  - VW T3 bus, 500 kg per wheel.
  - 30 cm soft snow (hardness grade 1), −15 °C, 5 cm crust below the surface.
  - Snow density and tyre type are not reported.
- **Surplus drawbar pull:**

| Configuration | Surplus pull |
|---|---|
| 4×2 | 0 |
| 4×2, half tyre pressure | 1 kN |
| 4×2, 2 chains | 3 kN |
| Syncro 4×4 | 4 kN |
| Syncro 4×4, half tyre pressure | 6 kN |
| Syncro 4×4, 4 chains | 9 kN (engine-limited) |

- **Joint fit (calc):** gross about 0.41 with total resistance about 0.20 W, assuming equal resistance for 4×2 and 4×4.

### B3. Vaa & Brandli (2014), "Traffic ability of heavy vehicles on an incline", PIARC Winter Road Congress [full, new]

- **Source:** https://proceedings-andorra2014.piarc.org/content/actes/28_eng.pdf
- **Setup:** trucks on a 7.2 % grade over compact snow with some loose snow; measured friction 0.20–0.28.
- **Implied traction (calc):**
  - rolling climbs pass up to about 0.28 required;
  - restarts fail at about 0.24 when empty.
- **Use:** evidence only. These vehicles are outside the simulator's classes.

### B4. JAF (2017) hill tests [full; reused, 10C.6B]

- **Source:** see `docs/vehicle_evidence_10c6b.md` (G1–G4).
- **Setup:** FWD Nissan Note on packed snow.
- **Restart results:**
  - studless: 12 % go, 20 % no-go;
  - all-season and summer: fail 12 %.

### B5. MLIT (2015), behaviour of inappropriate tyres on snow, vehicle test report [full, new]

- **Source:** https://www.mlit.go.jp/jidosha/carinf/rcl/common/data/201501_report.pdf
- **Finding:** a 4WD on summer tyres climbed the same grade as a 2WD on studless tyres.
- **Limits:** the grade and snow state are not stated, so the report gives a lower bound only.

## C. Tyre-level and test-standard surfaces

### C1. ASTM F1805-20 SRTT surface windows [full via Shenvi et al. 2023; new]

- **Source:** Shenvi, Sandu, Untaroiu & Pierce (2023), Cold Regions Sci. Technol. 103926, doi:10.1016/j.coldregions.2023.103926.
- **What the value is:** single-wheel spin traction averaged over a slip range, at −15 to −4 °C.
- **All-season reference tyre (SRTT) windows:**

| Surface | CTI | Traction |
|---|---|---|
| soft pack / new snow | 50–70 | 0.17–0.22 |
| medium pack | 70–80 | 0.23–0.41 |
| medium-hard pack | 80–84 | 0.25–0.38 |
| hard pack | 84–93 | 0.15–0.23 |

- **Older edition:** Giessler (C3) quotes slightly different windows; the slip range there is 20–300 %.
- **Use here:** reported. Not transferred to loose snow (Section 3 of the report).

### C2. ASTM F1805 task-force report (2025), winter reference tyre [snippet, new]

- **Source:** the report PDF returned HTTP 403.
- **Values:**
  - on medium pack: 0.29–0.44;
  - about 1.21 × the 14″ SRTT.
- **Regulatory minimum:** the severe-snow (3PMSF) minimum is 1.10–1.12 × SRTT (UNECE R117; USTMA bulletin).

### C3. Giessler (2011), *Mechanismen der Kraftübertragung des Reifens auf Schnee und Eis*, dissertation KIT [full, new]

- **Source:** https://publikationen.bibliothek.kit.edu/1000025620/2062281
- **Setup (Table 4-17):** Continental vehicle tests at Arvidsjaur, groomed CTI 82–88, mean traction over 10–40 % slip.
- **Results:**
  - winter tread: 0.34–0.42;
  - summer tread with a winter compound: 0.21–0.33, i.e. 0.62–0.87 of winter, an upper bound for a real summer tyre.

### C4. Hjort (VTI), "The snow grip of heavy vehicle drive axle winter tyres", HVTT [full, new]

- **Source:** https://hvttforum.org/wp-content/uploads/2019/11/Hjort-The-snow-grip-of-heavy-vehicle-drive-axle-winter-tyres.pdf
- **Truck tyres:**
  - Hard pack: winter 0.43–0.45 peak; summer/all-season 0.39.
  - Softer pack with loose snow on top: winter 0.45, summer 0.27.
- **Summer/winter ratio (calc):** 0.83–0.89 on hard pack and 0.60 with loose snow on top.

## D. Tyre-category and device ratios (vehicle tests)

- **Consumer Reports, 5–20 mph on packed snow** [snippet; 2016 socks also in 10C.6B]:
  - winter/all-season 1.28–1.48;
  - all-weather/winter 0.82;
  - socks on all-season 1.26;
  - Michelin Easy Grip on all-season 1.49.
- **Auto Express** [full page]:
  - traction index summer/winter 0.32;
  - all-weather/winter 0.976;
  - socks "a match" for winter tyres.
  - Sources: https://www.autoexpress.co.uk/product-group-tests/370354/alternative-winter-tyre-choices, https://www.autoexpress.co.uk/accessories-tyres/61242/winter-tyre-alternatives
- **TÜV Automotive (2001) AutoSock report** [full; file compiled in 10C.6B.2], acceleration on a winter-tyre base:
  - socks 1.15 (FWD) and 1.05 (RWD);
  - chains 1.20 and 1.01;
  - under ÖNORM V5117, socks reached 0.24 of the reference chain in acceleration.
- **Tekniikan Maailma 17/2015** [full; 10C.6B]: 20 tyres, 5→35 km/h. Studded ≈ Nordic studless in snow traction (spread 7 %).
- **Stiftung Warentest 2003** [snippet; 10C.6B]: AutoSock 98 % of the reference tyre on snow.

## E. Field statistics (context only)

- **MLIT Hokuriku, vehicles unable to climb, FY2010–2016** [full].
  - Source: https://www.hrr.mlit.go.jp/yukimirai-toyama/happyouni/13_tohannfunou.pdf
  - 86 % were on winter tyres and 87 % had no chains; 68 % were on grades of 3 % or more.
  - Mostly heavy vehicles at hill starts and stop-and-go.
  - Not usable for coefficients.

## F. Access limits

- **DTIC:** apps.dtic.mil served stubs, so the Internet Archive DTIC mirrors were used.
- **Blocked sources, not retried another way:**
  - ERDC Knowledge Core (CAPTCHA);
  - the ASTM 2025 report;
  - Consumer Reports, tyrereviews.com and tirerack.com (HTTP 403);
  - SAE papers on chains and socks (paywalled).
- **Primary go/no-go reports not found online:** Green & Blaisdell (WES) and Osborne & Guitar (1986). They are known only through Richmond (1993).
