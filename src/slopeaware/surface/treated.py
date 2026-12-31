"""The surface of roads that are plowed, and salted if paved, as usual (Phase 13.9).

The calibrated pavement, water and treatment models of Phases 10C.5A-C, started from a dry road
and the mean air temperature of the history. On Vermont highways the salted road agrees better with
the road sensors than the single-layer model of `reconstruction`. The schedule is an assumption.
"""

import numpy as np
import pandas as pd

from ..roads.access import osm_private
from . import pavement_v2, surface_water, winter_maintenance
from .reconstruction import TRAINING, components, row
from .state import SurfaceState

PAVEMENT = pavement_v2.Config(
    albedo=True, longwave=True, column=True, sky="prata", albedo_asphalt=0.25, h0=13.4, h_wind=1.8
)
WATER = surface_water.WaterConfig(drainage="overflow")
SCHEDULE = dict(period_h=2, delay_h=1, gap_h=3)  # from the first hour of snow or freezing rain on
SALT_G_M2 = {"plowed": 0.0, "salted": 15.4}  # with every pass; 200 lb per lane-mile
SEEN = "_seen_"  # "salted_seen_1h": salted as usual, and a plow truck drove by in the last hour


def treatment(road):
    """How a road is assumed to be treated: "none", "plowed" or "salted" (which is also plowed),
    the last two with the hours since a plow truck was seen, if one was."""
    winter = road["winter"]
    private = winter["responsibility"] == "private" or osm_private(
        road.get("osm_tags") or {}, road["highway"]
    )
    if private or winter["winter_maintenance_policy"] is False:
        return "none"
    paved = road["pavement"] != "unpaved" and road["material"] in ("asphalt", "concrete", "unknown")
    kind, hours = "salted" if paved else "plowed", winter.get("plow_truck_h")
    return f"{kind}{SEEN}{hours}h" if hours else kind


def runs(weather, elevation_m, history_h, seen=()):
    """For each frame of hourly weather, all over the same hours, the states by treatment. The first
    `history_h` hours give the starting temperature of the ground. `seen` has the hours since a plow
    truck was seen, counted from the end of the history, that need states too."""
    values = iter(simulate(weather, elevation_m, history_h, seen).tolist())
    names = [*SALT_G_M2, *(f"{k}{SEEN}{h}h" for h in seen for k in SALT_G_M2)]
    return [{k: _states(df.index, next(values)) for k in names} for df in weather]


def simulate(weather, elevation_m, history_h, seen=()):
    """Temperature, snow, water, ice and salt by frame and treatment, hour and quantity."""
    kinds = [(salt, h) for h in (None, *seen) for salt in SALT_G_M2.values()]
    cases = [_forcing(df, salt, history_h, h) for df in weather for salt, h in kinds]
    forcing = {k: np.array([c[k] for c in cases]) for k in cases[0]}
    forcing["pressure_hpa"] = surface_water.pressure_hpa(np.repeat(elevation_m, len(kinds)))
    ground = forcing["air_c"][:, : history_h + 1].mean(1)
    out = pavement_v2.simulate(
        forcing,
        PAVEMENT,
        np.repeat(ground[:, None], len(PAVEMENT.layers), 1),
        moisture=WATER,
        treatment=winter_maintenance.TreatmentConfig(),
    )
    stores = [np.maximum(out[k], 0) for k in ("snow_mm", "water_mm", "ice_mm", "salt_g_m2")]
    return np.stack([out["surface_c"], *stores], axis=-1)


def _forcing(df, salt_g_m2, end=None, seen_h=None):
    # Weather services round to 0.1 mm, which is also what starts a treatment.
    snow, rain = (x.to_numpy().round(6) for x in components(df))
    air = df.temperature_c.to_numpy(float)
    plow, salt = winter_maintenance.schedule(snow, rain, air, dose_g_m2=salt_g_m2, **SCHEDULE)
    if seen_h:  # the last pass assumed before `end` moves to the one seen, with its salt
        last = slice(end + 1 - SCHEDULE["period_h"], end + 1)
        dose = salt[last].max()
        plow[last] = salt[last] = 0
        plow[end + 1 - seen_h], salt[end + 1 - seen_h] = 1, dose
    return dict(
        air_c=air,
        dew_c=df.dew_point_c.to_numpy(float),
        cloud=df.cloud_cover_pct.to_numpy(float) / 100,
        wind=df.wind_speed_mps.to_numpy(float),
        solar=df.shortwave_radiation_w_m2.to_numpy(float),
        snow_mm=snow,
        rain_mm=rain,
        plow=plow,
        salt_g_m2=salt,
    )


def _states(times, values):
    """Hourly states as `reconstruction.run` gives them."""
    states = {
        t: SurfaceState(t, temperature, snow, 0.0, water, ice, salt, parameters=TRAINING)
        for t, (temperature, snow, water, ice, salt) in zip(times, values)
        if np.isfinite([temperature, snow, water, ice, salt]).all()
    }
    frame = pd.DataFrame(
        [row(states.get(t), "known" if t in states else "missing_weather") for t in times],
        index=times.rename("time_utc"),
    )
    frame.attrs["states"] = states
    return frame
