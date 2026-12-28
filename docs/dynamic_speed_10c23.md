# Dynamic speed profiles and realistic road geometry (Phase 10C.2.3)

Until now the simulator drove every road at one steady speed. On a 6.7 m driveway turn at 30 km/h
that is more than 1 g of lateral demand, which no driver would attempt. This phase adds a
versioned, geometry-based speed profile, new training strata for steep and tight roads, and a
2,000-configuration readiness pilot.

Nothing in the frozen release, its datasets or its test split was touched. No model was trained
and the 100,000-configuration dataset was not generated. All speeds here are assumptions fed to a
simulator, never driving advice.

## Summary

- **Speed profile `dsp-1`.** A modelled driver holds the requested cruising speed, slows for turns
  and stops, and speeds up again afterwards. Forward and backward passes limit acceleration and
  braking. The profile reads only geometry, stops and an optional posted limit; never friction,
  surface state or simulated outcomes.
- **Simulator.** Each interval now uses its local speed for lateral demand and its acceleration
  for longitudinal demand, traction margin and a new braking check. Constant-speed mode is the
  default and unchanged, so V1 reproduces exactly.
- **Experiments** (1,584 runs on six synthetic roads and five real windows). With a typical driver,
  the largest lateral demand falls from up to 2.1 g to 0.3 g. Turn exceedances drop sharply;
  braking before turns and accelerating after stops add new ones.
- **Stowe driveway.** With realistic turn speeds the 6.7 m turn stops mattering. The 25% gravel
  climb still makes the window extreme: 0.49 dry, 0.94 on packed snow, 1.0 on ice (extrapolated
  friction, unknown material taken as gravel).
- **Pilot** (2,000 configurations, 2,000 trials each). Reproducible, exact feature–label parity,
  0 failures, 175 s on six workers, 1.14 GB peak, 48.5 MiB on disk.
- **Compatibility.** On 209 paired configurations, dynamic labels differ from constant-speed
  labels by 0.088 on average, and 20% move by more than 0.05. **V1 and V2 constant-speed labels
  are not compatible with dynamic-speed labels; regenerate all labels for Phase 10C.3.**

## 1. Speed profile

`slopeaware/vehicle/speed_profile.py`, version `dsp-1`.

| Speed | Definition |
|---|---|
| Requested cruising speed | The user's or the configuration's speed, 5–40 km/h, as before |
| Posted limit | Optional per-interval cap (`limits`). Supported, but not populated yet: live OSM `maxspeed` and synthetic limits are not wired |
| Local operating speed | min(cruise, posted limit) |
| Cornering speed | √(a_lat · g / κ), the speed at which a turn of curvature κ needs the driver's accepted lateral acceleration, never below a 1.5 m/s creep speed |
| Approach and departure | Backward pass: slow down at the driver's braking rate before turns and stops. Forward pass: speed up at the driver's acceleration rate after them |
| Stops and restarts | Speed is 0 at every stop. The uphill restart is the existing impending-start check plus the acceleration demand that follows it |

Each interval's speed is the root-mean-square of its two edge speeds; its acceleration is
(v₂² − v₁²) / 2L. Both are exact for constant acceleration.

### Driver assumptions

| Driver | Accepted lateral acceleration | Acceleration | Braking |
|---|---|---|---|
| Cautious | 0.20 g | 0.8 m/s² | 1.8 m/s² |
| Typical (pilot default) | 0.30 g | 1.2 m/s² | 2.5 m/s² |
| Assertive | 0.45 g | 2.0 m/s² | 3.5 m/s² |

- **Values.** These are assumed comfort values, chosen to bracket ordinary driving. They were not
  calibrated against observed driving; the three drivers exist to measure that sensitivity.
- **No adaptation to conditions.** The driver does not slow for snow or ice. Doing so would need
  the friction the simulator samples, and a driver who slows to exactly what the road allows would
  remove the exceedances the simulator exists to count. A weather-informed driver is possible
  later only if it uses observed conditions, never sampled friction.
- **No grade limit.** Acceleration does not depend on grade or engine power, so steep climbs may
  overstate acceleration demand.
- **Route ends.** There is no stop at the end of a route or window.

## 2. Simulator integration

`risk.monte_carlo.simulate(..., driver=None)`; `driver=None` is the unchanged constant mode.

- **Lateral demand** uses v_local² · κ.
- **Longitudinal demand** adds the profile's acceleration to the force balance. The traction margin
  becomes available traction minus total demand, so accelerating counts against traction.
- **Braking.** The constraint now also applies where the driver brakes. It is exceeded when the
  required deceleration is more than the road can supply on that grade, or when no finite stop
  exists, as before.
- **Friction lookups** use the cruising speed, which is the profile's upper bound. Friction
  uncertainty, mixed-surface policies and registries are unchanged. The experiments use
  `unpaved-v2-evidence`.
- **Checks.**
  - On a straight flat road, dynamic and constant labels are identical (test).
  - Existing V1 and simulator tests pass unchanged.
  - Local speed never exceeds the cruising speed, and lateral demand never exceeds the driver's
    limit (pilot: maximum 0.300 g).

## 3. Geometry and training coverage

### New synthetic strata

These are in `dataset/v2.py`. The new `climb_m` and `turn_angle_deg` options draw from the random
stream only when a stratum sets them, so earlier datasets regenerate unchanged.

| Stratum | Grade | Turn | Length | Other |
|---|---|---|---|---|
| `driveway` | 15–30%, short climb of 40–150 m | radius 5–15 m, 60–135° | 200–400 m | asphalt, gravel or dirt; 0–1 stops |
| `urban_junction` | 1–8% | radius 5–15 m, 60–135° | 200–600 m | 1–2 stops |
| `mountain_access` | 8–20%, mixed or sustained | winding, hairpin, 10–40 m | 200–2,000 m | asphalt or gravel |

Real windows keep their main, residential, rural and private strata.

### Grade windows

The grade is now measured as the steepest 20 m and 30 m stretch (`dataset/kinematics.py`):

| Road | Steepest 5 m | 20 m | 30 m |
|---|---|---|---|
| Stowe driveway window (km 17.2–19.1) | 24.81% | 24.29% | 23.40% |
| Pilot, mean drop from 20 m to 30 m | | | 0.18 percentage points |

The 20 m window keeps short driveway pitches but is not sensitive to single DEM samples (lateral
offsets: 23.8–26.0% at 20 m against 26–35% at 5 m). **Recommend 20 m** for the domain check; 30 m
smooths away part of a genuine pitch.

### Genuine turns and geometry artifacts

A run of curvature tighter than 15 m counts as genuine when its radius is at least 5 m, about a
car's minimum turning radius, and it turns at least 30°, including 15 m of approach and exit.
Anything else is an artifact and is counted separately (`artifact_turn_count`), not clipped.

- **Real windows.** The Stowe 6.73 m and 12.57 m turns and the Boston 10.4 m turn are classed as
  genuine.
- **Pilot.** 47 rows have artifact turns.

### Road width

`ml.v2.dynamic_inputs` removes `avg_road_width_m`, per the width audit
([route_domain_width.md](route_domain_width.md)). It also removes the three speed-squared
interactions, which assume constant speed, and adds the 7 geometry and 13 kinematic inputs.
`features.csv` keeps its schema; the new inputs go to a separate `kinematics.csv`.

### Feature parity

Training and live inference use the same functions:

- `geometry_features` and `kinematic_features` for model inputs;
- `pipeline.model.window_kinematics` for live windows;
- `speed_profile` for the simulator.

On all 2,000 pilot rows, the kinematic features and the simulator's own speed summary agree
exactly (maximum difference 0.0).

## 4. Controlled experiments

`scripts/physics/dynamic_speed_experiments.py`; results in `data/experiments/dynamic_speed/`.

**Setup:**
- six synthetic roads and five real windows (Boston w0–w1, Stowe w7–w9, replayed offline);
- four forced surface states;
- all-season, winter and studded tyres;
- cruising speeds of 15, 30 and 40 km/h;
- constant speed and the three drivers;
- 2,000 trials per run.

![Assumed speed and lateral demand](figures/dynamic_speed/speed_profiles.png)

Mean route exceedance rate over eligible runs:

| Road | Constant | Cautious | Typical | Assertive | Largest lateral demand, constant → typical |
|---|---|---|---|---|---|
| Flat straight | 0 | 0 | 0 | 0 | 0 → 0 |
| Urban junction (6 m, stop) | 0.80 | 0.30 | 0.45 | 0.57 | 2.10 → 0.30 g |
| Steep icy climb (12%) | 0.22 | 0.22 | 0.22 | 0.22 | 0 → 0 |
| Downhill curve (25 m, −10%) | 0.37 | 0.27 | 0.32 | 0.38 | 0.50 → 0.30 g |
| Uphill stop and restart (10%) | 0.16 | 0.39 | 0.47 | 0.65 | 0 → 0 |
| Private driveway (6.7 m, 25%) | 0.84 | 0.63 | 0.54 | 0.75 | 1.88 → 0.30 g |
| Boston w0 | 0.25 | 0.19 | 0.23 | 0.25 | 0.35 → 0.30 g |
| Boston w1 (10.4 m turn) | 0.69 | 0.28 | 0.40 | 0.59 | 1.21 → 0.30 g |
| Stowe w7, w8, w9 | 0, –, – | | | | 1.87 → 0.30 g (w9) |

![Exceedance by road and driver](figures/dynamic_speed/experiment_rates.png)

**Physical demands.**
- At constant speed, 132 runs needed more than 0.5 g of lateral acceleration. With any driver,
  lateral demand stays at or below that driver's limit.
- New demands appear instead:
  - braking before turns: Boston w1 braking exceedance 0 → 0.21;
  - accelerating after stops: the 10% restart, traction 0.16 → 0.47.

**Exceedance rates.** On 297 typical/constant pairs, the mean change is −0.058; 46 rates are lower
and 32 higher by more than 0.01. Saturated labels (above 0.75) fall from 84 to 59.

**Unsupported configurations.** Eligibility does not depend on the speed mode: 75% in every mode.
The same gravel and snow configurations are unsupported by the evidence registry, along with the
Stowe windows' unknown material. Speed changes labels, not eligibility.

**Stowe driveway.** The windows have 8% unknown material and gravel under snow, so the evidence
registry leaves them unresolved in every mode. A labelled sensitivity run
(`--stowe`: unknown material taken as gravel, extrapolated `unpaved-v2` friction) gives:

| Window 9 (km 17.2–19.1) | Constant | Typical | Cautious |
|---|---|---|---|
| Dry | 0.65 (turn 0.50, climb 0.29) | 0.49 (turn 0.03, climb 0.39) | 0.32 |
| Packed snow | 0.94 | 0.94 | 0.88 |
| Ice | 1.00 | 1.00 | 1.00 |

Window 8 (12.6 m junction), dry: 0.39 constant, 0.03 typical.

At a realistic turn speed the 6.7 m turn stops mattering. The 24–25% gravel climb, taken from a
slow turn, dominates; on snow or ice no driver assumption changes the result. **The route's
remaining extremes are the climb and the surface, not the turn.**

## 5. Readiness pilot

**Configuration.** `configs/dataset_v2_dynamic_pilot.json`: refined-pilot settings with
`speed_profile: typical` and `friction_registry: unpaved-v2-evidence`.
- 200 synthetic roads × 5 configurations and 1,000 real-window configurations;
- strata: general 20, climb 10, long climb 5, junction 5, gravel 10, driveway 20, urban junction 20,
  mountain access 10.

**Checks:** `scripts/datasets/dynamic_pilot_summary.py`; results in `data/experiments/dynamic_pilot/`.

| Check | Result |
|---|---|
| Failures | 0 of 2,000 |
| Quality | 1,388 eligible, 535 unresolved, 77 partial |
| Eligibility by stratum | real main 0.90, rural 0.74, residential 0.65, private 0.53; synthetic general 0.83, urban junction 0.82, junction 0.82, long climb 0.74, climb 0.68, mountain access 0.63, driveway 0.55, gravel 0.15 |
| Physical consistency | lateral demand ≤ 0.300 g; mean speed ≤ cruise everywhere; no missing kinematic input |
| Feature parity | kinematic features equal the simulator's speeds exactly |
| Reproducibility | 209 of 209 rerun eligible labels identical |
| Extreme coverage | 223 rows with a 20 m grade of 20% or more, 71 of 25% or more (maximum 29.98%); 339 genuine turns of 5–10 m, 320 of 10–15 m; 91 rows both steep (15% or more) and tight (10 m or less), 52 of them eligible |
| Labels | mean 0.389; 36% zero, 18% saturated |
| Performance | 175 s on 6 workers (screening 49 s, Monte Carlo 124 s), 16.1 configurations/s, peak 1.14 GB across workers, parent 182 MB, 48.5 MiB on disk |

Unresolved rows are mostly gravel and dirt under snow or ice: the evidence registry has one
derived unpaved row ([unpaved_friction_10c22.md](unpaved_friction_10c22.md)).

### Label compatibility

**Method.** 300 pilot configurations were rerun at constant speed with the same seeds; 209 have
both labels.

**Results.**
- Mean change −0.056, mean absolute change 0.088, correlation 0.86.
- 20% of labels move by more than 0.05. Quality changes for none.

**By stratum.**

| Stratum | Mean change | Share changing by more than 0.05 |
|---|---|---|
| Junction | −0.54 | 80% |
| Urban junction | −0.11 | 44% |
| Real main roads | −0.13 | 20% |
| Driveways | +0.03 | 16% |
| Gravel (acceleration and braking) | +0.23 | 67% |
| Climbs and mountain access | about 0 | 0% |

![Constant against dynamic labels](figures/dynamic_speed/label_compatibility.png)

**Verdict.** The labels measure a different quantity. Combining them would teach a model two
incompatible definitions of exceedance at the same inputs. Keep the frozen V1 model and its
labels for constant-speed estimates only, and **regenerate every Phase 10C.3 label with one
speed-profile version**.

## 6. Frontend

**Speed tab.** The route profile has a fifth tab, Speed, with a Constant / Geometry-adjusted switch.
- The chart draws the requested cruising speed as a dashed line and the simulated local speed as an
  area.
- It shares the hover cursor with the map and the other charts.
- It always says the speed is an assumption and not a recommended speed.

**Data.** Geometry-adjusted speeds come from `GET /api/analysis/{id}/speed`, computed on the live
window geometry. The offline demo offers constant mode only.

**Model card.** In geometry-adjusted mode the card and the trip headline withhold the v1.0 number.
The frozen model was trained on constant-speed labels, and its compatibility with dynamic speeds
was not demonstrated; the experiment above shows it is not.

**Verification.** Checked in desktop and mobile layouts on a live route.

## 7. Readiness for Phase 10C.3

**Ready, with conditions.** The simulator, inputs, strata and pipeline work at pilot scale and are
reproducible.

**Before the full run:**
1. **Freeze the definition.** Freeze `dsp-1` with the typical driver as the label definition, and
   record the speed-profile version in the dataset manifest.
2. **Driver sensitivity.** Keep cautious and assertive as sensitivity runs on a held-aside 2–5%
   subset, not as training labels.
3. **Grade window.** Adopt the 20 m grade window in the applicability checks of the next model; the
   frozen v1 checks stay as they are.
4. **Unpaved friction.** Decide the unpaved policy. Under evidence-only friction, synthetic gravel
   eligibility is 15%, so plan gravel coverage through real windows or accept the extrapolated
   registry as a labelled experiment.
5. **Posted limits.** Optionally wire OSM `maxspeed` as the posted limit for real windows.

**Recommended configuration.**
- 100,000 configurations: 20,000 synthetic roads × 5 and 50,000 real-window configurations;
- the pilot's strata weights, 2,000 trials, `unpaved-v2-evidence`, speed profile `typical`;
- local and kinematic tables on.

**Estimated cost, scaled from the pilot.**

| Item | Estimate |
|---|---|
| Runtime | About 1.7–2 h on six workers (16 configurations/s, screening included) |
| Memory | About 1.2 GB peak across workers. Batches stream to disk, so memory does not grow with size |
| Storage | About 2.4 GB: 1.75 GB of batch checkpoints, which can be deleted after a verified run, and 0.65 GB of final CSV tables |

## Not done

- No model was trained on dynamic labels, and the frozen model was not used on them.
- Posted limits, grade-limited acceleration, a stop at the route end and weather-informed drivers
  are not modelled.
- Live curvature from 10 m smoothing still has short spikes, so the live speed profile shows brief
  slowdowns at minor polyline corners (visible on the Waitsfield–App Gap route).
