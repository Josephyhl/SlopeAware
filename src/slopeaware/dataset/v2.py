"""Dataset V2 pilot: targeted synthetic roads and real OSM/3DEP road windows, one plan.

Each road gets a terrain stratum and each configuration an environment stratum, aimed at the
gaps found in Phase 10C.1 (thin and partial ice near freezing, icy 4–12% climbs, stop-free
roads, junction turns, gravel). Labels come from the unchanged simulator; unsupported
materials stay unresolved.
"""

import json
import subprocess
import threading
import time
from pathlib import Path

import pandas as pd

from ..surface.local import LOCAL
from ..vehicle.speed_profile import VERSION as SPEED_VERSION
from .checkpoint import atomic, clean, now, read, save_batch
from .configuration import digest
from .features import schema
from .generation import TARGETS, peak_mib
from .kinematics import GEOMETRY, KINEMATIC
from .pipeline import execute, pool
from .v2_plan import (
    make_plan_expandable,
    make_plan_v2,
)
from .v2_screening import screen
from .v2_windows import load_real, load_windows


class MemorySampler:
    """Peak resident memory of this process and its workers, sampled with ps."""

    def __init__(self, interval=0.5):
        self.interval, self.peak_mib, self._stop = interval, 0.0, threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _tree(self):
        import os

        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss="], capture_output=True, text=True)
        rows = [tuple(map(int, line.split())) for line in out.stdout.splitlines() if line.strip()]
        children, rss = {}, {}
        for pid, ppid, kb in rows:
            children.setdefault(ppid, []).append(pid)
            rss[pid] = kb
        total, todo = 0, [os.getpid()]
        while todo:
            p = todo.pop()
            total += rss.get(p, 0)
            todo += children.get(p, [])
        return total / 1024

    def _run(self):
        while not self._stop.is_set():
            self.peak_mib = max(self.peak_mib, self._tree())
            time.sleep(self.interval)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()


def generate_v2(cfg, real_folder, workers=6):
    start = time.perf_counter()
    folder = Path(cfg["output_dir"])
    if cfg.get("speed_profile_version", SPEED_VERSION) != SPEED_VERSION:
        raise ValueError(f"Speed profile {cfg['speed_profile_version']} is not {SPEED_VERSION}")
    folders = [real_folder] if isinstance(real_folder, (str, Path)) else real_folder
    reuse = [Path(f) for f in cfg.get("reuse", ())]
    if cfg.get("expandable"):
        windows = load_windows(folders, cfg.get("subregions", False))
        # Tier builds reuse the base cell grid, so their window ids need the tier prefix.
        tiers = [
            [
                w | dict(id=f"{tier['name']}-{w['id']}")
                for w in load_windows([Path(f) for f in tier["real_folders"]], True)
            ]
            for tier in cfg.get("tiers", ())
        ]
        plan, roads = make_plan_expandable(cfg, windows, tiers)
    else:
        windows = load_real(
            folders, cfg["real_configurations"], cfg["seed"], cfg.get("subregions", False)
        )
        plan, roads = make_plan_v2(cfg, windows)
    if cfg.get("screening"):
        folder.mkdir(parents=True, exist_ok=True)
        plan = screen(cfg, plan, roads, folder, workers)
    screened_s = time.perf_counter() - start
    frame = pd.DataFrame(plan)
    key = spec_key(cfg) if cfg.get("expandable") else digest([cfg, digest(plan)])
    ids = set(frame.scenario_id)
    if len(ids) != len(plan):
        raise ValueError("Nonunique scenario")
    if (folder / "manifest.json").exists():
        if json.loads((folder / "manifest.json").read_text())["fingerprint"] != key:
            raise ValueError("Plan changed; use a new output folder")
    else:
        atomic(folder / "config.json", cfg)
        atomic(folder / "scenario_manifest.csv", frame)
        record = dict(created=now(), fingerprint=key, plan_hash=digest(plan))
        atomic(folder / "manifest.json", record)
    del frame
    where, _, bad = scan(folder, key, ids, reuse)
    retry = cfg.get("retry_failed", False)
    todo = [
        r for r in plan if r["scenario_id"] not in where or (retry and where[r["scenario_id"]][1])
    ]
    print(f"{len(where)} recovered, {len(todo)} to run, {len(bad)} bad batches", flush=True)
    batch, done = cfg["batch_size"], 0
    mc_start = time.perf_counter()
    with MemorySampler() as mem, pool(workers) as executor:
        for i in range(0, len(todo), batch):
            part = execute(cfg, todo[i : i + batch], roads, executor)
            save_batch(folder, key, part)
            done += len(part)
            elapsed = time.perf_counter() - mc_start
            print(
                f"{len(where) + done}/{len(plan)} {elapsed:.0f}s ETA "
                f"{(len(todo) - done) * elapsed / done:.0f}s peak {mem.peak_mib:.0f} MiB",
                flush=True,
            )
        mc_s = time.perf_counter() - mc_start
        write_start = time.perf_counter()
        write(folder, key, plan, cfg)
        write_s = time.perf_counter() - write_start
    elapsed = time.perf_counter() - start
    perf = dict(
        workers=workers,
        computed=done,
        seconds=elapsed,
        screening_seconds=screened_s,
        monte_carlo_seconds=mc_s,
        write_seconds=write_s,
        per_second=done / mc_s if done else None,
        peak_tree_mib=mem.peak_mib,
        parent_peak_mib=peak_mib(),
        trials=cfg["samples"],
    )
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest.setdefault("runs", []).append(perf | dict(finished=now()))
    atomic(folder / "manifest.json", manifest)
    return perf


SIZES = ("train", "output_dir", "reuse", "batch_size", "tiers", "retry_failed")


def spec_key(cfg):
    """Fingerprint of everything that defines a row, but not of how many training rows exist."""
    return digest({k: v for k, v in cfg.items() if k not in SIZES})


def scan(folder, key, ids, reuse=()):
    """Per scenario, the valid batch file holding its result (a non-failed one if any)."""
    where, diag, bad = {}, {}, []
    paths = [p for f in (*reuse, folder) for p in sorted((Path(f) / "batches").glob("*.json"))]
    for path in paths:
        try:
            data = read(path)
            rows = data["results"]
            if data["fingerprint"] != key or digest(rows) != data["checksum"]:
                raise ValueError("Invalid batch")
            names = [r["scenario_id"] for r in rows]
            if not names or len(names) != len(set(names)) or not set(names) <= ids:
                raise ValueError("Invalid identifiers")
        except (OSError, KeyError, ValueError, TypeError):
            bad.append(path.name)
            continue
        for r in rows:
            failed = r["metadata"]["quality"] == "failed"
            if r["scenario_id"] not in where or where[r["scenario_id"]][1]:
                where[r["scenario_id"]] = (path, failed)
            diag.update(dict.fromkeys(r["diagnostics"]))
    return where, list(diag), bad


META = (
    "weather_hash",
    "physical_hash",
    "maintenance_events",
    "observations",
    "surface_condition",
    "unsupported",
    "unsupported_reason",
    "preset_mass_kg",
    "preset_clearance_mm",
    "quality",
)


def write(folder, key, plan, cfg, extra_meta=()):
    """Stream the final tables from the batch files, one batch in memory at a time."""
    ids = {r["scenario_id"] for r in plan}
    where, diag_cols, _ = scan(folder, key, ids, [Path(f) for f in cfg.get("reuse", ())])
    missing = ids - where.keys()
    if missing:
        raise ValueError(f"{len(missing)} scenarios have no result")
    by_id = {r["scenario_id"]: r for r in plan}
    meta_cols = [*dict.fromkeys(c for r in plan for c in r), *META, *extra_meta]
    columns = {
        "features": list(schema(cfg)),
        "local": list(LOCAL),
        "diagnostics": diag_cols,
    }
    if cfg.get("speed_profile"):
        columns["kinematics"] = [*GEOMETRY, *KINEMATIC]
    targets = list(TARGETS)
    handles, temps = {}, []

    def append(name, frame):
        path = folder / f"{name}.csv"
        if name not in handles:
            temp = path.with_suffix(".csv.tmp")
            handles[name] = temp.open("w", encoding="utf8")
            temps.append((temp, path))
            frame.to_csv(handles[name], index=False)
        else:
            frame.to_csv(handles[name], index=False, header=False)

    try:
        for path in sorted({p for p, _ in where.values()}):
            rows = [r for r in read(path)["results"] if where[r["scenario_id"]][0] == path]
            sid = [r["scenario_id"] for r in rows]
            meta = pd.DataFrame(
                [clean(by_id[i]) | r["metadata"] for i, r in zip(sid, rows, strict=True)]
            ).reindex(columns=meta_cols)
            append("metadata", meta)
            append("splits", meta[["scenario_id", "road_id", "parent_id", "split"]])
            for name, cols in columns.items():
                t = pd.DataFrame([r.get(name, {}) for r in rows]).reindex(columns=cols)
                t.insert(0, "scenario_id", sid)
                append(name, t)
            t = pd.DataFrame([r.get("targets", {}) for r in rows]).reindex(columns=targets)
            t.insert(0, "scenario_id", sid)
            for split in sorted(set(meta.split)):
                append(f"labels_{split}", t[meta.split.eq(split).to_numpy()])
    finally:
        for h in handles.values():
            h.close()
    for temp, path in temps:
        temp.replace(path)
