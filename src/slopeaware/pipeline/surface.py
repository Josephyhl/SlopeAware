"""Surface reconstruction per weather unit with the Phase 9F model (no new physics)."""

from concurrent.futures import Executor

import numpy as np
import pandas as pd

from ..surface import reconstruction as rc
from .model import model_states


def _unit_runs(om, nws, valid, hours, events, departure):
    """Scenario runs for one unit: Open-Meteo throughout, and NWS for hours after `valid`.

    Also the frozen model's surface states at the departure hour, per provider.
    """
    start, end = hours[0], hours[-1]
    om = om.assign(source="open_meteo")
    forcings = {"open_meteo": rc.forcing(om)}
    future = nws.index > valid
    if future.any() and nws.loc[future, "temperature_c"].notna().any():
        mixed = pd.concat([om.loc[~future], nws.loc[future].assign(source="nws")])
        forcings["nws"] = rc.forcing(mixed, solar=om.shortwave_radiation_w_m2)
    out, model = {}, {}
    for provider, f in forcings.items():
        model[provider] = model_states(f, departure, events)
        runs = rc.scenarios(f, start, end)
        if events is not None and len(events):
            runs["custom"] = rc.custom(f, start, end, events)
        for frame in runs.values():
            # pandas copies the attributes with every column read, and the states are in them
            frame.attrs = {}
        rc.mask_spin_up(runs.values(), start)
        out[provider] = {k: rc.run_json(fr) for k, fr in runs.items()}
    # Without an NWS forecast both choices show the Open-Meteo runs; the fixture says so.
    out.setdefault("nws", out["open_meteo"])
    model.setdefault("nws", model["open_meteo"])
    return out, model


def surface(ctx, frames, points, road_rows, valid, events, departure, pool: Executor | None = None):
    d = points.distance_m
    samples = [info for info, _, _ in frames]
    unit_of, keys = rc.units(samples)
    route_unit, _ = rc.assign(d, samples, unit_of)
    first = {u: unit_of.index(u) for u in range(len(keys))}
    hours = frames[0][1].index
    departure = pd.Timestamp(departure).floor("h")
    jobs = {
        u: (frames[i][1], frames[i][2], valid, hours, events, departure) for u, i in first.items()
    }
    runs, model = {}, {}
    if pool is None:
        for n, (u, args) in enumerate(jobs.items(), 1):
            ctx.check()
            runs[u], model[u] = _unit_runs(*args)
            ctx.progress("surface", n / len(jobs))
    else:
        futures = {u: pool.submit(_unit_runs, *args) for u, args in jobs.items()}
        for n, (u, fut) in enumerate(futures.items(), 1):
            if ctx.cancelled():
                for f in futures.values():
                    f.cancel()
                ctx.check()
            runs[u], model[u] = fut.result()
            ctx.progress("surface", n / len(jobs))

    cuts = sorted(
        {r["start_m"] for r in road_rows}
        | {r["end_m"] for r in road_rows}
        | set(d[np.flatnonzero(np.diff(route_unit)) + 1])
        | {float(d[-1])}
    )
    bridge_at = [(r["start_m"], r["end_m"]) for r in road_rows if r["bridge"]]
    intervals = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        mid = (a + b) / 2
        intervals.append(
            {
                "startM": float(a),
                "endM": float(b),
                "unit": int(route_unit[min(np.searchsorted(d, mid), len(d) - 1)]),
                "bridge": any(s <= mid < e for s, e in bridge_at),
            }
        )
    custom = []
    if events is not None:
        for r in events.itertuples():
            custom.append(
                {
                    "timeUtc": r.time_utc.isoformat(),
                    "action": r.action,
                    "source": r.source,
                    "note": "" if pd.isna(r.note) else str(r.note),
                }
            )
    fixture = {
        "validTimeUtc": valid.isoformat(),
        "hours": [h.isoformat() for h in hours],
        "minHistoryHours": rc.MIN_HISTORY_H,
        "plowHours": list(rc.PLOW_HOURS),
        "customEvents": custom,
        "conditions": list(rc.CONDITIONS),
        "units": [
            {
                "id": u,
                "openMeteoCell": samples[i]["open_meteo_cell"],
                "nwsGrid": samples[i]["nws_grid"],
                "openMeteoElevationM": samples[i]["open_meteo_grid_elevation_m"],
                "nwsElevationM": samples[i]["nws_grid_elevation_m"],
                "samples": [s["label"] for s, k in zip(samples, unit_of) if k == u],
                "nwsForecast": runs[u]["nws"] is not runs[u]["open_meteo"],
            }
            for u, i in first.items()
        ],
        "intervals": intervals,
        "runs": {str(u): r for u, r in runs.items()},
        "sensitivity": [],
        "events": [],
        "readiness": None,
        "audit": None,
        "temperatureRmseC": None,
        "snowfallFactors": None,
    }
    inputs = {"unit_at": route_unit, "units": model, "departure": departure}
    return fixture, {"units": len(keys), "hours": len(hours)}, inputs
