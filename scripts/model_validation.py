"""Frozen v1.0 model against the Monte Carlo simulator on the Phase 10A routes.

Replays the cached Phase 10A inputs (no network requests), cuts each route into the model's
windows and, for every window, maintenance scenario and vehicle, runs the model and the
simulator (2,000 trials) on the same physical objects. The full route is also simulated to
test the window bounds. This measures agreement with the simulator only: nothing here is
compared with real driving.

    python scripts/model_validation.py            # about 15 min on an M1 Pro
"""

import argparse
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.api.app import make_client
from slopeaware.api.config import Settings as ApiSettings
from slopeaware.friction.model import friction_profile
from slopeaware.friction.tires import TireConfiguration
from slopeaware.maps.client import GeoClient
from slopeaware.ml import frozen
from slopeaware.pipeline import Context, analyze
from slopeaware.pipeline import model as mi
from slopeaware.risk.constraints import PHYSICAL
from slopeaware.risk.monte_carlo import Settings, simulate
from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration
from slopeaware.vehicle.forces import kmh_to_mps
from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION
from slopeaware.vehicle.snow_resistance import SnowModel

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/raw/api_experiments"
DEPARTURE = pd.Timestamp("2026-12-25T22:00Z")  # the Phase 10A experiment departure
NOW = DEPARTURE - pd.Timedelta(hours=1)  # any time in the original run gives the same requests
ROUTES = {
    "stowe": "27da511132e16c63",
    "app_gap": "956354ca7f14f1d6",
    "boston": "a15d0e9bacb6e9e0",
    "kancamagus": "8388c8c4c586d9f6",
    "lincoln_gap": "fec2932620a203a8",
}
CONFIGS = [
    ("sedan", "fwd", "all_season", "none", "automatic", 30.0),
    ("sedan", "fwd", "all_season", "none", "automatic", 20.0),
    ("hatchback", "fwd", "summer", "none", "automatic", 30.0),
    ("suv", "awd", "winter", "none", "automatic", 30.0),
    ("crossover", "awd", "all_weather", "snow_chains", "automatic", 30.0),
    ("van", "rwd", "winter", "snow_socks", "automatic", 30.0),
    ("pickup", "four_wd", "studded_winter", "none", "manual", 30.0),
]
KEYS = ("vehicle_type", "drivetrain", "tire_type", "traction_device", "transmission", "speed_kmh")
PRESETS = json.loads((ROOT / "configs/dataset_large_v1.json").read_text())["presets"]
SAMPLES = 2000
NOISE = 0.05  # differences below this are treated as ties when comparing vehicles


class Replay(GeoClient):
    """Serves the cached responses whatever their age; never touches the network."""

    def _get_json(self, url, params, max_age_s=...):
        return super()._get_json(url, params, None)


class TreeMemory:
    """Peak resident memory of this process and all its children, sampled with ps."""

    def __init__(self, every_s=0.25):
        self.peak_total = self.peak_main = 0
        self.every_s, self.stop = every_s, threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        me = os.getpid()
        while not self.stop.is_set():
            out = subprocess.run(["ps", "-axo", "pid=,ppid=,rss="], capture_output=True, text=True)
            rows = [tuple(map(int, line.split())) for line in out.stdout.splitlines()]
            kids, tree = {}, {me}
            for pid, ppid, _ in rows:
                kids.setdefault(ppid, []).append(pid)
            stack = [me]
            while stack:
                for k in kids.get(stack.pop(), []):
                    tree.add(k)
                    stack.append(k)
            rss = {pid: kb for pid, _, kb in rows}
            self.peak_total = max(self.peak_total, sum(rss.get(p, 0) for p in tree) / 1024)
            self.peak_main = max(self.peak_main, rss.get(me, 0) / 1024)
            time.sleep(self.every_s)


def prepare(route_id, pool):
    s = ApiSettings(cache_dir=WORK / "http", dem_cache=WORK / "dem", offline=True)
    client = make_client(s)
    client.__class__ = Replay
    route = json.loads((WORK / f"api/routes/{route_id}.json").read_text())
    lat = [p[1] for p in route["coordinates"]]
    lon = [p[0] for p in route["coordinates"]]
    ctx = Context(client=client, dem_cache=s.dem_cache, workers=4, pool=pool)
    t = time.perf_counter()
    res = analyze(ctx, lat, lon, DEPARTURE, now=NOW)
    if res["errors"] or client.stats.get("requests"):
        raise RuntimeError(f"Replay incomplete: {res['errors']} {dict(client.stats)}")
    return res["model_inputs"], time.perf_counter() - t, route["distance_m"]


def physical(m, window_m=mi.WINDOW_M):
    """Open-Meteo, 10 m smoothing: the inputs behind every shown estimate."""
    src = m["source"]
    wins = mi.windows(
        src["points"].distance_m, src["rows"], src["controls"], src["unit_at"], window_m
    )
    items = mi.physical(
        src["points"], src["frame"], src["z"], wins, src["units"], m["departure"], src["events"]
    )
    return {
        (k[1], k[3]): ph for k, ph in items if k[0] == "open_meteo" and k[2] == mi.SMOOTHING_M[0]
    }


def simulate_rate(task):
    """dataset.generation.run_one's simulator call, unchanged, on one real window."""
    road_id, ph, config, seed, *rest = task
    samples = rest[0] if rest else SAMPLES
    v = dict(zip(KEYS, config))
    vehicle = VehicleConfiguration(
        v["vehicle_type"],
        v["drivetrain"],
        TireConfiguration(v["tire_type"], v["traction_device"]),
        v["transmission"],
        *PRESETS[v["vehicle_type"]],
    )
    speed = kmh_to_mps(v["speed_kmh"])
    start = time.perf_counter()
    sections = friction_profile(
        road_id, ph.surface, ph.states, vehicle.tire, ph.end, mode="synthetic", speed_mps=speed
    )
    result = simulate(
        vehicle,
        sections,
        ph.surface,
        ph.profile,
        ph.geometry,
        ph.end,
        speed,
        parameters=Assumptions(
            SYNTHETIC_UTILIZATION[vehicle.drivetrain], 0.012, rolling_basis="background"
        ),
        snow_model=SnowModel("synthetic_depth", k_underbody=0.1),
        mode="synthetic",
        mixed_surface_policy="synthetic_mixture",
        weighting="equal",
        config=Settings(samples, seed, 128, "combined"),
    )
    r = result.route
    rate = r["route_exceedance_rate"]
    eligible = (
        np.isfinite(rate)
        and r["route_evaluable_sample_count"] >= 0.9 * samples
        and r["route_coverage_ratio"] >= 0.9
    )
    return {
        "sim": float(rate),
        "sim_eligible": bool(eligible),
        "sim_s": time.perf_counter() - start,
    } | {k: float(r[f"{k}_exceedance_rate"]) for k in PHYSICAL}


def concordance(frame, value):
    """Share of vehicle pairs ordered the same way by model and simulator, beyond noise."""
    agree = total = 0
    for _, g in frame.groupby(["route", "window", "scenario"]):
        g = g.set_index("config")
        for a, b in combinations(g.index, 2):
            ds = g.sim[a] - g.sim[b]
            if abs(ds) < NOISE:
                continue
            total += 1
            agree += np.sign(g[value][a] - g[value][b]) == np.sign(ds)
    return {"pairs": total, "concordant": round(agree / total, 3) if total else None}


def metrics(err):
    err = np.asarray(err, float)
    if not len(err):
        return {"n": 0}
    return {
        "n": len(err),
        "mae": round(float(np.abs(err).mean()), 4),
        "rmse": round(float(np.sqrt((err**2).mean())), 4),
        "bias": round(float(err.mean()), 4),
        "p95_abs": round(float(np.percentile(np.abs(err), 95)), 4),
        "max_abs": round(float(np.abs(err).max()), 4),
    }


def feature_status(x, dom):
    """available / tail / outside / missing per used numeric input, as frozen.check judges it."""
    out = {}
    for name, r in dom.iterrows():
        v = x[name]
        out[name] = (
            "missing"
            if pd.isna(v)
            else "outside"
            if v < r["min"] - 1e-9 or v > r["max"] + 1e-9
            else "tail"
            if v < r.p01 or v > r.p99
            else "available"
        )
    return out


def full_route_features(ph):
    """The route as one road, to show what applying the model without windows would mean."""
    f = mi.extract(
        mi.PLACEHOLDER, (ph.geometry, ph.profile, None), ph.surface, ph.weather, ph.end, ph.states
    )
    raw = pd.DataFrame([f])
    return mi.pilot_inputs(raw.drop(columns=list(mi.SPATIAL))).join(raw[list(mi.SPATIAL)]).iloc[0]


def latency(m):
    """Cold: release, checksums, training ranges and the first call. Warm: later calls."""
    frozen.release.cache_clear()
    frozen.domain.cache_clear()
    one = [dict(zip(KEYS, CONFIGS[0]))]
    grid = [
        dict(zip(KEYS, CONFIGS[0])) | {"drivetrain": d, "tire_type": t}
        for d in ("fwd", "rwd", "awd", "four_wd")
        for t in ("all_season", "all_weather", "winter", "studded_winter")
    ]
    t = time.perf_counter()
    frozen.estimate(m["rows"], m["windows"], one)
    cold = time.perf_counter() - t
    warm = {}
    for name, vs in (("1_vehicle", one), ("16_vehicles", grid)):
        times = []
        for _ in range(20):
            t = time.perf_counter()
            frozen.estimate(m["rows"], m["windows"], vs)
            times.append(time.perf_counter() - t)
        warm[name] = {
            "median_s": round(float(np.median(times)), 4),
            "p95_s": round(float(np.percentile(times, 95)), 4),
        }
    return {"cold_s": round(cold, 3), "warm": warm, "rows_per_vehicle": len(m["rows"]) // 2}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--routes", default=",".join(ROUTES))
    ap.add_argument("--out", type=Path, default=ROOT / "data/processed/model_validation.json")
    args = ap.parse_args()
    memory = TreeMemory()
    predictor, _, info = frozen.release()
    dom = frozen.domain()
    rows, routes, latencies, audit = [], {}, {}, []
    with ProcessPoolExecutor(4) as pool:
        for name in args.routes.split(","):
            m, replay_s, length = prepare(ROUTES[name], pool)
            if name == "stowe":
                latencies = latency(m)
            win = physical(m)
            full = physical(m, window_m=np.inf)
            base = m["rows"].xs(
                ("open_meteo", mi.SMOOTHING_M[0]), level=("provider", "smoothing_m")
            )
            infos = {w.index: w.info for w in m["windows"]}
            checks = {k: frozen.check(r, infos[k[1]], dom) for k, r in base.iterrows()}
            vehicles = [dict(zip(KEYS, c)) for c in CONFIGS]
            est = frozen.estimate(m["rows"], m["windows"], vehicles)
            route_status = {
                (n, s["scenario"]): s for n, r in enumerate(est["results"]) for s in r["scenarios"]
            }
            x = pd.concat([base.assign(**v, config=n) for n, v in enumerate(vehicles)])
            pred = predictor.predict_batch(
                x.drop(columns=["config", "_unknown_state_share"]).reset_index(drop=True)
            ).prediction_clipped.to_numpy()
            tasks, meta = [], []
            for i, ((scenario, w), r) in enumerate(x.iterrows()):
                c = int(r.config)
                # The status the app shows: window checks plus the tire and device checks.
                status, found = checks[(scenario, w)]
                found = [q["message"] for q in found if q["status"] in ("outside", "insufficient")]
                extra = frozen.vehicle_check(vehicles[c], base.loc[(scenario, w)], dom)
                status = frozen.worst([status, *(a for a, _ in extra)])
                seed = 1000 * c + 10 * w + mi.SCENARIOS.index(scenario)
                tasks.append((f"{name}:{w}", win[(scenario, w)], CONFIGS[c], seed))
                meta.append(
                    {
                        "route": name,
                        "level": "window",
                        "window": w,
                        "scenario": scenario,
                        "config": c,
                        "model": float(pred[i]),
                        "status": status,
                        "reasons": "; ".join([*found, *(m for _, m in extra)]),
                    }
                )
            for scenario in mi.SCENARIOS:
                for c in range(len(CONFIGS)):
                    s = route_status[(c, scenario)]
                    tasks.append((f"{name}:full", full[(scenario, 0)], CONFIGS[c], 99 + c))
                    meta.append(
                        {
                            "route": name,
                            "level": "route",
                            "window": -1,
                            "scenario": scenario,
                            "config": c,
                            "status": s["status"],
                            "model_lower": s["lower"],
                            "model_upper": s["upper"],
                        }
                    )
            t = time.perf_counter()
            results = list(pool.map(simulate_rate, tasks, chunksize=4))
            print(
                f"{name}: {len(tasks)} simulations in {time.perf_counter() - t:.0f} s", flush=True
            )
            rows += [a | b for a, b in zip(meta, results)]
            for w, r in base.xs("none", level="scenario").iterrows():
                audit += [
                    {"route": name, "level": "window", "feature": k, "status": v}
                    for k, v in feature_status(r, dom).items()
                ]
            whole = feature_status(full_route_features(full[("none", 0)]), dom)
            audit += [
                {"route": name, "level": "full_route", "feature": k, "status": v}
                for k, v in whole.items()
            ]
            routes[name] = {
                "length_km": round(length / 1000, 2),
                "windows": len(m["windows"]),
                "window_km": round(np.mean([w.end_m - w.start_m for w in m["windows"]]) / 1000, 2),
                "replay_s": round(replay_s, 1),
            }
    memory.stop.set()

    df = pd.DataFrame(rows)
    wdf = df[df.level == "window"].copy()
    wdf["err"] = wdf.model - wdf.sim
    usable = wdf.sim_eligible & wdf.status.isin(["supported", "limited"])
    rdf = df[df.level == "route"].copy()
    sim_w = wdf.groupby(["route", "scenario", "config"]).sim.agg(["max", "sum"])
    rdf = rdf.join(sim_w, on=["route", "scenario", "config"])
    rdf["sim_lower"], rdf["sim_upper"] = rdf["max"], rdf["sum"].clip(upper=1)
    rdf["sim_within_own_bounds"] = (rdf.sim >= rdf.sim_lower - NOISE) & (
        rdf.sim <= rdf.sim_upper + NOISE
    )
    has = rdf.model_lower.notna()
    rdf["sim_within_model_bounds"] = np.where(
        has, (rdf.sim >= rdf.model_lower - NOISE) & (rdf.sim <= rdf.model_upper + NOISE), np.nan
    )
    big = wdf[usable & (wdf.err.abs() >= 0.25)]
    summary = {
        "about": "Simulator agreement on identical inputs, not real-world validation",
        "departure_utc": DEPARTURE.isoformat(),
        "samples_per_configuration": SAMPLES,
        "configs": [dict(zip(KEYS, c)) for c in CONFIGS],
        "model": info,
        "routes": routes,
        "coverage": {
            "windows": int(wdf.groupby(["route", "window"]).ngroups),
            "window_rows": len(wdf),
            "status_counts": wdf.status.value_counts().to_dict(),
            "simulator_ineligible": int((~wdf.sim_eligible).sum()),
            "route_status": rdf.groupby("route")
            .status.agg(lambda s: s.value_counts().to_dict())
            .to_dict(),
            "rejection_reasons": wdf[wdf.status.isin(["outside", "insufficient"])]
            .reasons.str.split("; ")
            .explode()
            .str.replace(r" = [\d.e+-]+,", " =", regex=True)
            .value_counts()
            .head(15)
            .to_dict(),
        },
        "window_agreement": {
            "in_domain": metrics(wdf.err[usable]),
            "supported_only": metrics(wdf.err[usable & (wdf.status == "supported")]),
            "outside_domain_for_reference": metrics(wdf.err[wdf.sim_eligible & ~usable]),
            "by_route": {r: metrics(g.err) for r, g in wdf[usable].groupby("route")},
            "by_scenario": {r: metrics(g.err) for r, g in wdf[usable].groupby("scenario")},
            "by_config": {
                " ".join(map(str, CONFIGS[c])): metrics(g.err)
                for c, g in wdf[usable].groupby("config")
            },
            "nonzero_sim": metrics(wdf.err[usable & (wdf.sim > 0.01)]),
            "large_disagreements": big[["route", "window", "scenario", "config", "model", "sim"]]
            .round(3)
            .to_dict("records"),
        },
        "vehicle_ordering": {
            "windows_in_domain": concordance(wdf[usable], "model"),
            "routes_lower_bound": concordance(
                rdf[has & rdf.sim_eligible].assign(model=rdf.model_lower), "model"
            ),
        },
        "route_bounds": {
            "full_route_simulations": len(rdf),
            "eligible": int(rdf.sim_eligible.sum()),
            "sim_within_its_window_bounds": round(
                float(rdf.sim_within_own_bounds[rdf.sim_eligible].mean()), 3
            ),
            "with_model_estimate": int(has.sum()),
            "sim_within_model_bounds": round(
                float(rdf.sim_within_model_bounds[has & rdf.sim_eligible].mean()), 3
            )
            if (has & rdf.sim_eligible).any()
            else None,
            "lower_bound_error": metrics((rdf.model_lower - rdf.sim)[has & rdf.sim_eligible]),
            "upper_minus_lower_mean": round(
                float((rdf.model_upper - rdf.model_lower)[has].mean()), 3
            )
            if has.any()
            else None,
        },
        "feature_audit": {
            level: {
                "counts": g.status.value_counts().to_dict(),
                "outside_by_feature": g[g.status == "outside"].feature.value_counts().to_dict(),
                "tail_by_feature": g[g.status == "tail"].feature.value_counts().head(12).to_dict(),
                "missing_by_feature": g[g.status == "missing"].feature.value_counts().to_dict(),
            }
            for level, g in pd.DataFrame(audit).groupby("level")
        },
        "training_length_m": {
            "min": float(dom.loc["total_distance_m", "min"]),
            "max": float(dom.loc["total_distance_m", "max"]),
        },
        "latency": latencies,
        "memory_mb": {
            "peak_total_incl_workers": round(memory.peak_total),
            "peak_main": round(memory.peak_main),
        },
        "simulation_s": {
            "window_median": round(float(wdf.sim_s.median()), 3),
            "route_median": round(float(rdf.sim_s.median()), 3),
        },
    }
    args.out.write_text(json.dumps(summary, indent=2, default=float) + "\n")
    df.to_csv(args.out.with_suffix(".csv"), index=False)
    print(json.dumps(summary, indent=2, default=float))


if __name__ == "__main__":
    main()
