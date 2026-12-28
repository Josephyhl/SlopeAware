"""Experimental road-surface water exchange (Phase 10C.5B). Not used by the application.

Vapour exchange between the road stores and the air, by the bulk transfer used for sensible
heat (Lewis analogy, Le = 1):
    E = h / c_p * 0.622 * (e_s(T*) - e_a) / p        kg m-2 s-1 (= mm/s)
with h the convective coefficient of the energy balance (W m-2 K-1), T* the surface temperature
at the start of the step, e_a the vapour pressure at the dew point and e_s saturation over
water, or over ice for a frozen surface without a liquid film. Evaporation draws only on liquid
water, sublimation only on snow and ice, and neither can exceed what is stored. Condensation
deposits dew (liquid) above 0 degC and frost (ice) at or below it. The latent energy is removed
from, or added to, the surface energy balance. L_s = L_v + L_f keeps the enthalpy of every
path consistent. Missing humidity leaves the stores unknown (NaN).
"""

from dataclasses import dataclass, replace

import numpy as np

from .state import LATENT_HEAT_J_KG

VERSION = "surface-water-v1-experimental"
CP_AIR = 1005.0  # J kg-1 K-1
EPSILON = 0.622
LV = 2.501e6  # J kg-1 at 0 degC
LS = LV + LATENT_HEAT_J_KG


@dataclass(frozen=True)
class WaterConfig:
    evaporation: bool = True
    condensation: bool = False
    sublimation: bool = False
    drainage: str = "exponential"  # "exponential": Config drainage above retention; "overflow"
    capacity_mm: float = 0.5  # overflow: liquid water held by the surface, excess runs off

    def with_(self, **kw):
        return replace(self, **kw)


def saturation_water_hpa(t_c):
    """Alduchov and Eskridge (1996), over water."""
    return 6.1094 * np.exp(17.625 * t_c / (t_c + 243.04))


def saturation_ice_hpa(t_c):
    """Alduchov and Eskridge (1996), over ice."""
    return 6.1121 * np.exp(22.587 * t_c / (t_c + 273.86))


def pressure_hpa(elevation_m):
    """US Standard Atmosphere (1976) surface pressure at an elevation."""
    return 1013.25 * (1 - 2.25577e-5 * np.asarray(elevation_m, float)) ** 5.25588


def exchange(cfg, stores, t_surface, dew_c, h, pressure, dt, activity=1.0):
    """One step of vapour exchange. stores = (water, fresh, packed, ice) in mm.

    Returns the new stores, the energy taken from the surface (J m-2) and the masses (mm)
    evaporated, sublimated, condensed as dew and deposited as frost. `activity` lowers the
    saturation vapour pressure of a liquid film (brine).
    """
    water, fresh, packed, ice = stores
    zero = np.zeros_like(water)
    icy = (t_surface <= 0) & ~(water > 0)
    e_ice = saturation_ice_hpa(np.minimum(t_surface, 0))
    e_sat = np.where(icy, e_ice, activity * saturation_water_hpa(t_surface))
    potential = h / CP_AIR * EPSILON * (e_sat - saturation_water_hpa(dew_c)) / pressure * dt
    up = np.maximum(potential, 0)
    evap = np.where(water > 0, np.minimum(up, water), 0 * up) if cfg.evaporation else zero
    s1 = s2 = s3 = zero
    if cfg.sublimation:
        subl = np.where(~(water > 0), np.minimum(up, fresh + packed + ice), 0 * up)
        s1 = np.minimum(fresh, subl)
        s2 = np.minimum(packed, subl - s1)
        s3 = np.minimum(ice, subl - s1 - s2)
    subl = s1 + s2 + s3
    dew = frost = zero
    if cfg.condensation:
        down = np.maximum(-potential, 0)
        frost, dew = np.where(icy, down, 0 * down), np.where(icy, 0 * down, down)
    new = (water - evap + dew, fresh - s1, packed - s2, ice - s3 + frost)
    energy = LV * (evap - dew) + LS * (subl - frost)
    return new, energy, evap, subl, dew, frost
