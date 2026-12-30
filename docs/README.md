# Documentation

Start with the [main README](../README.md). Phase numbers such as 10C.4C refer to the order of the
work; the [research log](research_log.md) summarizes them.

## Using and developing SlopeAware

| Document | Contents |
|---|---|
| [development.md](development.md) | Setup, optional dependencies and what is not in Git |
| [backend_api.md](backend_api.md) | Endpoints, settings, provider limits and route experiments |
| [real_route_pipeline.md](real_route_pipeline.md) | Routing, elevation, road attributes, weather and surface for a real route |
| [route_coverage_13.md](route_coverage_13.md) | What is judged on a route, by which method, and what stays unknown |
| [codebase_organization_11e.md](codebase_organization_11e.md) | Code layout and conventions |
| [Frontend](../frontend/README.md) | The web interface, live mode and offline demo |
| [Research scripts](../scripts/README.md) | Index of the scripts |

## Overview of the research

| Document | Contents |
|---|---|
| [project_background.md](project_background.md) | Motivation, first milestone and research question |
| [research_log.md](research_log.md) | Summary of every research phase |
| [limitations.md](limitations.md) | What the estimates do not cover |

## Frozen model v1.0

| Document | Contents |
|---|---|
| [model_card_v1.md](model_card_v1.md) | Intended use, inputs, test results and known limits |
| [model_applicability.md](model_applicability.md) | The model on real routes, and agreement with the simulator |
| [ice_discrepancy_13_3.md](ice_discrepancy_13_3.md) | Ice: why the model and the two simulators disagree, and what to do about it |
| [model_diagnostics_10c1.md](model_diagnostics_10c1.md) | Why it generalizes poorly to real routes |
| [route_domain_width.md](route_domain_width.md) | Routes outside the training domain, and road width |
| [machine_learning.md](machine_learning.md), [model_evaluation.md](model_evaluation.md), [model_optimization.md](model_optimization.md) | First surrogate, evaluation protocol and hyperparameter search |
| [spatial_surface_features.md](spatial_surface_features.md), [feature_roles.md](feature_roles.md) | Features |

## Datasets and experimental models

| Document | Contents |
|---|---|
| [dataset_generation.md](dataset_generation.md), [dataset_schema.md](dataset_schema.md) | Synthetic dataset generation and schema |
| [large_dataset.md](large_dataset.md) | `large_v1`, the training data of v1.0 |
| [dataset_v2_design.md](dataset_v2_design.md), [v2_pilot_10c2.md](v2_pilot_10c2.md), [v2_refined_10c21.md](v2_refined_10c21.md) | Second dataset: design and pilots |
| [dynamic_speed_10c23.md](dynamic_speed_10c23.md) | Speed profiles |
| [v2_dynamic_20k_10c3a.md](v2_dynamic_20k_10c3a.md), [v2_dynamic_50k_10c3b.md](v2_dynamic_50k_10c3b.md) | 20,000 and 50,000 configurations with dynamic speed |
| [feature_selection_10c3c.md](feature_selection_10c3c.md) | Feature selection and long-route coverage |
| [ml_reliability_10c4b.md](ml_reliability_10c4b.md) | Reliability and generalization |
| [model_v2_13_5.md](model_v2_13_5.md) | A Model V2 candidate trained on the app's simulator |

## Simulator physics

| Document | Contents |
|---|---|
| [surface_model.md](surface_model.md), [friction_model.md](friction_model.md), [snow_resistance.md](snow_resistance.md), [vehicle_dynamics.md](vehicle_dynamics.md) | The base models |
| [accessibility_targets.md](accessibility_targets.md) | Constraints and Monte Carlo targets |
| [direct_calculation_13_6.md](direct_calculation_13_6.md) | How the app calculates the simulator's results without random trials |
| [treated_roads_13_9.md](treated_roads_13_9.md) | Roads plowed and salted as usual, the default surface, against road sensors |
| [physics_verification_10c4a.md](physics_verification_10c4a.md) | Independent verification from first principles |
| [unpaved_friction_10c22.md](unpaved_friction_10c22.md) | Unpaved road friction |
| [friction_evidence_10c6a.md](friction_evidence_10c6a.md), [label_sensitivity_10c6a.md](label_sensitivity_10c6a.md), [label_v3_pilot_10c6a1.md](label_v3_pilot_10c6a1.md) | Friction evidence and label rules |
| [vehicle_validation_10c6b.md](vehicle_validation_10c6b.md), [evidence](vehicle_evidence_10c6b.md) | Vehicle dynamics against published tests |
| [vehicle_dynamics_10c6b1.md](vehicle_dynamics_10c6b1.md), [evidence](vehicle_dynamics_evidence_10c6b1.md) | Drivetrain, weight transfer and hill starts |
| [ice_friction_10c6b2.md](ice_friction_10c6b2.md), [evidence](ice_friction_evidence_10c6b2.md) | Ice friction and braking |
| [deep_snow_10c6b3.md](deep_snow_10c6b3.md), [evidence](deep_snow_evidence_10c6b3.md) | Deep snow |
| [snow_traction_10c6b4.md](snow_traction_10c6b4.md), [evidence](snow_traction_evidence_10c6b4.md) | Snow traction |
| [integrated_physics_10c6c.md](integrated_physics_10c6c.md), [dataset_readiness_10c6d.md](dataset_readiness_10c6d.md) | The combined experimental physics |
| [physics_simulator_demo_10c6e.md](physics_simulator_demo_10c6e.md) | The simulator in the application |
| [physics_architecture_11d.md](physics_architecture_11d.md) | How physics versions are organized in code |

## Comparison with observations

| Document | Contents |
|---|---|
| [external_validation_10c4c.md](external_validation_10c4c.md) | Weather and surface against 15 road sensors |
| [observation_audit_10c4d.md](observation_audit_10c4d.md) | Quality of the sensor data |
| [pavement_calibration_10c5a.md](pavement_calibration_10c5a.md), [protocol](pavement_calibration_protocol_10c5a.md) | Pavement temperature |
| [pavement_night_10c5a1.md](pavement_night_10c5a1.md), [protocol](pavement_night_protocol_10c5a1.md) | Night bias |
| [surface_water_10c5b.md](surface_water_10c5b.md), [protocol](surface_water_protocol_10c5b.md) | Surface water and drying |
| [winter_maintenance_10c5c.md](winter_maintenance_10c5c.md), [protocol](winter_maintenance_protocol_10c5c.md) | Plowing and salt |
| [surface_audit_10c5d.md](surface_audit_10c5d.md), [precipitation_type_audit.md](precipitation_type_audit.md) | Surface model and precipitation audits |

## Performance

| Document | Contents |
|---|---|
| [performance_baseline_12a.md](performance_baseline_12a.md) | Method and starting point |
| [performance_optimization_12.md](performance_optimization_12.md) | Changes and results |
