"""Reject weather and patch draws whose surface misses the target, before any Monte Carlo trial."""

import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..surface.local import local_features
from .checkpoint import atomic, read
from .configuration import digest
from .generation import prepare_features
from .pipeline import pool
from .sampling import choose, seed
from .v2_plan import environment

SCREENED = ("partial_ice", "thin_ice", "icy_climb", "local_ice", "partial_snow", "deep_snow")


def check(stratum, f, loc):
    """Why the reconstructed surface misses the stratum's target; empty when it meets it."""
    icy, snow = f["estimated_icy_ratio"], f["estimated_snow_covered_ratio"]
    if stratum in ("partial_ice", "thin_ice", "icy_climb", "local_ice") and not icy > 0:
        return "no ice"
    if stratum == "partial_ice":
        return "ice under 1%" if icy < 0.01 else "ice over 50%" if icy > 0.5 else ""
    if stratum == "thin_ice":
        if not loc["icy_max_surface_temperature_c"] >= -1:
            return "ice colder than -1 C"
        return "ice thicker than 1 mm" if f["estimated_ice_thickness_mm"] / icy > 1 else ""
    if stratum == "icy_climb":
        return "" if 4 <= loc["max_uphill_grade_on_ice_pct"] <= 12 else "icy climb outside 4-12%"
    if stratum == "local_ice":
        return "icy run over 100 m" if loc["max_icy_run_m"] > 100 else ""
    if stratum == "deep_snow":
        return "" if f["estimated_snow_depth_cm"] >= 8 else "snow under 8 cm"
    if stratum == "partial_snow":
        if not 0 < snow < 1:
            return "snow not partial"
        steep = loc["max_downhill_grade_on_snow_pct"] >= 4
        curved = f["max_curvature_on_snow_per_m"] >= 1 / 150
        return "" if steep or curved else "no snow on a descent or curve"
    return ""


def redraw(cfg, row, road, attempt):
    """A new weather and patch draw for one configuration; vehicle and road are unchanged."""
    s = seed(row["simulation_seed"], attempt, 91)
    out = environment(cfg, s, row["env_stratum"], road, row["length_m"], cfg["weights"])
    if out.get("patch_mechanism") == "maintenance":
        w = cfg["weights"]["maintenance"]
        options = set(w) - {"unknown", row["maintenance"]}
        out["patch_maintenance"] = choose(w, np.random.default_rng(seed(s, 0, 3)), options)
    return out | dict(weather_seed=seed(row["simulation_seed"], attempt, 92))


def screen_task(task):
    cfg, rows, road = task
    limit = cfg["screening"]["max_attempts"]
    out = []
    for row in rows:
        log, chosen, change = [], None, {}
        for a in range(limit):
            new = {} if a == 0 else redraw(cfg, row, road, a)
            r = row | new
            try:
                f, _, surface, states, _, _ = prepare_features(cfg, r, road)
                loc = local_features(surface, road[1], road[0], states)
                reason = check(row["env_stratum"], f, loc)
            except Exception as exc:
                f, loc, reason = {}, {}, f"error: {type(exc).__name__}"
            log.append(
                dict(
                    scenario_id=row["scenario_id"],
                    stratum=row["env_stratum"],
                    attempt=a,
                    accepted=not reason,
                    reason=reason,
                    weather_family=r["weather_family"],
                    icy_ratio=f.get("estimated_icy_ratio"),
                    snow_ratio=f.get("estimated_snow_covered_ratio"),
                    surface_temperature_c=f.get("estimated_surface_temperature_c"),
                    uphill_grade_on_ice_pct=loc.get("max_uphill_grade_on_ice_pct"),
                )
            )
            if not reason:
                chosen, change = a, new
                break
        status = "accepted" if chosen is not None else "exhausted"
        out.append(dict(scenario_id=row["scenario_id"], change=change, status=status, log=log))
    return out


def screen(cfg, plan, roads, folder, workers):
    """Reject weather and patch draws whose reconstructed surface misses the target, before any
    Monte Carlo trial runs. Exhausted rows keep their first draw and are flagged."""
    if cfg.get("expandable"):
        return screen_rows(cfg, plan, roads, folder, workers)
    path = folder / "screening.json"
    key = digest(plan)
    if path.exists() and read(path)["plan_hash"] == key:
        decisions = read(path)["decisions"]
    else:
        todo = [r for r in plan if r["env_stratum"] in SCREENED]
        start = time.perf_counter()
        with pool(workers) as executor:
            decisions = execute_tasks(screen_task, cfg, todo, roads, executor)
        log = pd.DataFrame([e for d in decisions for e in d.pop("log")])
        atomic(folder / "screening.csv", log)
        seconds = time.perf_counter() - start
        atomic(path, dict(plan_hash=key, seconds=seconds, decisions=decisions))
    by_id = {d["scenario_id"]: d for d in decisions}
    out = []
    for r in plan:
        d = by_id.get(r["scenario_id"])
        status = d["status"] if d else "not screened"
        out.append(r | (d["change"] if d else {}) | dict(screen_status=status))
    return out


def screen_rows(cfg, plan, roads, folder, workers):
    """Screening cached per configuration, so an expanded plan screens only its new rows."""
    folders = [*map(Path, cfg.get("reuse", ())), folder]
    cache, logs = {}, []
    for f in folders:
        if (f / "screening_rows.json").exists():
            cache |= read(f / "screening_rows.json")
            logs.append(pd.read_csv(f / "screening.csv"))
    keys = {r["scenario_id"]: digest(r) for r in plan if r["env_stratum"] in SCREENED}
    todo = [r for r in plan if keys.get(r["scenario_id"]) not in (None, *cache)]
    if todo:
        start = time.perf_counter()
        with pool(workers) as executor:
            decisions = execute_tasks(screen_task, cfg, todo, roads, executor)
        logs.append(pd.DataFrame([e for d in decisions for e in d.pop("log")]))
        cache |= {keys[d["scenario_id"]]: d for d in decisions}
        atomic(folder / "screening.csv", pd.concat(logs).drop_duplicates())
        atomic(folder / "screening_rows.json", cache)
        print(f"screened {len(todo)} in {time.perf_counter() - start:.0f}s", flush=True)
    out = []
    for r in plan:
        d = cache.get(keys.get(r["scenario_id"]))
        status = d["status"] if d else "not screened"
        out.append(r | (d["change"] if d else {}) | dict(screen_status=status))
    return out


def execute_tasks(fn, cfg, rows, roads, executor):
    groups = {}
    for r in rows:
        groups.setdefault(r["road_id"], []).append(r)
    tasks = [(cfg, g, roads[k]) for k, g in groups.items()]
    chunks = map(fn, tasks) if executor is None else executor.map(fn, tasks, chunksize=4)
    return [x for chunk in chunks for x in chunk]
