# Phase 10C.6A.1: versioned v3 label rules (experimental pilot)

This phase implements the two label corrections recommended in [10C.6A](label_sensitivity_10c6a.md), as a separately versioned experimental configuration, and runs a small paired pilot. The labels are synthetic constraint-exceedance rates. They are not accident probabilities.

**Unchanged:**
- production code and defaults;
- friction coefficients;
- compaction, which stays off;
- the 50k dataset, frozen labels, models and artifacts;
- reserved test data.

Nothing was regenerated or retrained.

## What v3-exp1 changes

| Section state | v2 (frozen) | v3-exp1 |
|---|---|---|
| ice with liquid water ("mixed") | equal draw of ice row and wet-pavement row | ice row only; no wet contact. Any snow contact stays |
| slush | equal draw of wet-pavement and fresh-snow rows | slush row, where the road material has one. Unpaved slush keeps the v2 draw |
| everything else | — | identical |

The condition names, features and metadata stay as they are. Only the friction contact used by the label simulation changes. All random draws are shared between v2 and v3 runs of a scenario.

## How it is versioned

- **Rule table:** [label_rules.py](../src/slopeaware/experimental/label_rules.py). `RULES = {"v2": frozen, "v3-exp1": wet ice + slush}`. A rule that turns compaction on or changes the snow contacts is rejected.
- **Config:** [label_v3_exp1.json](../configs/experimental/label_v3_exp1.json), which names `base` (the unchanged 50k config) and `label_rules`.
  - `load_config` refuses any other override: no registry, output folder, seed or compaction change.
  - The base `name` is kept, because it seeds the plan. That keeps the scenarios identical.
- **Runner:** `label_rules.run_one(cfg, row, road)` runs the unchanged `generation.run_one` with the rules patched in for that call only. It records `metadata.label_rules`.
- **Production does not see any of this.** It never imports `slopeaware.experimental`, and it ignores `label_rules`. So the production dataset command cannot produce v3 labels by accident.

## Pilot

Script: [label_v3_pilot_10c6a1.py](../scripts/physics/label_v3_pilot_10c6a1.py) (`run`, `report`). Outputs: `data/experiments/label_v3_10c6a1/`.

**Sample.** 300 routes from `v2_dynamic_50k` train and validation, seed 20361:

| Stratum | Routes |
|---|---|
| wet ice | 120 |
| slush | 60 |
| snow | 60 |
| other | 60 |

The routes lie outside the 10C.6A sample, except the slush routes. 10C.6A had already used all 403 slush routes, so 60 slush routes repeat.

**Runs.** Each route ran three times with its stored seed:
1. production `run_one`;
2. the experimental runner with rules "v2";
3. the experimental config (v3-exp1).

**Reproducibility:**
- **v2 vs production:** identical on 300 of 300 routes. The comparison covers the whole output (features, targets, diagnostics, local, kinematics and metadata) and leaves out only the wall-clock `runtime_s`.
- **v2 vs stored labels:** all 15 targets match exactly (maximum difference 0.0).
- **v3 vs v2:** features and surface-condition strings are identical on 300 of 300 routes. No route changes quality.

**Label changes, v3-exp1 − v2.** 219 routes are eligible under both.

| Stratum | Routes | Mean signed | Median abs | Max abs | Changed | Into high (≥ 0.45) | Down |
|---|---|---|---|---|---|---|---|
| wet ice | 85 | +0.305 | 0.400 | 0.519 | 80 % | 9 % | 0 % |
| slush | 42 | +0.112 | 0.012 | 0.524 | 62 % | 14 % | 14 % |
| snow | 49 | 0 | 0 | 0 | 0 % | 0 % | 0 % |
| other | 43 | 0 | 0 | 0 | 0 % | 0 % | 0 % |

Mean signed change of the constraint rates:

| Constraint | Change |
|---|---|
| combined | +0.14 |
| traction | +0.12 |
| cornering | +0.10 |
| braking | +0.05 |
| hill start | +0.04 |
| clearance | 0 |

These are unweighted pilot figures, but they agree with the 50k-weighted estimates in 10C.6A.

![Pilot](figures/label_v3_10c6a1/pilot_v2_v3.png)

**Slush can go down.**
- In 6 of 42 slush routes the label falls, by at most −0.076. All are summer or all-season tyres on low-rate routes.
- The registry puts their slush row slightly above their fresh-snow row (summer traction 0.22 vs 0.19). Trials that v2 sent to fresh snow now sometimes pass.
- 10C.6A showed the same pattern: 11 of 288 slush routes.
- This follows from the unchanged coefficients, not from the rule. The evidence places summer slush lower (10C.6A, section 1), which is a registry question for a later version.

## Tests

[test_label_rules_10c6a1.py](../tests/test_label_rules_10c6a1.py) (11 tests) checks:
- the rule versions;
- that compaction stays off;
- that the config equals its base plus `label_rules`, and that other overrides are rejected;
- that the patch applies inside the run only and the tag is recorded;
- that coefficients are unchanged;
- that the "v2" rules reproduce stored labels exactly. This test is skipped without the local plan cache.

The 10C.6A candidate tests still pass.

## Not done

- No v3 dataset was generated. That needs a decision on the output name and a writer that applies `label_rules`. Only routes with wet-ice or slush sections (about 10,000) would change.
- No retraining.
- Not committed.
