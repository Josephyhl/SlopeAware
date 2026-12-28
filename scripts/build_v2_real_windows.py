"""Real road windows for the Dataset V2 pilot: OSM extracts, region splits and 3DEP terrain.

Each cell is checkpointed to data/raw/v2_real/cells, so an interrupted run resumes. Only train
and validation cells are sampled; test cells are reserved and development cells are excluded.
With --refined, each cell is split into four sub-regions that inherit its split, written to
data/raw/v2_real_refined; corridors and windows of the first build are respected.
"""

import argparse
import glob
import json
import time
import zlib
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import shape

from slopeaware.dataset import real_roads as rr
from slopeaware.maps.client import GeoClient

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/raw/v2_real"
SEED = 2031
WANTED = {"main": 3, "rural": 4, "residential": 3, "private": 2}
REFINED = {
    "train": {"main": 1, "rural": 1, "residential": 1, "private": 1},
    "validation": {"main": 2, "rural": 4, "residential": 2, "private": 2},
}
AGENT = "SlopeAware/0.1 (winter road accessibility research prototype)"


def development_points():
    lon, lat = [], []
    inputs = ROOT / "data/processed/diagnostics/route_inputs.pkl"
    if inputs.exists():
        for m in pd.read_pickle(inputs).values():
            p = m["source"]["points"]
            lon += list(p.lon)
            lat += list(p.lat)
    for f in glob.glob(str(ROOT / "data/api/routes/*.json")):
        c = json.loads(Path(f).read_text())["coordinates"]
        lon += [x for x, _ in c]
        lat += [y for _, y in c]
    for f in glob.glob(str(ROOT / "data/raw/long_routes/*.json")):
        c = json.loads(Path(f).read_text())["coordinates"]
        lon += [x for x, _ in c]
        lat += [y for _, y in c]
    for feature in json.loads((ROOT / "data/raw/stowe_route.geojson").read_text())["features"]:
        xy = shapely.get_coordinates(shape(feature["geometry"]))
        lon += list(xy[:, 0])
        lat += list(xy[:, 1])
    return np.array(lon), np.array(lat)


def signature(w):
    return tuple(np.round([w["lon"][0], w["lat"][0], w["lon"][-1], w["lat"][-1]], 5))


def catalog(client, cell, windows, attempts=3):
    for k in range(attempts):
        try:
            return rr.dem_sources(client, windows)
        except Exception as e:
            print(f"catalog {cell.cell}: {e}; retry", flush=True)
            time.sleep(10 * (k + 1))
    return None


def main(limit=None, refined=False, part=(0, 1)):
    out = ROOT / "data/raw/v2_real_refined" if refined else OUT
    (out / "cells").mkdir(parents=True, exist_ok=True)
    cells = rr.cell_table(SEED, development_points())
    corridors, reasons, seen = {}, Counter(), set()
    if refined:
        for f in sorted((OUT / "cells").glob("*.pkl")):
            for w in pd.read_pickle(f)["windows"]:
                corridors.update({k: w["split"] for k in w["corridors"]})
                seen.add(signature(w))
        cells = rr.subcells(cells)
    cells.to_csv(out / "cells.csv", index=False)
    print(cells.split.value_counts().to_dict(), flush=True)
    start = time.perf_counter()
    frames = [rr.read_state(ROOT / f"data/raw/osm/{s}-latest.osm.pbf") for s in rr.STATES]
    lines = pd.concat([f[0] for f in frames]).drop_duplicates("osm_id").reset_index(drop=True)
    points = pd.concat([f[1] for f in frames]).drop_duplicates("osm_id").reset_index(drop=True)
    mid = lines.geometry.representative_point()
    lines = lines.assign(mx=mid.x, my=mid.y)
    elapsed = time.perf_counter() - start
    print(f"OSM {len(lines)} ways, {len(points)} control nodes in {elapsed:.0f}s", flush=True)
    client = GeoClient(user_agent=AGENT, cache_dir=ROOT / "data/raw/api_cache", retries=2)
    sample = cells[cells.split.isin(["train", "validation"])]
    sample = sample.iloc[np.random.default_rng(SEED).permutation(len(sample))]
    if refined:
        sample = sample.sort_values("split", ascending=False, kind="stable")
    for f in sorted((out / "cells").glob("*.pkl")):
        for w in pd.read_pickle(f)["windows"]:
            corridors.update({c: w["split"] for c in w["corridors"]})
    k, n = part
    sample = sample.iloc[k::n]
    finished = set()
    # A second pass retries cells whose 3DEP catalog query failed in the first.
    for done, cell in enumerate([*sample.itertuples(), *sample.itertuples()]):
        path = out / "cells" / f"{cell.cell}.pkl"
        if cell.cell in finished:
            continue
        if path.exists():
            finished.add(cell.cell)
            saved = pd.read_pickle(path)
            for w in saved["windows"]:
                corridors.update({k: w["split"] for k in w["corridors"]})
            reasons.update(saved["reasons"])
            continue
        key = zlib.crc32(cell.cell.encode()) if refined else done
        rng = np.random.default_rng([SEED, key, 1] if refined else [SEED, key])
        wanted = REFINED[cell.split] if refined else WANTED
        windows, why = rr.candidates(lines, points, cell, rng, wanted, corridors, cell.split)
        if refined:
            why["duplicate of first build"] += sum(signature(w) in seen for w in windows)
            windows = [w for w in windows if signature(w) not in seen]
        if windows:
            sources = catalog(client, cell, windows)
            if sources is None:
                print(f"{cell.cell}: 3DEP catalog unavailable, left for a rerun", flush=True)
                continue
            for w in windows:
                try:
                    w["z"], meta = rr.terrain(w, sources, ROOT / "data/raw/dem_v2")
                    w["dem"] = [(s["product"], s["points"]) for s in meta["sources"]]
                except Exception as e:
                    w["z"], w["dem_error"] = None, f"{type(e).__name__}: {e}"
                    why["terrain failed"] += 1
        pd.to_pickle(dict(windows=windows, reasons=why), path)
        finished.add(cell.cell)
        reasons.update(why)
        print(
            f"{done + 1}/{len(sample)} {cell.cell} {cell.split} {len(windows)} windows "
            f"{time.perf_counter() - start:.0f}s",
            flush=True,
        )
        if limit and done + 1 >= limit:
            return
    name = "reasons.json" if n == 1 else f"reasons_{k}of{n}.json"
    (out / name).write_text(json.dumps(dict(reasons), indent=1))
    print("elapsed", time.perf_counter() - start, dict(reasons))


REGIONS = {
    "ne": dict(states=rr.STATES, bounds=rr.BOUNDS, prefix="c", seed=SEED, out="v2_real_10c3b"),
    "ny": dict(
        states=("new-york",), bounds=rr.NY_BOUNDS, prefix="n", seed=SEED + 7, out="v2_real_ny"
    ),
}
EXPANDED = {
    "train": dict.fromkeys(rr.EXPANDED, 3),
    "validation": {k: 1 for k in rr.EXPANDED if k not in ("parking", "private")},
}
FOLDERS = ("v2_real", "v2_real_refined", "v2_real_10c3b", "v2_real_ny")


def expanded(region, split, part=(0, 1)):
    """Phase 10C.3B windows in sub-cells of one region and split. Corridors and OSM ways of every
    earlier build are respected; build validation before training so training avoids them."""
    spec = REGIONS[region]
    out = ROOT / "data/raw" / spec["out"]
    (out / "cells").mkdir(parents=True, exist_ok=True)
    dev = development_points()
    cells = rr.subcells(
        rr.cell_table(spec["seed"], dev, bounds=spec["bounds"], prefix=spec["prefix"])
    )
    cells.to_csv(out / "cells.csv", index=False)
    corridors, taken, seen = {}, set(), set()

    def absorb():
        for name in FOLDERS:
            for f in sorted((ROOT / "data/raw" / name / "cells").glob("*.pkl")):
                for w in pd.read_pickle(f)["windows"]:
                    corridors.update({c: w["split"] for c in w["corridors"]})
                    taken.update(int(p["osm_id"]) for p in w["pieces"])
                    seen.add(signature(w))

    absorb()
    start = time.perf_counter()
    classes = rr.EXPANDED_CLASSES
    frames = [
        rr.read_state(ROOT / f"data/raw/osm/{s}-latest.osm.pbf", classes) for s in spec["states"]
    ]
    lines = pd.concat([f[0] for f in frames]).drop_duplicates("osm_id").reset_index(drop=True)
    points = pd.concat([f[1] for f in frames]).drop_duplicates("osm_id").reset_index(drop=True)
    mid = lines.geometry.representative_point()
    lines = lines.assign(mx=mid.x, my=mid.y)
    print(f"{region}: {len(lines)} ways in {time.perf_counter() - start:.0f}s", flush=True)
    client = GeoClient(user_agent=AGENT, cache_dir=ROOT / "data/raw/api_cache", retries=2)
    sample = cells[cells.split.eq(split)]
    sample = sample.iloc[np.random.default_rng(spec["seed"]).permutation(len(sample))]
    sample = sample.iloc[part[0] :: part[1]]
    reasons = Counter()
    for done, cell in enumerate([*sample.itertuples(), *sample.itertuples()]):
        path = out / "cells" / f"{cell.cell}.pkl"
        if path.exists():
            continue
        rng = np.random.default_rng([spec["seed"], zlib.crc32(cell.cell.encode()), 3])
        windows, why = rr.candidates(
            lines, points, cell, rng, EXPANDED[split], corridors, split, rr.EXPANDED, taken
        )
        why["duplicate of earlier build"] += sum(signature(w) in seen for w in windows)
        windows = [w for w in windows if signature(w) not in seen]
        if windows:
            sources = catalog(client, cell, windows)
            if sources is None:
                print(f"{cell.cell}: 3DEP catalog unavailable, left for a rerun", flush=True)
                continue
            for w in windows:
                try:
                    w["z"], meta = rr.terrain(w, sources, ROOT / "data/raw/dem_v2")
                    w["dem"] = [(s["product"], s["points"]) for s in meta["sources"]]
                except Exception as e:
                    w["z"], w["dem_error"] = None, f"{type(e).__name__}: {e}"
                    why["terrain failed"] += 1
        pd.to_pickle(dict(windows=windows, reasons=why), path)
        for w in windows:
            corridors.update({c: w["split"] for c in w["corridors"]})
            taken.update(int(p["osm_id"]) for p in w["pieces"])
        reasons.update(why)
        print(
            f"{done + 1}/{len(sample)} {cell.cell} {len(windows)}",
            f"{time.perf_counter() - start:.0f}s",
            flush=True,
        )
    tag = f"{region}_{split}_{part[0]}of{part[1]}"
    (out / f"reasons_{tag}.json").write_text(json.dumps(dict(reasons), indent=1))
    print("elapsed", round(time.perf_counter() - start), dict(reasons), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int)
    p.add_argument("--refined", action="store_true")
    p.add_argument("--part", default="0/1", help="k/n: process every n-th cell from k")
    p.add_argument("--region", choices=sorted(REGIONS), help="Phase 10C.3B expanded build")
    p.add_argument("--split", default="train", choices=["train", "validation"])
    a = p.parse_args()
    part = tuple(int(v) for v in a.part.split("/"))
    if a.region:
        expanded(a.region, a.split, part)
    else:
        main(a.limit, a.refined, part)
