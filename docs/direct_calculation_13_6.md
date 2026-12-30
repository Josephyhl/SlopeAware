# The simulator without random trials (Phase 13.6)

The app's physics simulator (phys-exp2) no longer draws 500 or 2,000 random trials. It calculates the
same shares directly. The physics, its assumptions and the ML model v1.0 are unchanged. Since
Phase 13.7 the calculation is the app's default result
([what the user sees](physics_simulator_demo_10c6e.md#1-what-the-user-sees)).

## Why it can be calculated

In one trial a single draw sets the grip of every tire and surface within its range. So the share of trials
over a limit is the share of that range below the grip the vehicle needs, and the need is known at
every place on the road ([Phase 13.5](model_v2_13_5.md)). What else differs between trials is spread evenly
instead of drawn ([`direct.py`](../src/slopeaware/experimental/direct.py)):

- **Snow and mixed surfaces.** 64 scenarios of the snow's drag and depth (±20 %) and of the contact of mixed
  surfaces. With central values only, results in 30 cm of snow were off by up to 14 points. Dry, wet and
  icy roads need one scenario.
- **Traffic lights.** 16 patterns in which each light is red half of the time, every combination of up to four.
- **Not decided.** Snow deeper than any measurement gives only a lower limit of the drag. As before, a
  result needs 90 % of the cases decided. Below that the app shows the part that is certain ("≥ 52 %").

Other assumptions have their central value.

## Compared with random trials

Points of the share over any limit; 2,000 trials each, windows with lights 500 for every combination of red
lights.

| | Cases | Mean difference | Largest | Random error of the trials |
|---|---|---|---|---|
| Windows of [the ice audit](ice_discrepancy_13_3.md) | 1,238 | 0.31 | 4.7 | 0.30 |
| – climbing | 1,208 | 0.30 | 3.2 | 0.28 |
| – braking | 1,147 | 0.19 | 3.0 | 0.19 |
| – cornering | 1,133 | 0.15 | 2.5 | 0.16 |
| – starting on a hill | 412 | 0.24 | 2.7 | 0.22 |
| Every surface a user can choose | 830 | 0.19 | 3.0 | 0.16 |
| – 30 cm of snow at 300 kg/m³, the worst | 37 | 0.59 | 2.5 | |
| Windows with traffic lights | 127 | 0.35 | 3.3 | 0.10 |
| Whole recorded routes | 168 | 0.16 | 2.5 | |

- **Mostly noise.** Except with traffic lights the difference is about as large as the trials' own error.
- **Length over a limit.** It differs by 2 m on average, at most by 39 m in the audit's windows and 40 m on
  chosen surfaces.
- **Same coverage.** The same windows have a result, except two of 2,770: one only by trials, one only calculated.
- **Whole routes.** 37 of the 168 are neither 0 nor 1; the others agree easily.

## What changes in the app

- **Faster.** A window takes 2 to 6 ms, 2,000 trials about 130 ms (seven at once). Through the API, before with four processes
  and 500 trials, now in one thread:

  | Route | Before | Now |
  |---|---|---|
  | 485 km | 7.9 s | 1.2 s |
  | 337 km, icy | 4.0 s | 0.6 s |
  | 107 km, mixed surfaces | 1.45 s | 0.94 s |
  | 107 km, recorded weather | 1.45 s | 0.29 s |

- **Every stretch without a model value is simulated.** The limit of 100 windows is gone.
- **Traffic lights corrected.** Every window used the same seed, so its first lights were red in the same
  trials. Results of windows with lights change most.
- **Removed.** The choice of 500 or 2,000 trials, the 95 % intervals, which described the random draws only,
  the process pool, the cache of windows and `SLOPEAWARE_SIM_WORKERS`. The API no longer takes `trials` or
  `complete`.

The random trials remain for datasets and as the reference
([`window_trials.py`](../src/slopeaware/research/window_trials.py)).

## Limits

- This is agreement with a simulator. No result was compared with what happened to a vehicle.
- A result without an interval is not a certain one. The friction ranges themselves are partly assumed.
- The expected length left out windows where no case is decided along the whole window. Since Phase
  13.8 each window with less than 90 % decided adds the part certainly over a limit, and the length is
  marked as a lower bound.

## Reproduce

```bash
python scripts/benchmarks/direct_calculation_13_6.py windows
python scripts/benchmarks/direct_calculation_13_6.py manual
python scripts/benchmarks/direct_calculation_13_6.py lights
python scripts/benchmarks/direct_calculation_13_6.py routes
```

12 to 80 seconds each on an Apple M1 Pro. They need the output of
[the audit's script](../scripts/benchmarks/ice_discrepancy_13_3.py).
