"""Phase 13.9: the app's surface with and without plowing and salting against Vermont road sensors.

    sensors   surface class and temperature at every winter hour with a surface code
    roads     recorded state highways driven at random such hours: the simulator's result on the
              reconstructed surface against that on the dry or wet surface the sensor reports

Uses the observations of scripts/surface/external_validation_10c4c.py and the recordings of
scripts/benchmarks/route_performance.py. Each step takes under a minute. Results in
docs/treated_roads_13_9.md.
"""

import argparse
import itertools
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd
import surface_water_10c5b as study

from slopeaware.experimental import direct
from slopeaware.experimental import route_simulation as rs
from slopeaware.research import pavement_protocol
from slopeaware.surface import pavement_v2, treated
from slopeaware.surface.reconstruction import TRAINING
from slopeaware.surface.state import SurfaceState

sys.path.append(str(Path(__file__).resolve().parents[1] / "benchmarks"))
import route_performance  # noqa: E402

PARTS = ("development", "calibration")
HISTORY_H = 72  # as in pipeline.weather
METHODS = ("none", "plowed", "salted")
ROUTES = ("mountain_12", "hills_42")  # Vermont state highways, up to 11 % and 9 %
VEHICLE = dict(vehicle_type="suv", drivetrain="awd", traction_device="none",
               transmission="automatic", speed_kmh=50)  # fmt: skip
TIRES = ("all_season", "winter")
STORES = ("snow", "water", "ice")


def treated_days(pair):
    """Every day of one station and winter from its own 72 h of weather, as the app would."""
    f = study.forcing(False)[pair]
    days = pavement_protocol.days_of(pair[1])
    hourly = pd.DataFrame(
        dict(source="era5", temperature_c=f.air_c, dew_point_c=f.dew_c, wind_speed_mps=f.wind,
             cloud_cover_pct=100 * f.cloud, shortwave_radiation_w_m2=f.solar,
             snowfall_cm=0.7 * f.snow_mm, rain_mm=f.rain_mm, precipitation_mm=np.nan),
        index=f.index,
    )  # fmt: skip
    first = f.index.get_indexer(days - pd.Timedelta(hours=HISTORY_H))
    weather = [hourly.iloc[i : i + HISTORY_H + 25] for i in first]
    elevation = study.observations.stations()[pair[0]]["z"]
    values = treated.simulate(weather, np.full(len(days), elevation), HISTORY_H)
    values = values[:, HISTORY_H + 1 :].reshape(len(days), len(treated.SALT_G_M2), 24, -1)
    out = pd.DataFrame({"site": pair[0], "winter": pair[1], "time_utc": np.concatenate(
        [w.index[HISTORY_H + 1 :] for w in weather])})  # fmt: skip
    for n, method in enumerate(treated.SALT_G_M2):
        by = values[:, n].reshape(len(out), -1).T
        out = out.assign(**{f"{method}:{k}": x for k, x in zip(("pred", *STORES), by)})
    return out


def table(part):
    """Observed hours with the states of every method. "none" is the single-layer model."""
    t, pairs = study.table(part)
    pairs = [p for p in pairs if p[0].startswith("VT")]
    with ProcessPoolExecutor() as pool:
        new = pd.concat(pool.map(treated_days, pairs))
    old = study.run(pairs, pavement_v2.PRODUCTION, store_h=48, history_h=0)
    t = study.attach(t, "none", old).merge(new, on=["site", "winter", "time_utc"], how="left")
    return t[t.surface.isin(["bare_dry", "bare_liquid", "frozen"])].dropna(subset=["none:pred"])


def sensors(_):
    columns = ["false_frozen_rate", "frozen_recall", "frozen_ba", "wet_ba"]
    for part in PARTS:
        t = table(part)
        s = study.score_surface(t, METHODS, "none").set_index("method")
        seen = t.dropna(subset=["pave_obs"])
        s["mae_c"] = [(seen[f"{m}:pred"] - seen.pave_obs).abs().mean() for m in METHODS]
        change = [f"d_false_frozen_rate{x}" for x in ("", "_lo", "_hi")]
        frozen = (t.surface == "frozen").mean()
        print(f"\n## {part}: {len(t)} hours, {frozen:.1%} frozen\n")
        print(s[[*columns, "mae_c", *change]].round(3).to_string())


@cache
def roads_driven():
    out = []
    for name, tire in itertools.product(ROUTES, TIRES):
        with tempfile.TemporaryDirectory() as folder:
            client, meta = route_performance.replay(name, folder)
            got, _ = route_performance.analyse(client, meta, folder, None)
        request = {"vehicles": [VEHICLE | {"tire_type": tire}],
                   "surface": {"mode": "reconstructed", "scenario": "none"}}  # fmt: skip
        tasks = rs.tasks(got["model_inputs"], got["sections"]["distance_m"], request)
        out.append((name, tire, [p for w, p in tasks if set(w["materials"]) == {"asphalt"}]))
    return out


def driven(hour):
    """The share of cases over a limit by route, tire and surface at one observed hour."""
    t = hour["time_utc"]

    def state(temperature, snow, water, ice):
        return SurfaceState(t, temperature, snow, 0.0, water, ice, parameters=TRAINING)

    states = {
        m: state(hour[f"{m}:pred"], *(max(hour[f"{m}:{k}"], 0) for k in STORES)) for m in METHODS
    }
    if hour["surface"] != "frozen":
        states["sensor"] = state(hour["pave_obs"], 0, float(hour["surface"] == "bare_liquid"), 0)
    rows = []
    for (name, tire, payloads), (method, state) in itertools.product(
        roads_driven(), states.items()
    ):
        outs = []
        for vehicle, road, profile, surface, _, _, *rest in payloads:
            uniform = {i.start_distance_m: state for i in surface.intervals}
            outs.append(({}, direct.window((vehicle, road, profile, surface, uniform, t, *rest))))
        found = {"rate": rs._route(outs)["route"]["rate"], "length": rs._length(outs)["share"]}
        rows.append(found | {"block": hour["block"], "surface": hour["surface"], "route": name,
                             "tire": tire, "method": method})  # fmt: skip
    return rows


def roads(hours):
    t = pd.concat([table(p) for p in PARTS]).dropna(subset=["pave_obs"])
    picked = [t[t.surface == s].sample(hours, random_state=0) for s in t.surface.unique()]
    with ProcessPoolExecutor() as pool:
        found = pool.map(driven, pd.concat(picked).to_dict("records"), chunksize=4)
        r = pd.DataFrame(itertools.chain.from_iterable(found))
    for (surface, tire), g in r.groupby(["surface", "tire"]):
        print(f"\n## sensor {surface}, {tire} tires")
        wide = g.pivot_table(index=["block", g.groupby("method").cumcount()], columns="method",
                             values=["rate", "length"])  # fmt: skip
        for method in wide["rate"]:
            x = wide["rate"][method].dropna()
            mean, low, high = pavement_protocol.Boot(x.index.get_level_values("block")).mean(x)
            length = wide["length"][method].mean()
            print(f"{method:7s} any limit {mean:.2f} [{low:.2f}, {high:.2f}]  length {length:.3f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("sensors", "roads"))
    parser.add_argument("--hours", type=int, default=90, help="hours per reported surface")
    args = parser.parse_args()
    globals()[args.step](args.hours)
