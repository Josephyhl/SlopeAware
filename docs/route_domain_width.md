# Live routes outside the training domain, and road width

Before Phase 10C.3, two live routes were rejected by the frozen v1.0 model: a 19.1 km Stowe, Vermont
route that ends on a private driveway, and a 5.8 km urban Boston route. This report finds what
triggered each rejection, audits road width across the pipeline, changes how applicability
handles non-physical inputs, and evaluates the V2 coverage needed for such roads.

The frozen release, its training data and the test split were not touched. No dataset was
generated and nothing was retrained. Both routes were replayed offline from the HTTP and DEM
caches (`scripts/routes/route_domain_investigation.py`), so no API result is new or invented. The road
width audit (`scripts/physics/applicability_audit.py`) reads large_v1 train and validation rows only.

## Summary

- **Stowe.** The flagged values come from real terrain and real junctions.
  - The 24.8% grade is the last 140 m, a private driveway climbing about 21 m on 1 m lidar.
  - The 6.7 m radius is the turn into that driveway.
  - Both lie in the final window, km 17.2–19.1. The km 15.3–17.2 window has an 84° junction (12.6 m).
  - The grade's magnitude depends on the 5 m measurement scale, and the radius on smoothing.
  - The route's end is not an artifact.
- **Boston.** Every width on the route comes from the 2007 MassGIS import, which wrote
  right-of-way width into OSM `width`.
  - OSM defines `width` as kerb-to-kerb carriageway width, so the 20–30 m values are not
    driving widths.
  - No simulator limit reads road width.
  - Width has negligible predictive weight: permutation rank 41 of 84, with MAE rising by 0.0002.
- **Policy.** Width and observation coverage are now warnings, and physical inputs still block.
  - A blocked window no longer hides the others: the route now returns partial diagnostics with
    the unsupported sections named.
  - Boston keeps two of three windows. The middle window is still outside, because a 10.4 m
    junction turn is beyond the 15 m training minimum.
- **V2 gap.** The refined pilot holds 12 training rows at 24.8% or steeper and 139 with radii of
  5–6.7 m.
  - None of them combines a steep grade, a tight radius and a speed that a driver could hold
    through that turn.
  - 61% of training rows with radii under 15 m are simulated faster than 0.3 g of lateral
    acceleration allows.

## Stowe driveway route

The replay reproduces the live flags exactly.

| Window | Flagged input | Value | Training range | Where |
|---|---|---|---|---|
| km 15.3–17.2 | curvature, min radius | 0.0796 /m, 12.57 m | radius ≥ 15.06 m | km 15.8, an 84° turn between two residential roads |
| km 17.2–19.1 | max uphill grade | 24.81% | ≤ 19.99% | km 19.1, `highway=service, service=driveway` |
| km 17.2–19.1 | curvature, min radius | 0.1485 /m, 6.73 m | radius ≥ 15.06 m | km 19.0, the 105–124° turn from a gravel residential road into the driveway |

### Grade

- **The rise is real.** The raw 1 m lidar DEM rises 21 m over the last 200 m.
- **Smoothing has no effect.** The steepest raw 5 m interval is 26.2%; after smoothing it is
  24.8%.
- **The terrain is steep across the corridor.** Sampled 2.5 and 5 m to either side of the
  centreline:
  - the driveway rises 20.5–21.6 m over 140 m, a mean of 14.6–15.4%;
  - the steepest 20 m stretch is 23.8–26.0%;
  - the steepest 5 m stretch is 26–35%.
- **The value depends on scale.** At 5 m the maximum depends on exactly where the centreline lies.
  At 20 m it is stable near 24–26%.

### Radius

- **The turns are real.** The value is set by real junction geometry, not GPS noise.
- **The size depends on smoothing.** Smoothing the map line over σ = 5, 10 and 15 m gives
  3.8, 5.7–6.7 and 7.4 m.
- **The driveway also switchbacks**, turning 126° over 35 m, about 13.7 m in radius.

### Endpoint and speed

- **The end is real.** The route ends where the address snapped, 15.5 m from it. The last
  DEM samples are real and there is no padding.
- **The modelled speed is impossible here.** The steady-speed simulator drives every turn at
  the chosen speed. At 30 km/h, a 6.7 m turn needs more than 1 g of lateral acceleration. At an
  accepted 0.3–0.5 g, drivers take it at 16–21 km/h.

**Verdict:** the conditions are genuine. A private driveway of about 15% average and 24–26% at
20 m, entered through a tight junction turn, is outside the training roads. The exact numbers are
measurement products (5 m grade interval, 10 m smoothing), so a V2 grade feature should be defined
on a 20 m base.

## Road width

### What OSM width means

- **OSM's definition.** The OSM wiki defines `width=*` as the carriageway width from kerb to
  kerb.
- **The MassGIS import.** The 2007 MassGIS road import mapped MassDOT `RightOfWayWidth` to
  `width` and left `SurfaceWidth` unused (OSM wiki, `MassGis_to_OSM_Attribute_Map`).
  - All 84 ways on the Boston route carry `source=massgis_import…` and `massgis:way_id`.
  - Their widths, 11.9–30.2 m, are property-line widths, not driving widths.
- **Lane counts don't fix this.** A width divided by lanes would still be right-of-way, so the
  pipeline does not do it.

`roads.osm.width_basis` now labels every mapped width `carriageway` or `right_of_way`. Only
carriageway widths reach model inputs and future V2 real-road rows. Right-of-way widths are kept
in the road attributes for display and counted per window.

### Width in training

| Dataset | Width source | Range | Missing |
|---|---|---|---|
| large_v1 (frozen v1.0) | Synthetic uniform 4–8 m; 3 m on dirt and driveway pieces | 3–8 m | 0% |
| V2 refined pilot | Synthetic 3–15 m; real OSM tags of unchecked basis | 2–45.7 m | 54% |

The V1 synthetic width means a usable carriageway. V2's real-road widths mixed carriageway with
right-of-way values, up to 45.7 m. Width correlates weakly with unpaved share: −0.20 in V1, −0.23
in V2.

### Width in the simulator

No module under `simulation`, `vehicle`, `risk` or `friction` reads road width. The 80
refined-pilot configurations (40 synthetic, 40 real) were relabelled with width 3 m and 30 m, and
all 80 labels were identical. Traction, braking, cornering, hill-start and clearance limits do
not depend on it.

### Width in the model

These results are on 3,695 eligible large_v1 validation rows; the frozen model's MAE there is
0.0246.

**Permutation importance (5 repeats).** Width ranks 41 of 84 inputs: MAE +0.000199 (sd
0.000054). For comparison:

| Input | MAE increase |
|---|---|
| speed | 0.085 |
| tire type | 0.080 |
| max uphill grade | 0.051 |
| max curvature | 0.028 |
| min turn radius | 0.0024 |

44 of the 84 inputs are at or below 0.0002.

**Controlled sweep.** Every validation row was set to one width:

| Width | 3 m | 4 m | 6 m | 8 m | 12, 20, 30 m | unknown |
|---|---|---|---|---|---|---|
| Mean change in prediction | 0.0077 | 0.0031 | 0.0015 | 0.0031 | 0.0031 | 0.0015 |

- **Flat above 8 m.** Trees cannot extrapolate, so 12, 20 and 30 m give exactly the 8 m result.
- **Small effect.** MAE stays within 0.0245–0.0255.

**Refit without width** (release hyperparameters, 3 seeds): mean MAE 0.02454 against 0.02439 with
width. The difference is smaller than the spread between seeds (0.0002–0.0003).

Width is therefore contextual: no physical role and no predictive weight. An out-of-range width
cannot justify rejecting a route.

## Feature classes

Each of the 78 range-checked inputs falls into one class.

| Class | Inputs | Out of training range |
|---|---|---|
| Physically critical | grade, elevation and steep-distance features; curvature, radius, sinuosity, turn and heading features; stops; material and paved/unpaved ratios; private, maintenance and plowing features; estimated snow, ice, water, temperature and state ratios; their combinations (steep × curve × ice/snow); length | Outside, blocks the window |
| Predictively important (subset of the above, plus vehicle inputs) | speed, tire, max uphill grade, dry share, curvature on snow, snow depth, max curvature, drivetrain, grade on snow, steep icy climb, ice thickness (MAE +0.012 to +0.085) | Outside; vehicle inputs are checked separately |
| Contextual | `avg_road_width_m`, `maintenance_observation_coverage_ratio` (importance 0; records data availability) | Limited, with the reason given |
| Redundant | `has_curve`, `has_stop`, `plow_age_available` (indicators of other inputs, importance ≤ 3×10⁻⁶); left/right turn counts and net heading change (importance ≤ 0.00014, derived from curvature) | Binary indicators cannot leave the range. The derived counts stay blocking, because they flag unusual geometry |

`frozen.CONTEXTUAL` holds the contextual set and its reasons. Unknown width remains limited, as
before, and now says whether no width was mapped or the mapped width was right-of-way.

## Partial diagnostics

`frozen.estimate` now returns, per scenario:

- **`window_values`:** every window's range, status, value and smoothing spread. The value is
  null where the window is outside or has insufficient data.
- **`partial`:** present when the route has no estimate but some windows are usable. It holds
  the largest window value and capped sum over usable windows, their length and route share,
  and each excluded section with its kilometre range and blocking reasons.

The route-level `lower` and `upper` stay null whenever any window is blocked. The planner card
shows the partial value as "Partial diagnostic · supported sections only", with the route share
covered and each section not estimated. Grade and curvature reasons now say where the extreme
lies, for example "min_turn_radius_m = 6.733 at km 19.0".

| Route | Before | Now |
|---|---|---|
| Boston (3 windows) | No estimate; all 3 windows outside for width | Windows 1 and 3 limited (width unknown, traffic signals); window 2 outside for a 10.4 m turn at km 3.7. Partial value ≈ 0.002 on 67% of the route |
| Stowe (10 windows) | No estimate | Windows 1–8 limited; 9 and 10 outside as above. Partial value ≈ 0.008 on 80% of the route |

Both routes are kept as development regression cases in `tests/test_route_domain.py`. The
fixtures in `tests/fixtures/route_domain/` (`boston_urban`, `stowe_driveway`) hold only window
inputs and window information: no names, addresses or coordinates. They are not test-split data
and are used for development only. Regenerate them with:

```
python scripts/routes/route_domain_investigation.py <route_id> --fixture <name>
```

## V2 coverage for urban, suburban, rural, mountain and private roads

`scripts/datasets/v2_coverage_audit.py` reads eligible V2 refined training rows: 5,508 rows, features and
metadata only.

| Stratum | Rows | Grade p99 / max | ≥ 20% | Radius p01 | 5–10 m radius | < 5 m radius | Width missing | Speed above 0.3 g feasible |
|---|---|---|---|---|---|---|---|---|
| Real main | 870 | 17.8 / 27.8 | 3 | 3.7 | 151 | 31 | 82% | 25% |
| Real residential | 590 | 16.9 / 29.4 | 1 | 3.9 | 101 | 14 | 87% | 29% |
| Real rural | 916 | 17.1 / 21.5 | 3 | 3.5 | 146 | 30 | 85% | 26% |
| Real private | 273 | 18.0 / 25.0 | 2 | 4.2 | 97 | 6 | 93% | 51% |
| Synthetic general | 1,062 | 24.7 / 24.9 | 233 | 4.1 | 0 | 10 | 27% | 10% |
| Synthetic climb / long climb | 1,360 | 12.0 / 12.0 | 0 | 4.0 / 7.6 | 36 | 10 | 25–30% | 12–13% |
| Synthetic gravel | 115 | 24.7 / 24.8 | 31 | 4.6 | 2 | 2 | 16% | 10% |
| Synthetic junction | 322 | 12.0 / 12.0 | 0 | 2.7 | 89 | 27 | 33% | 56% |

**Grade.** Grades from 20 to 30% are represented almost only by synthetic general and gravel
roads, which are capped at 25%, and 9 real rows.

**No real mountain-road coverage.** There is no real mountain stratum. Steep climbing is
synthetic and capped at 12%.

**Steep turns at a feasible speed.** No row combines a grade of 24.8% or more, a radius of 5–10 m
and a speed a driver could hold through that radius. That combination is the Stowe driveway.

**Junction speeds.** In the junction stratum, 56% of rows run faster than 0.3 g allows on their
tightest turn.

**Turns under 5 m.** 130 rows have turns under 5 m. They are most likely polyline vertices that
smoothing did not round, rather than driveable arcs. This was not checked row by row.

**Boston-like turns.** 586 rows have radii of 5–15.6 m at a feasible speed. The tight-turn data
already exist; the frozen v1 model lacks them only because its large_v1 training set stops at
15 m.

### Proposals for the V2 full dataset

1. **One width definition.** Use carriageway kerb-to-kerb width only. Real OSM widths are used
   only when `width_basis` is `carriageway`, which `real_roads.describe` already enforces for new
   builds. Keep width as a contextual input or drop it: the refit shows no loss without it. Do
   not divide by lane count, and do not reuse the pilot's mixed-basis widths.
2. **Grade to 30%, on a 20 m base.**
   - Add the steepest 20 m grade as the domain-checked input. Keep the 5 m grade only as a
     feature.
   - Allow 25–30% only on short pieces: 150 m or less in the driveway stratum and 300 m or less
     on mountain access roads.
   - These limits rest on measured terrain such as the Stowe driveway (24–26% at 20 m, mean 15%
     over 140 m) and on the real pilot rows up to 29.4%, not on a design standard.
   - Longer sustained grades stay at most 20%.
3. **Radii down to 5 m, at junctions only.**
   - Add a junction-entry piece: a turn of 60–135° and radius 5–15 m between two straight
     approaches, sampled for residential and private entries.
   - Below 5 m, treat a radius as a vertex artifact: flag it and smooth again rather than train
     on it.
4. **Feasible speeds.**
   - On rows whose tightest turn is under 15 m, draw speed no higher than
     v = √(a · g · r), with a sampled from 0.3–0.5 g. That gives 13.8–17.8 km/h at 5 m and
     16.0–20.6 km/h at 6.7 m.
   - Better still, let the simulator slow for turns and junction stops.
   - Today's uniform 5–40 km/h makes most tight-turn labels cornering exceedances that no driver
     would produce.
5. **Context strata.** Allocate rows explicitly to:
   - urban: arterials and residential streets with signals and junctions;
   - suburban: residential streets and collectors;
   - rural: paved and unpaved;
   - mountain: real climbs over 12%, from Vermont and New Hampshire VTrans and OSM corridors;
   - private: driveways with steep short climbs and junction entries.

   The pilot's real `private` stratum has 273 eligible rows. Its steep subset holds 2 rows of 20%
   or more, so a dedicated driveway stratum is needed.

These are proposals for the V2 full configuration. None was generated, trained or applied to the
frozen model.

## What was not done

- **Unvalidated values.** The partial values inherit the frozen model's real-road error and are
  diagnostic, like the route bounds. Window MAE against the simulator on five real routes was 0.081.
- **Boston's turn.** Its 10.4 m turn still blocks one window. It is a physical input outside
  training, so the right fix is V2 junction coverage, not a wider threshold.
- **Grade scale.** The 20 m grade is proposed, not implemented, because it would change model
  inputs.
- **No MassDOT `SurfaceWidth`.** It is not in OSM, so the right-of-way widths are treated as
  unknown rather than converted.
