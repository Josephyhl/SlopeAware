"""The frozen v1.0 release applied to real routes: applicability checks and route bounds.

The model estimates the share of 2,000 simulator trials with any exceeded traction, braking,
cornering, hill-start or clearance limit on one training-sized road. It is not an accident
probability, an accessibility guarantee or a safety recommendation.
"""

import json
import threading
import time
from dataclasses import dataclass
from functools import lru_cache, wraps
from pathlib import Path

import numpy as np
import pandas as pd

from ..dataset.features import SPATIAL, pilot_inputs
from ..dataset.schema import CATEGORIES
from .dataset import COLUMNS
from .inference import load_release

ROOT = Path(__file__).resolve().parents[3]
RELEASE = ROOT / "artifacts/releases/v1.0"
DATASET = ROOT / "data/datasets/large_v1"
STATUSES = ("supported", "limited", "insufficient", "outside")
BLOCKING = ("insufficient", "outside")
USER = (*CATEGORIES, "speed_kmh")
SPEED_KMH = (5.0, 40.0)
OTHER_SPEED = "Training speeds were 5–40 km/h"
# Shares of a window above which data gaps or untrained materials stop the estimate.
MAX_UNKNOWN_MATERIAL = 0.2
MAX_UNTRAINED_MATERIAL = 0.05
SMOOTHING_SPREAD = 0.05
DEEP_SNOW_CM = 20.0
# Out-of-range inputs that the simulator never reads and that move predictions little are
# warnings; every other input is a physical driver or derived from one and stops the window.
# Evidence: docs/route_domain_width.md (permutation importance, refits, simulator invariance).
CONTEXTUAL = {
    "avg_road_width_m": "no simulator limit uses road width, and the model's response is flat "
    "above 8 m",
    "maintenance_observation_coverage_ratio": "it records data availability, not road physics",
}
# Phase 10B check against the simulator on five real routes (scripts/models/model_validation.py).
# Until route-level bounds are validated they are diagnostics, not intervals.
SIMULATOR_CHECK = {
    "route_bounds_validated": False,
    "route_bounds_coverage": 0.46,
    "route_runs": 50,
    "window_mae": 0.081,
    "window_max_abs_error": 0.598,
    "ordering_agreement": 0.965,
}
LIMITATIONS = (
    "The value is the share of simulated trials in which a modelled vehicle exceeds a "
    "traction, braking, cornering, hill-start or clearance limit. It is not an accident "
    "probability, a guarantee that the road is passable, or advice to drive.",
    "The simulator's friction, snow and vehicle parameters come from literature ranges and "
    "have not been calibrated against real driving.",
    "The vehicle travels at one steady speed; slowing for curves, junctions and traffic is "
    "not modelled.",
    "Road surface states are reconstructed from weather; no road observations are used.",
    "Route bounds combine window values and are not validated: against the simulator on five "
    "real routes they contained the simulated route value in 46% of cases.",
)


class ModelUnavailable(RuntimeError):
    pass


def _loaded_once(load):
    """Keep the first result, and let callers that arrive during the load wait for it."""
    cached, lock = lru_cache(maxsize=1)(load), threading.RLock()

    @wraps(load)
    def loaded():
        with lock:
            return cached()

    loaded.cache_clear = cached.cache_clear
    return loaded


@_loaded_once
def release():
    """Load once; refuses changed files and a schema that differs from the feature code."""
    start = time.perf_counter()
    try:
        predictor = load_release(RELEASE)
    except FileNotFoundError as e:
        raise ModelUnavailable(f"Model release not found: {e.filename}") from e
    schema = json.loads((RELEASE / "feature_schema.json").read_text())
    pre = predictor.pipeline.named_steps["preprocess"]
    fitted = [c for name, _, cols in pre.transformers_ if name != "remainder" for c in cols]
    if schema["inputs"] != [*COLUMNS, *SPATIAL] or sorted(schema["used"]) != sorted(fitted):
        raise ModelUnavailable("Feature schema differs from the release")
    summary = json.loads((RELEASE / "evaluation_summary.json").read_text())
    manifest = json.loads((RELEASE / "manifest.json").read_text())
    sums = dict(
        reversed(line.split("  "))
        for line in (RELEASE / "checksums.sha256").read_text().splitlines()
    )
    info = {
        "name": manifest["model"],
        "version": manifest["version"],
        "sha256": sums["model.joblib"],
        "checksums_verified": True,
        "target": "Share of 2,000 simulator trials with any exceeded vehicle limit",
        "test_mae": round(summary["test"]["mae"]["estimate"], 4),
        "test_p95_abs_error": round(summary["test"]["p95_ae"]["estimate"], 4),
        "used_inputs": len(schema["used"]),
        "load_s": round(time.perf_counter() - start, 3),
    }
    return predictor, schema["used"], info


@_loaded_once
def domain():
    """Range of every used numeric input over eligible training rows (no labels are read)."""
    split = pd.read_csv(DATASET / "splits.csv", usecols=["scenario_id", "split"])
    meta = pd.read_csv(DATASET / "metadata.csv", usecols=["scenario_id", "quality"])
    ids = split.merge(meta).query("split == 'train' and quality == 'eligible'").scenario_id
    raw = pd.read_csv(DATASET / "features.csv").set_index("scenario_id").loc[ids]
    x = pilot_inputs(raw.drop(columns=list(SPATIAL))).join(raw[list(SPATIAL)])
    _, used, _ = release()
    num = x[[c for c in used if c not in USER]].astype(float)
    dom = pd.DataFrame(
        {
            "min": num.min(),
            "p01": num.quantile(0.01),
            "p99": num.quantile(0.99),
            "max": num.max(),
            "missing": num.isna().mean(),
        }
    ).assign(rows=len(num))
    devices = x[x.traction_device != "none"]
    dom.attrs = {
        "combinations": set(zip(x.tire_type, x.traction_device)),
        "device_bare_max": float((devices.estimated_dry_ratio + devices.estimated_wet_ratio).max()),
        "device_asphalt_min": float(devices.asphalt_ratio.min()),
        "snow_free_unpaved": bool(snow_free_unpaved(x).any()),
    }
    return dom


def snow_free_unpaved(x):
    """Whether a window, or each training road, is mostly gravel or dirt with no snow on it, as
    the model's inputs define snow: a window under ice alone counts too."""
    return (x["gravel_ratio"] + x["dirt_ratio"] > 0.5) & (x["estimated_snow_covered_ratio"] == 0)


def overrated_ice(row):
    """Whether a window has ice on which the training data had clearly more grip than vehicle
    tests show: ice without snow on it, or any ice near freezing (docs/ice_discrepancy_13_3.md)."""
    snow, temperature = row["estimated_snow_covered_ratio"], row["estimated_surface_temperature_c"]
    return row["estimated_icy_ratio"] > 0 and (snow < 1 - 1e-9 or temperature > -1)


def road_limits():
    """What a road alone may not exceed for an estimate, for `pipeline.model.divide`; None if the
    release is not installed."""
    try:
        dom = domain()
    except (ModelUnavailable, FileNotFoundError):
        return None
    slack = 1e-9
    return {
        "climb_pct": dom["max"]["max_uphill_grade_pct"] + slack,
        "descent_pct": dom["max"]["max_downhill_grade_pct"] + slack,
        "curvature_per_m": dom["max"]["max_abs_curvature_per_m"] + slack,
        "length_m": dom["min"]["total_distance_m"],
        "unknown_material": MAX_UNKNOWN_MATERIAL,
        "untrained_material": MAX_UNTRAINED_MATERIAL,
    }


def _fmt(v):
    return f"{v:.4g}"


@dataclass(frozen=True)
class Ranges:
    """The training ranges as arrays, to compare every window with every input at once."""

    names: tuple
    low: np.ndarray
    high: np.ndarray
    p01: np.ndarray
    p99: np.ndarray
    complete: np.ndarray

    @classmethod
    def of(cls, dom):
        columns = (dom[k].to_numpy(float) for k in ("min", "max", "p01", "p99"))
        return cls(tuple(dom.index), *columns, dom.missing.to_numpy() == 0)

    def noticed(self, frame):
        """Per row, the inputs that are missing or not well inside the training range: every
        other one gives no reason."""
        v = frame[list(self.names)].to_numpy(float)
        with np.errstate(invalid="ignore"):
            inside = (v >= self.low - 1e-9) & (v <= self.high + 1e-9)
            inside &= (v >= self.p01) & (v <= self.p99)
        missing = np.isnan(v) & ~self.complete
        return [np.flatnonzero(row) for row in ~(inside | missing)]


def _share(x):
    return f"{x:.0%}" if round(100 * x) else "under 1%"


def check(row, info, dom, noticed=None):
    """(status, reasons) for one window under one scenario, before the vehicle is known.

    `noticed` are positions in `dom` that may need a reason (`Ranges.noticed`); all by default.
    """
    reasons = []

    def add(status, message, feature=None):
        reasons.append({"status": status, "feature": feature, "message": message})

    unknown_state = row["_unknown_state_share"]
    if unknown_state > 0:
        text = f"Surface state unknown on {_share(unknown_state)} of the length"
        add("insufficient", text, "surface_state")
    elif snow_free_unpaved(row) and not dom.attrs["snow_free_unpaved"]:
        text = (
            "Mostly gravel or dirt without snow: no road in the training dataset had this "
            "combination of material and snow"
        )
        add("outside", text, "snow_free_unpaved")
    elif overrated_ice(row):
        text = (
            "Ice without snow on it, or near freezing: vehicle tests show less grip there than "
            "the model was trained with"
        )
        add("outside", text, "ice")
    unknown = info["unknown_material_share"]
    if unknown > 0:
        status = "insufficient" if unknown > MAX_UNKNOWN_MATERIAL else "limited"
        add(status, f"Surface material unknown on {_share(unknown)}", "unknown_material")
    if info["untrained_material_share"] > 0:
        add(
            "outside" if info["untrained_material_share"] > MAX_UNTRAINED_MATERIAL else "limited",
            f"{', '.join(map(label, info['untrained_materials']))} on "
            f"{_share(info['untrained_material_share'])}; "
            "training roads were asphalt, gravel or dirt",
            "untrained_material",
        )
    if info.get("assumed_share"):
        add("limited", f"Rests on an assumption for {_share(info['assumed_share'])}", "assumption")
    at = info.get("at_m", {})
    for name, r in (dom if noticed is None else dom.iloc[noticed]).iterrows():
        v = row[name]
        here = f" at km {at[name] / 1000:.1f}" if name in at else ""
        if pd.isna(v):
            if r.missing == 0 and name == "avg_road_width_m":
                why = (
                    "mapped width is right-of-way, not carriageway"
                    if info.get("right_of_way_width_share", 0) > 0
                    else "no mapped width"
                )
                add("limited", f"Road width unknown ({why}); the fitted median is used", name)
            elif r.missing == 0:
                add("insufficient", f"{name} is missing", name)
        elif v < r["min"] - 1e-9 or v > r["max"] + 1e-9:
            span = f"{name} = {_fmt(v)}{here}, training range {_fmt(r['min'])}–{_fmt(r['max'])}"
            if name in CONTEXTUAL:
                add(
                    "limited",
                    f"{span}; not used to stop the estimate because {CONTEXTUAL[name]}",
                    name,
                )
            else:
                add("outside", span, name)
        elif v < r.p01 or v > r.p99:
            add("limited", f"{name} = {_fmt(v)}{here}, beyond 98% of training roads", name)
    if info["traffic_signals"]:
        text = f"{info['traffic_signals']} traffic signal(s); stops there are not modelled"
        add("limited", text, "traffic_signals")
    if row["estimated_snow_depth_cm"] >= DEEP_SNOW_CM:
        add("limited", "Snow 20 cm or deeper, where test errors were largest", "deep_snow")
    if row["paved_ratio"] > 0 and row["unpaved_ratio"] > 0:
        text = "Mixed paved and unpaved surface, where test errors were higher"
        add("limited", text, "mixed_surface")
    if 0 < row["estimated_icy_ratio"] < 1:
        add("limited", "Ice on part of the length; partial ice was rare in training", "partial_ice")
    if abs(row["estimated_surface_temperature_c"]) <= 1:
        text = "Surface within 1 °C of freezing, where test errors were higher"
        add("limited", text, "near_freezing")
    status = max((r["status"] for r in reasons), key=STATUSES.index, default="supported")
    return status, reasons


def label(key):
    return key.replace("_", " ")


def vehicle_check(v, row, dom):
    """Tire and traction device combinations that no eligible training row had."""
    tire, device = v["tire_type"], v["traction_device"]
    support = dom.attrs
    if (tire, device) not in support["combinations"]:
        name = label(device)
        return [("outside", f"No eligible training road has {label(tire)} tires with {name}")]
    if device == "none":
        return []
    bare = row["estimated_dry_ratio"] + row["estimated_wet_ratio"]
    out = []
    if bare > support["device_bare_max"] + 1e-9:
        out.append(
            (
                "outside",
                f"{label(device).capitalize()} were only simulated on fully snow-covered roads; "
                f"{bare:.0%} is bare",
            )
        )
    if row["asphalt_ratio"] < support["device_asphalt_min"] - 1e-9:
        out.append(("outside", f"{label(device).capitalize()} were only simulated on asphalt"))
    return out


def worst(statuses):
    return max(statuses, key=STATUSES.index, default="supported")


def estimate(rows, windows, vehicles, provider="open_meteo"):
    """Model estimates for each vehicle and maintenance scenario, with route bounds.

    A route event happens if any window has one, so exact window values p would put the route
    value between max(p) and min(1, sum(p)). Model errors are not in these bounds, so they are
    reported as diagnostics (SIMULATOR_CHECK), not as route intervals.
    """
    predictor, _, model = release()
    dom = domain()
    start = time.perf_counter()
    rows = rows.xs(provider, level="provider")
    base = rows.xs(10.0, level="smoothing_m")
    info = {w.index: w.info for w in windows}
    noticed = Ranges.of(dom).noticed(base)
    records = dict(zip(base.index, base.to_dict("records")))
    checks = {k: check(r, info[k[1]], dom, seen) for (k, r), seen in zip(records.items(), noticed)}

    inputs = rows.drop(columns=["_unknown_state_share"])
    x = pd.concat([inputs.assign(**v) for v in vehicles], ignore_index=True)
    pred = predictor.predict_batch(x)
    keys = [(n, *k) for n in range(len(vehicles)) for k in rows.index]
    # kept in the model's own precision: the route bounds are sums in that precision
    clipped = dict(zip(keys, pred.prediction_clipped.to_numpy()))
    complete = dict(zip(keys, pred.completeness.tolist()))
    scenario_names = list(base.index.get_level_values("scenario").unique())
    inference_s = time.perf_counter() - start

    out = []
    for n, v in enumerate(vehicles):
        speed_ok = SPEED_KMH[0] <= v["speed_kmh"] <= SPEED_KMH[1]
        scenarios = []
        for scenario in scenario_names:
            status, reasons, own = [], [], []
            for w in windows:
                s, rs = checks[(scenario, w.index)]
                where = f"km {w.start_m / 1000:.1f}–{w.end_m / 1000:.1f}"
                extra = [
                    {"status": a, "feature": "traction_device", "message": m}
                    for a, m in vehicle_check(v, records[(scenario, w.index)], dom)
                ]
                status.append(worst([s, *(e["status"] for e in extra)]))
                reasons += [r | {"where": where} for r in [*rs, *extra]]
                own.append([*rs, *extra])
            per_window = dict(zip(STATUSES, (status.count(s) for s in STATUSES)))
            values = np.array([clipped[(n, scenario, 10.0, w.index)] for w in windows])
            spreads = np.array(
                [
                    max(abs(clipped[(n, scenario, s, w.index)] - values[i]) for s in (5.0, 15.0))
                    for i, w in enumerate(windows)
                ]
            )
            usable = np.array([s not in BLOCKING for s in status])
            route_status = []
            if not speed_ok:
                route_status.append("outside")
                reasons.append(
                    {"status": "outside", "feature": "speed_kmh", "where": "route",
                     "message": OTHER_SPEED}
                )  # fmt: skip
            spread = float(spreads.max())
            if spread > SMOOTHING_SPREAD:
                route_status.append("limited")
                reasons.append(
                    {"status": "limited", "feature": "curvature", "where": "route",
                     "message": f"Window values move by up to {spread:.2f} when the map line is "
                     "smoothed over 5 or 15 m instead of 10 m"}
                )  # fmt: skip
            overall = worst([*status, *route_status])
            whole = overall not in BLOCKING
            completeness = float(min(complete[(n, scenario, 10.0, w.index)] for w in windows))
            usable &= speed_ok
            merged, place = merge_reasons(reasons)
            stopped = [] if speed_ok else [place["outside", OTHER_SPEED]]
            scenarios.append(
                {
                    "scenario": scenario,
                    "status": overall,
                    "lower": float(values.max()) if whole else None,
                    "upper": float(min(1.0, values.sum())) if whole else None,
                    "windows": len(windows),
                    "window_status": per_window,
                    "window_values": [
                        {
                            "start_m": w.start_m,
                            "end_m": w.end_m,
                            "status": status[i],
                            "value": float(values[i]) if usable[i] else None,
                            "smoothing_spread": round(float(spreads[i]), 3),
                            "reasons": [*stopped, *(place[same_reason(r)] for r in own[i])],
                        }
                        for i, w in enumerate(windows)
                    ],
                    "partial": None if whole else _partial(windows, values, usable, own),
                    "completeness": round(completeness, 3),
                    "smoothing_spread": round(spread, 3),
                    "reasons": merged,
                }
            )
        preset = [s for s in scenarios if s["scenario"] != "custom"]
        ok = [s for s in preset if s["lower"] is not None]
        out.append(
            {
                "vehicle": v,
                "scenarios": scenarios,
                "maintenance_range": {
                    "lower": min(s["lower"] for s in ok) if ok else None,
                    "upper": max(s["upper"] for s in ok) if ok else None,
                    "included": [s["scenario"] for s in ok],
                    "excluded": [s["scenario"] for s in preset if s["lower"] is None],
                },
            }
        )
    return {
        "model": model | {"training_rows": int(dom["rows"].iloc[0])},
        "provider": provider,
        "windows": [{"start_m": w.start_m, "end_m": w.end_m} for w in windows],
        "results": out,
        "simulator_check": SIMULATOR_CHECK,
        "limitations": list(LIMITATIONS),
        "inference_s": round(inference_s, 4),
    }


def _partial(windows, values, usable, own):
    """Bounds over the supported windows only, when others stop the route estimate.

    They describe the covered sections, not the route: an excluded section can only add events.
    """
    if not usable.any():
        return None
    total = windows[-1].end_m - windows[0].start_m
    covered = sum(w.end_m - w.start_m for w, u in zip(windows, usable) if u)
    return {
        "lower": float(values[usable].max()),
        "upper": float(min(1.0, values[usable].sum())),
        "covered_m": covered,
        "covered_share": round(covered / total, 3),
        "excluded": [
            {
                "start_m": w.start_m,
                "end_m": w.end_m,
                "reasons": list(dict.fromkeys(r["message"] for r in rs if r["status"] in BLOCKING)),
            }
            for w, u, rs in zip(windows, usable, own)
            if not u
        ],
    }


def same_reason(reason):
    """What two reasons have in common when they differ only in the place."""
    return reason["status"], reason["message"]


def merge_reasons(reasons):
    """One entry per message, worst first, listing every place it applies; and the position of
    each entry by `same_reason`."""
    merged = {}
    for r in reasons:
        merged.setdefault(same_reason(r), r | {"where": []})["where"].append(r["where"])
    order = sorted(merged.values(), key=lambda r: -STATUSES.index(r["status"]))
    out = [r | {"where": ", ".join(dict.fromkeys(r["where"]))} for r in order]
    return out, {same_reason(r): i for i, r in enumerate(out)}
