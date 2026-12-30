# A candidate for Model V2 (Phase 13.5)

The frozen model v1.0 learned from an older simulator than the one in the app. This candidate learns
from the app's simulator, phys-exp2, and sees what each stretch of road asks of the tires. It is an
experiment: the app still uses v1.0, and nothing in `artifacts` changed.

- **Accuracy.** The mean error against phys-exp2 is 0.8 points on roads kept out of training and 1.5 points
  on the benchmark of icy, snowy and recorded roads. v1.0 is 22 points away on both. Most of that gap is the
  older physics v1.0 was trained with, not a poor fit.
- **Comparing vehicles.** On the same road it puts 99 % of vehicle pairs in the simulator's order, v1.0 82 %.
- **Fewer inputs.** 51 instead of 84. Most of them are new: the friction the vehicle needs on each kind of
  surface.
- **No model is needed for this.** With the same inputs the simulator's result can be calculated directly in
  3.5 ms, as exactly as the simulator repeats itself ([below](#the-result-can-be-calculated)). That is the
  better next step for the app.
- **Not validated.** All of this is agreement with a simulator. No route result was ever compared with what
  happened to a vehicle.

## Changes

**New training data.** 103,097 configurations labelled by phys-exp2 at the app's speed profile, 2,000 trials
each. They are the 50,000-row plan with 36,000 more training rows, and its icy paved roads again with chains or
socks, which the plan had only in snow ([generator](../src/slopeaware/dataset/integrated_generation.py),
[configuration](../configs/experimental/dataset_phys_exp2_v2.json)). 93 % have a usable label. The 51 road
windows within 15 m of a benchmark route are left out, which leaves 89,149 rows for training and 6,677 on
other roads for validation.

**New inputs.** In one trial the simulator draws one level of grip for the whole stretch. A limit is
exceeded where the need for grip is largest, and little else about the road matters.
[`friction_need`](../src/slopeaware/experimental/friction_need.py) calculates that need for eight kinds of
surface (ice, snow on ice, slush, snow, and wet or dry on paved or unpaved road) and for climbing, braking,
cornering, all of them together, and starting on a hill. It uses the grade, the driver's speed profile,
rolling and snow resistance, and the load on the driven wheels. It never reads the friction of a tire; the model
learns how much each tire has. A test compares the need with the simulator's own utilization: they agree to
0.00001 for every drivetrain and surface tested.

**Red lights.** Half of the traffic lights are red in the simulator, drawn at random, and the old inputs only
counted the lights. A red light is now a stop like any other. A prediction for a road with lights is the mean over
eight draws.

**Settings.** 40 combinations were tried on three folds of whole training roads (error 1.26 → 0.85 points).
Finer bins, 1,024 instead of 256, and sampling the inputs at every split helped most.

## Results

Mean absolute error against phys-exp2, in points of the share of trials over a limit. The first four columns
add one change each.

| | v1.0 | New labels, old inputs | New inputs | **Candidate** | Cases |
|---|---|---|---|---|---|
| Validation roads | 22.3 | 2.2 | 1.3 | **0.8** (0.8–0.9) | 6,677 |
| Benchmark | 21.8 | 3.3 | 2.1 | **1.5** (1.3–1.7) | 12,372 |
| – recorded routes, recorded weather | 2.7 | 0.3 | 0.2 | **0.1** | 1,211 |
| – recorded routes, icy cases of the audit | 21.1 | 4.4 | 2.5 | **1.6** | 3,973 |
| – controlled surfaces | 25.5 | 3.5 | 2.2 | **1.7** | 3,867 |
| – new generated roads | 25.0 | 3.0 | 2.1 | **1.5** | 1,521 |
| – several vehicles on one road | 25.7 | 3.0 | 1.9 | **1.5** | 1,800 |

In brackets: 95 % interval over roads. The candidate has no bias (0.0 on validation roads, −0.2 on the
benchmark), and 0.4 % of the benchmark cases are off by 25 points or more, against 33 % with v1.0. v1.0 is judged on
every case here, also where the app withholds it.

| Surface | v1.0 | Candidate | | Surface | v1.0 | Candidate |
|---|---|---|---|---|---|---|
| Wet ice, 0 °C | 55.4 | 0.7 | | 5 cm snow | 14.5 | 1.2 |
| Bare ice, −0.5 °C | 34.4 | 0.9 | | 10 cm snow on ice | 24.1 | 1.3 |
| Bare ice, −12 °C | 21.0 | 0.9 | | Packed snow | 19.1 | **6.7** |
| Dry | 2.5 | 0.1 | | Packed snow on ice | 24.0 | **4.4** |

- **Like for like.** v1.0 is 5.0 points from its own training simulator on the audit's cases. The candidate is 1.6
  points from its own.
- **Packed snow** is not in the training data, because the surface model never compacts snow. In the app it
  occurs only when a user chooses it.
- **Slush** is the weakest trained surface: 1.9 points on validation roads, where it is rare (89 rows). Dry
  pavement has 0.4, ice 0.7, snow 1.0 and snow on ice 1.2.
- **More of the same data** helps slowly: twice the rows lower the error by about 13 %.
- **A steeper need never matters less.** With every need 10 % higher the prediction falls by more than 2 points
  in 0.03 % of the cases.
- **Speed.** About 1 ms per window and vehicle, nearly all of it for the inputs. The simulator takes 51 ms with
  500 trials.

Tried and left out: snow density as an input of its own (no effect), constraints that force the prediction to
rise with the need (worse), a neural network (worse), one model per tire (worse than the final settings) and the
mean of five models (0.01 points better).

## The result can be calculated

The need is exact, and the grip of a tire is a range from which the simulator draws evenly. The share of trials
over a limit is then the share of that range below the need. `calculated` in the
[script](../scripts/models/model_v2_13_5.py) works it out from the needs and the friction table, with every other
assumption at its central value and without the simulator. On 1,228 cases of the audit:

| | Difference from the simulator (2,000 trials) | Time per window and vehicle |
|---|---|---|
| Calculation | 0.32 points, at most 4.8 | 3.5 ms |
| The simulator's own random error | 0.30 points | 116 ms (51 ms with 500 trials) |
| Candidate | 1.6 points | 1 ms |

A model can only approach what the calculation gives exactly. The candidate remains useful as a check, and
where predictions for many thousands of cases are needed at once.

## Limits

- The candidate repeats phys-exp2 with everything assumed in it: friction ranges, driver, snow resistance.
  [The ice audit](ice_discrepancy_13_3.md) lists what is measured and what is not.
- It must be trained again when that physics changes, because its needs come from the same vehicle model.
- The settings were chosen on training roads only. The choice of inputs also looked at the validation roads and
  the benchmark, so these are not untouched test data. Reserved test labels were not read.
- It has no rules yet for where it may be used. Unknown surfaces have no need and get no prediction.

## To decide

1. **Recommended: calculate instead of drawing.** Replace the random trials of the app's simulator by this
   calculation. A route with 300 windows would take about a second, so the app could judge every stretch with
   phys-exp2 and would not need a model for this number. The simulator's other results (length over a limit,
   single limits, intervals of uncertainty) would have to be calculated too or dropped, so it needs approval.
2. **Or use the candidate in the app** in place of v1.0. That needs its own rules of applicability, a
   release with a model card, and changed texts.
3. **Or keep v1.0** with the rules of Phases 13.1 to 13.4.

## Reproduce

```bash
python scripts/models/model_v2_13_5.py data
python scripts/models/model_v2_13_5.py needs
python scripts/models/model_v2_13_5.py benchmark
python scripts/models/model_v2_13_5.py tune
python scripts/models/model_v2_13_5.py train
python scripts/models/model_v2_13_5.py report
python scripts/models/model_v2_13_5.py direct
```

On an Apple M1 Pro: 90 minutes for the data and 19 for the needs, both while other programs were running,
then 2, 40, 1, 0.2 and 0.4 minutes. Data, benchmark and model stay outside Git. The benchmark needs the output of
[the audit's script](../scripts/benchmarks/ice_discrepancy_13_3.py).
