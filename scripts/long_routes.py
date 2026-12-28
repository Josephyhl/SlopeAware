"""Phase 10C.3B: development-only long-distance routes (up to 500 km).

  fetch   OSRM geometry for the development routes (cached in data/raw/long_routes)
  run     segment each route, analyse every segment with the live pipeline at its estimated
          arrival time, and score windows with the frozen and experimental models' domains

The app keeps its own route-length limit; this harness never changes it. Window results are
reported per window and by distance, never combined as independent probabilities.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.maps.client import GeoClient, LatLon
from slopeaware.maps.route import Route

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/raw/long_routes"
AGENT = "SlopeAware/0.1 (winter road accessibility research prototype)"
BOSTON = (42.3550, -71.0656)
# Public landmarks only; the existing private-driveway route stays under its generic name.
DESTINATIONS = {
    "boston_stowe": (44.5303, -72.7814),
    "boston_killington": (43.6260, -72.7960),
    "boston_mount_snow": (42.9602, -72.9204),
    "boston_attitash": (44.0828, -71.2295),
    "boston_wildcat": (44.2643, -71.2394),
    "boston_wachusett": (42.5030, -71.8868),
    "boston_cambridge": (42.3736, -71.1190),
    "boston_nyc": (40.7580, -73.9855),
}


def client():
    return GeoClient(user_agent=AGENT, cache_dir=ROOT / "data/raw/api_cache", retries=2)


def fetch():
    OUT.mkdir(parents=True, exist_ok=True)
    c = client()
    for name, dest in DESTINATIONS.items():
        path = OUT / f"{name}.json"
        if path.exists():
            continue
        a, b = LatLon(*BOSTON), LatLon(*dest)
        r = Route.from_osrm(c.route(a, b, alternatives=False), a, b)
        coords = np.round(np.c_[r.points.lon, r.points.lat], 6).tolist()
        path.write_text(
            json.dumps(
                dict(
                    name=name,
                    coordinates=coords,
                    distance_m=r.osrm_distance_m,
                    duration_s=r.osrm_duration_s,
                )
            )
        )
        print(name, f"{r.osrm_distance_m / 1000:.0f} km", flush=True)
        time.sleep(1.5)


def routes():
    out = {p.stem: json.loads(p.read_text()) for p in sorted(OUT.glob("*.json"))}
    return {k: v for k, v in out.items() if "coordinates" in v}


SEGMENT_M = 40_000.0
PAD_M = 1_000.0
CLASS_KMH = {  # used only where no limit is mapped
    "motorway": 105, "trunk": 90, "primary": 80, "secondary": 70, "tertiary": 60,
    "unclassified": 50, "residential": 40, "service": 15, "track": 15,
}  # fmt: skip


def segments(d, shared):
    """(core_start, core_end) runs of at most SEGMENT_M over the distance not shared with an
    earlier route; each is analysed with PAD_M of context on both sides."""
    runs, start = [], None
    for x, s in zip(d, shared, strict=True):
        if not s and start is None:
            start = x
        if s and start is not None:
            runs.append((start, x))
            start = None
    if start is not None:
        runs.append((start, d[-1]))
    out = []
    for a, b in runs:
        if b - a < 200:
            continue
        n = int(np.ceil((b - a) / SEGMENT_M))
        cuts = np.linspace(a, b, n + 1)
        out += list(zip(cuts[:-1], cuts[1:]))
    return out


def posted_kmh(rows, a, b):
    """Length-weighted mapped limit over a window, else the class default; dominant class."""
    inner = [(min(r["end_m"], b) - max(r["start_m"], a), r) for r in rows]
    inner = [(w, r) for w, r in inner if w > 0]
    by_class = {}
    for w, r in inner:
        by_class[r.get("highway") or "unknown"] = by_class.get(r.get("highway") or "unknown", 0) + w
    cls = max(by_class, key=by_class.get) if by_class else "unknown"
    lim = [(w, r["speed_limit_mph"] * 1.609344) for w, r in inner if r.get("speed_limit_mph")]
    if lim:
        return cls, sum(w * v for w, v in lim) / sum(w for w, _ in lim), "mapped"
    base = cls.removesuffix("_link")
    return cls, float(CLASS_KMH.get(base, 50)), "class default"


def analyse(name, route, a, b, departure, now, ctx):
    """One padded segment: the live pipeline at the segment's estimated arrival time."""
    import model_diagnostics as md

    from slopeaware.ml import frozen
    from slopeaware.pipeline import analyze
    from slopeaware.pipeline import model as mi
    from slopeaware.surface.local import local_features
    from slopeaware.vehicle.speed_profile import DRIVERS

    xy = np.array(route["coordinates"])
    d = _distance(xy)
    lo, hi = max(0.0, a - PAD_M), min(d[-1], b + PAD_M)
    keep = (d >= lo) & (d <= hi)
    eta = departure + pd.Timedelta(seconds=route["duration_s"] * lo / d[-1])
    start = time.perf_counter()
    res = analyze(ctx, xy[keep, 1], xy[keep, 0], eta, now=now)
    seconds = time.perf_counter() - start
    m = res.get("model_inputs")
    base = dict(route=name, core_start_m=a, core_end_m=b, eta=str(eta), seconds=seconds)
    if m is None:
        return base | dict(error=json.dumps(res["errors"])), [], None
    dom = frozen.domain()
    _, phs = md.physicals(m)
    src = m["source"]
    speed = mi.route_speed(src, 60.0, DRIVERS["typical"], step_m=50.0)
    rows = []
    for w in m["windows"]:
        mid = lo + (w.start_m + w.end_m) / 2
        if not (a <= mid < b or (b == d[-1] and mid <= b)):
            continue
        row = m["rows"].loc[("open_meteo", "none", mi.SMOOTHING_M[0], w.index)]
        status, reasons = frozen.check(row, w.info, dom)
        cls, kmh, basis = posted_kmh(src["rows"], w.start_m, w.end_m)
        ph = phs[("none", w.index)]
        cruise = min(kmh, 60.0)
        feats = row.drop(labels=["_unknown_state_share"]).to_dict()
        feats |= local_features(ph.surface, ph.profile, ph.geometry, ph.states)
        feats |= mi.window_kinematics(ph, cruise, DRIVERS["typical"])
        rows.append(
            dict(
                route=name,
                start_m=lo + w.start_m,
                end_m=lo + w.end_m,
                lon=float(np.interp(mid, d, xy[:, 0])),
                lat=float(np.interp(mid, d, xy[:, 1])),
                highway=cls,
                posted_kmh=kmh,
                speed_basis=basis,
                frozen_status=status,
                frozen_reasons="; ".join(
                    r["message"] for r in reasons if r["status"] in frozen.BLOCKING
                ),
                unknown_material_share=w.info["unknown_material_share"],
                untrained_material_share=w.info["untrained_material_share"],
                class_default_share=_class_default(src["rows"], w.start_m, w.end_m),
                cruise_kmh=cruise,
                **{f"x:{k}": v for k, v in feats.items()},
            )
        )
    sd, sv = speed["distance_m"] + lo, speed["local_kmh"]
    core = (sd >= a) & (sd <= b)
    base |= dict(
        windows=len(rows),
        timings=json.dumps(res["timings"]),
        elevation_start=float(np.interp(a - lo, src["points"].distance_m, src["z"])),
        elevation_end=float(np.interp(b - lo, src["points"].distance_m, src["z"])),
    )
    return (
        base,
        rows,
        np.c_[sd[core], sv[core], np.interp(sd[core] - lo, src["points"].distance_m, src["z"])],
    )


def _class_default(rows, a, b):
    from slopeaware.dataset.real_roads import PAVED_CLASSES

    total = 0.0
    for r in rows:
        w = min(r["end_m"], b) - max(r["start_m"], a)
        if w > 0 and r["material"] == "unknown" and r.get("highway") in PAVED_CLASSES:
            total += w
    return total / (b - a)


def _distance(xy):
    from pyproj import Geod

    g = Geod(ellps="WGS84")
    return np.r_[0, np.cumsum(g.inv(xy[:-1, 0], xy[:-1, 1], xy[1:, 0], xy[1:, 1])[2])]


def run(departure, now, workers=4):
    """Every development route, sequentially; segments and windows are checkpointed."""
    import gc
    from concurrent.futures import ProcessPoolExecutor

    from scipy.spatial import cKDTree

    from slopeaware.api.config import Settings
    from slopeaware.pipeline import Context

    work = ROOT / "data/experiments/long_routes"
    (work / "segments").mkdir(parents=True, exist_ok=True)
    s = Settings()
    ctx_client = client()
    done_xy = np.empty((0, 2))
    kx, ky = 111_320 * np.cos(np.radians(43)), 110_540
    with ProcessPoolExecutor(workers) as pool:
        ctx = Context(client=ctx_client, dem_cache=s.dem_cache, workers=workers, pool=pool)
        for name, route in sorted(routes().items(), key=lambda kv: kv[1]["distance_m"]):
            xy = np.array(route["coordinates"])
            d = _distance(xy)
            if len(done_xy):
                dist, _ = cKDTree(done_xy * [kx, ky]).query(xy * [kx, ky])
                shared = dist < 30
            else:
                shared = np.zeros(len(d), bool)
            complete = True
            for a, b in segments(d, shared):
                path = work / "segments" / f"{name}_{int(a):07d}.pkl"
                if path.exists():
                    continue
                for attempt in range(4):
                    seg, rows, profile = analyse(name, route, a, b, departure, now, ctx)
                    if "error" not in seg:
                        break
                    time.sleep(60 * (attempt + 1))
                if "error" in seg:
                    print(name, f"{a / 1000:.0f} km failed: {seg['error']}", flush=True)
                    complete = False
                    continue
                pd.to_pickle(dict(segment=seg, windows=rows, profile=profile), path)
                print(
                    name,
                    f"{a / 1000:.0f}-{b / 1000:.0f} km",
                    len(rows),
                    f"{seg['seconds']:.0f}s",
                    flush=True,
                )
                gc.collect()
            if complete:  # later routes reuse only what was analysed
                done_xy = np.r_[done_xy, xy[~shared]]
            (work / f"{name}.shared.json").write_text(
                json.dumps(
                    dict(distance_m=float(d[-1]), shared_m=float(np.diff(d)[shared[1:]].sum()))
                )
            )


def summary():
    """Per-route distance, frozen-domain coverage, reasons, classes, time, memory and how well
    elevation and speed join across segment boundaries."""
    work = ROOT / "data/experiments/long_routes"
    segs, wins, joins = [], [], []
    for name in routes():
        parts = [pd.read_pickle(p) for p in sorted((work / "segments").glob(f"{name}_*.pkl"))]
        segs += [p["segment"] for p in parts]
        wins += [w for p in parts for w in p["windows"]]
        for p, q in zip(parts, parts[1:]):
            x, y = p["profile"], q["profile"]
            if len(x) and len(y) and abs(x[-1, 0] - y[0, 0]) <= 100:
                joins.append(
                    dict(
                        route=name,
                        at_m=float(y[0, 0]),
                        dz_m=abs(p["segment"]["elevation_end"] - q["segment"]["elevation_start"]),
                        dv_kmh=abs(x[-1, 1] - y[0, 1]),
                    )
                )
    s, w, j = pd.DataFrame(segs), pd.DataFrame(wins), pd.DataFrame(joins)
    w["length_m"] = w.end_m - w.start_m
    w["supported"] = ~w.frozen_status.isin(["insufficient", "outside"])
    out = []
    for name, g in w.groupby("route"):
        info = json.loads((work / f"{name}.shared.json").read_text())
        sg = s[s.route.eq(name)]
        out.append(
            dict(
                route=name,
                distance_km=info["distance_m"] / 1000,
                shared_km=info["shared_m"] / 1000,
                analysed_km=g.length_m.sum() / 1000,
                windows=len(g),
                supported_pct=100 * g.length_m[g.supported].sum() / g.length_m.sum(),
                seconds=sg.seconds.sum(),
                segments=len(sg),
            )
        )
    table = pd.DataFrame(out)
    table.to_csv(work / "summary_routes.csv", index=False)
    blocked = w[~w.supported].assign(reason=w.frozen_reasons.str.split("; ")).explode("reason")
    blocked["reason"] = blocked.reason.str.replace(r" = .*| on \d.*", "", regex=True)
    blocked.groupby("reason").length_m.sum().div(w.length_m.sum() / 100).sort_values(
        ascending=False
    ).rename("pct_of_distance").to_csv(work / "summary_reasons.csv")
    by = w.groupby("highway").agg(km=("length_m", "sum"), windows=("route", "size"))
    by["km"] /= 1000
    by["supported_pct"] = (
        w[w.supported].groupby("highway").length_m.sum() / w.groupby("highway").length_m.sum()
    ).fillna(0) * 100
    by.sort_values("km", ascending=False).to_csv(work / "summary_classes.csv")
    j.to_csv(work / "summary_joins.csv", index=False)
    mem = pd.read_csv(work / "memory.log", sep=" ", names=["t", "kb"])
    total = dict(
        distance_km=table.distance_km.sum(),
        analysed_km=table.analysed_km.sum(),
        shared_km=table.shared_km.sum(),
        supported_pct=100 * w.length_m[w.supported].sum() / w.length_m.sum(),
        limited_pct=100 * w.length_m[w.frozen_status.eq("limited")].sum() / w.length_m.sum(),
        mapped_limit_pct=100 * w.length_m[w.speed_basis.eq("mapped")].sum() / w.length_m.sum(),
        class_default_material_pct=100
        * (w.class_default_share * w.length_m).sum()
        / w.length_m.sum(),
        analysis_hours=s.seconds.sum() / 3600,
        peak_rss_gb=mem.kb.max() / 2**20,
        joins=len(j),
        join_dz_max_m=j.dz_m.max(),
        join_dv_max_kmh=j.dv_kmh.max(),
        join_dv_median_kmh=j.dv_kmh.median(),
    )
    (work / "summary.json").write_text(json.dumps(total, indent=1))
    print(table.round(1).to_string(index=False))
    print(json.dumps(total, indent=1))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["fetch", "run", "summary"])
    p.add_argument("--departure", default="2026-12-26T14:00Z")
    a = p.parse_args()
    if a.stage == "fetch":
        fetch()
    elif a.stage == "summary":
        summary()
    else:
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        run(pd.Timestamp(a.departure), pd.Timestamp.now(tz="UTC"))
