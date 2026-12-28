# Development setup

From the repository root with Python 3.12 installed, run the following commands on macOS or Linux.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --dry-run -e '.[api,dev]'
python -m pip install -e '.[api,dev]'
python -m pip check
python -m pytest
ruff check .
ruff format --check .
```

| Install | Adds |
|---|---|
| `.` | Route analysis, the simulator and the frozen v1.0 model |
| `.[api]` | The FastAPI backend |
| `.[training]` | Optuna, LightGBM and CatBoost for the model search |
| `.[research]` | Figures, Folium maps and the OSM extracts behind the real road windows |
| `.[dev]` | All of the above, with pytest and ruff |

The research scripts are indexed in [scripts/README.md](../scripts/README.md); the layout and
conventions of the code are in [docs/codebase_organization_11e.md](codebase_organization_11e.md).
What an analysis costs, and why, is in
[docs/performance_optimization_12.md](performance_optimization_12.md).

## What is not in Git

The trained v1.0 model (`artifacts/releases/v1.0/*.joblib`), the generated datasets and the raw
downloads are excluded from the repository. In a fresh clone:

- route analysis, the physics simulator and the offline demo work;
- `POST /api/analysis/{id}/estimate` answers 503 `model_unavailable`, and the interface shows no ML
  estimate. `GET /api/health` reports the same under `model`;
- tests that need the model or the datasets skip themselves.

The release also needs `data/datasets/large_v1` for the training ranges. The commands recorded in
its `manifest.json`, at their current paths, are:

```sh
python scripts/datasets/generate_dataset.py --config configs/dataset_large_v1.json
python scripts/models/run_large_experiment.py
python scripts/models/run_final_evaluation.py
```

[large_dataset.md](large_dataset.md) describes the first two steps and
[model_card_v1.md](model_card_v1.md) the last. The test split was evaluated once and must not be
used for model selection.
