"""Distance-based speeds a modelled driver holds on a road, from geometry and stops only.

The driver aims for the requested cruising speed, capped by any posted limit and by the speed
at which a turn needs no more than the accepted lateral acceleration, and stops at every stop
location. A forward pass limits acceleration and a backward pass limits braking, so the
driver slows before a turn or stop and speeds up after it.

Speeds never depend on friction, surface state or simulated outcomes: a driver who slowed to
exactly what the road allows would remove the exceedances the simulator exists to count.
"""

from dataclasses import asdict, dataclass

import numpy as np

from slopeaware.terrain.curvature import aligned_intervals
from slopeaware.terrain.features import segment_boundaries

from .forces import G


@dataclass(frozen=True)
class Driver:
    """Behaviour assumptions; see docs/dynamic_speed_10c23.md for their sources."""

    name: str = "typical"
    lateral_g: float = 0.30
    accel_mps2: float = 1.2
    decel_mps2: float = 2.5
    # Slowest speed through any turn: walking pace in first gear.
    creep_mps: float = 1.5


VERSION = "dsp-1"
DRIVERS = {
    "typical": Driver(),
    "cautious": Driver("cautious", 0.20, 0.8, 1.8),
    "assertive": Driver("assertive", 0.45, 2.0, 3.5),
}


@dataclass(frozen=True)
class Profile:
    edges_m: np.ndarray
    edge_mps: np.ndarray
    target_mps: np.ndarray
    speed_mps: np.ndarray
    accel_mps2: np.ndarray
    cruise_mps: float
    driver: Driver

    def summary(self):
        lengths = np.diff(self.edges_m)
        slow = self.speed_mps < 0.9 * self.cruise_mps
        return dict(
            speed_profile=VERSION,
            driver=self.driver.name,
            min_local_speed_mps=float(self.speed_mps.min()),
            mean_local_speed_mps=float(np.average(self.speed_mps, weights=lengths)),
            slowed_distance_ratio=float(lengths[slow].sum() / lengths.sum()),
            max_accel_mps2=float(self.accel_mps2.max()),
            max_decel_mps2=float(-self.accel_mps2.min()),
        )


def speed_profile(edges, curvature, cruise_mps, stops=(), driver=DRIVERS["typical"], limits=None):
    """Speeds at interval edges, and each interval's speed and constant acceleration.

    curvature and limits are per interval; stops are distances snapped to the nearest edge.
    """
    edges = np.asarray(edges, float)
    lengths = np.diff(edges)
    if lengths.min() <= 0 or cruise_mps < 0:
        raise ValueError("Expected increasing edges and a non-negative speed")
    target = np.full(len(lengths), float(cruise_mps))
    if limits is not None:
        target = np.fmin(target, limits)
    k = np.abs(np.asarray(curvature, float))
    with np.errstate(divide="ignore"):
        turn = np.sqrt(driver.lateral_g * G / k)
    target = np.minimum(target, np.maximum(turn, min(driver.creep_mps, cruise_mps)))
    cap = np.r_[target[0], np.minimum(target[:-1], target[1:]), target[-1]]
    if len(stops):
        cap[np.abs(edges[:, None] - np.asarray(stops, float)[None]).argmin(axis=0)] = 0.0
    v = cap.copy()
    for i in range(1, len(v)):
        v[i] = min(v[i], np.sqrt(v[i - 1] ** 2 + 2 * driver.accel_mps2 * lengths[i - 1]))
    for i in range(len(v) - 2, -1, -1):
        v[i] = min(v[i], np.sqrt(v[i + 1] ** 2 + 2 * driver.decel_mps2 * lengths[i]))
    return Profile(
        edges_m=edges,
        edge_mps=v,
        target_mps=target,
        # Mean of v^2 over a constant-acceleration interval.
        speed_mps=np.sqrt((v[:-1] ** 2 + v[1:] ** 2) / 2),
        accel_mps2=(v[1:] ** 2 - v[:-1] ** 2) / (2 * lengths),
        cruise_mps=float(cruise_mps),
        driver=driver,
    )


def road_profile(geometry, profile, stops, cruise_mps, driver, boundaries=(), segment_m=50.0):
    """speed_profile on the simulator's interval grid for one road."""
    end = geometry.distance_m[-1]
    bounds = np.r_[segment_boundaries(end, segment_m), list(boundaries), list(stops or ())]
    d, k, _ = aligned_intervals(geometry, profile, np.unique(bounds))
    return speed_profile(d, k, cruise_mps, stops or (), driver)


def describe(driver):
    return {"version": VERSION, **asdict(driver)}
