"""Controlled vehicle scenarios through the unchanged label path (first used in Phase 10C.6B).

One straight or curved synthetic road, one surface state, one vehicle, labelled with the 50k
dataset's settings. The physics phase scripts (scripts/physics) and the regression tests share it.
"""

from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext

import numpy as np
import pandas as pd

from ..experimental.label_candidates import applied
from ..experimental.label_rules import rule
from ..friction.evidence import registry
from ..friction.model import friction_profile
from ..friction.tires import TireConfiguration
from ..risk.monte_carlo import Settings, current, simulate
from ..roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile
from ..roads.maintenance import MaintenanceObservation, MaintenancePolicy
from ..simulation.geometry import generate_geometry
from ..simulation.roads import generate_road
from ..surface.state import SurfaceParameters, SurfaceState
from ..vehicle.configuration import Assumptions, VehicleConfiguration
from ..vehicle.parameters import SYNTHETIC_PRESETS, SYNTHETIC_UTILIZATION
from ..vehicle.snow_resistance import SnowModel

T0 = pd.Timestamp("2025-01-15", tz="UTC")
SURFACE = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
TABLE = registry("unpaved-v2-evidence")  # the 50k registry
SNOW = SnowModel("synthetic_depth", k_underbody=0.1)  # the 50k resistance model
CRR = 0.012  # the 50k background rolling coefficient
SAMPLES, SEED = 400, 7
LENGTH = 300.0
# Explicit surface states: (fresh SWE, packed SWE, water, ice, surface temperature C).
# Fresh snow 100 kg/m3 (1 mm SWE = 1 cm), packed 300 kg/m3.
CONDITIONS = {
    "dry": (0, 0, 0, 0, -5),
    "wet": (0, 0, 0.5, 0, 2),
    "fresh_snow": (2.0, 0, 0, 0, -5),
    "packed_snow": (0, 3.0, 0, 0, -5),
    "slush": (2.0, 0, 1.0, 0, 0),
    "ice": (0, 0, 0, 1.0, -5),
    "wet_ice": (0, 0, 0.5, 1.0, 0),
}
TIRES = {
    "summer": ("summer", "none"),
    "all_season": ("all_season", "none"),
    "all_weather": ("all_weather", "none"),
    "winter": ("winter", "none"),
    "studded": ("studded_winter", "none"),
    "all_season+chains": ("all_season", "snow_chains"),
    "all_season+socks": ("all_season", "snow_socks"),
}


def state(cond, depth_cm=None):
    fresh, packed, water, ice, temp = CONDITIONS[cond]
    if depth_cm is not None:
        fresh = float(depth_cm)  # fresh snow depth in cm equals SWE in mm at 100 kg/m3
    return SurfaceState(T0, temp, fresh, packed, water, ice, parameters=SURFACE)


def vehicle(kind="sedan", drivetrain="fwd", tire="all_season"):
    mass, gap = SYNTHETIC_PRESETS[kind]
    t, device = TIRES[tire]
    return VehicleConfiguration(
        kind, drivetrain, TireConfiguration(t, device), "automatic", mass, gap
    )


def surface(stops=()):
    obs = MaintenanceObservation(False, False, False, None, None, None, T0, "synthetic")
    section = RoadInterval(
        0,
        LENGTH,
        "asphalt",
        RoadAttributes("residential", 6, 2),
        MaintenancePolicy(True, "municipal", "regular"),
        obs,
    )
    return SurfaceProfile(LENGTH, (section,), stops)


def label(
    v,
    s,
    grade,
    speed_mps=8.0,
    *,
    geometry="straight",
    radius=None,
    stops=(),
    rules="v2",
    samples=SAMPLES,
    uncertainty="combined",
    table=TABLE,
):
    """Route-level labels for one scenario through the unchanged `simulate` (50k settings).
    `table` is the friction registry."""
    profile = generate_road(
        "custom",
        road_length_m=LENGTH,
        sampling_interval_m=5,
        segments=[(LENGTH, grade)],
        minimum_grade_pct=-35,
        maximum_grade_pct=35,
    )
    kw = dict(turn_radius_m=radius, turn_angle_deg=180) if radius else {}
    geo = generate_geometry(geometry, road_length_m=LENGTH, sampling_interval_m=2, **kw)
    sf = surface(stops)
    secs = friction_profile(
        "r", sf, {0.0: s}, v.tire, T0, mode="synthetic", registry=table, speed_mps=speed_mps
    )
    with applied(rule(rules)) if rules != "v2" else nullcontext():
        r = simulate(
            v,
            secs,
            sf,
            profile,
            geo,
            T0,
            speed_mps,
            parameters=Assumptions(
                SYNTHETIC_UTILIZATION[v.drivetrain], CRR, rolling_basis="background"
            ),
            snow_model=SNOW,
            mode="synthetic",
            registry=table,
            mixed_surface_policy="synthetic_mixture",
            config=Settings(samples, SEED, 128, uncertainty),
        )
    return r.route


RATES = [
    "route_exceedance_rate",
    "traction_exceedance_rate",
    "braking_exceedance_rate",
    "cornering_exceedance_rate",
    "combined_exceedance_rate",
    "hill_start_exceedance_rate",
    "clearance_exposure_rate",
    "no_finite_stop_rate",
]


def central(cond, tire, rules="v2"):
    """Central (traction, braking, lateral) of the contact the label path uses, its weight."""
    v = vehicle(tire=tire)
    sf = surface()
    sec = friction_profile(
        "r", sf, {0.0: state(cond)}, v.tire, T0, mode="synthetic", registry=TABLE, speed_mps=8.0
    )[0]
    with applied(rule(rules)) if rules != "v2" else nullcontext():
        contacts = current().contacts(sec, 8.0, "equal", None, TABLE)
    if not contacts:
        e = sec.estimate
        return [(cond, e.mu_traction, e.mu_braking, e.mu_lateral, 1.0)]
    return [
        (
            c.condition,
            c.estimate.mu_traction,
            c.estimate.mu_braking,
            c.estimate.mu_lateral,
            c.weight,
        )
        for c in contacts
    ]


def crossing(g, y, level):
    """First grade at which y reaches level (linear interpolation), NaN if never."""
    y = np.asarray(y, float)
    idx = np.flatnonzero(np.nan_to_num(y, nan=-1) >= level)
    if not len(idx):
        return np.nan
    i = idx[0]
    if i == 0:
        return float(g[0])
    return float(g[i - 1] + (level - y[i - 1]) * (g[i] - g[i - 1]) / (y[i] - y[i - 1]))


def run_cells(task, cells, workers, size=6, initializer=None):
    """Map `task` over chunks of `size` cells in a process pool; one row per result, in order."""
    chunks = [cells[k : k + size] for k in range(0, len(cells), size)]
    rows = []
    with ProcessPoolExecutor(workers, initializer=initializer) as pool:
        for part in pool.map(task, chunks):
            rows += part
            print(len(rows), flush=True)
    return pd.DataFrame(rows)
