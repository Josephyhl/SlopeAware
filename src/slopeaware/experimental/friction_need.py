"""The friction a vehicle needs from each kind of surface on one stretch of road (Phase 13.5).

Inputs of the Model V2 candidate; not used by production or the app. A trial of the simulator draws
one level of grip for the whole stretch, so the result hardly depends on anything but the largest
need on every kind of surface. A need is a friction coefficient. It follows from the grade, the
driver's speed profile, rolling and snow resistance and the load on the driven wheels (dyn-exp1 and
snow-exp2 at their central values). The friction of a tire is never read: relating the need to it is
left to the model.
"""

import numpy as np

from ..pipeline.model import PAVED
from ..roads.features import forward_grade
from ..surface.classification import classify
from ..terrain.curvature import aligned_intervals
from ..terrain.features import segment_boundaries
from ..vehicle.forces import G, kmh_to_mps
from ..vehicle.speed_profile import speed_profile
from . import snow_resistance, vehicle_dynamics

DYNAMICS = vehicle_dynamics.model("dyn-exp1")
SNOW = snow_resistance.model("snow-exp2")
ROLLING = 0.012  # the background rolling coefficient of the labels
KINDS = (
    "ice",
    "snow_on_ice",
    "slush",
    "snow",
    "wet_paved",
    "dry_paved",
    "wet_unpaved",
    "dry_unpaved",
)
LIMITS = ("drive", "brake", "side", "combined", "start")
NAMES = (
    *(f"need_{limit}_on_{kind}" for limit in LIMITS for kind in KINDS),
    "max_snow_resistance",
    "ice_temperature_c",
)


def kinds(surface, states):
    """Which intervals of the surface are of each kind: one of them for every interval. The kinds
    are the contacts of the labels (v3-exp1), where ice is as slippery with water on it."""
    flags = [classify(state) for state in states]
    ice, fresh, packed, wet = (
        np.array([bool(f[f"has_{name}"]) for f in flags])
        for name in ("ice", "fresh_snow", "packed_snow", "liquid_water")
    )
    snow, paved = fresh | packed, np.array([s.surface_material in PAVED for s in surface.intervals])
    bare = ~ice & ~snow
    return {
        "ice": ice & ~snow,
        "snow_on_ice": ice & snow,
        "slush": snow & wet & ~ice,
        "snow": snow & ~wet & ~ice,
        "wet_paved": bare & wet & paved,
        "dry_paved": bare & ~wet & paved,
        "wet_unpaved": bare & wet & ~paved,
        "dry_unpaved": bare & ~wet & ~paved,
    }


def along(vehicle, geometry, profile, surface, states, driver, density, clearance_mm):
    """The needs of `vehicle` (type, drivetrain, speed_kmh) along the road and at every stop of
    `surface`, whose intervals have `states`. Fresh snow has `density` (kg/m3)."""
    stops = np.array(surface.stop_locations_m or (), float)
    starts = np.array([s.start_distance_m for s in surface.intervals])
    bounds = np.r_[segment_boundaries(surface.road_length_m, 50), starts, stops]
    d, curvature, grade = aligned_intervals(geometry, profile, np.unique(bounds))
    speed = speed_profile(d, curvature, kmh_to_mps(vehicle["speed_kmh"]), tuple(stops), driver)
    at, at_stop = (starts.searchsorted(x, "right") - 1 for x in (d[:-1], stops))

    radius = snow_resistance.RADIUS_M[vehicle["vehicle_type"]]
    loose = np.array([100 * (s.fresh_snow_swe_mm or 0) / density for s in states])
    packed = np.array([s.packed_snow_depth_cm or 0 for s in states], float)
    snow = np.array(
        [
            snow_resistance.drag(SNOW, *depths, density, clearance_mm, radius).lower
            for depths in zip(loose, packed)
        ]
    )
    axles = vehicle_dynamics.geometry(vehicle["vehicle_type"], vehicle["drivetrain"])

    def driven(slope, accel):
        """The share of the weight on the wheels that receive torque."""
        loads = vehicle_dynamics.axle_loads(axles.front_share, axles.h_over_l, slope, accel)
        rear = np.mean(DYNAMICS.awd_rear_max)
        return vehicle_dynamics.driven_share(vehicle["drivetrain"], *loads, rear)

    slope = grade / 100
    normal = G / np.hypot(1, slope)
    accel, side = speed.accel_mps2 / normal, speed.speed_mps**2 * np.abs(curvature) / normal
    steady = slope + ROLLING + snow[at]
    ahead = steady + accel
    drive = np.maximum(ahead, 0) / driven(slope, accel)
    slow = np.maximum(-ahead, 0)
    brake = np.maximum(-(steady + np.minimum(accel, 0)), 0)
    slope = np.array([forward_grade(profile, x) for x in stops]) / 100
    accel = DYNAMICS.start_accel_mps2 / (G / np.hypot(1, slope))
    start = np.maximum(slope + ROLLING + snow[at_stop] + accel, 0) / driven(slope, accel)

    return {
        "length": np.diff(d),
        "at": at,  # the interval of the surface
        "drive": drive,
        "slow": slow,
        "brake": brake,  # as slow, but never helped by speeding up
        "side": side,
        "at_stop": at_stop,
        "start": start,
        "snow": snow,  # resistance of each interval
    }


def friction_need(vehicle, geometry, profile, surface, states, *assumed):
    """NAMES, from `along`: 0 where a kind of surface is absent, NaN if the state of any interval is
    unknown."""
    starts = [s.start_distance_m for s in surface.intervals]
    if not states.keys() >= {*starts}:
        return dict.fromkeys(NAMES, np.nan)
    states = [states[a] for a in starts]
    n = along(vehicle, geometry, profile, surface, states, *assumed)
    combined = np.hypot(n["drive"] + n["slow"], n["side"])
    needs = {k: (n[k], n["at"]) for k in ("drive", "brake", "side")}
    needs |= {"combined": (combined, n["at"]), "start": (n["start"], n["at_stop"])}
    found = kinds(surface, states)
    out = {
        f"need_{limit}_on_{kind}": float(np.nanmax(values[on[at]], initial=0.0))
        for limit, (values, at) in needs.items()
        for kind, on in found.items()
    }
    icy = (found["ice"] | found["snow_on_ice"])[n["at"]]
    where = n["at"][np.argmax(np.where(icy, combined, -1))]
    temperature = states[where].surface_temperature_c if icy.any() else np.nan
    return out | {"max_snow_resistance": float(n["snow"].max()), "ice_temperature_c": temperature}
