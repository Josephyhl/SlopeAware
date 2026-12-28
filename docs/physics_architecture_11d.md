# Label physics architecture (Phase 11D)

The label path no longer swaps module globals at runtime. One immutable `Physics` object carries every replaceable part of it and is passed explicitly. Physical equations, coefficients, sampling distributions, label definitions and outputs are unchanged.

## The physics object

`slopeaware.risk.monte_carlo.Physics` is a frozen dataclass. `Physics()` is the frozen v2 physics.

| Field | v2 default | Used by |
|---|---|---|
| `contacts` | `mixed_surface.candidates` | Monte Carlo: mixture contacts per section |
| `snow_draws` | `monte_carlo._snow_draws` | Monte Carlo: snow drag per trial |
| `balance` | `vehicle.dynamics.operating_balance` | Monte Carlo: force balance |
| `interval_states` | `risk.constraints.interval_states` | Monte Carlo: constraint states |
| `targets` | `risk.targets.targets` | Monte Carlo: route targets |
| `registry` | `friction.evidence.registry` | Dataset generation: friction registry lookup |
| `compaction` | 0.0 | Dataset generation: hourly snow compaction |
| `label_stops` | () | Dataset generation: stops seen by the label only (signals) |
| `on_sections` | None | Dataset generation: hook on the friction sections (material-map share) |

## Who passes it

- `monte_carlo.simulate(..., physics=None)`.
- `generation.run_one(cfg, row, road, physics=None, features=None)`. It runs three parts:
  - `prepare_features(cfg, row, road, physics, features)`: surface simulation and features. `features` replaces the 7C extractor, for example with 7D.
  - `label(cfg, row, road, prepared, physics)`: friction, Monte Carlo and targets. Returns the output and the simulation result.
  - Local features and kinematics.
- Every experimental module has a pure `extend(physics, name, ...)`, which returns a new `Physics`. `integrated.extend` composes them in a fixed order:
  1. label rules;
  2. dynamics;
  3. ice;
  4. snow;
  5. traction;
  6. material map.
- Order matters: dyn-exp1 replaces the balance, and snow-exp1's lower bound wraps whatever balance it receives.
- Two entry points build one `Physics` per row from the config and pass it on:
  - `integrated.run_one` for dataset generation;
  - `integrated.label` for live route windows, called by `route_simulation.run_window`.
- A call without physics uses `monte_carlo.current()`, which is v2.

## Historical scripts

The context managers `applied(...)` of each module are kept for scripts written before 11D. They are one-line forms of `extend`, set through `monte_carlo.applying`. That sets a `ContextVar` for the with-block, so the change is local to the thread or asyncio task, not a module-global swap. Calls inside the block that pass no physics see it.

## Concurrency

- A `Physics` holds no mutable state except two pieces.
- The snow lower-bound mask passed from balance to interval states is kept per thread.
- The material-map `record` dict belongs to one row. `integrated` builds one per row.
- `tests/test_physics_concurrency_11d.py` runs every physics version, live windows and one shared `Physics` object on 8 threads. Every output and trial table must equal its serial run.
- The same parallel workload through `applied()` on the pre-11D patching code returned the wrong configuration's results in 17 of 24 runs.

## Numerical baselines

`tests/test_physics_regression_11d.py` and `tests/fixtures/physics_baseline_11d.json` record 165 cases with fixed seeds:
- every physics version on fixed synthetic plan rows;
- live windows;
- the 10C.6B validation scenarios.

On the recording platform, whole outputs and trial-table hashes must match bit for bit. Elsewhere, every trial's discrete outcomes (its flags and counts) must match exactly, and route targets and rates to 1e-9.

Regenerate the baseline only for an intended physics change:

```bash
SLOPEAWARE_WRITE_BASELINE=1 pytest tests/test_physics_regression_11d.py
```

## Removed internal names

- `generation.registry`: use `Physics().registry`.
- `signals.applied`: use `signals.extend` and `signals.extractor`.
- The per-module `CONFIG_KEYS` and `_CACHE` dicts.
- Config loading is now one function, `integrated.load_versions`. The modules' `load_config` and `run_one` call it, or `integrated.run_versions`.

## Remaining runtime swaps (outside the label-path physics)

- `scripts/physics/verify_physics_10c4a.py`: its sensitivity probes reassign `sample_bands`, `SYNTHETIC_UTILIZATION`, `SnowModel` and `route_dynamics`, and it spies on `generation.simulate`. These scripts are single-threaded.
- Three validation scripts swap the 10C.6B script's own `TABLE`.
