"""One window of a route under phys-exp2 by random trials: what `experimental.direct` replaces in
the app, kept as the reference it is compared with."""

import json
from math import isfinite
from time import perf_counter

import numpy as np

from ..experimental import integrated
from ..experimental.direct import KEYS, config
from ..risk.constraints import ROAD


def run(payload, seed, trials=2000, **changes):
    """The result of `trials` draws for a payload of `route_simulation.tasks`, with `changes` to
    the simulator's configuration."""
    vehicle, geometry, profile, surface, states, end, density, lights, _ = payload
    start = perf_counter()
    row = vehicle | dict(
        road_id="live", geometry_hash="live", vehicle_id="v", simulation_seed=seed,
        length_m=float(profile.distance_m[-1]), signal_positions=json.dumps(list(lights)),
    )  # fmt: skip
    cfg = config() | changes | dict(samples=trials, minimum_evaluable=int(0.9 * trials))
    cfg["local_features"] = False
    prepared = ({}, end, surface, states, "[]", "live")
    out, result = integrated.label(cfg, row, (geometry, profile, None), prepared, (None, density))
    t, route = result.trials, result.route
    bits = {
        k: np.packbits(
            np.stack([t[k + "_applicable"], t[k + "_unknown"], t[k + "_exceeded"]]).astype(bool),
            axis=1,
        )
        for k in KEYS
    }
    spatial = t.unknown_distance_m == 0
    seg = result.segments
    cols = ["start_distance_m", "end_distance_m", "interval_exceedance_rate"] + [
        f"interval_{k}_exceedance_rate" for k in ROAD
    ]
    meta = out["metadata"]
    return dict(
        n=len(t),
        bits=bits,
        rates={k: _f(route.get(_rate(k))) for k in KEYS},
        quality=meta["quality"],
        unsupported=meta.get("unsupported_reason", ""),
        coverage=_f(route.get("route_coverage_ratio")),
        mapped=meta.get("mapped_distance_ratio", 0.0),
        signal_stops=meta.get("active_signal_stops", 0),
        segments=seg[cols].to_numpy(float).round(4).tolist(),
        stops=result.stops[["distance_m", "stop_exceedance_rate"]].to_numpy(float).round(4).tolist()
        if len(result.stops)
        else [],
        exceeded_m=_f(t.any_exceeded_distance_m[spatial].mean()) if spatial.any() else None,
        length_m=round(float(profile.distance_m[-1]), 1),
        elapsed_s=round(perf_counter() - start, 3),
    )


def random_vehicle(rng):
    """A vehicle without a traction device."""
    choices = dict(
        vehicle_type=list(config()["presets"]),
        drivetrain=["fwd", "rwd", "awd", "four_wd"],
        tire_type=["summer", "all_season", "all_weather", "winter", "studded_winter"],
        speed_kmh=[10.0, 20.0, 30.0, 40.0],
    )
    v = {k: rng.choice(values).item() for k, values in choices.items()}
    return v | dict(traction_device="none", transmission="automatic")


def _f(x):
    return None if x is None or not isfinite(float(x)) else round(float(x), 4)


def _rate(k):
    return {"clearance": "clearance_exposure_rate", "no_finite_stop": "no_finite_stop_rate"}.get(
        k, k + "_exceedance_rate"
    )
