"""Phase 10C.6D: final physics and dataset readiness (experimental, not production).

Subcommands: tyres, materials, density, access, signals, features, pilot, report, plots, all.
Outputs go to data/experiments/dataset_readiness_10c6d (ignored) and
docs/figures/dataset_readiness_10c6d. Uses train/validation windows and labels only.
"""

import argparse
import importlib.util
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from slopeaware.experimental import ice_friction as ice  # noqa: E402
from slopeaware.experimental import integrated as it  # noqa: E402


def _module(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ip = _module("ip", "integrated_physics_10c6c.py")
vv, ds = ip.vv, ip.ds
OUT = ROOT / "data/experiments/dataset_readiness_10c6d"
FIG = ROOT / "docs/figures/dataset_readiness_10c6d"
PHYS1 = it.PHYSICS["phys-exp1"]
PHYS2 = it.PHYSICS["phys-exp2"]
ip.VARIANTS |= {
    "phys-exp1": PHYS1,
    "phys1+ice11": PHYS1 | {"ice_friction": "ice-exp1.1"},
}

# ---------------------------------------------------------------- 1. tyres

ICE_SURFACES = ("ice_-10", "ice_-3", "ice_-1", "ice_0", "wet_ice", "packed_snow", "dry")
TYRE_RUNS = ("phys-exp1", "phys1+ice11")


def _tyre_task(cells):
    out = []
    for (kind, dt), tire, surf, case in cells:
        rec = dict(vehicle=kind, drivetrain=dt, tire=tire, surface=surf, grade=case[0])
        rec |= dict(stop=case[1], radius=case[2] or 0.0)
        for variant in TYRE_RUNS:
            out.append(rec | dict(variant=variant) | ip.label(kind, dt, tire, surf, case, variant))
    return out


def tyres(args):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in ("v2", "ice-exp1", "ice-exp1.1"):
        t = ice.registry_for(vv.TABLE, name)
        for p in t:
            if p.material.value == "asphalt" and p.condition == "ice" and p.direction != "lateral":
                b = p.band
                rows.append(dict(model=name, tire=p.tire_type, device=p.device,
                                 direction=p.direction, central=b.central, lower=b.lower_bound,
                                 upper=b.upper_bound, source=p.parameter_source))  # fmt: skip
    pd.DataFrame(rows).to_csv(OUT / "tyre_bands.csv", index=False)
    r = pd.DataFrame([vars(x) for x in ice.RATIOS])
    r.to_csv(OUT / "tyre_ratios.csv", index=False)
    cells = list(product(ip.PAIRS, ip.TIRES, ICE_SURFACES, ip.CASES))
    d = ds._run(_tyre_task, cells, args.workers, size=8)
    d.to_csv(OUT / "tyre_controlled.csv", index=False)
    p = d.pivot_table(
        index=["variant", "surface"], columns="tire", values="route_exceedance_rate"
    ).round(3)
    print(p.to_string())


# ---------------------------------------------------------------- 2-3. materials, density

from slopeaware.experimental import material_map as mm  # noqa: E402
from slopeaware.experimental import snow_resistance as sr  # noqa: E402
from slopeaware.friction.evidence import registry  # noqa: E402

MATERIALS = ("asphalt", "concrete", "compacted", "gravel", "fine_gravel", "dirt", "ground",
             "sand", "paving_stones")  # fmt: skip
CONDITIONS = ("dry", "wet", "fresh_snow", "packed_snow", "slush", "ice")


def materials(_):
    """Coverage of (tyre, device, direction) combinations per material and condition."""
    OUT.mkdir(parents=True, exist_ok=True)
    base = registry("unpaved-v2-evidence")
    full = mm.table(base)
    combos = {(p.tire_type, p.device, p.direction) for p in base if p.material.value == "asphalt"}
    rows = []
    for m, c in product(MATERIALS, CONDITIONS):
        kinds = Counter()
        for p in full:
            if p.material.value == m and p.condition == c:
                kinds["mapped" if p.parameter_source.startswith("mapped_") else
                      "literature" if p.parameter_source.startswith("literature_") else
                      "v1_synthetic"] += 1  # fmt: skip
        rows.append(dict(material=m, condition=c, combinations=len(combos), **kinds))
    t = pd.DataFrame(rows).fillna(0)
    for k in ("literature", "v1_synthetic", "mapped"):
        if k not in t:
            t[k] = 0
    t["unsupported"] = (t.combinations - t.literature - t.v1_synthetic - t.mapped).clip(lower=0)
    t.to_csv(OUT / "material_coverage.csv", index=False)
    print(t.to_string(index=False))


def density(_):
    """Snow drag and sinkage against density at constant snow water equivalent (snow-exp2)."""
    m = sr.model("snow-exp2")
    rows = []
    for vehicle, clearance in (("sedan", 140), ("suv", 220)):
        for swe in (5, 10, 20, 30):
            for rho in (60, 80, 100, 125, 150, 200, 250, 300):
                h = swe * 100 / rho / 10 * 10  # cm = SWE (mm) x 100 / rho
                d = sr.drag(m, h, 0.0, rho, clearance, sr.RADIUS_M[vehicle])
                rows.append(dict(vehicle=vehicle, swe_mm=swe, density=rho, depth_cm=round(h, 1),
                                 drag=d.value, lower=d.lower, supported=d.supported,
                                 sinkage_cm=round(d.sinkage_cm, 1), multiplier=d.multiplier,
                                 underbody=round(d.underbody, 4)))  # fmt: skip
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "density_table.csv", index=False)
    print(t.pivot_table(index=["vehicle", "swe_mm"], columns="density", values="lower").round(3))


# ---------------------------------------------------------------- 5. signals

FOLDERS = ("v2_real", "v2_real_refined", "v2_real_10c3b", "v2_real_ny")
SIGNALS = OUT / "signal_positions.json"
MATCH_M = 3.0


def _signal_points():
    import pyogrio

    frames = []
    for f in sorted((ROOT / "data/raw/osm").glob("*-latest.osm.pbf")):
        pts = pyogrio.read_dataframe(f, layer="points", where="highway = 'traffic_signals'",
                                     columns=["osm_id", "highway"])  # fmt: skip
        frames.append(np.c_[pts.geometry.x.to_numpy(), pts.geometry.y.to_numpy()])
        print(f.name, len(pts), flush=True)
    return np.unique(np.vstack(frames), axis=0)


def _on_line(lon, lat, d, pts):
    """Distance along the window of each point within MATCH_M of its polyline."""
    kx, ky = 111_320 * np.cos(np.radians(np.mean(lat))), 110_540
    x, y = (lon - lon[0]) * kx, (lat - lat[0]) * ky
    px, py = (pts[:, 0] - lon[0]) * kx, (pts[:, 1] - lat[0]) * ky
    ax, ay, bx, by = x[:-1], y[:-1], x[1:], y[1:]
    out = []
    for qx, qy in zip(px, py, strict=True):
        vx, vy = bx - ax, by - ay
        t = np.clip(((qx - ax) * vx + (qy - ay) * vy) / np.maximum(vx**2 + vy**2, 1e-12), 0, 1)
        gap = np.hypot(ax + t * vx - qx, ay + t * vy - qy)
        k = int(np.argmin(gap))
        if gap[k] <= MATCH_M:
            out.append(round(float(d[k] + t[k] * (d[k + 1] - d[k])), 3))
    return sorted(set(out))


def signals(_):
    """Signal positions of real windows with signals, recovered from the OSM extracts."""
    from scipy.spatial import cKDTree

    from slopeaware.dataset.v2 import load_windows, real_road

    OUT.mkdir(parents=True, exist_ok=True)
    pts = _signal_points()
    tree = cKDTree(pts * [0.74, 1.0])
    windows = load_windows([ROOT / "data/raw" / f for f in FOLDERS])
    out, rows = {}, []
    for w in windows:
        if not w["traffic_signals"]:
            continue
        lon, lat, d = np.asarray(w["lon"]), np.asarray(w["lat"]), np.asarray(w["distance_m"])
        centre = np.array([lon.mean() * 0.74, lat.mean()])
        near = tree.query_ball_point(centre, d[-1] / 111_000 + 0.001)
        found = _on_line(lon, lat, d, pts[near]) if near else []
        found = [x for x in found if 0 < x < d[-1]]
        key = real_road(w)[0]["geometry_hash"]  # window ids repeat across folders
        if out.get(key, found) != found:
            raise ValueError("Two windows with one geometry and different signals")
        out[key] = found
        rows.append(dict(id=w["id"], geometry_hash=key, split=w["split"],
                         counted=w["traffic_signals"], found=len(found)))  # fmt: skip
    SIGNALS.write_text(json.dumps(out, indent=0, sort_keys=True))
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "signal_match.csv", index=False)
    print(
        len(r),
        "windows; exact count match",
        (r.counted == r.found).mean().round(3),
        "found/counted",
        r.found.sum(),
        r.counted.sum(),
    )


# ---------------------------------------------------------------- 6-7. generator pilot

from slopeaware.dataset import integrated_generation as ig  # noqa: E402
from slopeaware.dataset.generation import TARGETS  # noqa: E402

PILOT_CONFIG = ROOT / "configs/experimental/dataset_phys_exp2_pilot.json"
BASE_CONFIG = ROOT / "configs/dataset_v2_dynamic_50k.json"
COMPARE = {
    "phys-exp1": PHYS1,
    "+ice": PHYS1 | {"ice_friction": "ice-exp1.1"},
    "+snow": PHYS1 | {"snow_resistance": "snow-exp2"},
    "+map": PHYS1 | {"material_map": "map-exp1"},
    "+sig": PHYS1 | {"signals": "sig-exp1"},
}
META_KEEP = ("quality", "unsupported_reason", "snow_density_class", "snow_density_kg_m3",
             "active_signal_stops", "mapped_distance_ratio", "mapped_kinds")  # fmt: skip
DIAG_KEEP = ("route_coverage_ratio", "route_evaluable_sample_count", "elapsed_s")


def pilot(args):
    cfg = ig.load(PILOT_CONFIG)
    perf = ig.generate(cfg, args.workers)
    print(json.dumps(perf, indent=1))


def _compare_task(task):
    cfg, rows, road = task
    out = []
    for row in rows:
        for name, names in COMPARE.items():
            rec = dict(scenario_id=row["scenario_id"], run=name)
            try:
                r = it.run_one(cfg | names | {"physics": name}, row, road)
                rec |= {k: r["targets"].get(k) for k in TARGETS}
                rec |= {k: r["metadata"].get(k) for k in META_KEEP}
                rec |= {k: r["diagnostics"].get(k) for k in DIAG_KEEP[:2]}
                rec["runtime_s"] = r["diagnostics"].get("runtime_s")
            except Exception as exc:  # recorded, never silent
                rec |= dict(quality="failed", error=f"{type(exc).__name__}: {exc}")
            out.append(rec)
    return out


def compare(args):
    cfg = ig.load(PILOT_CONFIG)
    plan, roads = ig.build_plan(cfg, Path(cfg["output_dir"]), args.workers)
    base = json.loads(BASE_CONFIG.read_text())
    groups = {}
    for r in plan:
        groups.setdefault(r["road_id"], []).append(r)
    tasks = [(base, g, roads[k]) for k, g in groups.items()]
    rows = []
    with ig.pool(args.workers) as ex:
        for part in ex.map(_compare_task, tasks, chunksize=2):
            rows += part
            if len(rows) % 1000 < len(part):
                print(len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "compare_runs.csv", index=False)


SIGNAL_ROWS = 400


def _signal_task(task):
    cfg, rows, road = task
    out = []
    for row in rows:
        for name in ("phys-exp1", "+sig"):
            r = it.run_one(cfg | COMPARE[name] | {"physics": name}, row, road)
            meta = r["metadata"]
            out.append(dict(scenario_id=row["scenario_id"], run=name, quality=meta["quality"],
                            rate=r["targets"][RATE], active=meta.get("active_signal_stops"),
                            signals=len(json.loads(row["signal_positions"]))))  # fmt: skip
    return out


def signal_check(args):
    """phys-exp1 against +sig on 400 train/validation 50k rows with interior signals."""
    import pickle

    by_id, roads = pickle.loads(ls.PLAN.read_bytes())
    found = json.loads(SIGNALS.read_text())
    rows = sorted((r for r in by_id.values() if found.get(r["geometry_hash"])),
                  key=lambda r: r["scenario_id"])  # fmt: skip
    rng = np.random.default_rng(20368)
    take = sorted(rng.choice(len(rows), min(SIGNAL_ROWS, len(rows)), replace=False))
    rows = [rows[i] | dict(signal_positions=json.dumps(found[rows[i]["geometry_hash"]]))
            for i in take]  # fmt: skip
    base = json.loads(BASE_CONFIG.read_text())
    groups = {}
    for r in rows:
        groups.setdefault(r["road_id"], []).append(r)
    with ig.pool(args.workers) as ex:
        parts = ex.map(_signal_task, [(base, g, roads[k]) for k, g in groups.items()])
        d = pd.DataFrame([x for p in parts for x in p])
    d.to_csv(OUT / "signal_check.csv", index=False)
    w = d.pivot_table(index="scenario_id", columns="run", values=["rate", "quality", "active"],
                      aggfunc="first")  # fmt: skip
    both = (w["quality"]["phys-exp1"] == "eligible") & (w["quality"]["+sig"] == "eligible")
    diff = (w["rate"]["+sig"] - w["rate"]["phys-exp1"])[both].astype(float)
    act = w["active"]["+sig"][both].astype(float) > 0
    res = dict(rows=len(w), both_eligible=int(both.sum()), mean_change=round(diff.mean(), 4),
               mean_change_active=round(diff[act].mean(), 4), active_share=round(act.mean(), 3),
               up=int((diff > 0.02).sum()), down=int((diff < -0.02).sum()))  # fmt: skip
    (OUT / "signal_check.json").write_text(json.dumps(res, indent=1))
    print(res)


# ---------------------------------------------------------------- report

ls = ip.ls
PILOT = OUT / "pilot"
RATE = "route_exceedance_rate"


def _pilot_tables():
    meta = pd.read_csv(PILOT / "metadata.csv", index_col="scenario_id", low_memory=False)
    labels = pd.concat(pd.read_csv(PILOT / f"labels_{k}.csv", index_col=0)
                       for k in ("train", "validation"))  # fmt: skip
    feats = pd.read_csv(PILOT / "features.csv", index_col=0)
    return meta, labels.loc[meta.index], feats.loc[meta.index]


def _v2_tables(ids):
    meta = pd.read_csv(ls.DATA / "metadata.csv", index_col="scenario_id", low_memory=False,
                       usecols=["scenario_id", "quality", "unsupported_reason"])  # fmt: skip
    labels = pd.concat(pd.read_csv(ls.DATA / f"labels_{k}.csv", index_col=0)
                       for k in ("train", "validation"))  # fmt: skip
    feats = pd.read_csv(ls.DATA / "features.csv", index_col=0)
    return meta.loc[ids], labels.loc[ids], feats.loc[ids]


def _runs():
    """One frame per run (v2 from the 50k, phys-exp1 and single changes, phys-exp2)."""
    meta, labels, _ = _pilot_tables()
    vm, vl, _ = _v2_tables(meta.index)
    c = pd.read_csv(OUT / "compare_runs.csv", low_memory=False)
    runs = {"v2": vm[["quality", "unsupported_reason"]].join(vl[[RATE]])}
    for name, g in c.groupby("run"):
        runs[name] = g.set_index("scenario_id").loc[meta.index]
    keep = [c for c in META_KEEP if c in meta] + ["pilot_weight"]
    runs["phys-exp2"] = meta[keep].join(labels[[RATE]])
    return meta, runs


def _wmean(x, w):
    x, w = np.asarray(x, float), np.asarray(w, float)
    m = np.isfinite(x)
    return float(np.sum(x[m] * w[m]) / np.sum(w[m])) if m.any() else np.nan


def _boot(d, w, rng, n=1000):
    d, w = np.asarray(d, float), np.asarray(w, float)
    m = np.isfinite(d)
    d, w = d[m], w[m]
    if not len(d):
        return [np.nan, np.nan]
    idx = rng.integers(0, len(d), (n, len(d)))
    means = (d[idx] * w[idx]).sum(1) / w[idx].sum(1)
    return [round(float(np.quantile(means, 0.025)), 4), round(float(np.quantile(means, 0.975)), 4)]


ORDER = ("v2", "phys-exp1", "+ice", "+snow", "+map", "+sig", "phys-exp2")


def report(_):
    meta, runs = _runs()
    w = meta.pilot_weight.to_numpy(float)
    rng = np.random.default_rng(7)
    out = dict(rows=len(meta), splits=meta.split.value_counts().to_dict())
    elig = {k: (r.quality == "eligible").to_numpy() for k, r in runs.items()}
    rate = {k: r[RATE].to_numpy(float) for k, r in runs.items()}
    out["eligible_share"] = {k: round(_wmean(elig[k], w), 4) for k in ORDER}
    out["quality"] = {
        k: {q: round(_wmean((runs[k].quality == q).to_numpy(), w), 4)
            for q in sorted(set(runs[k].quality.dropna()))}
        for k in ORDER
    }  # fmt: skip
    out["mean_rate_eligible"] = {k: round(_wmean(np.where(elig[k], rate[k], np.nan), w), 4)
                                 for k in ORDER}  # fmt: skip
    # changes against phys-exp1 (10C.6C): eligibility and rate where both are eligible
    base = "phys-exp1"
    delta = {}
    for k in ORDER:
        if k == base:
            continue
        both = elig[k] & elig[base]
        d = np.where(both, rate[k] - rate[base], np.nan)
        delta[k] = dict(
            eligible=round(_wmean(elig[k], w) - _wmean(elig[base], w), 4),
            newly_eligible=round(_wmean(elig[k] & ~elig[base], w), 4),
            lost=round(_wmean(~elig[k] & elig[base], w), 4),
            rate=round(_wmean(d, w), 4),
            ci=_boot(d, w, rng),
            changed=round(_wmean(np.where(both, np.abs(d) > 0.05, np.nan), w), 4),
        )
    out["vs_phys_exp1"] = delta
    # eligibility by road stratum and material
    by = []
    for col in ("road_stratum", "material", "env_stratum", "tire_type", "source"):
        for val, idx in meta.groupby(col).indices.items():
            rec = dict(by=col, value=val, n=len(idx), weight=round(float(w[idx].sum()), 1))
            for k in ("v2", "phys-exp1", "phys-exp2"):
                rec[f"{k}_eligible"] = round(_wmean(elig[k][idx], w[idx]), 4)
                rec[f"{k}_rate"] = round(_wmean(np.where(elig[k], rate[k], np.nan)[idx], w[idx]), 4)
            by.append(rec)
    pd.DataFrame(by).to_csv(OUT / "by_group.csv", index=False)
    # label distribution
    bins = ip.SEVERITY
    dist = {}
    for k in ("v2", "phys-exp1", "phys-exp2"):
        cut = pd.cut(pd.Series(rate[k]), bins, right=False, labels=ip.SEVERITY_NAMES)
        cut = cut.cat.add_categories("ineligible").where(elig[k], "ineligible")
        dist[k] = {str(c): round(float(w[(cut == c).to_numpy()].sum() / w.sum()), 4)
                   for c in ["ineligible", *ip.SEVERITY_NAMES]}  # fmt: skip
    out["severity"] = dist
    hist = np.histogram(rate["phys-exp2"][elig["phys-exp2"]], bins=10, range=(0, 1),
                        weights=w[elig["phys-exp2"]])[0]  # fmt: skip
    out["rate_histogram_phys_exp2"] = [round(float(x / hist.sum()), 4) for x in hist]
    out["rate_by_split_phys_exp2"] = {s: round(_wmean(np.where(elig["phys-exp2"], rate["phys-exp2"],
                                      np.nan)[meta.split.eq(s).to_numpy()],
                                      w[meta.split.eq(s).to_numpy()]), 4)
                                      for s in ("train", "validation")}  # fmt: skip
    # unsupported reasons
    reasons = {}
    for k in ("v2", "phys-exp1", "phys-exp2"):
        r = runs[k].unsupported_reason.fillna("").astype(str)
        c = Counter()
        for i, text in enumerate(r):
            for part in filter(None, text.split(" | ")):
                c[part.split(":")[0].strip()[:70]] += w[i]
        tot = w.sum()
        reasons[k] = {a: round(b / tot, 4) for a, b in c.most_common(12)}
    out["unsupported_reasons"] = reasons
    # material map, density, signals, tyres
    p2 = runs["phys-exp2"]
    mapped = p2.mapped_distance_ratio.fillna(0).to_numpy(float)
    out["mapped"] = dict(
        any_share=round(_wmean(mapped > 0, w), 4),
        eligible_with_mapped=round(_wmean((mapped > 0) & elig["phys-exp2"], w), 4),
        mean_ratio_when_used=round(_wmean(np.where(mapped > 0, mapped, np.nan), w), 4),
        kinds={k: round(float(w[p2.mapped_kinds.fillna("").str.contains(k).to_numpy()].sum()
                              / w.sum()), 4) for k in ("cover", "tyre_transfer", "equivalent",
                                                       "paved")},
    )  # fmt: skip
    snowy = meta.env_stratum.isin(["snow", "deep_snow", "partial_snow"]).to_numpy()
    dens = {}
    for cls, idx in runs["+snow"].groupby("snow_density_class").indices.items():
        sel = np.zeros(len(meta), bool)
        sel[idx] = True
        both = sel & elig["+snow"] & elig[base]
        dens[cls] = dict(
            share=round(float(w[sel].sum() / w.sum()), 4),
            snow_rows=int((sel & snowy).sum()),
            rate_change_snow_env=round(_wmean(np.where(both & snowy, rate["+snow"] - rate[base],
                                                       np.nan), w), 4),
            eligible_change_snow_env=round(_wmean(elig["+snow"][sel & snowy], w[sel & snowy])
                                           - _wmean(elig[base][sel & snowy], w[sel & snowy]), 4),
        )  # fmt: skip
    out["density"] = dens
    sig = meta.signal_positions.fillna("[]").map(lambda x: len(json.loads(x))).to_numpy()
    with_sig = sig > 0
    both = with_sig & elig["+sig"] & elig[base]
    out["signals"] = dict(
        rows_with_signals=int(with_sig.sum()),
        weighted_share=round(_wmean(with_sig, w), 4),
        active_stops_mean=round(float(runs["+sig"].active_signal_stops[with_sig].mean()), 3),
        rate_change=round(_wmean(np.where(both, rate["+sig"] - rate[base], np.nan), w), 4),
        ci=_boot(np.where(both, rate["+sig"] - rate[base], np.nan), w, rng),
    )
    icy = meta.env_stratum.isin(["partial_ice", "thin_ice", "icy_climb", "local_ice",
                                 "freeze_thaw"]).to_numpy()  # fmt: skip
    tyre = []
    for t, idx in meta.groupby("tire_type").indices.items():
        sel = np.zeros(len(meta), bool)
        sel[idx] = True
        sel &= icy
        rec = dict(tire=t, n=int(sel.sum()))
        for k in ("v2", "phys-exp1", "+ice", "phys-exp2"):
            rec[k] = round(_wmean(np.where(elig[k] & sel, rate[k], np.nan), w), 4)
        tyre.append(rec)
    out["ice_env_rate_by_tyre"] = tyre
    out["features"] = feature_checks(meta)
    out["resources"] = resources()
    (OUT / "report.json").write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps({k: out[k] for k in ("eligible_share", "mean_rate_eligible",
                                          "vs_phys_exp1")}, indent=1))  # fmt: skip


def feature_checks(meta):
    """7C columns of the pilot equal the 50k's; 7D additions are present and consistent."""
    from slopeaware.dataset.features import FULL_SCHEMA, SCHEMA_7D

    _, _, f2 = _pilot_tables()
    _, _, f1 = _v2_tables(meta.index)
    common = [c for c in FULL_SCHEMA if c in f1 and c in f2]
    diff = {}
    for c in common:
        a, b = f2[c], f1[c]
        numeric = pd.api.types.is_numeric_dtype
        if not (numeric(a) and numeric(b)):
            bad = int((a.astype(str) != b.astype(str)).sum())
        else:
            x, y = a.to_numpy(float), b.to_numpy(float)
            bad = int(((np.isnan(x) ^ np.isnan(y)) | (np.abs(np.nan_to_num(x - y)) > 1e-9)).sum())
        if bad:
            diff[c] = bad
    added = [c for c in SCHEMA_7D if c not in FULL_SCHEMA]
    sig = meta.signal_positions.fillna("[]").map(lambda x: len(json.loads(x)))
    split = f2.estimated_fresh_snow_depth_cm + f2.estimated_packed_snow_depth_cm
    return dict(
        columns_7d=len(f2.columns), columns_7c_compared=len(common),
        rows_compared=len(f2), differing_7c_columns=diff,
        missing_share={c: round(float(f2[c].isna().mean()), 4) for c in added},
        signal_count_matches_positions=bool((f2.traffic_signal_count.to_numpy() ==
                                             sig.to_numpy()).all()),
        fresh_plus_packed_equals_total=float(np.nanmax(np.abs(split - f2.estimated_snow_depth_cm))),
        fresh_positive_share=round(float((f2.estimated_fresh_snow_depth_cm > 0).mean()), 4),
        packed_positive_share=round(float((f2.estimated_packed_snow_depth_cm > 0).mean()), 4),
    )  # fmt: skip


def resources():
    m = json.loads((PILOT / "manifest.json").read_text())
    run = m["runs"][-1]
    size = sum(p.stat().st_size for p in PILOT.rglob("*") if p.is_file())
    tables = sum(p.stat().st_size for p in PILOT.glob("*.csv"))
    per_s = run["per_second"]
    rows = run["rows"]
    est = 100_000
    return dict(
        pilot_rows=rows, workers=run["workers"], per_second=round(per_s, 2),
        monte_carlo_s=round(run["monte_carlo_seconds"]), plan_s=round(run["plan_seconds"]),
        write_s=round(run["write_seconds"]), peak_tree_mib=round(run["peak_tree_mib"]),
        parent_peak_mib=round(run["parent_peak_mib"]), folder_mib=round(size / 2**20, 1),
        tables_mib=round(tables / 2**20, 1),
        estimate_100k=dict(
            hours_at_pilot_rate=round(est / per_s / 3600, 2),
            storage_gib=round(size / rows * est / 2**30, 2),
            note="pilot mix over-weights priority strata; see the report for the caveats",
        ),
    )  # fmt: skip


# ---------------------------------------------------------------- figures

plt = ip.plt
INK, MUTED, SLOTS = ls.INK, ls.MUTED, ls.SLOTS


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / name, dpi=160)
    plt.close(fig)


def plots(_):
    # 1. cold-ice braking bands by tyre: ice-exp1 against ice-exp1.1
    b = pd.read_csv(OUT / "tyre_bands.csv")
    b = b[(b.direction == "braking") & (b.device == "none")]
    tires = ["summer", "all_season", "all_weather", "winter", "studded_winter"]
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    for k, model in enumerate(("v2", "ice-exp1", "ice-exp1.1")):
        g = b[b.model == model].set_index("tire").reindex(tires)
        y = np.arange(len(tires)) + 0.22 * (k - 1)
        ax.hlines(y, g.lower, g.upper, color=SLOTS[k], lw=2, alpha=0.6)
        ax.plot(g.central, y, "o", ms=6, color=SLOTS[k], label=model)
    ax.set_yticks(range(len(tires)), [t.replace("_", " ") for t in tires], fontsize=8)
    ax.set_xlabel("asphalt ice braking coefficient (central, band)", fontsize=8)
    ax.set_title("Cold-ice braking by tyre: v2, ice-exp1, ice-exp1.1", fontsize=9)
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    ls._style(ax, "x")
    _save(fig, "ice_tyre_bands.png")

    # 2. eligibility by road stratum
    g = pd.read_csv(OUT / "by_group.csv")
    g = g[g.by == "road_stratum"].sort_values("phys-exp2_eligible")
    fig, ax = plt.subplots(figsize=(7.5, 5.2))
    y = np.arange(len(g))
    for k, run in enumerate(("v2", "phys-exp1", "phys-exp2")):
        ax.plot(100 * g[f"{run}_eligible"], y, "o", ms=6 if run == "phys-exp2" else 5,
                color=SLOTS[k], label=run, mfc="white" if run == "v2" else SLOTS[k])  # fmt: skip
    ax.set_yticks(y, g.value, fontsize=7)
    ax.set_xlabel("eligible configurations, % (pilot, weighted within stratum)", fontsize=8)
    ax.set_title("Label eligibility by road stratum", fontsize=9)
    ax.legend(frameon=False, fontsize=7, loc="lower left")
    ls._style(ax, "x")
    _save(fig, "eligibility_strata.png")

    # 3. single changes against phys-exp1
    r = json.loads((OUT / "report.json").read_text())["vs_phys_exp1"]
    names = ["+ice", "+snow", "+map", "+sig", "phys-exp2"]
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.2))
    y = np.arange(len(names))
    axes[0].barh(y, [100 * r[n]["eligible"] for n in names], color=SLOTS[1], height=0.5)
    axes[0].set_xlabel("change in eligible share, points", fontsize=8)
    mid = np.array([r[n]["rate"] for n in names])
    lo = mid - np.array([r[n]["ci"][0] for n in names])
    hi = np.array([r[n]["ci"][1] for n in names]) - mid
    axes[1].errorbar(mid, y, xerr=[lo, hi], fmt="o", color=SLOTS[0], ms=5, capsize=3)
    axes[1].axvline(0, color=MUTED, lw=1)
    axes[1].set_xlabel("mean change in exceedance rate (both eligible, 95% CI)", fontsize=8)
    for ax in axes:
        ax.set_yticks(y, names, fontsize=8)
        ls._style(ax, "x")
    fig.suptitle("Each 10C.6D change alone, against phys-exp1 (10C.6C)", fontsize=9)
    _save(fig, "changes_vs_phys_exp1.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command")
    ap.add_argument("--workers", type=int, default=7)
    args = ap.parse_args()
    commands = {
        "tyres": tyres,
        "signals": signals,
        "materials": materials,
        "density": density,
        "pilot": pilot,
        "compare": compare,
        "signal-check": signal_check,
        "report": report,
        "plots": plots,
    }
    if args.command == "all":
        for fn in commands.values():
            fn(args)
    else:
        commands[args.command](args)


if __name__ == "__main__":
    main()
