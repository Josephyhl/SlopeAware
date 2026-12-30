"""Versioned integrated-physics dataset generator (Phase 10C.6D). Experimental, not production.

Rows come from the production expandable plan (`make_plan_expandable`) of the base config, so a
row of this generator and of the base dataset share road, weather, vehicle and seeds. Then:

1. optional deterministic subset (pilots): quotas per (road stratum, environment stratum) cell,
   priority road strata first; each kept row carries `pilot_weight` = cell size / kept;
2. weather screening as in production, reusing screening caches (identical rows, identical
   decisions);
3. `signal_positions` per row: real windows from the recovered OSM sidecar (keyed by geometry
   hash, since window ids repeat across window folders), synthetic roads and windows without
   signals none;
4. optional copies of paved rows in icy weather with chains or socks (`devices_on_ice`), which the
   base plan only draws in snowy weather;
5. `integrated.run_one` per row in a process pool, checkpointed per batch (fingerprinted,
   checksummed, resumable), then the production table writer.

Only train and validation rows exist in the base plan; no test split is created or read.
"""

import json
import time
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from ..experimental import integrated
from .checkpoint import atomic, now, save_batch
from .configuration import digest
from .generation import peak_mib
from .pipeline import git, pool
from .sampling import seed
from .v2 import MemorySampler, scan, write
from .v2_plan import THIN, make_plan_expandable
from .v2_screening import screen_rows
from .v2_windows import load_windows

VERSION = "igen-1"
KEYS = {
    "base", "physics", "snow_traction", "generator", "output_dir", "feature_version",
    "signal_positions", "screening_cache", "subset", "train", "validation", "batch_size",
    "description", "status", "devices_on_ice", "tier_train",
}  # fmt: skip
COPIED = ("train", "validation", "batch_size", "subset", "devices_on_ice")
EXTRA_META = (
    *integrated.NAMES,
    "physics",
    "snow_density_class",
    "snow_density_kg_m3",
    "active_signal_stops",
    "mapped_distance_ratio",
    "mapped_kinds",
)


def load(path, root=None):
    """The base config under the spec's physics, with the generator's own keys."""
    path = Path(path)
    root = Path(root) if root else path.resolve().parents[2]
    spec = json.loads(path.read_text())
    if set(spec) - KEYS or spec.get("generator") != VERSION or "output_dir" not in spec:
        raise ValueError(f"Generator spec needs generator={VERSION!r} and output_dir")
    core = {k: spec[k] for k in ("base", "physics", "snow_traction") if k in spec}
    cfg = integrated.compose(core, root)
    sidecar = root / spec["signal_positions"] if spec.get("signal_positions") else None
    cfg |= {k: spec[k] for k in COPIED if k in spec}
    if more := spec.get("tier_train"):
        cfg["tiers"] = [t | dict(train=more.get(t["name"], t["train"])) for t in cfg["tiers"]]
    return cfg | dict(
        output_dir=str(root / spec["output_dir"]),
        feature_version=spec.get("feature_version", cfg.get("feature_version")),
        generator=VERSION,
        reuse=[],
        screening_cache=[str(root / f) for f in spec.get("screening_cache", ())],
        signal_positions=str(sidecar) if sidecar else None,
        signal_hash=digest(sidecar.read_text()) if sidecar else None,
    )


def key(cfg):
    """Fingerprint of everything that defines a row (not paths or batch size)."""
    skip = {"output_dir", "reuse", "batch_size", "retry_failed", "screening_cache"}
    skip |= {"signal_positions"}  # its content is in signal_hash
    return digest({k: v for k, v in cfg.items() if k not in skip})


def subset(plan, spec):
    """Deterministic stratified pilot subset with representativeness weights."""
    rng = np.random.default_rng(seed(int(spec["seed"]), 0, 120))
    cells = {}
    for r in plan:
        cells.setdefault((r["road_stratum"], r["env_stratum"]), []).append(r)
    out = []
    for cell in sorted(cells):
        rows = sorted(cells[cell], key=lambda r: r["scenario_id"])
        k = spec["per_priority"] if cell[0] in spec["priority"] else spec["per_other"]
        take = sorted(rng.choice(len(rows), min(k, len(rows)), replace=False))
        out += [rows[i] | dict(pilot_weight=len(rows) / len(take)) for i in take]
    return out


def devices_on_ice(plan):
    """The paved rows in weather that covers a road with ice, again with chains or socks on
    all-season tires. Road, weather, seeds and split stay those of the original."""
    rows = [
        r for r in plan
        if r["material"] == "asphalt" and r["weather_family"] in THIN
        and r["traction_device"] == "none"
    ]  # fmt: skip
    out = []
    for n, r in enumerate(rows):
        device = ("snow_chains", "snow_socks")[n % 2]
        kit = (r["vehicle_type"], r["drivetrain"], "all_season", device, r["transmission"])
        out.append(r | dict(scenario_id=f"{r['scenario_id']}-{device}", tire_type="all_season",
                            traction_device=device, vehicle_id="-".join(kit)))  # fmt: skip
    return out


def _signals(plan, path):
    found = json.loads(Path(path).read_text()) if path else {}
    out = []
    for r in plan:
        if r["source"] != "real":
            pos = []
        else:
            pos = found.get(r["geometry_hash"], [])
        out.append(r | dict(signal_positions=None if pos is None else json.dumps(pos)))
    return out


def build_plan(cfg, folder, workers):
    windows = load_windows([Path(f) for f in cfg["real_folders"]], cfg.get("subregions", False))
    tiers = [
        [
            w | dict(id=f"{tier['name']}-{w['id']}")
            for w in load_windows([Path(f) for f in tier["real_folders"]], True)
        ]
        for tier in cfg.get("tiers", ())
    ]
    plan, roads = make_plan_expandable(cfg, windows, tiers)
    if cfg.get("subset"):
        picked = subset(plan, cfg["subset"])
        weights = {r["scenario_id"]: r.pop("pilot_weight") for r in picked}
        plan = picked
    if cfg.get("screening"):
        folder.mkdir(parents=True, exist_ok=True)
        plan = screen_rows(cfg | {"reuse": cfg["screening_cache"]}, plan, roads, folder, workers)
    if cfg.get("subset"):
        plan = [r | dict(pilot_weight=weights[r["scenario_id"]]) for r in plan]
    if cfg.get("devices_on_ice"):
        plan += devices_on_ice(plan)
    plan = _signals(plan, cfg.get("signal_positions"))
    keep = {r["road_id"] for r in plan}
    return plan, {k: v for k, v in roads.items() if k in keep}


def worker(task):
    cfg, rows, road = task
    results = []
    for row in rows:
        start = perf_counter()
        try:
            result = integrated.run_one(cfg, row, road)
        except Exception as exc:
            result = dict(
                features={},
                targets={},
                metadata=dict(quality="failed"),
                diagnostics=dict(error=f"{type(exc).__name__}: {exc}"),
            )
        result.update(scenario_id=row["scenario_id"])
        result["diagnostics"].update(elapsed_s=perf_counter() - start, worker_peak_mib=peak_mib())
        results.append(result)
    return results


def execute(cfg, rows, roads, executor):
    groups = {}
    for r in rows:
        groups.setdefault(r["road_id"], []).append(r)
    tasks = [(cfg, g, roads[k]) for k, g in groups.items()]
    chunks = map(worker, tasks) if executor is None else executor.map(worker, tasks)
    return [x for chunk in chunks for x in chunk]


def generate(cfg, workers=6):
    """Build (or resume) the dataset in cfg["output_dir"]; returns run statistics."""
    start = time.perf_counter()
    folder = Path(cfg["output_dir"])
    fp = key(cfg)
    if (folder / "manifest.json").exists():
        if json.loads((folder / "manifest.json").read_text())["fingerprint"] != fp:
            raise ValueError("Configuration changed; use a new output folder")
    plan, roads = build_plan(cfg, folder, workers)
    planned_s = time.perf_counter() - start
    ids = {r["scenario_id"] for r in plan}
    if len(ids) != len(plan) or any(r["split"] not in ("train", "validation") for r in plan):
        raise ValueError("Nonunique scenario or unexpected split")
    if not (folder / "manifest.json").exists():
        atomic(folder / "config.json", cfg)
        atomic(folder / "scenario_manifest.csv", pd.DataFrame(plan))
        record = dict(
            created=now(), fingerprint=fp, plan_hash=digest(plan), generator=VERSION,
            commit=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain")),
        )  # fmt: skip
        atomic(folder / "manifest.json", record)
    elif json.loads((folder / "manifest.json").read_text())["plan_hash"] != digest(plan):
        raise ValueError("Plan is not reproducible from the configuration")
    where, _, bad = scan(folder, fp, ids)
    todo = [r for r in plan if r["scenario_id"] not in where or where[r["scenario_id"]][1]]
    print(f"{len(where)} recovered, {len(todo)} to run, {len(bad)} bad batches", flush=True)
    batch, done = cfg["batch_size"], 0
    mc_start = time.perf_counter()
    with MemorySampler() as mem, pool(workers) as executor:
        for i in range(0, len(todo), batch):
            part = execute(cfg, todo[i : i + batch], roads, executor)
            save_batch(folder, fp, part)
            done += len(part)
            elapsed = time.perf_counter() - mc_start
            print(f"{len(where) + done}/{len(plan)} {elapsed:.0f}s ETA "
                  f"{(len(todo) - done) * elapsed / done:.0f}s peak {mem.peak_mib:.0f} MiB",
                  flush=True)  # fmt: skip
        mc_s = time.perf_counter() - mc_start
        write_start = time.perf_counter()
        write(folder, fp, plan, cfg, EXTRA_META)
        write_s = time.perf_counter() - write_start
    perf = dict(
        workers=workers, computed=done, rows=len(plan), seconds=time.perf_counter() - start,
        plan_seconds=planned_s, monte_carlo_seconds=mc_s, write_seconds=write_s,
        per_second=done / mc_s if done else None, peak_tree_mib=mem.peak_mib,
        parent_peak_mib=peak_mib(), trials=cfg["samples"],
    )  # fmt: skip
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest.setdefault("runs", []).append(perf | dict(finished=now()))
    atomic(folder / "manifest.json", manifest)
    return perf
