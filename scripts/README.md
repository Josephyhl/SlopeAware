# Research scripts

Run every script from the repository root, for example
`python scripts/physics/verify_physics_10c4a.py plots`. The commands and results of each phase are
in [docs](../docs). Most scripts need the optional dependencies described in the
[development setup](../docs/development.md).

Conventions:

- A script lives with others of the same purpose. It may import a script from its own directory
  only; code shared more widely, or used by tests, is in `src/slopeaware/research`.
- Phase scripts keep their phase suffix (`_10c6b`), which the reports in `docs` refer to.
- Outputs go to `data/experiments`, `data/processed`, `docs/figures` or `outputs`, never next to
  the script.

## Paths before Phase 11E

The scripts were directly under `scripts/` until Phase 11E. Only the directory changed, so
`scripts/NAME.py` is now `scripts/DIRECTORY/NAME.py` with the directory listed below. The release
manifest `artifacts/releases/v1.0/manifest.json` is checksummed and keeps the commands as they were
at its commit:

| In the v1.0 manifest | Now |
| --- | --- |
| `scripts/generate_dataset.py` | `scripts/datasets/generate_dataset.py` |
| `scripts/run_large_experiment.py` | `scripts/models/run_large_experiment.py` |
| `scripts/run_final_evaluation.py` | `scripts/models/run_final_evaluation.py` |

## benchmarks

Measure how long an analysis takes, and how its methods differ. Routes are recorded once and replayed
offline.

| Script | Purpose |
| --- | --- |
| [route_performance](benchmarks/route_performance.py) | Record routes, then measure, profile and compare their analysis offline |
| [stress_api](benchmarks/stress_api.py) | Load, cancellation, provider failures, expiry and leaks of the HTTP API, offline |
| [page_performance.mjs](benchmarks/page_performance.mjs) | Measure the built page against a recorded route in Chromium |
| [direct_calculation_13_6](benchmarks/direct_calculation_13_6.py) | Compare the app's calculated simulator results with random trials |
| [ice_discrepancy_13_3](benchmarks/ice_discrepancy_13_3.py) | Compare the frozen model, its training simulator and the app's simulator on icy roads |

## datasets

Generate, validate and describe the training datasets.

| Script | Purpose |
| --- | --- |
| [analyze_dataset](datasets/analyze_dataset.py) | Distribution and coverage figures of a generated dataset |
| [build_v2_real_windows](datasets/build_v2_real_windows.py) | Real road windows for the V2 pilot: OSM extracts, region splits, 3DEP terrain |
| [dynamic_pilot_summary](datasets/dynamic_pilot_summary.py) | Phase 10C.2.3 readiness checks on the dynamic-speed V2 pilot |
| [generate_dataset](datasets/generate_dataset.py) | Generate a V1 dataset from a config |
| [generate_v2_pilot](datasets/generate_v2_pilot.py) | Generate a V2 dataset from a config; rerun to resume |
| [pilot_plots](datasets/pilot_plots.py) | Figures of the V2 pilot, used by analyze_dataset and pilot_v2_ablation; not run directly |
| [pilot_v2_ablation](datasets/pilot_v2_ablation.py) | Matched synthetic comparisons on independent training-only roads |
| [prepare_ml_dataset](datasets/prepare_ml_dataset.py) | Build the model-ready arrays and preprocessor from a dataset |
| [reconstruct_surface_features](datasets/reconstruct_surface_features.py) | Rebuild spatial surface features for an existing dataset |
| [v2_coverage_audit](datasets/v2_coverage_audit.py) | How far the refined V2 pilot covers the two development routes |
| [v2_pilot_summary](datasets/v2_pilot_summary.py) | Composition of the V2 pilot against large_v1 |
| [v2_reconstruct_v1](datasets/v2_reconstruct_v1.py) | Local features of large_v1 rows, rebuilt from the plan |
| [v2_refresh_local](datasets/v2_refresh_local.py) | Refined local features for large_v1 and V2-pilot rows |
| [validate_dataset](datasets/validate_dataset.py) | Check a generated dataset |

## models

Train, evaluate, diagnose and plot the ML models.

| Script | Purpose |
| --- | --- |
| [analyze_models](models/analyze_models.py) | Error analysis of the trained models |
| [analyze_optimization](models/analyze_optimization.py) | Analysis of the hyperparameter search |
| [benchmark_models](models/benchmark_models.py) | Inference timing of the trained models |
| [benchmark_optimization](models/benchmark_optimization.py) | Inference timing of the optimized models |
| [compare_objectives](models/compare_objectives.py) | Squared-error against logistic objectives |
| [dynamic_training](models/dynamic_training.py) | Phase 10C.3A: models on the 20,000-row dynamic-speed dataset |
| [dynamic_training_50k](models/dynamic_training_50k.py) | Phase 10C.3B: models on the 50,000-row dynamic-speed dataset |
| [evaluate_models](models/evaluate_models.py) | Evaluate the trained models |
| [feature_ablation](models/feature_ablation.py) | Phase 10C.3C: feature inventory and ablations |
| [ml_reliability_10c4b](models/ml_reliability_10c4b.py) | Phase 10C.4B: reliability of the experimental xgb_dyn model |
| [model_diagnostics](models/model_diagnostics.py) | Phase 10C.1: where the v1.0 model and the simulator disagree |
| [model_validation](models/model_validation.py) | Phase 10B: v1.0 model against the simulator on five real routes |
| [model_v2_13_5](models/model_v2_13_5.py) | Phase 13.5: a Model V2 candidate trained on the app's simulator |
| [optimize_models](models/optimize_models.py) | Optuna hyperparameter search |
| [plot_dynamic_50k](models/plot_dynamic_50k.py) | Phase 10C.3B figures |
| [plot_final](models/plot_final.py) | Phase 8A figures |
| [plot_large](models/plot_large.py) | Large-dataset figures |
| [plot_models](models/plot_models.py) | Validation and timing figures |
| [plot_optimization](models/plot_optimization.py) | Hyperparameter search figures |
| [plot_surface](models/plot_surface.py) | Spatial surface feature figures |
| [predict_example](models/predict_example.py) | Predict one scenario with a trained model |
| [road_domain_audit](models/road_domain_audit.py) | Phase 10C.3B: road-domain audit |
| [run_ablation](models/run_ablation.py) | Feature-group ablation |
| [run_final_evaluation](models/run_final_evaluation.py) | Phase 8A: held-out test evaluation and the v1.0 release |
| [run_large_experiment](models/run_large_experiment.py) | Train and compare models on large_v1 |
| [run_learning_curves](models/run_learning_curves.py) | Learning curves over training size |
| [run_spatial_pairs](models/run_spatial_pairs.py) | Matched road controls for the spatial features |
| [run_surface_experiment](models/run_surface_experiment.py) | Spatial surface feature experiment |
| [train_models](models/train_models.py) | Train the baseline models |
| [v2_experiments](models/v2_experiments.py) | Phase 10C.2: controlled V2 training experiments |
| [v2_refined_experiments](models/v2_refined_experiments.py) | Phase 10C.2.1: original against refined V2 pilot |

## physics

Vehicle, friction, snow and label experiments on the simulator.

| Script | Purpose |
| --- | --- |
| [applicability_audit](physics/applicability_audit.py) | Phase 10C.2.3: which applicability inputs matter |
| [benchmark_accessibility](physics/benchmark_accessibility.py) | Simulation cost per configuration |
| [dataset_readiness_10c6d](physics/dataset_readiness_10c6d.py) | Phase 10C.6D: final physics and dataset readiness |
| [deep_snow_10c6b3](physics/deep_snow_10c6b3.py) | Phase 10C.6B.3: deep snow resistance, `snow-exp1` |
| [dynamic_speed_experiments](physics/dynamic_speed_experiments.py) | Phase 10C.2.3: constant against dynamic speed |
| [ice_friction_10c6b2](physics/ice_friction_10c6b2.py) | Phase 10C.6B.2: ice friction and braking, `ice-exp1` |
| [integrated_physics_10c6c](physics/integrated_physics_10c6c.py) | Phase 10C.6C: integrated vehicle physics, `phys-exp1` |
| [label_sensitivity_10c6a](physics/label_sensitivity_10c6a.py) | Phase 10C.6A: frozen labels against candidate corrections |
| [label_v3_pilot_10c6a1](physics/label_v3_pilot_10c6a1.py) | Phase 10C.6A.1: `v3-exp1` labels against v2 |
| [physics_demo_10c6e](physics/physics_demo_10c6e.py) | Phase 10C.6E: experimental physics on real routes through a running API |
| [plot_dynamic_speed](physics/plot_dynamic_speed.py) | Phase 10C.2.3 figures |
| [snow_traction_10c6b4](physics/snow_traction_10c6b4.py) | Phase 10C.6B.4: snow traction sensitivity |
| [unpaved_friction_experiments](physics/unpaved_friction_experiments.py) | Phase 10C.2.2: unpaved friction registries |
| [vehicle_dynamics_10c6b1](physics/vehicle_dynamics_10c6b1.py) | Phase 10C.6B.1: drivetrain and hill starts, `dyn-exp1` |
| [vehicle_validation_10c6b](physics/vehicle_validation_10c6b.py) | Phase 10C.6B: vehicle dynamics and accessibility validation |
| [verify_physics_10c4a](physics/verify_physics_10c4a.py) | Phase 10C.4A: independent verification of the simulator and labels |

## surface

Road surface and weather validation against observations.

| Script | Purpose |
| --- | --- |
| [external_validation_10c4c](surface/external_validation_10c4c.py) | Phase 10C.4C: validation against public winter road observations |
| [observation_audit_10c4d](surface/observation_audit_10c4d.py) | Phase 10C.4D: RWIS observation quality |
| [pavement_calibration_10c5a](surface/pavement_calibration_10c5a.py) | Phase 10C.5A: pavement temperature calibration |
| [pavement_night_10c5a1](surface/pavement_night_10c5a1.py) | Phase 10C.5A.1: night bias, longwave and terrain |
| [precipitation_type_audit](surface/precipitation_type_audit.py) | Precipitation type audit before Phase 10C.5D |
| [surface_audit_10c5d](surface/surface_audit_10c5d.py) | Phase 10C.5D: final surface model audit |
| [surface_water_10c5b](surface/surface_water_10c5b.py) | Phase 10C.5B: surface water and drying |
| [winter_maintenance_10c5c](surface/winter_maintenance_10c5c.py) | Phase 10C.5C: maintenance and road salt |

## routes

Real routes: data retrieval, the backend and coverage.

| Script | Purpose |
| --- | --- |
| [api_experiments](routes/api_experiments.py) | Run the backend on real routes with a cold, then a warm cache |
| [demo_real_route](routes/demo_real_route.py) | Fetch an OSRM route and export GeoJSON, CSV and a Folium map |
| [long_routes](routes/long_routes.py) | Phase 10C.3B: development-only routes up to 500 km |
| [real_road_attributes](routes/real_road_attributes.py) | OSM and VTrans attributes of the Stowe route |
| [real_surface](routes/real_surface.py) | Road surface of the Stowe route from its weather |
| [real_terrain](routes/real_terrain.py) | Elevation of the Stowe route |
| [real_weather](routes/real_weather.py) | Weather along the Stowe route |
| [route_coverage_10c3c](routes/route_coverage_10c3c.py) | Phase 10C.3C: analysis and model coverage per mode |
| [route_domain_investigation](routes/route_domain_investigation.py) | Where out-of-domain grade and curvature come from |

## demos

Figures and exports from the synthetic demo roads.

| Script | Purpose |
| --- | --- |
| [demo_accessibility](demos/demo_accessibility.py) | Accessibility cases for five vehicles |
| [demo_friction](demos/demo_friction.py) | Friction along the demo roads |
| [demo_geometry](demos/demo_geometry.py) | Curvature and turns of the demo roads |
| [demo_snow_resistance](demos/demo_snow_resistance.py) | Snow resistance controls, sensitivity and uncertainty |
| [demo_surface](demos/demo_surface.py) | Road material, plowing and stop features |
| [demo_surface_state](demos/demo_surface_state.py) | Surface state over a winter event |
| [demo_terrain](demos/demo_terrain.py) | Elevation and grade |
| [demo_vehicle](demos/demo_vehicle.py) | Vehicle forces and limits |
| [demo_weather](demos/demo_weather.py) | Weather features |
