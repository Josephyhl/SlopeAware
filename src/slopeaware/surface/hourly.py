"""The surface simulation on complete hourly weather, returning only its hourly states.

This is `simulation.simulate` written on plain numbers for the case the route pipeline repeats
hundreds of times: hourly rows, whole timesteps per hour and maintenance at the start only. Every
expression keeps the operand order of `temperature.advance_temperature` and
`hydrology.redistribute`, so the states are equal to the last bit; tests compare the two.
"""

from dataclasses import replace
from math import expm1, isfinite

from .maintenance import apply_event
from .state import LATENT_HEAT_J_KG

HOUR_S = 3600.0


def supports(initial):
    """Whether `hourly_states` can run from this state: a known one with whole steps per hour."""
    steps = 60 / initial.parameters.timestep_minutes
    return (
        None
        not in (
            initial.accounted_water_mm,
            initial.surface_temperature_c,
            initial.surface_salt_mass_g_m2,
        )
        and steps >= 1
        and steps == int(steps)
        and (60 * initial.parameters.timestep_minutes).is_integer()
    )


def hourly_states(rows, times, first, last, initial, events=(), keep=None):
    """States at rows `first`..`last` of hourly weather, from `initial` at row `first`.

    `rows` holds (temperature, snow water, liquid, solar, wind) per hour as plain floats and
    `times` their timestamps. `events` happen at the first row. `keep` limits which offsets from
    `first` are returned. After missing weather a state is None, as it stays unknown.
    """
    p = initial.parameters
    state = initial
    for event in sorted(set(events)):
        state = apply_event(state, event)
    seconds = 60.0 * p.timestep_minutes
    steps = int(HOUR_S / seconds)
    hours = seconds / 3600
    capacity, point = p.heat_capacity_j_m2_k, p.freezing_point_c
    air_exchange, wind_exchange = p.air_exchange, p.wind_exchange_w_s_m3_k
    absorptivity, extra = p.solar_absorptivity, p.extra_flux_w_m2
    exchanges = bool(air_exchange or wind_exchange)
    left_after_compaction = (1 - p.hourly_compaction_fraction) ** hours
    drainage, retention, washoff = p.drainage_per_hour, p.retention_mm, p.salt_washoff_fraction
    sinks = []
    for infiltration in (
        p.infiltration_per_hour,
        p.infiltration_per_hour * p.frozen_infiltration_fraction,
    ):
        rate = infiltration + drainage
        sinks.append((-expm1(-rate * hours), drainage / rate if rate else None))
    warm, frozen_ground = sinks

    temp = state.surface_temperature_c
    fresh, packed = state.fresh_snow_swe_mm, state.packed_snow_swe_mm
    water, ice = state.liquid_water_mm, state.ice_swe_mm
    salt, runoff = state.surface_salt_mass_g_m2, state.cumulative_runoff_mm
    infiltrated, removed = state.cumulative_infiltration_mm, state.cumulative_salt_removed_g_m2
    fixed = state.cumulative_evaporation_mm + state.cumulative_plowed_swe_mm
    started = initial.accounted_water_mm
    salt_started = (
        initial.surface_salt_mass_g_m2
        + state.cumulative_salt_applied_g_m2
        - initial.cumulative_salt_applied_g_m2
        + initial.cumulative_salt_removed_g_m2
    )
    before = fresh + packed + water + ice + runoff + infiltrated + fixed
    if abs(started - before) > 1e-9 * max(1.0, before):
        raise ArithmeticError("Surface mass balance failed")
    precip = 0.0
    out = [state] if keep is None or 0 in keep else []

    for i in range(first + 1, last + 1):
        left, right = rows[i - 1][0], rows[i][0]
        _, snow, rain, solar, wind = rows[i]
        solar = solar if absorptivity else 0.0
        wind = wind if wind_exchange else 0.0
        if not exchanges:
            left = right = 0.0
        if not isfinite(snow + rain + solar + wind + left + right):
            missing = range(i - first, last - first + 1)
            out.extend(None for k in missing if keep is None or k in keep)
            return out
        h = air_exchange + wind_exchange * wind
        flux = absorptivity * solar + extra
        divisor = capacity + h * seconds
        snowed, rained, added = snow * hours, rain * hours, (snow + rain) * hours
        for k in range(steps):
            air = left + (right - left) * (k * seconds + seconds / 2) / HOUR_S
            old = temp
            fresh = fresh + snowed
            water = water + rained

            budget = capacity * (old - point) + seconds * (h * (air - point) + flux)
            if budget < 0:
                froze = min(water, -budget / LATENT_HEAT_J_KG)
                water -= froze
                ice += froze
                latent = froze * LATENT_HEAT_J_KG
            else:
                melt = budget / LATENT_HEAT_J_KG
                a = min(fresh, melt)
                b = min(packed, melt - a)
                c = min(ice, melt - a - b)
                fresh -= a
                packed -= b
                ice -= c
                water += a + b + c
                latent = -(a + b + c) * LATENT_HEAT_J_KG
            temp = point + (budget + latent) / divisor
            external = seconds * (h * (air - temp) + flux)

            remaining = fresh * left_after_compaction
            share, drained = frozen_ground if temp <= point else warm
            lost = max(water - retention, 0) * share
            ran = lost * drained if drained is not None else 0
            washed = salt * washoff * (lost / water) if water else 0
            packed = packed + (fresh - remaining)
            fresh = remaining
            water = water - lost
            runoff = runoff + ran
            infiltrated = infiltrated + (lost - ran)
            salt = salt - washed
            removed = removed + washed

            precip += added
            now = fresh + packed + water + ice + runoff + infiltrated + fixed
            limit = 1e-9 * max(1.0, now + precip)
            if (
                abs(before + added - now) > limit
                or abs(started + precip - now) > limit
                or abs(salt_started - salt - removed) > 1e-8
            ):
                raise ArithmeticError("Surface mass balance failed")
            if abs(external + latent - capacity * (temp - old)) > 1e-6 + 1e-10 * (
                abs(external) + abs(latent)
            ):
                raise ArithmeticError("Surface energy balance failed")
            before = now
        if keep is None or i - first in keep:
            out.append(
                replace(
                    state,
                    timestamp=times[i],
                    surface_temperature_c=temp,
                    fresh_snow_swe_mm=fresh,
                    packed_snow_swe_mm=packed,
                    liquid_water_mm=water,
                    ice_swe_mm=ice,
                    surface_salt_mass_g_m2=salt,
                    cumulative_runoff_mm=runoff,
                    cumulative_infiltration_mm=infiltrated,
                    cumulative_salt_removed_g_m2=removed,
                )
            )
    return out
