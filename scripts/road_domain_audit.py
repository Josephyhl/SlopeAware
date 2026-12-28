"""Phase 10C.3B road-domain audit.

physics   what the simulator leaves out at higher speeds, per speed
matrix    every predictive input and hard rule against real road data: training ranges,
          out-of-range shares on real windows and development routes, by distance
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "data/experiments/v2_dynamic_50k"
G, RHO = 9.81, 1.2
# Assumed drag areas (Cd x frontal area) and masses; typical published magnitudes, not measured.
VEHICLES = {"sedan": (0.65, 1500), "pickup": (1.1, 2300)}


def physics():
    from slopeaware.friction.evidence import registry
    from slopeaware.vehicle.speed_profile import DRIVERS

    reg = registry("unpaved-v2-evidence")
    speed_domains = sum(p.speed_range_mps is not None for p in reg)
    mu = {
        c: np.mean(
            [
                p.band.central
                for p in reg
                if p.material.value == "asphalt"
                and p.condition == c
                and p.direction == "traction"
                and p.device == "none"
            ]
        )
        for c in ("wet", "packed_snow", "ice")
    }
    rows = []
    for kmh in (20, 40, 60, 80, 100, 130):
        v = kmh / 3.6
        out = dict(speed_kmh=kmh)
        for name, (cda, mass) in VEHICLES.items():
            g = 0.5 * RHO * cda * v**2 / mass / G
            out[f"omitted_drag_g_{name}"] = g
            out[f"drag_over_rolling_{name}"] = g / 0.012
            out[f"drag_share_ice_traction_{name}"] = g / mu["ice"]
        out["stop_on_ice_m"] = v**2 / (2 * mu["ice"] * G)
        out["stop_on_packed_snow_m"] = v**2 / (2 * mu["packed_snow"] * G)
        out["typical_driver_braking_m"] = v**2 / (2 * DRIVERS["typical"].decel_mps2)
        rows.append(out)
    t = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT / "physics_check.csv", index=False)
    meta = dict(
        registry_rows=len(reg),
        rows_with_speed_domain=speed_domains,
        central_asphalt_traction=mu,
        rolling_coefficient=0.012,
    )
    (OUT / "physics_check.json").write_text(json.dumps(meta, indent=1))
    print(t.round(3).to_string(), meta)


CATEGORIES_ = {
    "interstate / motorway": ("motorway",),
    "ramps and links": (
        "motorway_link",
        "trunk_link",
        "primary_link",
        "secondary_link",
        "tertiary_link",
    ),
    "state highway (trunk, primary)": ("trunk", "primary"),
    "secondary": ("secondary",),
    "rural (tertiary, unclassified)": ("tertiary", "unclassified"),
    "residential": ("residential", "living_street"),
    "service and driveways": ("service",),
    "track": ("track",),
}
PAVED = ("asphalt", "concrete")
# Inputs whose definitions differ between sources, found in this audit.
DEFINITIONS = {
    "max_uphill_grade_pct": "5 m interval grade; the domain check should use the 20 m window",
    "max_uphill_grade_20m_pct": "20 m window, the same in training and live (kinematics.py)",
    "max_curvature_per_m": "10 m smoothing; includes polyline artifacts (genuine turns separate)",
    "stop_count": "real windows count every stop node; live counts stops facing travel only",
    "avg_road_width_m": "right-of-way where tagged so; removed from experimental inputs",
    "speed_kmh": "requested speed; frozen model 5-40 km/h, dsp-1 labels capped at 60 km/h",
    "material": "untagged major roads: unknown live, class-default asphalt in 10C.3B windows",
}


def _windows(folders):
    from slopeaware.dataset.v2 import load_windows

    rows = []
    for f in folders:
        if not (ROOT / f / "cells").exists():
            continue
        for w in load_windows([ROOT / f], True):
            for p in w["pieces"]:
                rows.append(
                    dict(
                        folder=f,
                        window=w["id"],
                        split=w["split"],
                        stratum=w["stratum"],
                        highway=p["highway"],
                        length_m=p["end_m"] - p["start_m"],
                        material=p["material"],
                        bridge=p["bridge"],
                        inferred=p.get("material_source") == "class_default",
                    )
                )
    return pd.DataFrame(rows)


def long_route_windows():
    out = []
    for f in sorted((ROOT / "data/experiments/long_routes/segments").glob("*.pkl")):
        out += pd.read_pickle(f)["windows"]
    t = pd.DataFrame(out)
    t["length_m"] = t.end_m - t.start_m
    return t


def category(h):
    return next((k for k, v in CATEGORIES_.items() if h in v), "other")


def matrix():
    from dynamic_training import columns, load

    from slopeaware.ml import frozen
    from slopeaware.ml import v2 as ex

    params, _, used = ex.release_spec()
    cols = columns(used, True)
    xt, _, _ = load("train")
    routes = long_route_windows()
    w = routes.length_m.to_numpy()
    xr = routes[[f"x:{c}" for c in cols if f"x:{c}" in routes]].rename(columns=lambda c: c[2:])
    fdom = frozen.domain()
    feat = []
    for c in cols:
        numeric = c in xt and pd.api.types.is_numeric_dtype(xt[c])
        lo, hi = (xt[c].min(), xt[c].max()) if numeric else (np.nan, np.nan)
        row = dict(feature=c, train_min=lo, train_max=hi)
        v = pd.to_numeric(xr[c], errors="coerce").to_numpy() if c in xr and numeric else None
        if v is not None and np.isfinite(v).any():
            out = (v < lo - 1e-9) | (v > hi + 1e-9)
            row |= dict(
                route_min=np.nanmin(v),
                route_max=np.nanmax(v),
                route_outside_share=float((w * out).sum() / w.sum()),
                route_missing_share=float((w * np.isnan(v)).sum() / w.sum()),
            )
        if c in fdom.index:
            row |= dict(frozen_min=fdom.loc[c, "min"], frozen_max=fdom.loc[c, "max"])
        row["definition_note"] = DEFINITIONS.get(c, "")
        feat.append(row)
    feat = pd.DataFrame(feat)
    feat.to_csv(OUT / "audit_features.csv", index=False)

    # Hard rules on the development routes, by distance.
    reasons = routes.frozen_reasons.fillna("")
    rules = {
        "surface state unknown": reasons.str.contains("Surface state unknown"),
        "surface material unknown > 20%": reasons.str.contains("Surface material unknown"),
        "untrained material > 5%": reasons.str.contains("training roads were"),
        "feature outside training range": reasons.str.contains("training range"),
        "feature missing": reasons.str.contains("is missing"),
    }
    rule_rows = [
        dict(rule=k, blocked_distance_share=float((w * m).sum() / w.sum()),
             sole_reason_share=float((w * (m & (sum(rules.values()) == 1))).sum() / w.sum()))
        for k, m in rules.items()
    ]  # fmt: skip
    outside = reasons.str.extractall(r"(\w+) = [^;]*training range")[0]
    by_feature = (
        outside.reset_index(level=1, drop=True).to_frame("f").join(routes.length_m).groupby("f")
        .length_m.sum().div(w.sum()).sort_values(ascending=False)
    )  # fmt: skip
    speed_over = routes.posted_kmh.gt(60)
    rule_rows.append(
        dict(rule="posted speed above 60 km/h (physics, 10C.3B)",
             blocked_distance_share=float((w * speed_over).sum() / w.sum()))
    )  # fmt: skip
    rule_rows.append(
        dict(rule="posted speed above 40 km/h (frozen speed range)",
             blocked_distance_share=float((w * routes.posted_kmh.gt(40)).sum() / w.sum()))
    )  # fmt: skip
    pd.DataFrame(rule_rows).to_csv(OUT / "audit_rules.csv", index=False)
    by_feature.rename("distance_share").to_csv(OUT / "audit_outside_features.csv")

    # Road categories: training inventory, new windows, development-route distance.
    old = _windows(["data/raw/v2_real", "data/raw/v2_real_refined"])
    new = _windows(["data/raw/v2_real_10c3b", "data/raw/v2_real_ny"])
    cats = []
    routes["category"] = routes.highway.map(category)
    for name in [*CATEGORIES_, "other"]:
        r = routes[routes.category.eq(name)]
        o = old[old.highway.map(category).eq(name)]
        n = new[new.highway.map(category).eq(name)]
        cats.append(
            dict(
                category=name,
                v2_train_km=o[o.split.eq("train")].length_m.sum() / 1000,
                new_train_km=n[n.split.eq("train")].length_m.sum() / 1000,
                new_validation_km=n[n.split.eq("validation")].length_m.sum() / 1000,
                route_km=r.length_m.sum() / 1000,
                route_share=r.length_m.sum() / w.sum(),
                frozen_usable_share=float(
                    r.length_m[~r.frozen_status.isin(frozen.BLOCKING)].sum()
                    / max(r.length_m.sum(), 1)
                ),
            )
        )
    for label, mask_old, mask_new, mask_route in (
        ("bridges and tunnels", old.bridge, new.bridge, None),
        ("unpaved material", ~old.material.isin(PAVED), ~new.material.isin(PAVED), None),
        ("class-default material", old.inferred, new.inferred, routes.class_default_share.gt(0)),
    ):  # fmt: skip
        cats.append(
            dict(
                category=label,
                v2_train_km=old[mask_old & old.split.eq("train")].length_m.sum() / 1000,
                new_train_km=new[mask_new & new.split.eq("train")].length_m.sum() / 1000,
                new_validation_km=new[mask_new & new.split.eq("validation")].length_m.sum() / 1000,
                route_km=float((routes.length_m * routes.class_default_share).sum() / 1000)
                if mask_route is not None
                else np.nan,
            )
        )
    cats = pd.DataFrame(cats)
    cats.to_csv(OUT / "audit_categories.csv", index=False)

    # Physical ranges against the research targets.
    phys = {
        "grade (%), 20 m": ("max_uphill_grade_20m_pct", "max_downhill_grade_20m_pct", (-30, 30)),
        "turn radius (m)": ("genuine_min_turn_radius_m", None, (5, 5000)),
        "requested speed (km/h)": ("speed_kmh", None, (5, 130)),
        "local speed (km/h)": ("dyn_min_speed_kmh", "dyn_mean_speed_kmh", (0, 130)),
        "surface temperature (C)": ("estimated_surface_temperature_c", None, (-40, 20)),
        "snow depth (cm)": ("estimated_snow_depth_cm", None, (0, 100)),
        "ice coverage": ("estimated_icy_ratio", None, (0, 1)),
    }
    rows = []
    for name, (a, b, target) in phys.items():
        vals = [xt[a].astype(float)] + (
            [-xt[b].astype(float)] if b and "downhill" in b else [xt[b].astype(float)] if b else []
        )
        tr = pd.concat(vals)
        rv = [xr[a].astype(float)] if a in xr else []
        if b and b in xr:
            rv.append(-xr[b].astype(float) if "downhill" in b else xr[b].astype(float))
        rt = pd.concat(rv) if rv else pd.Series(dtype=float)
        rows.append(
            dict(quantity=name, target_min=target[0], target_max=target[1], train_min=tr.min(),
                 train_max=tr.max(), routes_min=rt.min(), routes_max=rt.max())
        )  # fmt: skip
    pd.DataFrame(rows).to_csv(OUT / "audit_physical.csv", index=False)
    print(pd.DataFrame(rule_rows).round(3).to_string())
    print(by_feature.head(10).round(3).to_string())
    print(cats.round(2).to_string())
    print(pd.DataFrame(rows).round(2).to_string())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["physics", "matrix"])
    a = p.parse_args()
    physics() if a.stage == "physics" else matrix()
