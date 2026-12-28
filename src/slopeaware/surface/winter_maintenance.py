"""Experimental winter maintenance: plowing and road salt (Phase 10C.5C). Not used by the app.

Treatment events arrive as hourly forcing (`plow`: 1 for a pass at the start of the hour;
`salt_g_m2`: NaCl applied at the start of the hour). They are scenario assumptions, never
observations. Salt is dissolved in the liquid water on the road; the brine freezes at the
NaCl liquidus temperature of its mass fraction, capped at the eutectic. The heat of solution
(+66 kJ/kg, about 1 kJ/m2 for a typical dose) is neglected. The top-node phase
change is solved as an equilibrium: the net freeze (or melt) makes the provisional surface
temperature equal the freezing point of the brine left behind. Salt is lost to immediate
scatter, to traffic (faster on a wet road) and to runoff in proportion to the dissolved share.
"""

from dataclasses import dataclass, replace

import numpy as np

VERSION = "winter-maintenance-v1-experimental"
# NaCl-water liquidus: mass fraction against freezing point (degC). TABLE_SOURCE below.
# CRC Handbook of Chemistry and Physics, 86th ed. (2005), concentrative properties of aqueous
# solutions (NaCl), as tabulated on Wikipedia's sodium chloride data page; eutectic 23.3 %.
NACL_FRACTION = np.array(
    [0, 0.005, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09, 0.10, 0.12, 0.14, 0.16]
    + [0.18, 0.20, 0.22, 0.233]
)
NACL_FREEZING_C = -np.array(
    [0, 0.30, 0.59, 1.19, 1.79, 2.41, 3.05, 3.70, 4.38, 5.08, 5.81, 6.56, 8.18, 9.94, 11.89]
    + [14.04, 16.46, 19.18, 21.1]
)
TABLE_SOURCE = "CRC Handbook 86th ed. (2005) NaCl freezing points; eutectic FHWA-RD-95-202"
EUTECTIC_FRACTION = 0.233
EUTECTIC_C = -21.1
SATURATION_FRACTION = 0.2628  # NaCl solubility at 0 C (CRC)
FUSION_J_MOL = 6009.5
GAS_J_MOL_K = 8.314


@dataclass(frozen=True)
class TreatmentConfig:
    residual_snow_mm: float = 0.5  # SWE left by a plow pass (no published value; assumed)
    scatter_fraction: float = 0.25  # applied salt lost at once (bounce, blow-off)
    loss_wet_per_hour: float = 0.3  # traffic spray-off from a wet road
    loss_dry_per_hour: float = 0.02  # traffic blow-off from a moist or dry road
    wet_mm: float = 0.05  # wet above this liquid water (VTI: 50 g/m2)
    brine_activity: bool = True  # brine lowers the vapour pressure of the road water
    iterations: int = 30

    def with_(self, **kw):
        return replace(self, **kw)


def mass_fraction(salt_g_m2, water_mm):
    """Dissolved NaCl mass fraction of the road brine, capped at the eutectic (saturation)."""
    brine = salt_g_m2 + 1000 * np.maximum(water_mm, 0)
    w = np.divide(salt_g_m2, brine, out=np.zeros_like(brine, dtype=float), where=brine > 0)
    return np.minimum(w, EUTECTIC_FRACTION)


def freezing_point_c(salt_g_m2, water_mm):
    """Liquidus temperature of the brine; 0 without salt, the eutectic once saturated."""
    w = mass_fraction(salt_g_m2, water_mm)
    w = np.where((salt_g_m2 > 0) & ~(water_mm > 0), EUTECTIC_FRACTION, w)
    return np.interp(w, NACL_FRACTION, NACL_FREEZING_C)


def dissolved(salt_g_m2, water_mm):
    """Salt in solution, g/m2: at most a saturated brine in the liquid water."""
    cap = SATURATION_FRACTION / (1 - SATURATION_FRACTION) * 1000 * np.maximum(water_mm, 0)
    return np.minimum(salt_g_m2, cap)


def water_activity(salt_g_m2, water_mm):
    """Water activity of the brine from its freezing point (ice-brine equilibrium,
    ln a = L_f/R (1/T0 - 1/Tf)), consistent with the liquidus table; 1 without salt."""
    tf = freezing_point_c(salt_g_m2, np.maximum(water_mm, 1e-12)) + 273.15
    return np.exp(FUSION_J_MOL / GAS_J_MOL_K * (1 / 273.15 - 1 / tf))


def phase_change(budget, stiff, latent_heat, water, frozen_stores, salt, iterations=30):
    """Net freezing (positive) or melting (negative), mm, at brine equilibrium.

    The provisional top-node temperature after a change d is (budget + L d) / stiff; the
    equilibrium makes it equal the freezing point of the brine left, which rises with d.
    Bounded by the liquid water (freezing) and the snow and ice (melting) present.
    """
    lo, hi = -frozen_stores, water
    d = np.clip(-budget / latent_heat, lo, hi)
    k = np.flatnonzero(salt > 0)
    if not k.size:
        return d
    budget, stiff, water, salt, lo, hi = (x[k] for x in (budget, stiff, water, salt, lo, hi))

    def f(x):
        return (budget + latent_heat * x) / stiff - freezing_point_c(salt, water - x)

    f_lo, f_hi = f(lo), f(hi)
    a, b = lo.copy(), hi.copy()
    for _ in range(iterations):
        mid = (a + b) / 2
        above = f(mid) > 0
        b = np.where(above, mid, b)
        a = np.where(above, a, mid)
    d[k] = np.where(f_hi <= 0, hi, np.where(f_lo >= 0, lo, (a + b) / 2))
    return d


def plow(fresh, packed, residual_mm):
    """A pass removes snow above the residual, top (fresh) first. Bonded ice stays."""
    removed = np.maximum(fresh + packed - residual_mm, 0)
    from_fresh = np.minimum(fresh, removed)
    return fresh - from_fresh, packed - (removed - from_fresh), removed


def salt_losses(cfg, salt, water, runoff, dt):
    """Traffic losses over a step and wash-off of the dissolved share with the runoff."""
    rate = np.where(water > cfg.wet_mm, cfg.loss_wet_per_hour, cfg.loss_dry_per_hour)
    traffic = salt * -np.expm1(-rate * dt / 3600)
    salt = salt - traffic
    liquid = water + runoff
    washed = np.divide(
        dissolved(salt, liquid) * runoff,
        liquid,
        out=np.zeros_like(salt, dtype=float),
        where=liquid > 0,
    )
    return salt - washed, traffic, washed


def winter_precipitation(snow_mm, rain_mm, air_c, precip_mm=0.1, rain_air_c=1.0):
    """Hours that trigger treatment: snow, or any precipitation at or below rain_air_c."""
    snow, rain, air = (np.asarray(x, float) for x in (snow_mm, rain_mm, air_c))
    return (snow >= precip_mm) | ((snow + rain >= precip_mm) & (air <= rain_air_c))


def schedule(
    snow_mm,
    rain_mm,
    air_c,
    *,
    plow=True,
    dose_g_m2=0.0,
    period_h=3,
    delay_h=1,
    gap_h=3,
    min_air_c=-9.4,
    cleanup=True,
    pretreat_g_m2=0.0,
    lead_h=6,
):
    """Assumed hourly events (plow, salt g/m2) at the start of each hour of a 1-D series.

    A storm is active from its first triggering hour until gap_h hours pass without one.
    Passes start delay_h hours after the first triggering hour ends and repeat every period_h
    hours while the storm is known to be active; a cleanup pass follows its detected end.
    Salt goes with a pass unless the last air temperature is below min_air_c. All of this uses
    weather up to the previous hour, except anti-icing (pretreat_g_m2), placed lead_h hours
    before onset, which assumes a perfect forecast.
    """
    wp = winter_precipitation(snow_mm, rain_mm, air_c)
    n = len(wp)
    active = np.convolve(wp.astype(float), np.ones(gap_h))[:n] > 0
    lag = 1 + delay_h
    known = np.r_[np.zeros(min(lag, n), bool), active[: max(n - lag, 0)]]
    air_prev = np.r_[np.nan, np.asarray(air_c, float)[:-1]]
    passes, salt = np.zeros(n), np.zeros(n)
    start = None
    for i in range(n):
        if known[i]:
            if start is None:
                start = i
            due = (i - start) % period_h == 0
        else:
            due = cleanup and start is not None
            start = None
        if due:
            passes[i] = float(plow)
            if dose_g_m2 and air_prev[i] >= min_air_c:
                salt[i] = dose_g_m2
    if pretreat_g_m2:
        onset = np.flatnonzero(wp & ~np.r_[False, active[:-1]])
        for j in onset - lead_h:
            if j > 0 and not salt[j] and air_prev[j] >= min_air_c:
                salt[j] = pretreat_g_m2
    return passes, salt
