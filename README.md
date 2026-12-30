# SlopeAware

SlopeAware analyzes winter driving routes in mountainous terrain. For a route in the United States, it combines elevation, road attributes and weather, reconstructs snow and ice on the road, and shows where steep grades, sharp curves and stops coincide with them. A physics-based simulator, and a machine learning model trained to imitate an earlier version of it, estimate how often a given vehicle would exceed a traction, braking, cornering, hill-start or clearance limit.

![SlopeAware offline demo: a route near Stowe, Vermont, colored by estimated demand, with trip details and an elevation profile](frontend/screenshots/desktop-analysis.jpg)

*The offline demo with real route and terrain data. Its percentage and colors come from an illustrative formula; live mode uses the simulator or the ML model.*

> **Research prototype.** The estimates describe a simulator, not real driving. They are not crash probabilities or safety advice. See [Results](#results) and [Limitations](#limitations).

## Features

- **Live route analysis** for US routes up to 500 km: OSRM routing, USGS elevation (1 m lidar where available), OpenStreetMap road attributes, and forecasts from the National Weather Service and Open-Meteo.
- **Road surface reconstruction** from the hourly weather history: snow, ice and water on the road, plowed and salted as usual or under other scenarios.
- **Physics simulator** (experimental), the default result: it calculates the share of the possible tire grip that is too low, at every place on the road, and compares twelve combinations of tires and drivetrain.
- **ML model v1.0**, one click away: it imitates an earlier version of the simulator, with checks that withhold the result when a road lies outside the training data.
- **Map-based interface** with elevation, grade, snow and ice profiles, segment details, vehicle comparison and an offline demo.

## Architecture

```mermaid
flowchart LR
    UI["React + MapLibre<br/>web interface"] <--> API["FastAPI<br/>background jobs"]
    API --> P["Route pipeline<br/>terrain, roads, weather"]
    EXT["OSRM, OpenStreetMap,<br/>USGS, NWS,<br/>Open-Meteo, VTrans"] --> P
    P --> S["Road surface<br/>model"]
    S --> ML["XGBoost<br/>surrogate v1.0"]
    S --> MC["Physics<br/>simulator"]
    MC -. "training data" .-> ML
```

An analysis runs as a background job with progress and cancellation. Numerical work runs in a process pool, responses from data providers are cached on disk, and routes over 50 km are split into sections. If a source other than elevation fails, the result is marked partial and the missing data is shown as unavailable, never guessed.

| Area | Technologies |
|---|---|
| Backend | Python 3.12, FastAPI, NumPy, pandas, SciPy |
| Geospatial | rasterio, pyproj, Shapely |
| Machine learning | XGBoost, scikit-learn; Optuna, LightGBM and CatBoost for model selection |
| Frontend | TypeScript, React, Vite, MapLibre GL JS, Recharts, Tailwind CSS |
| Quality | pytest, Vitest, Ruff, GitHub Actions |

## Results

### ML model against the simulator

Model v1.0 is an XGBoost regressor trained on 17,125 configurations from a synthetic dataset of 30,000, each labeled with 2,000 simulator trials. It predicts the share of trials that exceed a vehicle limit. These figures measure **how well it imitates the simulator**, not how well it predicts real driving.

| Test | Data | Result |
|---|---|---|
| Held-out synthetic roads | 3,695 configurations on 827 unseen roads | MAE 0.024, R² 0.981 |
| Five real New England routes | 700 window runs inside the training domain | MAE 0.081; 560 of 1,260 runs withheld |

A prediction takes about 2 ms once its inputs are prepared, against about 140 ms for the simulator (71× faster). Including surface reconstruction, the gain is 5.8×. Details are in the [model card](docs/model_card_v1.md) and the [real-route study](docs/model_applicability.md).

### Inputs against real-world observations

The weather and surface reconstruction were compared, without tuning, with 15 road weather stations in Vermont, New Hampshire and Massachusetts over two winters ([report](docs/external_validation_10c4c.md)). The freezing and road-state figures use ERA5 weather and assume no plowing or salting.

| Quantity | Result |
|---|---|
| Air temperature (GFS history, used by the app) | MAE 1.3 °C |
| Pavement temperature | MAE 2.6–2.9 °C |
| Freezing and thawing of the pavement | 82% of 0 °C crossings matched within 6 hours |
| Snow or ice on maintained highways | Recall 0.82, precision 0.23: strongly overestimated |
| Black ice | Recall 0.11, precision 0.05: not reliable |
| Whether a vehicle gets through | **Not validated**; no suitable public data was found |

### Performance

Time for a complete analysis before and after the latest optimization, replaying recorded provider responses on an Apple M1 Pro. The outputs are identical ([report](docs/performance_optimization_12.md)).

| Route | First request | Repeated request |
|---|---|---|
| 12 km, mountain | 30.2 s → 12.9 s | 6.95 s → 0.69 s |
| 49 km, hills | 71.3 s → 30.5 s | 19.5 s → 1.99 s |
| 107 km | 189.6 s → 79.5 s | 43.2 s → 4.25 s |

Over seven routes, first requests are 2.0× and repeated requests 9.1× as fast on average. Most of the remaining first-request time is spent waiting for public data services, which are asked for one thing at a time.

## Quick start

Requires Python 3.12 and Node.js 24 on macOS or Linux.

```sh
git clone https://github.com/Josephyhl/SlopeAware.git
cd SlopeAware
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[api]'
uvicorn slopeaware.api.app:create_app --factory --port 8000
```

In a second terminal:

```sh
cd SlopeAware/frontend
npm ci
npm run dev
```

Open <http://localhost:5173> for live analysis, or <http://localhost:5173/?mode=demo> for the offline demo, which does not need the backend. API documentation is at <http://localhost:8000/docs>.

The trained model file and the datasets are not in Git. Without them, live analysis and the simulator work, but ML estimates are reported as unavailable ([details](docs/development.md#what-is-not-in-git)).

To run the checks, install the development dependencies:

```sh
python -m pip install -e '.[dev]'
python -m pytest && ruff check . && ruff format --check .
cd frontend && npm test && npm run typecheck
```

## Limitations

- Friction, snow and vehicle parameters come from published ranges and are not calibrated against real driving.
- Surface conditions are reconstructed from weather. Actual plowing and salting are unknown; the usual treatment is [assumed](docs/treated_roads_13_9.md).
- The ML model assumes one steady speed of at most 40 km/h, and its error on real roads is about three times its synthetic test error.

Use the results alongside current road reports and local advisories. The full list is in [docs/limitations.md](docs/limitations.md).

## Documentation

- [Documentation index](docs/README.md): all reports by topic
- [Research log](docs/research_log.md): summary of each experiment and its findings
- [Real-route pipeline](docs/real_route_pipeline.md) and [backend API](docs/backend_api.md)
- [Development setup](docs/development.md), [code layout](docs/codebase_organization_11e.md), [frontend](frontend/README.md) and [scripts](scripts/README.md)

Map and route data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, ODbL. Elevation from USGS 3DEP; weather from the National Weather Service and [Open-Meteo](https://open-meteo.com).
