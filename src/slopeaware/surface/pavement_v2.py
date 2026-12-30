"""Experimental pavement temperature model (Phase 10C.5A). The app uses it for treated roads.

A surface energy balance over a 1-D conduction column, vectorised over independent runs
(axis 0). Each process can be switched off; with all of them off it reproduces the production
single-slab model (`temperature.advance_temperature`) step for step. SI units throughout.

Surface flux into the top node, linearised about the previous surface temperature T*:
    F = (1 - albedo) S + eps L_down - eps sigma T*^4 - 4 eps sigma T*^3 (T0 - T*) + h (Ta - T0)
    h = h0 + h_wind U10
Road snow raises the albedo linearly from 1 to 6 mm water equivalent (METRo) and, optionally,
adds the series resistance d / k_snow.
Conduction is backward Euler finite volume with a zero-flux bottom. Phase change at the top
node follows the production rule: energy that would carry it across 0 degC freezes surface
water or melts fresh snow, packed snow and ice, in that order.
"""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from . import surface_water as sw
from . import winter_maintenance as wm
from .state import LATENT_HEAT_J_KG

VERSION = "pavement-v2.3-experimental"  # earlier configurations reproduce unchanged
SIGMA = 5.670374419e-8
KELVIN = 273.15
# Top to bottom: thickness m, conductivity W/m/K, volumetric heat capacity J/m3/K. Asphalt k
# from MEPDG/LTPP; heat capacities and the base (crushed rock) and subgrade (sand) values from
# the METRo source (macadam.c).
ASPHALT = (1.16, 2.1e6)
BASE = (0.95, 2.1e6)
SUBGRADE = (1.0, 2.0e6)
COLUMN = (
    ((0.01, *ASPHALT), (0.015, *ASPHALT), (0.025, *ASPHALT), (0.05, *ASPHALT))
    + ((0.1, *BASE), (0.15, *BASE), (0.15, *BASE))
    + ((0.25, *SUBGRADE), (0.5, *SUBGRADE), (0.75, *SUBGRADE))
)


@dataclass(frozen=True)
class Config:
    albedo: bool = False  # False: production absorptivity applies to all shortwave
    longwave: bool = False
    column: bool = False
    snow_insulation: bool = False
    absorptivity: float = 0.55
    albedo_asphalt: float = 0.10
    albedo_snow: float = 0.60
    snow_cover_start_mm: float = 1.0
    snow_full_cover_mm: float = 6.0
    emissivity: float = 0.92
    sky: str = "brutsaert"
    extra_flux_w_m2: float = 0.0
    h0: float = 120000 / 7200
    h_wind: float = 0.0
    slab_capacity: float = 120000.0
    layers: tuple = COLUMN
    fresh_density: float = 100.0
    packed_density: float = 300.0
    drainage_per_hour: float = 0.5
    retention_mm: float = 0.5
    timestep_minutes: float = 10.0

    def with_(self, **kw):
        return replace(self, **kw)


PRODUCTION = Config()


def vapour_pressure_hpa(dew_c):
    """Saturation vapour pressure at the dew point over water (Alduchov and Eskridge 1996)."""
    return 6.1094 * np.exp(17.625 * dew_c / (dew_c + 243.04))


def clear_sky_emissivity(air_c, dew_c, method="brutsaert"):
    """Brutsaert (1975); Prata (1996); Dilley and O'Brien (1998), as compared by
    Flerchinger et al. (2009). Vapour pressure in hPa, temperature in K."""
    t = air_c + KELVIN
    e = vapour_pressure_hpa(dew_c)
    if method == "brutsaert":
        return 1.24 * (e / t) ** (1 / 7)
    w = 46.5 * e / t  # precipitable water, cm (Prata 1996)
    if method == "prata":
        return 1 - (1 + w) * np.exp(-np.sqrt(1.2 + 3 * w))
    if method == "dilley":
        down = 59.38 + 113.7 * (t / 273.16) ** 6 + 96.96 * np.sqrt(10 * w / 25)
        return down / (SIGMA * t**4)
    raise ValueError(method)


def sky_emissivity(air_c, dew_c, cloud_fraction, method="brutsaert"):
    """Clear-sky emissivity with the Unsworth and Monteith (1975) cloud correction."""
    clear = clear_sky_emissivity(air_c, dew_c, method)
    return (1 - 0.84 * cloud_fraction) * clear + 0.84 * cloud_fraction


def solar_position(times, lat, lon):
    """Solar elevation and azimuth (deg) from the NOAA general solar position equations."""
    t = pd.DatetimeIndex(times)
    doy = t.day_of_year.to_numpy() - 1
    hour = t.hour.to_numpy() + t.minute.to_numpy() / 60
    g = 2 * np.pi / 365 * (doy + (hour - 12) / 24)
    eqt = 229.18 * (
        0.000075
        + 0.001868 * np.cos(g)
        - 0.032077 * np.sin(g)
        - 0.014615 * np.cos(2 * g)
        - 0.040849 * np.sin(2 * g)
    )
    dec = (
        0.006918
        - 0.399912 * np.cos(g)
        + 0.070257 * np.sin(g)
        - 0.006758 * np.cos(2 * g)
        + 0.000907 * np.sin(2 * g)
        - 0.002697 * np.cos(3 * g)
        + 0.00148 * np.sin(3 * g)
    )
    ha = np.radians((hour * 60 + eqt + 4 * lon) / 4 - 180)
    phi = np.radians(lat)
    cz = np.sin(phi) * np.sin(dec) + np.cos(phi) * np.cos(dec) * np.cos(ha)
    zen = np.arccos(np.clip(cz, -1, 1))
    az = (
        np.degrees(np.arctan2(np.sin(ha), np.cos(ha) * np.sin(phi) - np.tan(dec) * np.cos(phi)))
        + 180
    )
    return 90 - np.degrees(zen), az % 360


def snow_conductivity(density):
    """Sturm et al. (1997), density in kg/m3."""
    rho = density / 1000
    return np.where(rho < 0.156, 0.023 + 0.234 * rho, 0.138 - 1.01 * rho + 3.233 * rho**2)


def geometry(cfg):
    if not cfg.column:
        return np.array([cfg.slab_capacity]), np.zeros(0)
    dz, k, rc = np.array(cfg.layers, float).T
    half = dz / (2 * k)
    return rc * dz, 1 / (half[:-1] + half[1:])


def simulate(
    forcing,
    cfg=PRODUCTION,
    initial=None,
    stores=True,
    profiles=False,
    moisture=None,
    treatment=None,
):
    """Hourly states for runs given hourly forcing arrays of shape (runs, hours + 1).

    forcing: air_c, solar (W/m2, mean of the hour ending at each index), wind (m/s), and
    with longwave dew_c and cloud (0-1); with stores snow_mm and rain_mm (mm/h, hour-ending).
    Optional sky_view (runs,): terrain fills the rest of the hemisphere at air temperature.
    moisture: a surface_water.WaterConfig adds vapour exchange and its latent heat (needs
    dew_c; optional pressure_hpa (runs,)) and reports the water balance.
    treatment: a winter_maintenance.TreatmentConfig applies the scenario events in forcing
    `plow` and `salt_g_m2` (start of each hour) and tracks the salt balance.
    initial: column temperatures (runs, layers); default the first air temperature everywhere.
    Returns hourly top-node temperature, snow and ice water equivalent, optionally every
    hourly column profile, and the largest per-step energy residual (J/m2).
    """
    air = np.asarray(forcing["air_c"], float)
    runs, n_hours = air.shape
    cap, cond = geometry(cfg)
    n = cap.size
    sub = round(60 / cfg.timestep_minutes)
    dt = 3600 / sub
    temp = np.repeat(air[:, :1], n, axis=1) if initial is None else np.array(initial, float)
    fresh, packed, ice, water = (np.zeros(runs) for _ in range(4))
    names = ("surface_c", "snow_mm", "ice_mm", "water_mm")
    out = {k: np.full((runs, n_hours), np.nan) for k in names}
    out["surface_c"][:, 0] = temp[:, 0]
    out["snow_mm"][:, 0] = out["ice_mm"][:, 0] = out["water_mm"][:, 0] = 0
    flux_names = ("precipitation", "evaporated", "sublimated", "dew", "frost", "runoff")
    flux = {k: np.zeros(runs) for k in flux_names}
    vapour = np.zeros(runs)
    salt_names = ("applied", "scattered", "traffic", "washed")
    salt_flux = {k: np.zeros(runs) for k in salt_names}
    salt, plowed = np.zeros(runs), np.zeros(runs)
    if treatment is not None:
        out["salt_g_m2"] = np.zeros((runs, n_hours))
    pressure = np.asarray(forcing.get("pressure_hpa", 1013.25), float)
    if profiles:
        out["profiles"] = np.full((runs, n_hours, n), np.nan)
        out["profiles"][:, 0] = temp
    # Elimination coefficients for T_i = p_i + q_i T_(i-1), i >= 1; constant for fixed dt.
    upper = np.r_[-cond, 0.0]
    lower = np.r_[0.0, -cond]
    diag = cap / dt + np.r_[cond, 0] + np.r_[0, cond]
    q = np.zeros(n)
    denom = np.ones(n)
    for i in range(n - 1, 0, -1):
        denom[i] = diag[i] + (upper[i] * q[i + 1] if i + 1 < n else 0)
        q[i] = -lower[i] / denom[i]
    g0 = cond[0] if n > 1 else 0.0
    residual = 0.0
    svf = np.asarray(forcing.get("sky_view", 1.0), float)
    for hour in range(1, n_hours):
        a, b = air[:, hour - 1], air[:, hour]
        solar = forcing["solar"][:, hour]
        h = cfg.h0 + cfg.h_wind * forcing["wind"][:, hour] if cfg.h_wind else cfg.h0
        if cfg.longwave:
            dew = forcing["dew_c"][:, hour - 1 : hour + 1]
            cloud = forcing["cloud"][:, hour - 1 : hour + 1]
        if stores:
            snow_rate, rain_rate = forcing["snow_mm"][:, hour], forcing["rain_mm"][:, hour]
        if moisture is not None:
            dew_h = forcing["dew_c"][:, hour - 1 : hour + 1]
        if treatment is not None and stores:
            passes = forcing["plow"][:, hour] > 0
            f2, p2, removed = wm.plow(fresh, packed, treatment.residual_snow_mm)
            fresh, packed = np.where(passes, f2, fresh), np.where(passes, p2, packed)
            plowed += np.where(passes, removed, 0)
            dose = forcing["salt_g_m2"][:, hour]
            salt_flux["applied"] += dose
            salt_flux["scattered"] += dose * treatment.scatter_fraction
            salt = salt + dose * (1 - treatment.scatter_fraction)
        for s in range(sub):
            w = (s + 0.5) / sub
            ta = a + (b - a) * w
            if stores:
                fresh = fresh + snow_rate * dt / 3600
                water = water + rain_rate * dt / 3600
                flux["precipitation"] += (snow_rate + rain_rate) * dt / 3600
            span = cfg.snow_full_cover_mm - cfg.snow_cover_start_mm
            cover = np.clip((fresh + packed - cfg.snow_cover_start_mm) / span, 0, 1)
            if cfg.albedo:
                albedo = cfg.albedo_asphalt + cover * (cfg.albedo_snow - cfg.albedo_asphalt)
                absorbed = (1 - albedo) * solar
            else:
                absorbed = cfg.absorptivity * solar
            coef = h
            source = absorbed + h * ta + cfg.extra_flux_w_m2
            if cfg.longwave:
                td = dew[:, 0] + (dew[:, 1] - dew[:, 0]) * w
                cf = cloud[:, 0] + (cloud[:, 1] - cloud[:, 0]) * w
                black = SIGMA * (ta + KELVIN) ** 4
                down = (svf * sky_emissivity(ta, td, cf, cfg.sky) + 1 - svf) * black
                t_ref = temp[:, 0] + KELVIN
                emit = cfg.emissivity * SIGMA * t_ref**3
                coef = coef + 4 * emit
                source = source + cfg.emissivity * down + emit * (3 * t_ref - 4 * KELVIN)
            if cfg.snow_insulation:
                depth = fresh / cfg.fresh_density + packed / cfg.packed_density
                k_snow = snow_conductivity((fresh + packed) / np.maximum(depth, 1e-12))
                scale = 1 / (1 + coef * depth / k_snow)
                coef, source = coef * scale, source * scale
            if moisture is not None and stores:
                td = np.minimum(dew_h[:, 0] + (dew_h[:, 1] - dew_h[:, 0]) * w, ta)
                act = 1.0
                if treatment is not None and treatment.brine_activity:
                    act = wm.water_activity(salt, water)
                (water, fresh, packed, ice), q_vap, *m = sw.exchange(
                    moisture, (water, fresh, packed, ice), temp[:, 0], td, h, pressure, dt, act
                )
                for k, v in zip(flux_names[1:5], m):
                    flux[k] += v
                vapour += q_vap
                source = source - q_vap / dt
            # Upward sweep for the right-hand sides, then the top node.
            p = np.zeros((runs, n))
            for i in range(n - 1, 0, -1):
                rhs = cap[i] / dt * temp[:, i] - (upper[i] * p[:, i + 1] if i + 1 < n else 0)
                p[:, i] = rhs / denom[i]
            below = g0 * p[:, 1] if n > 1 else 0.0
            budget = cap[0] * temp[:, 0] + dt * (source + below)
            stiff = cap[0] + dt * (coef + g0 - g0 * (q[1] if n > 1 else 0))
            if treatment is None:
                frozen = np.minimum(water, np.maximum(-budget, 0) / LATENT_HEAT_J_KG)
                melt = np.maximum(budget, 0) / LATENT_HEAT_J_KG
            else:
                d = wm.phase_change(
                    budget,
                    stiff,
                    LATENT_HEAT_J_KG,
                    water,
                    fresh + packed + ice,
                    salt,
                    treatment.iterations,
                )
                frozen, melt = np.maximum(d, 0), np.maximum(-d, 0)
            m1 = np.minimum(fresh, melt)
            m2 = np.minimum(packed, melt - m1)
            m3 = np.minimum(ice, melt - m1 - m2)
            fresh, packed = fresh - m1, packed - m2
            ice = ice + frozen - m3
            water = water - frozen + m1 + m2 + m3
            latent = (frozen - m1 - m2 - m3) * LATENT_HEAT_J_KG
            new = np.empty_like(temp)
            new[:, 0] = (budget + latent) / stiff
            for i in range(1, n):
                new[:, i] = p[:, i] + q[i] * new[:, i - 1]
            external = dt * (source - coef * new[:, 0])
            stored = (cap * (new - temp)).sum(1)
            residual = max(residual, np.nanmax(np.abs(stored - external - latent), initial=0))
            temp = new
            if stores:
                if moisture is not None and moisture.drainage == "overflow":
                    off = np.maximum(water - moisture.capacity_mm, 0)
                else:
                    mobile = np.maximum(water - cfg.retention_mm, 0)
                    off = mobile * -np.expm1(-cfg.drainage_per_hour * dt / 3600)
                water = water - off
                flux["runoff"] += off
                if treatment is not None:
                    salt, traffic, washed = wm.salt_losses(treatment, salt, water, off, dt)
                    salt_flux["traffic"] += traffic
                    salt_flux["washed"] += washed
        out["surface_c"][:, hour] = temp[:, 0]
        out["snow_mm"][:, hour] = fresh + packed
        out["ice_mm"][:, hour] = ice
        out["water_mm"][:, hour] = water
        if treatment is not None:
            out["salt_g_m2"][:, hour] = salt
        if profiles:
            out["profiles"][:, hour] = temp
    out["column_c"] = temp
    out |= {f"{k}_mm": v for k, v in flux.items()}
    out["vapour_energy_j_m2"] = vapour
    gain = flux["precipitation"] + flux["dew"] + flux["frost"]
    loss = flux["evaporated"] + flux["sublimated"] + flux["runoff"] + plowed
    out["plowed_mm"] = plowed
    out |= {f"salt_{k}_g_m2": v for k, v in salt_flux.items()}
    lost = salt_flux["scattered"] + salt_flux["traffic"] + salt_flux["washed"]
    out["salt_residual_g_m2"] = salt_flux["applied"] - lost - salt
    out["water_residual_mm"] = gain - loss - (water + fresh + packed + ice)
    out["energy_residual_j_m2"] = residual
    return out
