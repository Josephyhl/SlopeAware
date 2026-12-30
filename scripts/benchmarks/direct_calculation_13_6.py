"""Phase 13.6: the calculated phys-exp2 results of the app against random trials.

    python scripts/benchmarks/direct_calculation_13_6.py windows   # the cases of the ice audit
    python scripts/benchmarks/direct_calculation_13_6.py manual    # every surface a user can choose
    python scripts/benchmarks/direct_calculation_13_6.py lights    # windows with traffic lights
    python scripts/benchmarks/direct_calculation_13_6.py routes    # whole recorded routes

Uses the cases and replays that scripts/benchmarks/ice_discrepancy_13_3.py stores. Each step takes
about a minute. Results: docs/direct_calculation_13_6.md.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import compress, product
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.experimental import route_simulation as rs
from slopeaware.research import window_trials
from slopeaware.research.window_trials import random_vehicle

ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / "data/experiments/ice_discrepancy_13_3"
SNOW = [(d, rho) for d in (5, 10, 20, 30, 40) for rho in (80, 125, 200, 300)]
MANUAL = [{"condition": c} for c in rs.CONDITIONS if c != "fresh_snow"]
MANUAL += [{"condition": "fresh_snow", "depth_cm": d, "density_kg_m3": rho} for d, rho in SNOW]


def payload(ph, v, lights=(), surface=None, seed=0):
    """What `route_simulation.tasks` would pass on; `surface` is a manual one."""
    states, density = ph.states, rs.DENSITY["typical"]
    if surface:
        state = rs.manual_state(surface, ph.end)
        states = {i.start_distance_m: state for i in ph.surface.intervals}
        density = rs.density_of(surface | {"mode": "manual"})
    road = (ph.geometry, ph.profile, ph.surface, states, ph.end)
    return v, *road, density, lights or (), seed


def compared(task):
    """One window by both methods; the trials for every (payload, seed)."""
    p, trials, runs = task
    return rs.run_safe(p), [window_trials.run(*r, trials) for r in runs]


def results(outs):
    """The mean results of `outs`, or none if one of them has no result."""
    if any(o.get("quality", "eligible") != "eligible" for o in outs):
        return {}
    rows = [o["rates"] | {"exceeded_m": o["exceeded_m"]} for o in outs]
    return pd.DataFrame(rows, dtype=float).mean(skipna=False).to_dict()


def report(name, tasks, workers, by=None):
    """Errors of every limit over single windows."""
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(compared, tasks, chunksize=4))
    mine = pd.DataFrame([results([m]) for m, _ in done])
    truth = pd.DataFrame([results(runs) for _, runs in done])[mine.columns]
    error = (mine - truth).abs()
    table = error.describe().T[["count", "mean", "max"]]
    trials, seeds = done[0][1][0]["n"], len(done[0][1])
    rates = truth.drop(columns="exceeded_m")
    table["random error"] = (0.8 * np.sqrt(rates * (1 - rates) / trials / seeds)).mean()
    print(f"\n## {name}\n\n{table.round(4).to_string()}")
    both = pd.crosstab(truth.route.notna(), mine.route.notna())
    print(f"\nhas a result by trials (rows) and by calculation (columns)\n{both}")
    if by is not None:
        print(f"\n{error.route.groupby(by, sort=False).agg(['count', 'mean', 'max']).round(4)}")
    ms = np.median([1000 * m["elapsed_s"] for m, _ in done])
    old = np.median([1000 * r["elapsed_s"] for _, runs in done for r in runs])
    print(f"\nmedian time {ms:.1f} ms, {old:.0f} ms with {trials} trials")


def windows(workers):
    cases = pd.read_pickle(AUDIT / "cases.pkl")[::7]
    cases = [c for c in cases if not c["info"].get("signal_positions_m")]
    tasks = [(payload(c["ph"], c["vehicle"]), c["seed"]) for c in cases]
    report("windows", [(p, 2000, [(p, seed)]) for p, seed in tasks], workers)


def recorded():
    """The recorded routes as (weather, windows)."""
    replays = pd.read_pickle(AUDIT / "replays.pkl")
    return [(view, wins) for _, _, views in replays for view, wins in views.items()]


def manual(workers):
    rng, wins = np.random.default_rng(1), [ph for _, wins in recorded() for _, ph in wins]
    tasks, names = [], []
    for surface in MANUAL:
        for i in rng.choice(len(wins), 45, replace=False):
            p = payload(wins[i], random_vehicle(rng), surface=surface)
            tasks.append((p, 2000, [(p, len(tasks))]))
            names.append(" ".join(str(x) for x in surface.values()))
    report("manual surfaces", tasks, workers, names)


def lights(workers):
    """The trials are run for every combination of red lights, up to five of them."""
    rng, tasks = np.random.default_rng(2), []
    for _, wins in recorded():
        for w, ph in wins:
            found = w.info.get("signal_positions_m") or ()
            if not 0 < len(found) <= 5:
                continue
            p, runs = payload(ph, random_vehicle(rng), found, seed=len(tasks)), []
            for red in product((False, True), repeat=len(found)):
                stops = {*(ph.surface.stop_locations_m or ()), *compress(found, red)}
                ground = replace(ph.surface, stop_locations_m=tuple(sorted(stops)))
                runs.append(
                    (payload(replace(ph, surface=ground), p[0]), 100 * len(tasks) + len(runs))
                )
            tasks.append((p, 500, runs))
    report("windows with lights", tasks, workers)


def routes(workers):
    """A trial of a route exceeds a limit if any window does. Without traffic lights."""
    rng, tasks, spans = np.random.default_rng(3), [], []
    for _, wins in recorded():
        for v in (random_vehicle(rng), random_vehicle(rng), random_vehicle(rng)):
            some = wins[:: 1 + len(wins) // 60]  # of the longest routes only every few windows
            spans.append(slice(len(tasks), len(tasks) + len(some)))
            tasks += [(p := payload(ph, v), 2000, [(p, len(spans))]) for _, ph in some]
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(compared, tasks, chunksize=4))
    found = []
    for span in spans:
        some = [x for x in done[span] if rs.summarize(x[0]) is None and results(x[1])]
        if some:
            bits = [np.unpackbits(r["bits"]["route"], axis=1, count=r["n"]) for _, [r] in some]
            _, unknown, hit = np.any(bits, axis=0)
            mine = rs._route([(None, m) for m, _ in some])["route"]["rate"]
            found.append((mine, hit.sum() / (hit | ~unknown).sum()))
    found = pd.DataFrame(found, columns=["mine", "truth"])
    error = (found.mine - found.truth).abs()
    print(f"\n## whole routes\n\n{error.describe().round(4)}")
    print(f"neither 0 nor 1: {found.truth.between(0.01, 0.99).sum()}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("step", choices=("windows", "manual", "lights", "routes"))
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    globals()[args.step](args.workers)


if __name__ == "__main__":
    main()
