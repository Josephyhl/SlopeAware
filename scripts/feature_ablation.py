"""Phase 10C.3C: feature inventory and ablations on the 50k dynamic-speed dataset.

inventory  one row per experimental model input: definition, source, roles, missingness,
           redundancy and gain importance (data/experiments/feature_selection)
ablation   XGBoost + dynamic interactions without each candidate feature or group, five seeds,
           same cohorts and hyperparameters as 10C.3B
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dynamic_training as dt  # noqa: E402
import dynamic_training_50k as d50  # noqa: E402
import model_diagnostics as md  # noqa: E402

from slopeaware.dataset.schema import CATEGORIES, GROUPS  # noqa: E402
from slopeaware.ml import frozen  # noqa: E402
from slopeaware.ml import v2 as ex  # noqa: E402

OUT = ROOT / "data/experiments/feature_selection"
SEEDS = range(5)
NET = ["avg_grade_pct"]
GAIN_LOSS = ["elevation_gain_m", "elevation_loss_m"]
TURNING = ["total_abs_heading_change_deg"]
# Plain counts only; stop positions, uphill restarts and stop-surface interactions stay.
STOPS = ["stop_sign_count", "uphill_stop_count", "downhill_stop_count"]
VARIANTS = {
    "baseline": [],
    "- net grade": NET,
    "- elevation gain": ["elevation_gain_m"],
    "- elevation loss": ["elevation_loss_m"],
    "- total turning angle": TURNING,
    "- stop counts": STOPS,
    "- transmission": ["transmission"],
    "- terrain group": NET + GAIN_LOSS,
    "- geometry group": TURNING + STOPS,
    "- all candidates": NET + GAIN_LOSS + TURNING + STOPS + ["transmission"],
}
WEATHER = ["wind_speed", "wind_direction", "wind_gust", "shortwave_radiation", "cloud_cover"]
SETS = (
    "all",
    "fixed all",
    "fixed representative, real",
    "fixed stress, real",
    "expansion, all",
    "all partial ice",
    "all deep snow (>= 8 cm)",
    "all steep (>= 15% over 20 m)",
    "all tight junction (radius <= 15 m)",
    "all uphill restart (stop on >= 6%)",
    "all driveway stratum",
    "unpaved (real)",
)


def _roles(c):
    """Where a model input comes from and what else uses it."""
    dyn = c.startswith("dyn_")
    surface = c.startswith(("estimated_", "steep_ice", "steep_snow", "icy", "snow_", "sharp_ice",
                            "sharp_snow", "max_grade_on", "max_curvature_on", "max_continuous_icy",
                            "max_continuous_snow", "steep_uphill_ice", "steep_downhill_ice",
                            "steep_uphill_snow", "steep_downhill_snow", "steep_curve_ice",
                            "steep_curve_snow", "max_uphill_grade_on", "max_downhill_grade_on",
                            "climb_ice", "max_icy", "min_icy", "steep_ice_max", "hazard_run",
                            "min_hazard", "steep_uphill_icy",
                            "steep_uphill_snow_stop"))  # fmt: skip
    if c in CATEGORIES or c == "speed_kmh":
        source = "user vehicle choice"
    elif dyn:
        source = "DSP-1 speed profile (typical driver)"
    elif surface:
        source = "surface reconstruction (weather, maintenance)"
    elif any(c in g for k, g in GROUPS.items() if k in ("roads", "maintenance")) or c.endswith(
        "_ratio"
    ):
        source = "OSM / VTrans road attributes"
    elif "stop" in c:
        source = "OSM traffic controls"
    else:
        source = "USGS 3DEP terrain and route geometry"
    return source


def _definition(c):
    for g in GROUPS.values():
        if c in g:
            return g[c]
    return {
        "dyn_min_speed_kmh": "Lowest local speed of the DSP-1 profile",
        "dyn_mean_speed_kmh": "Distance-weighted mean local speed",
        "dyn_slowed_ratio": "Share of length below the requested speed",
        "max_uphill_grade_20m_pct": "Steepest climb over 20 m",
        "max_downhill_grade_20m_pct": "Steepest descent over 20 m",
        "genuine_min_turn_radius_m": "Tightest turn not explained by map vertices, capped at 15 m",
        "tight_turn_count": "Turns of radius at most 15 m",
        "artifact_turn_count": "Turns attributed to map vertex artifacts",
    }.get(c, c.replace("_", " "))


def _units(c):
    for s, u in (("_pct", "%"), ("_m", "m"), ("_per_m", "1/m"), ("_deg", "deg"), ("_kmh", "km/h"),
                 ("_g", "g"), ("_cm", "cm"), ("_mm", "mm"), ("_c", "°C"), ("_ratio", "share"),
                 ("_count", "count"), ("_share", "share")):  # fmt: skip
        if c.endswith(s):
            return u
    return "category" if c in CATEGORIES else "-"


def inventory():
    params, _, used = ex.release_spec()
    cols = dt.columns(used, True)
    xt, yt, _ = d50.load("train")
    fitted, _ = dt.fit("xgb_dyn", cols, xt, yt, params, 0)
    names = fitted.named_steps["preprocess"].get_feature_names_out()
    gain = fitted.named_steps["model"].feature_importances_
    imp = {}
    for n, g in zip(names, gain, strict=True):
        part = n.split("__", 1)[1].removeprefix("missingindicator_")
        raw = next((c for c in CATEGORIES if part.startswith(c + "_")), part)
        imp[raw] = imp.get(raw, 0.0) + float(g)
    num = xt[[c for c in cols if c not in CATEGORIES]].astype(float)
    r = num.rank().corr().abs().to_numpy(copy=True)
    np.fill_diagonal(r, 0)
    corr = pd.DataFrame(r, num.columns, num.columns).fillna(0)
    fdom = frozen.domain()
    rows = []
    for c in cols:
        twin = corr[c].idxmax() if c in corr else None
        rows.append(
            dict(
                feature=c,
                definition=_definition(c),
                units=_units(c),
                source=_roles(c),
                frozen_v1_input=c in used,
                experimental_input=True,
                frozen_applicability=c in fdom.index,
                missing_share=round(float(xt[c].isna().mean()), 4),
                most_correlated=twin,
                spearman=round(float(corr.loc[c, twin]), 3) if twin else None,
                gain_importance=round(imp.get(c, 0.0), 5),
            )
        )
    t = pd.DataFrame(rows).sort_values("gain_importance", ascending=False)
    t["importance_rank"] = np.arange(1, len(t) + 1)
    t.to_csv(OUT / "inventory.csv", index=False)
    print(len(t), "inputs;", int((t.gain_importance < 1e-3).sum()), "below 0.001 gain")
    print(t[t.feature.isin(sum(VARIANTS.values(), []))][
        ["feature", "gain_importance", "importance_rank", "most_correlated", "spearman"]
    ].to_string(index=False))  # fmt: skip


def ablation():
    params, _, used = ex.release_spec()
    base = dt.columns(used, True)
    xt, yt, _ = d50.load("train")
    xv, yv, mv = d50.load("validation")
    masks = d50.sets(xv, yv, mv)
    y = yv.to_numpy()
    dev, _ = dt.development_inputs(md.routes(None))
    ok = dev.sim_eligible.astype(bool).to_numpy()
    routes = d50.long_routes()
    rows, preds, other = [], {}, []
    for name, drop in VARIANTS.items():
        cols = [c for c in base if c not in drop]
        dom = ex.domain(xt, cols)
        cov = d50.route_coverage(name, routes, dom, cols)[0] if routes is not None else {}
        ps = []
        for s in SEEDS:
            fitted, fit_s = dt.fit("xgb_dyn", cols, xt, yt, params, s)
            start = time.perf_counter()
            p = dt.predict(fitted, cols, xv)
            batch_s = time.perf_counter() - start
            one = xv.iloc[[0]]
            start = time.perf_counter()
            for _ in range(20):
                dt.predict(fitted, cols, one)
            single_ms = (time.perf_counter() - start) / 20 * 1000
            ps.append(p)
            for k in SETS:
                if k in masks:
                    rows.append(
                        dict(variant=name, seed=s, set=k) | ex.metrics(y[masks[k]], p[masks[k]])
                    )
            pdv = dt.predict(fitted, cols, dev)
            other.append(
                dict(
                    variant=name,
                    seed=s,
                    inputs=len(cols),
                    fit_s=fit_s,
                    batch_ms_per_1k=batch_s / len(xv) * 1e6,
                    single_row_ms=single_ms,
                    dev_mae=float(np.abs(pdv[ok] - dev.sim[ok]).mean()),
                    route_inputs_in_range=cov.get("inputs_in_range"),
                    route_covered=cov.get("covered"),
                )  # fmt: skip
            )
        preds[name] = np.mean(ps, axis=0)
        print(name, len(cols), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "ablation_seeds.csv", index=False)
    pd.DataFrame(other).to_csv(OUT / "ablation_cost.csv", index=False)
    boot = []
    pairs = [(k, "baseline") for k in VARIANTS if k != "baseline"]
    for k in SETS:
        if k in masks:
            m = masks[k]
            b = ex.bootstrap(y[m], {n: p[m] for n, p in preds.items()}, mv.group[m], pairs)
            boot.append(b.assign(set=k))
    pd.concat(boot).to_csv(OUT / "ablation_bootstrap.csv", index=False)
    (OUT / "weather_inputs.json").write_text(
        json.dumps({w: [c for c in base if w in c] for w in WEATHER}, indent=1)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["inventory", "ablation"])
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    inventory() if a.stage == "inventory" else ablation()
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20
    print(f"{a.stage}: {time.perf_counter() - start:.0f}s, peak {peak:.0f} MiB")
