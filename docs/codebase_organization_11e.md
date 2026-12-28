# Codebase organization (Phase 11E)

Phase 11E moved code; it changed no result. The HTTP API, the interface, the physics versions and
the outputs of the historical experiments are the same as before.

## Where things live

| Directory | Contents |
|---|---|
| `src/slopeaware/` | The library: route analysis, simulator, surface model, frozen model, API |
| `src/slopeaware/api/routers/` | One router per resource; `app.py` only assembles the application |
| `src/slopeaware/experimental/` | Versioned experimental physics, used by the opt-in simulator mode |
| `src/slopeaware/research/` | Code shared by research scripts and tests; the API never imports it |
| `scripts/` | Research scripts grouped by purpose, indexed in [scripts/README.md](../scripts/README.md) |
| `frontend/src/hooks/` | Application state: routes, analysis, model requests, selection |
| `frontend/src/components/` | Views; `compare/` holds the two vehicle comparisons |
| `frontend/src/services/` | Service interfaces, the live client (`http`, `wire`, `live`) and the demo |

## Conventions

- Imports are relative inside `src/slopeaware` and absolute in scripts and tests. No file edits
  `sys.path`.
- A script imports another script only from its own directory. Anything shared more widely, or
  needed by a test, goes to `slopeaware.research`.
- Phase scripts and reports keep their suffix (`_10c6b`), so a report and its script can be matched.
- A leading underscore means private to the module.
- `experimental` is imported only by `api/simulation.py`, `dataset/integrated_generation.py` and
  `research/vehicle_scenarios.py`; a test checks this.
- A new dependency goes into the group that needs it: core, `api`, `training` or `research`. CI
  starts the backend from `.[api]` alone.

## Moved modules

Reports written before Phase 11E use the names on the left.

| Before | Now |
|---|---|
| `scripts/NAME.py` | `scripts/<purpose>/NAME.py`, see [scripts/README.md](../scripts/README.md) |
| `dataset.v2` plans and strata | `dataset.v2_plan` |
| `dataset.v2` real windows | `dataset.v2_windows` |
| `dataset.v2` screening, `check` | `dataset.v2_screening` |
| `pipeline.segmented` sectioning | `pipeline.sections` |
| `pipeline.segmented` merging | `pipeline.merging` |
| `pipeline.segmented` `estimate`, `coverage`, `speed` | `pipeline.section_estimates` |
| `ml.final.load_release` | `ml.inference.load_release` |
| `api.app` errors, limits, `make_client`, endpoints | `api.errors`, `api.limits`, `api.providers`, `api.routers` |
| `services/live.ts` requests and conversion | `services/http.ts`, `services/wire.ts` |

`dataset.v2` still has generation and the final tables, and `pipeline.segmented` still has
`analyze_route`.

## Remaining debt

- **Phase chains.** Some scripts still import an earlier phase's script from their directory, such
  as `winter_maintenance_10c5c` from `surface_water_10c5b`. The chains follow the history of the
  experiments, so they were kept.
- **Long functions.** 21 library functions exceed 100 lines, mostly numerical kernels such as
  `generate_weather` and `monte_carlo.simulate`. They are covered by the bit-exact baselines but
  were not split.
- **Research modules in `ml/` and `dataset/`.** Training and study modules still sit beside the
  frozen model. The dependency groups separate them; the directories do not.
- **Working directory.** Training modules read `configs/` relative to the current directory when
  imported, so they must run from the repository root. The API no longer does.
- **Large views.** `RouteMap.tsx` (505 lines) drives MapLibre through ordered effects, which the
  jsdom tests cannot exercise. `DataSources.tsx`, `Physics.tsx` and `Analysis.tsx` are above 400 lines.
- **Request size check.** A malformed `Content-Length` still raises an error in `body_limit`, and
  chunked bodies are not limited.
- **Unpinned packages.** NumPy, pandas, SciPy and Shapely have no upper bound and there is no lock
  file for development; only the v1.0 release has one.
