# Friction evidence notes (Phase 10C.6A)

Compiled 2026-12-27 from public sources. Companion to [label_sensitivity_10c6a.md](label_sensitivity_10c6a.md).

How the PDFs were read: several PDFs came back from the web tool as binary. I extracted their text locally with a minimal zlib/ToUnicode text extractor and read the tables in that text. Entries marked "read" were read from the full text this way, or from an HTML page. "abstract only" and "snippet only" mean exactly that.

Conversions: braking distance d from speed v → mean deceleration a = v²/(2d), then divided by g = 9.81 m/s². Acceleration time t over Δv → mean acceleration Δv/t divided by g. These are **mean ABS (or traction-controlled) vehicle decelerations or accelerations over the stated speed window**. They are not peak μ. For a front-wheel-drive car, acceleration is also limited by the driven-axle load share, so it is not a μ.

Abbreviations: CE = Central-European studless winter tyre; Nordic = Nordic studless (friction) tyre; BV12 = VTI tyre-test truck (single measuring wheel, braking-torque ramp to lock-up, or slip-angle sweep); SFT = Saab Surface Friction Tester (skiddometer, fixed slip); RFD = road friction device.

---

## 1. Measurement table

| key | citation | URL | location in source | condition | tyre category | direction | metric | value / range | temperature | speed | vehicle / rig | n / spread | verification | applicability notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SV-1 | Svendenius J. (2007) *Validation of the Brush Model towards VTI-measurement data recorded in Arjeplog 2006*, TFRT-7617, Lund Univ. (IVSS Road Friction Estimation) | https://lup.lub.lu.se/search/files/4590032/8627412.pdf | Table 4 / Table 6 / Table 10 | test-track snow (Colmis, Arjeplog; groomed proving-ground snow) | CE winter (Continental ContiWinterContact TS810 215/55R16) | braking (longitudinal) | peak μ from brush-model fit to braking-torque ramp | 0.40 (2 kN), 0.40 (4 kN), 0.41 (6 kN); individual runs 0.382–0.423 | not stated in report | not stated in extracted text | VTI BV12 Scania truck, 2.5 bar | 2 runs per load (Table 10) | read | Report notes no distinct peak on snow for winter/studded tyres (friction kept rising with slip). Proving-ground snow. |
| SV-2 | same | same | Table 4 / Table 10 | test-track snow | summer (Conti SportContact 225/45R17) | braking | peak μ (fit) | 0.26 avg; runs 0.245–0.29 | n.s. | n.s. | BV12 | 6 straight-braking runs | read | |
| SV-3 | same | same | Table 4 / Table 10 | test-track snow | studded (Gislaved Nord Frost 3 215/55R16) | braking | peak μ (fit) | 0.51 avg in Table 4; runs 0.458, 0.466, 0.507 | n.s. | n.s. | BV12 | 3 runs | read | Older Nordic studded tyre. |
| SV-4 | same | same | Table 4 / Table 6 / Table 10 | test-track ice (Arjeplog) | CE winter TS810 | braking | peak μ (fit) | 0.10 (2 kN), 0.078 (4 kN), 0.081 (6 kN); runs 0.0723–0.114 | n.s. | n.s. | BV12 | 2–3 runs per load | read | Ice preparation and temperature not given. |
| SV-5 | same | same | Table 4 / Table 10 | test-track ice | summer | braking | peak μ (fit) | 0.077 avg; runs 0.0587–0.0864 | n.s. | n.s. | BV12 | 3 runs | read | |
| SV-6 | same | same | Table 4 / Table 10 | test-track ice | studded Nord Frost 3 | braking | peak μ (fit) | 0.16 avg; runs 0.158, 0.163 | n.s. | n.s. | BV12 | 2 runs | read | |
| SV-7 | same | same | Table 7 / Table 9 / Table 11 | test-track snow | CE winter TS810 | lateral | peak lateral μ (fit; "Norm; Corr") | 0.36/0.369 (2 kN), 0.387/0.379 (4 kN), 0.411/0.412 (6 kN); runs 0.31–0.432 | n.s. | n.s. | BV12 steer sweep | 4 runs per load | read | Lateral ≈ longitudinal on snow for this tyre. |
| SV-8 | same | same | Table 7 / Table 11 | test-track snow | summer | lateral | peak lateral μ | 0.296/0.297; runs 0.291–0.302 | n.s. | n.s. | BV12 | 4 runs | read | Lateral is slightly above longitudinal (0.26) for summer on snow. |
| SV-9 | same | same | Table 7 / Table 11 | test-track snow | studded | lateral | peak lateral μ | 0.448/0.449; runs 0.414–0.476 | n.s. | n.s. | BV12 | 4 runs | read | Lateral is about 10% below longitudinal (0.51). |
| SV-10 | same | same | Table 7 / Table 11 | test-track ice | CE winter TS810 | lateral | peak lateral μ | 0.0873/0.0952 (2 kN), 0.0775/0.076 (4 kN), 0.073/0.0796 (6 kN); runs 0.056–0.126 | n.s. | n.s. | BV12 | 4–9 runs per load | read | |
| SV-11 | same | same | Table 7 / Table 11 | test-track ice | summer | lateral | peak lateral μ | 0.0916/0.0943; runs 0.084–0.103 | n.s. | n.s. | BV12 | 4 runs | read | |
| SV-12 | same | same | Table 7 / Table 11 | test-track ice | studded | lateral | peak lateral μ | 0.113/0.113; runs 0.098–0.136 | n.s. | n.s. | BV12 | 4 runs | read | Studded lateral on ice (0.11) is clearly below studded braking (0.16). |
| SV-13 | same (Hallered data reproduced) | same | Table 6 (and Table 5) | wet asphalt, Hallered proving ground | CE winter TS810 | braking | peak μ (fit) | 0.977 (2 kN), 1.02 (4 kN), 1.05 (6 kN) | n.s. | n.s. | BV12 | averages | read | Water depth not stated in extract. High-grip proving-ground asphalt with a thin film is far above typical road "wet" values. |
| SV-14 | same | same | Table 9 / Table 12 | wet asphalt, Hallered | CE winter; summer | lateral | peak lateral μ | winter 0.988–1.05 (runs); summer 1.02–1.06 | n.s. | n.s. | BV12 | 3–6 runs | read | |
| SV-15 | same | same | Table 12 | dry asphalt, Hallered | CE winter; summer | lateral | peak lateral μ | winter 1.09–1.16; summer 1.04–1.16 | n.s. | n.s. | BV12 | 3 runs each | read | |
| SV-16 | same | same | Table 12 | "low friction" surface, Hallered (surface type not described in extract) | CE winter | lateral | peak lateral μ | 0.237–0.37 | n.s. | n.s. | BV12 | 6 runs | read | Surface type unclear; listed for completeness only. |
| TM-1 | Tekniikan Maailma 17/2015, "Studded or non-studded?" (English translation, Antila) | https://tekniikanmaailma.fi/wp-content/uploads/2015/07/tm_17_2016_english.pdf | results charts p.20 ("ABS braking on ice") | ice, outdoor tracks plus indoor ice hall; averaged over several temperatures | 12 studded + 8 Nordic studless, 205/55R16 | braking | mean ABS decel over 50→0 km/h (converted) | 40.3–64.3 m → **0.244–0.153 g**. Studded-only brands (Dunlop, Hankook, Sava, Gislaved, Linglong): 44.0–58.5 m → 0.223–0.168 g. Studless-only brand Nankang: 64.2 m → 0.153 g | "different temperatures", averaged (values not given) | 50→0 km/h | Ford Focus, VBox, reference-tyre correction | each result is a mean of several tests | read | Chart does not label studded vs studless for brands present in both groups. Includes indoor ice, which is typically more slippery than outdoor ice. |
| TM-2 | same | same | p.20 "ABS braking on snow" | natural snow, outdoor plus indoor hall | studded + Nordic studless | braking | mean ABS decel 80→0 | 51.8–53.5 m → **0.486–0.470 g** | averaged | 80→0 km/h | Ford Focus | means | read | Snow state not described; test-track compacted natural snow. Very small spread between tyre types. |
| TM-3 | same | same | p.21 "ABS braking on wet asphalt" | wet asphalt | studded + Nordic studless | braking | mean ABS decel 80→0 | 36.3–43.9 m → **0.693–0.573 g** | n.s. | 80→0 km/h | Ford Focus | means | read | Water depth not given. |
| TM-4 | same | same | p.21 "Braking on dry asphalt" | dry asphalt | studded + Nordic studless | braking | mean ABS decel | 31.8–39.6 m → **0.791–0.636 g if 80→0** | n.s. | method text says "snow and asphalt (80–0 km/h)"; dry chart itself gives no window | Ford Focus | means | read (speed window inferred from method text) | |
| TM-5 | same | same | p.20 "Acceleration on ice" | ice | studded + Nordic studless | traction | mean accel 5→20 km/h | 3.5–7.9 s → **0.121–0.054 g** | averaged | 5→20 km/h | Ford Focus (FWD) | means | read | Vehicle-level value; FWD, so it is limited by front-axle load share and traction control. Not a μ. |
| TM-6 | same | same | p.20 "Acceleration on snow" | snow | studded + Nordic studless | traction | mean accel 5→35 km/h | 5.8–6.2 s → **0.146–0.137 g** | averaged | 5→35 km/h | Ford Focus (FWD) | means | read | Same caveat as TM-5. |
| TM-7 | same | same | p.20 "Handling test on ice / snow" | ice, snow | studded + Nordic studless | lateral / combined | lap time | ice 60.6–70.5 s; snow 57.5–61.7 s | — | — | — | — | read | No μ obtainable. Shows that ice handling spreads more than snow. |
| TM-8 | same | same | wear side-study | ice (indoor) | 4 studded + 2 studless | braking | relative grip after 15,000 km | "approx. 80% of that of a new tyre" for both types | indoor standard | — | — | 6 tyres | read | Wear sensitivity. |
| BG-1 | Bogdevičius M., Ružinskas A., … Gauterin F. (2019) "Investigation of tire force transmission on interaction with slush", *Transport Problems* 14(1) | https://bibliotekanauki.pl/articles/374117.pdf | Sect. 3, Fig. 4 | slush: 110 L water + 22 L fresh snow, 4 cm initial layer, on KIT internal drum | winter tyre 205/55R16, 8 mm tread | traction (acceleration run) | max longitudinal force coefficient Fx/Fz | **max 0.3** | air 0 to 1 °C | ≈48 km/h drum | KIT 3.8 m internal drum, 4000 N, 2.2 bar | one acceleration measurement (~14 s) | read | Single run, lab drum, one tyre. Slush depth decays to ~20 mm during the run. No braking or lateral data. |
| KW-1 | Kawato H., Oyu H., Sasaki S. (2015) "Measurement of coefficient of friction of the road surface in winter", *Jpn J Forensic Sci Technol* 20(1):51–58 | https://www.jstage.jst.go.jp/article/jafst/20/1/20_680/_article/-char/en | abstract | slush ("usual slush … little snow and heavy traffic"); melting slush; "almost melted and water" | not stated (police test vehicle) | presumably braking (method not stated in abstract) | "coefficient of friction" | slush **0.35–0.40**; melting slush **0.40**; almost melted + water **0.54** | n.s. | n.s. | n.s. | n.s. | abstract only | Forensic road tests in Aomori, Japan. Fresh and compacted snow were measured, but the abstract gives no numbers for them. |
| JS-1 | Jimenez E., Sandu C. (2020) "Experimental investigation of the tractive performance of pneumatic tires on ice", *Tire Sci. Technol.* 48(1):22–45 | https://par.nsf.gov/servlets/purl/10216180 | Results, Fig. 15–16 text | smooth indoor ice at −3 °C with an applied water film vs without | SRTT 225/60R16 (ASTM all-season reference tyre); tire B 235/55R19 asymmetric all-season | traction (drawbar pull) | peak drawbar-pull coefficient, relative | SRTT peak **decreased ≈11%** with water film near melting; tire B "approximately maintain[ed]" traction | ice −3 °C (wet film); −10 °C dry-ice runs | carriage **7 cm/s** (very low) | Virginia Tech terramechanics rig | 3 repeats averaged; max SD 0.03 | read | Quasi-static speed, so frictional heating and hydrodynamic effects at road speeds are absent. |
| JS-2 | same | same | Fig. 14 text | smooth ice (dry) | SRTT | traction | peak drawbar-pull coefficient | **0.16–0.21** peak (varied with inflation 60–100%); saturated 0.14–0.17 | text does not tie this figure to a temperature (study used −3 and −10 °C) | 7 cm/s | same | — | read | Peak at 5–10% slip. |
| ED-1 | Eddie R. (1994) "Ice, ABS, and Temperature", SAE 940724 | https://saemobilus.sae.org/content/940724 | abstract | flooded-frozen ice track; asphalt with newly fallen snow | summer, all-season, winter | braking (ABS on/off) | vehicle deceleration | **0.10–0.30 g** overall; same tyre/surface gave "twice as much or half as much" traction after a temperature change | "just below freezing" mentioned; values n.s. | n.s. | passenger car | n.s. | abstract only | On smooth ice and hard-packed snow, winter, all-weather and summer tyres performed very similarly (masked by temperature). Snow tyres were best in loose snow. With ABS off, traction was better on fresh snow just below freezing. |
| MC-1 | Macnabb M.J. et al. (1996) "Tire/Ice Friction Values", SAE 960959 | https://saemobilus.sae.org/content/960959 | abstract | ice (road + ice arena; smooth and rough) | various | braking (locked and ABS) | — | conventional reconstruction value **0.10** for locked wheel on ice; paper reports "large percentage variations" | various | n.s. | passenger cars | 3 winters | abstract only | Warns against a single representative ice value. |
| HJ-1 | Hjort M., Bruzelius F., Kharrazi S. et al. (2024) "A method for obtaining reference friction values for validation of road friction estimation algorithms", LNME pp. 50–56 | https://research.chalmers.se/publication/543381/file/543381_Fulltext.pdf | Sect. 3 (search snippet) | test-track snow; test-track ice (Northern Sweden) | — (RFD measuring tyre) | braking (device) | RFD friction value | snow **0.28–0.44**; ice **0.05–0.45** | varied | n.s. | ViaFriction RFD trailer vs BV12 and Volvo XC60 | 2 two-week campaigns | snippet only (numbers); the pages I could extract confirm the qualitative findings → "read" for qualitative statements | Read text: RFD underestimates braking friction on very slippery ice and on packed snow. Studded tyre gives more ice grip than the others but is "on par with the studless tyres on snow". CE winter tyre has lower ice grip than Nordic. RFD value is ~10% lower in a 0.1 g curve. Test-track snow is "much harder" than typical road snow (snippet). |
| VTI980-1 | Sjögren L., Niska A., Hjort M. et al. (2020) VTI rapport 980 | https://www.transportstyrelsen.se/globalassets/global/regler/jarnvag/plan-och-byggregler-for-vagar-och-sparbunden-trafik/vti-rapport-friktionsegenskaper.pdf | Sect. 5.5, Fig. 19–20, Table 1 | wet pavement (new surfacings, Sweden 2015) | SFT measuring tyre | braking (fixed slip) | friction number, 20 m means | largest class 0.65–0.70 (≈20% of values); ~3% below 0.50 limit | n.s. | 70 km/h | SFT (skiddometer, water film) | national 2015 data set | read | Measuring tyre, not a vehicle tyre. |
| VTI980-2 | same | same | Sect. 5.5 "Friktionsnivåer på vägar i bruk" | wet pavement, roads in use with low macrotexture (MPD < 0.35 mm) | SFT | braking (fixed slip) | 1 m friction values | modal class 0.75–0.80; 5th percentile 0.63; ~1.3% below 0.50 | n.s. | n.s. | SFT | Östergötland sections | read | |
| VTI980-3 | same | same | Table 10 | wet pavement, 10 test sections | SFT, patterned T49 tyre | braking (fixed slip) | friction number | 0.45–1.01 at 40 km/h; 0.34–0.89 at 70 km/h (white-painted sections G1/G2 lowest) | n.s. | 40/60/70/80 km/h | SFT | 5 runs per speed | read | Shows the speed dependence of wet friction. |
| VTI980-4 | same (citing Vägverket DRIFT 96) | same | Table 3 | winter roads | SFT or similar | braking (fixed slip) | maintenance friction classes | satisfactory μ > 0.25; slippery μ < 0.25; very slippery μ < 0.15 | — | — | — | — | read | Classes, not measurements. |
| VTI980-5 | same (Norway contract rule) | same | Sect. 7.7 | wet pavement, 0.5 mm water | Norwegian device | braking, 18% fixed slip | intervention threshold | 0.40 at 60 km/h (0.50 where posted > 80 km/h) | — | 60 km/h | — | — | read | Threshold, not a measurement. |
| TR-1 | Tire Rack 2026 all-weather vs winter test, via a search summary | https://www.tyrereviews.com/Tyre-Tests/2026-Tire-Rack-All-Weather-vs-Winter-Tire-Test.htm | search snippet | ice | studless winter vs all-season | braking | mean decel 19→0 km/h (converted from "just under 12 m" and "almost 18 m") | ≈0.12 g (best winter) vs ≈0.08 g (weakest all-season) | n.s. | 19→0 km/h | n.s. | n.s. | snippet only | Page returned 403. Approximate distances only. |
| TR-2 | Tire Rack 2012 ice test (Honda Civic), via a search summary | https://www.tirerack.com/tires/tests/testDisplay.jsp?ttid=116 | search snippet | ice | winter vs all-season | braking | stopping distance | 35.1 ft vs 53.6 ft (winter 34% shorter) | n.s. | not given in snippet | Honda Civic | n.s. | snippet only | Speed window unknown, so it cannot be converted. |
| VTI875 | Hjort M., Eriksson O. (2015) VTI rapport 875 *Test av is- och snögrepp för slitna vinterdäck* | https://swov.nl/en/publicatie/test-av-och-snogrepp-slitna-vinterdack-jamforelse-av-olika-kategorier-av-vinterdack-test | catalogue abstract / search snippets | ice (VTI stationary tyre test facility); snow (BV12) | studded, Nordic, CE, summer (new and worn) | braking (+ steering) | relative | Nordic braking distance "in general 30 percent longer" than studded on ice. Worn CE studless ≈ summer tyres on ice. Worn studded loses 20–30%, studless 10–15% (press) | n.s. | n.s. | VTI facility / BV12 | many tyres | snippet only | Full PDF not retrieved. Peer-reviewed version: Hjort, Eriksson & Bruzelius (2017) *Tire Sci. Technol.* 45(3):175–199 (paywalled; abstract: 77 tyres, 42 on a passenger car). |
| VTI901 | VTI rapport 901 (2016) *Väggrepp på våt asfalt för slitna och nya vinterdäck* | https://swov.nl/en/publicatie/vaggrepp-pa-vat-asfalt-slitna-och-nya-vinterdack-jamforelse-av-olika-kategorier-av | catalogue abstract (search summary) | wet asphalt | studded, Nordic, CE, summer | braking and steering | relative | studded ≈ Nordic studless. New CE ~10–13% better than new studded/Nordic. Summer ≥ CE | n.s. | n.s. | VTI | 84 tyres (31 new, 53 used) | snippet only | |
| VTI1183 | Hjort, Bruzelius, Kharrazi, Ydenius (2023) VTI rapport 1183 *Test av åretruntdäck* | https://www.vti.se/en/archives/news/archives/2023-11-02-not-roadworthy-vti-does-not-recommend-the-use-of-all-weather-tyres | news (search snippet; page later 404) | ice, snow, bare road | 14 all-season/all-weather vs Nordic, CE, summer | braking | relative | non-winter-approved all-weather tyres had "up to 40 percent longer braking distances". Ice grip "much worse" than Nordic reference | n.s. | n.s. | VTI | 14 tyres | snippet only | Full report PDF not retrievable (404). |
| VTI354 | VTI rapport 354 (1990), road grip on ice | (search summary) | abstract snippet | very slippery ice | studded vs non-studded vs summer | braking | relative | studs can bring "reduction of the braking distance to half" on very slippery ice | n.s. | n.s. | n.s. | n.s. | snippet only | Old tyre technology. |

---

## 2. Per-condition summary vs project central values

The project values listed are central peak values in the form (traction / braking / lateral).

### Dry pavement
- Evidence: peak lateral μ from the BV12 on Hallered dry asphalt is 1.09–1.16 for the CE winter tyre and 1.04–1.16 for the summer tyre (SV-15). Mean ABS deceleration for Nordic studless and studded tyres is 0.64–0.79 g, if the window is 80→0 (TM-4). I found no dry braking peak μ for summer or all-season tyres in sources I could open.
- Comparison:
  - Project dry braking values (0.71–0.88) are **below** the rig peak μ (≈1.0–1.16).
  - Project values sit **inside or slightly above** the vehicle mean-ABS range for winter and studded tyres (0.64–0.79). Project winter 0.76 and studded 0.71 are inside that range.
  - Project lateral values (0.64–0.79) are **below** the rig lateral peaks (1.04–1.16).

### Wet pavement
- Evidence:
  - Rig peak μ for the CE winter tyre on Hallered wet asphalt: braking 0.98–1.05, lateral 0.99–1.05. Summer lateral: 1.02–1.06 (SV-13/14).
  - Mean ABS deceleration from 80 km/h for Nordic and studded tyres: 0.57–0.69 g (TM-3).
  - Road-network SFT friction numbers, wet, measuring tyre: typically 0.65–0.80, 5th percentile 0.63, threshold 0.50 (VTI980-1/2/3).
  - VTI 901 (snippet): studded ≈ Nordic on wet asphalt; new CE about 10–13% better.
- Comparison:
  - Project wet braking (0.50–0.64) is **below** the rig peaks.
  - It is **at or below the lower end** of the vehicle ABS-mean range (0.57–0.69). Project studded braking 0.50 is **below** every tyre in TM-3, which includes 12 studded tyres.
  - Project studded wet values are 0.08–0.11 lower than its winter wet values. VTI 901 (snippet) reports studded ≈ Nordic studless on wet.

### Fresh / loose snow
- Evidence: no source I could open distinguishes loose snow from compacted snow with numbers.
  - Eddie 1994 (abstract only): snow tyres best in loose snow; overall 0.10–0.30 g across ice and snow.
  - Wambold & Andresen 1998 (read, qualitative only): loose snow and slush add contaminant-displacement drag, compaction resistance and partial planing. Their "shape factor separates loose snow and slush from packed snow and ice".
- Comparison: there are no numeric loose-snow measurements to compare against. Project summer fresh snow (0.20 braking) is below the measured summer value on test-track snow (0.25–0.29, SV-2/SV-8), but that measured snow was compacted.

### Packed snow (test-track / compacted)
- Evidence:
  - Braking peak μ: CE winter 0.40 (SV-1); studded 0.46–0.51 (SV-3); summer 0.25–0.29 (SV-2).
  - Lateral peak μ: CE winter 0.36–0.41; studded 0.41–0.48; summer 0.29–0.30 (SV-7/8/9).
  - Mean ABS deceleration from 80 km/h: Nordic and studded 0.47–0.49 g (TM-2).
  - RFD on test-track snow: 0.28–0.44 (HJ-1, snippet).
  - Mean traction (FWD vehicle) 5→35 km/h: 0.137–0.146 g (TM-6). This is vehicle-limited, not μ.
- Comparison:
  - Project packed-snow braking for winter (0.35), studded (0.39) and summer (0.17) is **below** the rig peaks (0.40, 0.46–0.51, 0.25–0.29) and below the vehicle ABS-mean values (0.47–0.49).
  - Project lateral values (winter 0.30, studded 0.32, summer 0.13) are **below** the measured lateral peaks (0.38, 0.45, 0.30).
  - Caveat: the evidence comes from hard test-track snow, which Hjort et al. describe as harder than typical road snow.

### Ice (cold / dry)
- Evidence:
  - Braking peak μ (rig): CE winter 0.072–0.114 (4 kN mean 0.078); summer 0.059–0.086; studded 0.158–0.163 (SV-4/5/6).
  - Lateral peak μ (rig): CE winter 0.056–0.126; summer 0.084–0.103; studded 0.098–0.136 (SV-10/11/12).
  - Vehicle mean ABS deceleration from 50 km/h, studded and Nordic, averaged over temperatures: 0.153–0.244 g. Studded-only brands: 0.168–0.223 g (TM-1).
  - Vehicle deceleration across tyre types: 0.10–0.30 g (ED-1, abstract only). Reconstruction convention for a locked wheel: 0.10 (MC-1).
  - Approximate Tire Rack mean deceleration from 19 km/h: 0.12 g for winter vs 0.08 g for all-season (TR-1, snippet).
  - Rig drawbar peak for SRTT (all-season reference): 0.16–0.21 (JS-2, quasi-static).
  - Relative: Nordic braking distance ~30% longer than studded (VTI 875, snippet); worn CE ≈ summer (VTI 875, snippet).
  - Vehicle mean acceleration 5→20 km/h (FWD): 0.054–0.121 g (TM-5).
- Comparison:
  - Project winter ice braking (0.19) is **inside** the Nordic/studded vehicle ABS range (0.15–0.24). It is **well above** the CE winter rig peak (0.08–0.10). The project's single "winter" row does not separate Nordic from CE.
  - Project studded braking (0.24) is **at the top** of the TM-1 range (the best tyre was 0.244) and **above** the 2006 studded rig peak (0.16).
  - Project summer (0.09) is **inside** the summer rig range (0.06–0.09).
  - Project all-season (0.13) is **above** the snippet-only all-season ≈0.08 g (TR-1) and **inside** Eddie's 0.10–0.30 g.
  - Project studded lateral (0.19) is **above** the measured studded lateral (0.10–0.14). Project winter lateral (0.15) is **above** the CE lateral (0.06–0.13).

### Slush
- Evidence:
  - Winter tyre, traction, max Fx/Fz = 0.3 on a 4 cm snow–water slush on a lab drum at 0–1 °C, 48 km/h (BG-1, single run).
  - Forensic road tests: slush 0.35–0.40, melting slush 0.40, almost melted + water 0.54 (KW-1, abstract only, method unknown).
- Comparison:
  - Project winter slush traction (0.35) is **above** the single drum value (0.30).
  - Project slush braking (0.24–0.38) is **inside or below** the Kawato range (0.35–0.40) for all-weather, winter and all-season tyres. Summer (0.24) is **below** it.
  - Project slush values for winter and studded tyres (0.35–0.37) are **below** its own packed-snow evidence (0.40–0.51) but **above** its own packed-snow central values (0.35–0.39).

### Wet ice
- Evidence: see Section 3. There is no absolute passenger-tyre μ for wet ice in any source I opened.
- Comparison: the project models wet ice as half ice and half wet pavement, for example winter braking (0.19 + 0.58)/2 ≈ 0.385. That is **about 2× the project's own dry-ice value**, while all the evidence found indicates wet ice ≤ cold/dry ice.

---

## 3. Wet ice, slush, loose-on-packed snow

**Wet ice / near-0 °C ice**
- Jimenez & Sandu 2020 (read): on −3 °C ice with an applied water film, peak traction of the SRTT fell by about 11% compared with the dry film. A siped all-season tyre roughly kept its traction. The rig was quasi-static (7 cm/s), so road-speed water-film effects are not represented. The authors state that near the melting point "viscous friction will dominate".
- Eddie 1994 (abstract only): interface temperature was the dominant factor. The same tyre on the same surface gave twice or half the traction after a temperature change. Tyre-type differences on smooth ice were masked by temperature.
- Wambold & Andresen 1998 (read, qualitative only): "Wet, hard ice is an obvious candidate for hydroplaning". Friction rises as surface temperature falls because shear strength increases and free water is absent. Their temperature model has a breakpoint at about 267–268 K.
- Kawato 2015 (abstract only): "almost melted [slush] and water" gave 0.54, higher than slush (0.35–0.40). This is a melted-slush-to-wet-road transition, not wet ice.
- Aviation RCAM (FAA TALPA) was not verified: the FAA PDFs returned 403. From memory only, not read: RCAM places wet ice at code 0 and ice at code 1. Treat as unverified.
- Net: the direction (wet ice ≤ dry ice) is supported qualitatively by every source found. The magnitude at road speed for passenger tyres was **not found**.

**Slush vs fresh snow and wet pavement**
- The only direct tyre measurement is BG-1: 0.3 (traction, winter tyre, drum, one run).
- Kawato places slush at 0.35–0.40, with progressively melted slush rising toward 0.54. This is below typical wet-road ABS values (0.57–0.69, TM-3) and in the same range as or below compacted test-track snow (0.40–0.51 rig, 0.47–0.49 g vehicle).
- Ružinskas et al. (2021, *Eksploatacja i Niezawodność* 23(1):103–109, KIT drum; snippet only): doubling the snow-and-water slush amount decreased friction, while crushed-ice-and-water slush showed the opposite trend. Not read in full.
- I found no tyre-category breakdown for slush.

**Loose snow on packed snow**
- I found **no quantitative measurement**.
- Qualitative (read): Wambold & Andresen describe a loose layer giving displacement drag plus partial "snow planing" on top of the base. Eddie (abstract): snow tyres best in loose snow; ABS-off better on fresh snow just below 0 °C. That second point suggests a wedge of loose snow helps locked-wheel braking, which is relevant to braking vs ABS but not to peak μ.
- Hjort et al. (read): RFD underestimates braking friction on packed snow.

**Braking vs traction vs lateral (the measurements are not interchangeable)**
- Snow (SV): for the CE winter tyre, lateral ≈ braking (0.38 vs 0.40). Studded lateral is about 10% below braking (0.45 vs 0.51). Summer lateral is slightly above braking (0.30 vs 0.26).
- Ice (SV): for the CE winter tyre, lateral ≈ braking (≈0.08). Studded lateral (0.11) is about 30% below studded braking (0.16). Summer lateral (0.09) ≈ braking (0.08).
- Device in a curve: the RFD value is about 10% lower at 0.1 g lateral (HJ-1, read).
- Vehicle traction (TM-5/6) is much lower than vehicle braking on the same tyres: 0.05–0.12 g vs 0.15–0.24 g on ice, and 0.14 g vs 0.47–0.49 g on snow. This is largely a vehicle effect (FWD axle load, traction control, low-speed window), not evidence of a lower traction μ.
- No source I opened gave tyre-level peak traction μ alongside braking μ for the same tyre and surface. The only tyre-level traction values are rig drawbar (JS) and drum (BG).

---

## 4. Not found / not verified

1. **Wallman & Åström, VTI meddelande 911A (2001)**: PDF not found. The vti.se/pdf/reports/M911A.pdf link returns 404 and the transportforum.se link is dead. Its friction-by-condition table was not seen.
2. **IVSS Road Friction Estimation II (2010) final report, Table 1**: not found. Only the 2006 IVSS RFE (phase I) Arjeplog data was read (Svendenius TFRT-7617, above). The project's statement that it uses "IVSS RFE II Table 1" could not be checked.
3. **VTI rapport 875, 901 and 1183 full texts**: not retrieved (trimis link redirects, folksam link 404, VTI news page 404). Only catalogue or press snippets were seen. The peer-reviewed Hjort et al. 2017 paper (*Tire Sci. Technol.* 45(3)) is paywalled (403).
4. **CRREL / Shoop** (ADA276484 "Three Approaches to Winter Traction Testing"; Blaisdell 1983 ADA136115 all-season vs M+S on ice; SAE 2006-01-1627 cornering on ice and snow): DTIC and SAE pages returned 403. No numbers seen.
5. **Tyre Reviews, Tire Rack, Edmunds, Consumer Reports** (ADAC, Auto Bild, Teknikens Värld, Tire Rack data): all returned 403 or a bot check. There are no verified numbers for all-season, all-weather or summer tyres on ice or snow from magazine tests. TR-1 and TR-2 are snippet only.
6. **FAA RCAM (AC 150/5200-30D, AC 91-79B, TALPA pilot RCAM)**: 403. Not verified. ICAO GRF and Transport Canada CRFI were not checked.
7. **Absolute wet-ice μ for passenger tyres at road speed**: not found. Only a relative −11% at quasi-static speed (JS-1).
8. **Loose snow over packed snow, freezing-rain glaze**: no quantitative tyre data found.
9. **All-weather (3PMSF) tyre absolute μ** on any surface: not found in an opened source.
10. **Peak traction μ (driving) for passenger tyres on snow or ice at road speed**: not found. Only vehicle acceleration times (TM) and low-speed rig drawbar (JS) were seen.
11. **Temperatures for SV (Arjeplog) and TM tests**: not stated in the extracted text. Wet-film depth for the Hallered wet asphalt (SV-13/14) was not stated in the extract.
12. **Giessler et al. 2010** (*Tire Sci. Technol.* 38:4–23, friction heat on ice and snow) and **Bhoopalam et al. 2015** (*J. Terramechanics* 60) were not opened.
13. **KIT slush study** (Ružinskas et al. 2021): not opened. The trend comes from a search snippet only.
