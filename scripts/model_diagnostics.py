"""Phase 10C.1: where and why the frozen v1.0 model and the simulator disagree on real routes.

Replays the Phase 10A routes and the live App Gap route from cache (no network) and writes
tables to data/processed/diagnostics/ and figures to docs/figures/diagnostics/. Training labels
come from labels_train.csv only; reserved test labels are never opened. Nothing is retrained.

    python scripts/model_diagnostics.py                       # all stages, about 15 min
    python scripts/model_diagnostics.py audit parity          # selected stages
"""

import argparse
import json
import sys
import time
import tracemalloc
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import ks_2samp  # noqa: E402
from sklearn.neighbors import NearestNeighbors  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import model_validation as mv  # noqa: E402

from slopeaware.api.app import make_client  # noqa: E402
from slopeaware.api.config import Settings as ApiSettings  # noqa: E402
from slopeaware.dataset.features import SPATIAL, pilot_inputs  # noqa: E402
from slopeaware.friction.model import friction_profile  # noqa: E402
from slopeaware.friction.tires import TireConfiguration  # noqa: E402
from slopeaware.ml import frozen  # noqa: E402
from slopeaware.pipeline import Context, analyze  # noqa: E402
from slopeaware.pipeline import model as mi  # noqa: E402
from slopeaware.roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile  # noqa: E402
from slopeaware.roads.maintenance import MaintenancePolicy  # noqa: E402
from slopeaware.roads.surface import SurfaceMaterial  # noqa: E402
from slopeaware.simulation.geometry import generate_geometry  # noqa: E402
from slopeaware.surface.state import SurfaceState  # noqa: E402
from slopeaware.terrain.geometry import RoadGeometry  # noqa: E402
from slopeaware.terrain.profile import RoadProfile  # noqa: E402

ROOT = mv.ROOT
OUT = ROOT / "data/processed/diagnostics"
FIG = ROOT / "docs/figures/diagnostics"
DATASET = ROOT / "data/datasets/large_v1"
LIVE = ("cdfd3ddcc7a41e58", pd.Timestamp("2026-12-26T00:00Z"))  # live App Gap route, Phase 10B
BIG = 0.25
NON_DEVICE = [0, 1, 2, 3, 6]  # mv.CONFIGS without chains or socks
STAGES = ("audit", "parity", "errors", "aggregation", "fallback")


def keyed(series):
    return {
        " / ".join(map(str, k)) if isinstance(k, tuple) else str(k): v for k, v in series.items()
    }


def save(name, frame_or_dict):
    OUT.mkdir(parents=True, exist_ok=True)
    if isinstance(frame_or_dict, pd.DataFrame):
        frame_or_dict.to_csv(OUT / f"{name}.csv", index=False)
    else:
        (OUT / f"{name}.json").write_text(json.dumps(frame_or_dict, indent=1, default=float))


def figure(name):
    FIG.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(FIG / f"{name}.png", dpi=130)
    plt.close("all")


def routes(pool):
    path = OUT / "route_inputs.pkl"
    if path.exists():
        return pd.read_pickle(path)
    out = {name: mv.prepare(rid, pool)[0] for name, rid in mv.ROUTES.items()}
    s = ApiSettings(offline=True)
    client = make_client(s)
    client.__class__ = mv.Replay
    route = json.loads((ROOT / f"data/api/routes/{LIVE[0]}.json").read_text())
    lat, lon = ([p[i] for p in route["coordinates"]] for i in (1, 0))
    ctx = Context(client=client, dem_cache=s.dem_cache, workers=4, pool=pool)
    out["app_gap_live"] = analyze(ctx, lat, lon, LIVE[1], now=LIVE[1] - pd.Timedelta("1h"))[
        "model_inputs"
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    pd.to_pickle(out, path)
    return out


def physicals(m, edges=None, smoothing=10.0):
    src = m["source"]
    wins = mi.windows(
        src["points"].distance_m, src["rows"], src["controls"], src["unit_at"], edges=edges
    )
    items = mi.physical(
        src["points"], src["frame"], src["z"], wins, src["units"], m["departure"], src["events"]
    )
    keep = {(k[1], k[3]): ph for k, ph in items if k[0] == "open_meteo" and k[2] == smoothing}
    return wins, keep


def base_rows(m):
    rows = m["rows"].xs(("open_meteo", 10.0), level=("provider", "smoothing_m"))
    return rows.drop(index="custom", level="scenario", errors="ignore")


def predict(x, configs):
    """Model values, shape (len(configs), len(x))."""
    predictor = frozen.release()[0]
    x = x.drop(columns="_unknown_state_share", errors="ignore")
    rows = pd.concat([x.assign(**dict(zip(mv.KEYS, c))) for c in configs])
    p = predictor.predict_batch(rows.reset_index(drop=True)).prediction_clipped.to_numpy()
    return p.reshape(len(configs), len(x))


def model_value(ph, config):
    return float(predict(mi.inputs([(0, ph)], ph.end), [config])[0, 0])


def training(labels=False):
    split = pd.read_csv(DATASET / "splits.csv", usecols=["scenario_id", "split"])
    cols = ["scenario_id", "quality", "weather_family", "geometry_family", "elevation_family"]
    meta = pd.read_csv(DATASET / "metadata.csv", usecols=[*cols, "material", "design"])
    meta = split.merge(meta).query("split == 'train' and quality == 'eligible'")
    raw = pd.read_csv(DATASET / "features.csv").set_index("scenario_id").loc[meta.scenario_id]
    x = pilot_inputs(raw.drop(columns=list(SPATIAL))).join(raw[list(SPATIAL)])
    x = x.join(meta.set_index("scenario_id").drop(columns=["split", "quality"]))
    if labels:
        y = pd.read_csv(
            DATASET / "labels_train.csv", usecols=["scenario_id", "route_exceedance_rate"]
        )
        x = x.join(y.set_index("scenario_id"))
    return x


def numeric():
    _, used, _ = frozen.release()
    return [c for c in used if c not in frozen.USER]


def real_rows(m):
    return pd.concat(
        {name: base_rows(r) for name, r in m.items() if name != "app_gap_live"}, names=["route"]
    ).reset_index()


def scaled(train, frames, cols):
    """Scale by the training 1st–99th percentile span; missing values take the training median."""
    lo, hi = train[cols].quantile(0.01), train[cols].quantile(0.99)
    span = (hi - lo).where(hi - lo > 0, train[cols].std()).replace(0, 1)
    med = train[cols].median()
    return [((f[cols].astype(float).fillna(med)) - lo) / span for f in frames]


def validation():
    d = pd.read_csv(ROOT / "data/processed/model_validation.csv")
    return d[d.level == "window"], d[d.level == "route"]


# Training distribution audit


def audit(m, pool):
    train = training()
    real = real_rows(m)
    cols = numeric()
    table = []
    for c in cols:
        t, r = train[c].astype(float), real[c].astype(float)
        tv, rv = t.dropna(), r.dropna()
        q = tv.quantile([0, 0.01, 0.05, 0.5, 0.95, 0.99, 1]).to_numpy()
        rank = np.searchsorted(np.sort(tv), rv) / len(tv) if len(rv) else np.array([np.nan])
        table.append(
            dict(
                feature=c,
                train_min=q[0],
                train_p01=q[1],
                train_p05=q[2],
                train_p50=q[3],
                train_p95=q[4],
                train_p99=q[5],
                train_max=q[6],
                train_missing=t.isna().mean(),
                real_min=rv.min(),
                real_p50=rv.median(),
                real_max=rv.max(),
                real_missing=r.isna().mean(),
                real_outside=((rv < q[0] - 1e-9) | (rv > q[6] + 1e-9)).sum() / len(r),
                real_tail=((rv < q[1]) | (rv > q[5])).sum() / len(r),
                real_median_train_pct=float(np.median(rank)),
                ks=ks_2samp(tv, rv).statistic if len(rv) else np.nan,
            )
        )
    table = pd.DataFrame(table).sort_values(["real_outside", "real_tail", "ks"], ascending=False)
    save("audit_features", table)

    # Joint coverage: distance from each real window to its nearest training road.
    env = [c for c in cols if train[c].notna().mean() > 0.5]
    a, b = scaled(train, [train, real], env)
    nn = NearestNeighbors(n_neighbors=2).fit(a.to_numpy())
    ref = nn.kneighbors(a.to_numpy())[0][:, 1]
    dist, idx = nn.kneighbors(b.to_numpy(), n_neighbors=1)
    diff = (b.to_numpy() - a.to_numpy()[idx[:, 0]]) ** 2
    top = [", ".join(np.array(env)[np.argsort(-d)[:3]]) for d in diff]
    novelty = real[["route", "scenario", "window"]].assign(
        nn_distance=dist[:, 0],
        nn_train_pct=np.searchsorted(np.sort(ref), dist[:, 0]) / len(ref),
        nearest_family=train.geometry_family.to_numpy()[idx[:, 0]],
        largest_gaps=top,
    )
    save("audit_novelty", novelty)

    icy, temp = real.estimated_icy_ratio, real.estimated_surface_temperature_c

    def share(f, x):
        return float(f(x).mean())

    lateral = 8.33**2  # 30 km/h
    conditions = {
        "Partial ice (0 < icy < 1)": lambda x: (
            (x.estimated_icy_ratio > 0) & (x.estimated_icy_ratio < 1)
        ),
        "Full ice": lambda x: x.estimated_icy_ratio >= 0.999,
        "Ice with surface at or above -1 °C": lambda x: (
            (x.estimated_icy_ratio > 0) & (x.estimated_surface_temperature_c >= -1)
        ),
        "Partial ice with surface at or above -1 °C": lambda x: (
            (x.estimated_icy_ratio > 0)
            & (x.estimated_icy_ratio < 1)
            & (x.estimated_surface_temperature_c >= -1)
        ),
        "Grade on ice >= 4%": lambda x: x.max_grade_on_ice_pct >= 4,
        "Curve radius on ice <= 80 m": lambda x: x.max_curvature_on_ice_per_m >= 1 / 80,
        "Lateral demand on ice >= 1 m/s2 at 30 km/h": lambda x: (
            lateral * x.max_curvature_on_ice_per_m >= 1
        ),
        "Turn radius < 15 m": lambda x: x.min_turn_radius_m < 15,
        "Grade > 15%": lambda x: (
            x[["max_uphill_grade_pct", "max_downhill_grade_pct"]].abs().max(axis=1) > 15
        ),
        "Width > 8 m": lambda x: x.avg_road_width_m > 8,
        "Width missing": lambda x: x.avg_road_width_m.isna(),
        "Unpaved share > 0": lambda x: x.unpaved_ratio > 0,
        "More than 600 deg of turning": lambda x: x.total_abs_heading_change_deg > 600,
        "More than 6 turns": lambda x: x.left_turn_count + x.right_turn_count > 6,
    }
    joint = pd.DataFrame(
        [
            {"condition": k, "training_share": share(f, train), "real_share": share(f, real)}
            for k, f in conditions.items()
        ]
    )
    save("audit_joint", joint)

    context = []
    for name, r in m.items():
        if name == "app_gap_live":
            continue
        rows = pd.DataFrame(r["source"]["rows"])
        length = (rows.end_m - rows.start_m).to_numpy()
        mats = rows.material.to_numpy()
        context.append(
            dict(
                route=name,
                km=round(length.sum() / 1000, 2),
                windows=len(r["windows"]),
                posted_over_40kmh=float(
                    length[(rows.speed_limit_mph.fillna(0) > 25)].sum() / length.sum()
                ),
                posted_unknown=float(length[rows.speed_limit_mph.isna()].sum() / length.sum()),
                width_known=float(length[rows.width_m.notna()].sum() / length.sum()),
                width_max_m=float(rows.width_m.max()),
                untrained_material=float(
                    length[~np.isin(mats, [*mi.TRAINED_MATERIALS, "unknown"])].sum() / length.sum()
                ),
                min_turn_radius_m=float(base_rows(r).min_turn_radius_m.min()),
                lateral_at_min_radius_30kmh=float(lateral / base_rows(r).min_turn_radius_m.min()),
                traffic_signals=int(sum(w.info["traffic_signals"] for w in r["windows"])),
            )
        )
    save("audit_routes", pd.DataFrame(context))

    plot = table[(table.real_outside > 0) | (table.real_tail > 0.05) | (table.ks > 0.5)].head(30)
    fig, ax = plt.subplots(figsize=(8, 0.28 * len(plot) + 1.5))
    for i, c in enumerate(plot.feature):
        tv = np.sort(train[c].dropna().astype(float))
        rv = real[c].dropna().astype(float)
        pct = np.searchsorted(tv, rv, side="right") / len(tv)
        out = (rv < tv[0]) | (rv > tv[-1])
        ax.scatter(pct[~out], np.full((~out).sum(), i), s=8, color="#2563eb", alpha=0.5)
        ax.scatter(
            np.where(rv[out] > tv[-1], 1.03, -0.03),
            np.full(out.sum(), i),
            s=14,
            color="#dc2626",
            marker="x",
        )
    ax.set_yticks(range(len(plot)), plot.feature, fontsize=7)
    ax.axvspan(0.01, 0.99, color="#e5e7eb", zorder=0)
    ax.set_xlabel("Training percentile of each real-route window value (red x: outside range)")
    ax.invert_yaxis()
    figure("audit_percentiles")

    fig, ax = plt.subplots(figsize=(6, 3.2))
    bins = np.linspace(0, max(ref.max(), dist.max()), 60)
    ax.hist(
        ref, bins, density=True, alpha=0.6, label="training road to nearest other", color="#94a3b8"
    )
    ax.hist(
        dist[:, 0],
        bins,
        density=True,
        alpha=0.6,
        label="real window to nearest training",
        color="#2563eb",
    )
    ax.set_xlabel("Distance in scaled input space")
    ax.legend(fontsize=8)
    figure("audit_novelty")
    return dict(
        features=len(cols),
        outside_features=int((table.real_outside > 0).sum()),
        tail_features=int((table.real_tail > 0).sum()),
        novelty_beyond_train_p99=float((novelty.nn_train_pct > 0.99).mean()),
        novelty_median_pct=float(novelty.nn_train_pct.median()),
        icy_real=dict(
            partial=float(((icy > 0) & (icy < 1)).mean()),
            full=float((icy >= 0.999).mean()),
            near_freezing=float(((icy > 0) & (temp >= -1)).mean()),
        ),
    )


# Feature parity


def synthetic(geometry, profile, pieces, weather, end, stops=()):
    """A training-style road: pieces are (start_m, end_m, state, material)."""
    obs = mi.observation("none", end, None)
    intervals = tuple(
        RoadInterval(
            a,
            b,
            SurfaceMaterial(mat),
            RoadAttributes("residential", 6.0, 2, False),
            MaintenancePolicy(True, "municipal", "regular"),
            obs,
        )
        for a, b, _, mat in pieces
    )
    surface = SurfaceProfile(float(geometry.distance_m[-1]), intervals, tuple(stops))
    states = {a: replace(s, timestamp=end) for a, _, s, _ in pieces}
    return mi.Physical(geometry, profile, surface, states, weather, end, 0.0)


def polyline(g, vertex_m, sigma_m, spacing=5.0):
    """The real-route path for a synthetic road: OSM-like vertices, 5 m resampling, smoothing."""
    d = g.distance_m
    keep = np.unique(np.r_[np.searchsorted(d, np.arange(0, d[-1], vertex_m)), len(d) - 1])
    seg = np.r_[0, np.cumsum(np.hypot(np.diff(g.x_m[keep]), np.diff(g.y_m[keep])))]
    grid = np.r_[np.arange(0, seg[-1], spacing), seg[-1]]
    x, y = np.interp(grid, seg, g.x_m[keep]), np.interp(grid, seg, g.y_m[keep])
    xs, ys = mi.smoothed(x, y, spacing, sigma_m)
    return mi.geometry(grid, xs, ys)


def flat(d, grade=0.0):
    return RoadProfile(d, 300 + d * grade / 100)


def templates(m):
    """Weather, departure and an icy state from the worst real window (Kancamagus 7)."""
    ph = physicals(m["kancamagus"])[1][("none", 7)]
    icy = ph.states[ph.surface.intervals[-1].start_distance_m]
    return ph.weather, ph.end, icy


def dry(end, t):
    return SurfaceState.dry(end, t)


def parity(m, pool):
    weather, end, icy = templates(m)
    rows = []
    for family, radius in [("straight", None)] + [
        ("sharp_curve", r) for r in (15, 20, 30, 50, 80, 150, 300)
    ]:
        g = generate_geometry(
            family,
            road_length_m=1000,
            sampling_interval_m=5,
            turn_radius_m=radius,
            turn_angle_deg=None if radius is None else 90,
        )
        variants = {("exact", 0, 0): g}
        for v in (10, 20, 40):
            for s in mi.SMOOTHING_M:
                variants[("pipeline", v, s)] = polyline(g, v, s)
        for (path, vertex, sigma), geo in variants.items():
            ph = synthetic(
                geo,
                flat(geo.distance_m, 5),
                [(0, geo.distance_m[-1], icy, "asphalt")],
                weather,
                end,
            )
            f = mi.inputs([(0, ph)], end).iloc[0]
            rows.append(
                dict(
                    family=family,
                    radius_m=radius,
                    path=path,
                    vertex_m=vertex,
                    sigma_m=sigma,
                    phys=ph,
                    model=model_value(ph, mv.CONFIGS[0]),
                    **{
                        k: f[k]
                        for k in (
                            "max_abs_curvature_per_m",
                            "min_turn_radius_m",
                            "avg_abs_curvature_per_m",
                            "total_abs_heading_change_deg",
                            "sharp_curve_distance_m",
                            "total_distance_m",
                        )
                    },
                )
            )
    tasks = [(f"parity{i}", r["phys"], mv.CONFIGS[0], 500 + i) for i, r in enumerate(rows)]
    for r, s in zip(rows, pool.map(mv.simulate_rate, tasks, chunksize=2)):
        r.update(sim=s["sim"], sim_eligible=s["sim_eligible"])
        del r["phys"]
    geo = pd.DataFrame(rows)
    save("parity_geometry", geo)

    # The short final step: the live App Gap route with and without the Phase 10B merge.
    live = m["app_gap_live"]
    keep = mi.window_index
    out = {}
    for label, fn in (("merged", keep), ("unmerged", lambda d, i, j, s: np.arange(i, j + 1))):
        mi.window_index = fn
        try:
            wins, phs = physicals(live)
            last = len(wins) - 1
            f = mi.inputs([(0, phs[("none", last)])], live["departure"]).iloc[0]
            out[label] = {
                k: float(f[k])
                for k in (
                    "min_turn_radius_m",
                    "max_abs_curvature_per_m",
                    "total_abs_heading_change_deg",
                )
            }
        finally:
            mi.window_index = keep

    # Smoothing sensitivity on the real windows.
    spread = []
    for name, r in m.items():
        if name == "app_gap_live":
            continue
        x = r["rows"].xs("open_meteo", level="provider")
        p = predict(x, [mv.CONFIGS[0]])[0]
        frame = x.reset_index()[["scenario", "smoothing_m", "window"]].assign(
            model=p,
            max_curv=x.max_abs_curvature_per_m.to_numpy(),
            heading=x.total_abs_heading_change_deg.to_numpy(),
        )
        g = frame.groupby(["scenario", "window"])
        spread.append(
            pd.DataFrame(
                {
                    "route": name,
                    "model_spread": g.model.agg(np.ptp),
                    "max_curvature_ratio": g.max_curv.max() / g.max_curv.min().replace(0, np.nan),
                    "heading_ratio": g.heading.max() / g.heading.min().replace(0, np.nan),
                }
            ).reset_index()
        )
    spread = pd.concat(spread)
    save("parity_smoothing", spread)

    fig, ax = plt.subplots(figsize=(6, 3.4))
    for (vertex, sigma), g in geo[geo.path == "pipeline"].groupby(["vertex_m", "sigma_m"]):
        if sigma != 10:
            continue
        g = g.dropna(subset=["radius_m"])
        ax.plot(
            g.radius_m,
            1 / g.max_abs_curvature_per_m,
            marker="o",
            label=f"vertices every {vertex} m, σ 10 m",
        )
    e = geo[(geo.path == "exact")].dropna(subset=["radius_m"])
    ax.plot(e.radius_m, 1 / e.max_abs_curvature_per_m, "k--", label="training (exact arc)")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("True arc radius (m)")
    ax.set_ylabel("Radius seen by the features (m)")
    ax.legend(fontsize=7)
    figure("parity_curvature")
    return dict(
        short_final_step=out,
        smoothing_model_spread_p95=float(spread.model_spread.quantile(0.95)),
        smoothing_model_spread_max=float(spread.model_spread.max()),
        windows_spread_over_0_05=float((spread.model_spread > 0.05).mean()),
    )


# Large-error investigation


def joined(m):
    win, _ = validation()
    feats = real_rows(m)
    return (
        win[win.sim_eligible & (win.status != "outside")]
        .merge(feats, on=["route", "scenario", "window"])
        .assign(err=lambda d: d.model - d.sim)
    )


def ice_class(x):
    return np.select([x == 0, x >= 0.999], ["no ice", "full ice"], "partial ice")


def errors(m, pool):
    d = joined(m)
    d["ice"] = ice_class(d.estimated_icy_ratio)
    d["temp"] = pd.cut(
        d.estimated_surface_temperature_c,
        [-30, -4, -1, 0.5, 30],
        labels=["< -4", "-4 to -1", "-1 to 0.5", "> 0.5"],
    )
    d["grade"] = pd.cut(
        d.max_uphill_grade_pct.abs().clip(lower=d.max_downhill_grade_pct.abs()),
        [0, 4, 8, 20],
        labels=["< 4%", "4–8%", "> 8%"],
        include_lowest=True,
    )
    d["radius"] = pd.cut(
        d.min_turn_radius_m.fillna(1e4),
        [0, 50, 150, 1e5],
        labels=["< 50 m", "50–150 m", "> 150 m or straight"],
    )
    d["config_name"] = d.config.map(lambda c: " ".join(map(str, mv.CONFIGS[c][:4])))

    def summary(g):
        return pd.Series(
            {
                "n": len(g),
                "mae": g.err.abs().mean(),
                "bias": g.err.mean(),
                "large": (g.err.abs() >= BIG).sum(),
                "sim_mean": g.sim.mean(),
            }
        )

    by = {
        k: d.groupby(k, observed=True).apply(summary, include_groups=False).reset_index()
        for k in ("ice", "temp", "grade", "radius", "config_name", "scenario")
    }
    save(
        "errors_by_factor",
        pd.concat([v.rename(columns={k: "level"}).assign(factor=k) for k, v in by.items()]),
    )
    save(
        "errors_ice_temp",
        d.groupby(["ice", "temp"], observed=True)
        .apply(summary, include_groups=False)
        .reset_index(),
    )

    big = d[d.err.abs() >= BIG]
    pairs = (
        big.groupby(["route", "window", "config"])
        .agg(n=("err", "size"), model=("model", "mean"), sim=("sim", "mean"))
        .reset_index()
    )

    # Constraint breakdown and the controlled swaps on each large-error window (no maintenance).
    phs = {name: physicals(m[name])[1] for name in pairs.route.unique()}
    swaps = {
        "real": lambda ph, cfg: (ph, cfg),
        "straight": lambda ph, cfg: (
            replace(
                ph,
                geometry=RoadGeometry(
                    ph.geometry.distance_m, ph.geometry.distance_m, 0 * ph.geometry.distance_m
                ),
            ),
            cfg,
        ),
        "flat": lambda ph, cfg: (replace(ph, profile=flat(ph.profile.distance_m)), cfg),
        "full ice": lambda ph, cfg: (with_states(ph, lambda s, ice: ice), cfg),
        "no ice": lambda ph, cfg: (
            with_states(ph, lambda s, ice: dry(s.timestamp, s.surface_temperature_c)),
            cfg,
        ),
        "ice at -6 °C": lambda ph, cfg: (
            with_states(
                ph,
                lambda s, ice: (
                    replace(s, surface_temperature_c=-6.0, liquid_water_mm=0.0)
                    if s.ice_swe_mm > 0
                    else s
                ),
            ),
            cfg,
        ),
        "20 km/h": lambda ph, cfg: (ph, cfg[:5] + (20.0,)),
        "winter tires": lambda ph, cfg: (ph, cfg[:2] + ("winter",) + cfg[3:]),
    }
    rows, tasks = [], []
    for _, p in pairs.iterrows():
        ph0 = phs[p.route][("none", p.window)]
        for label, fn in swaps.items():
            ph, cfg = fn(ph0, mv.CONFIGS[p.config])
            rows.append(
                dict(
                    route=p.route,
                    window=p.window,
                    config=p.config,
                    swap=label,
                    model=model_value(ph, cfg),
                    **state_summary(ph),
                )
            )
            tasks.append((f"{p.route}:{p.window}", ph, cfg, 7000 + len(tasks)))
    for r, s in zip(rows, pool.map(mv.simulate_rate, tasks, chunksize=2)):
        r.update(s)
    swap = pd.DataFrame(rows)
    save("errors_swaps", swap)

    # What training says near each large-error window: labels of the nearest training roads
    # with the same tire, no device and a similar speed.
    train = training(labels=True)
    env = [c for c in numeric() if train[c].notna().mean() > 0.5]
    near = []
    for _, p in pairs.iterrows():
        cfg = dict(zip(mv.KEYS, mv.CONFIGS[p.config]))
        pool_rows = train[
            (train.tire_type == cfg["tire_type"])
            & (train.traction_device == "none")
            & ((train.speed_kmh - cfg["speed_kmh"]).abs() <= 5)
        ]
        x = d[
            (d.route == p.route)
            & (d.window == p.window)
            & (d.config == p.config)
            & (d.scenario == "none")
        ]
        a, b = scaled(train, [pool_rows, x], env)
        nn = NearestNeighbors(n_neighbors=25).fit(a.to_numpy())
        dist, idx = nn.kneighbors(b.to_numpy())
        lab = pool_rows.route_exceedance_rate.to_numpy()[idx[0]]
        near.append(
            dict(
                route=p.route,
                window=p.window,
                config=p.config,
                model=float(x.model.iloc[0]),
                sim=float(x.sim.iloc[0]),
                neighbour_label_mean=float(lab.mean()),
                neighbour_label_sd=float(lab.std()),
                neighbour_distance=float(dist[0].mean()),
                neighbour_families=", ".join(pool_rows.weather_family.to_numpy()[idx[0]][:3]),
            )
        )
    save("errors_neighbours", pd.DataFrame(near))

    grid = controlled(m, pool)

    fig, ax = plt.subplots(figsize=(5, 4.5))
    for ice, color in (("no ice", "#94a3b8"), ("partial ice", "#f59e0b"), ("full ice", "#2563eb")):
        g = d[d.ice == ice]
        ax.scatter(g.sim, g.model, s=9, alpha=0.6, color=color, label=f"{ice} ({len(g)})")
    ax.plot([0, 1], [0, 1], "k:", lw=1)
    ax.set_xlabel("Simulator, 2,000 trials")
    ax.set_ylabel("Frozen model")
    ax.legend(fontsize=8)
    figure("errors_scatter")
    return dict(
        in_domain=len(d),
        large=len(big),
        large_underestimates=int((big.err < 0).sum()),
        pairs=len(pairs),
        mae_by_ice=by["ice"].set_index("ice").mae.round(4).to_dict(),
        controlled_points=len(grid),
    )


def with_states(ph, fn):
    icy = max(ph.states.values(), key=lambda s: s.ice_swe_mm)
    return replace(ph, states={k: fn(s, icy) for k, s in ph.states.items()})


def state_summary(ph):
    parts = ph.surface.intervals
    length = np.array([p.end_distance_m - p.start_distance_m for p in parts])
    st = [ph.states.get(p.start_distance_m) for p in parts]
    icy = np.array([s is not None and s.ice_swe_mm > 0 for s in st])
    temp = np.array([np.nan if s is None else s.surface_temperature_c for s in st])
    return dict(
        icy_share=float(length[icy].sum() / length.sum()),
        temp_icy=float(np.average(temp[icy], weights=length[icy])) if icy.any() else np.nan,
        temp_mean=float(np.average(temp, weights=length)),
    )


CONTROLLED_BASE = dict(
    coverage=1.0,
    where="curve",
    temp=-2.65,
    water=0.0,
    grade=5.0,
    radius=80.0,
    speed=30.0,
    stops=0,
    config=0,
)
CONTROLLED_LEVELS = {
    "coverage": [0, 0.05, 0.1, 0.25, 0.5, 0.75, 1.0],
    "temp": [-10, -6, -2.65, -1, -0.3, 0.0],
    "water": [0.0, 0.2, 0.4],
    "grade": [0, 3, 6, 9, 12, 15],
    "radius": [None, 300, 150, 80, 50, 30],
    "speed": [10, 20, 30, 40],
    "config": NON_DEVICE,
}


def controlled_points(m):
    """(factor, level, Physical, vehicle) for one factor at a time on a 1 km training-style road."""
    weather, end, icy = templates(m)
    base, levels = CONTROLLED_BASE, CONTROLLED_LEVELS
    points = [("base", None, base)]
    for k, vals in levels.items():
        points += [(k, v, base | {k: v}) for v in vals if v != base[k]]
    points += [("stops, straight", k, base | {"stops": k, "radius": None}) for k in (0, 1, 2, 4)]
    for grade in (base["grade"], 0.0):  # a quarter of the road icy, on or away from the curve
        points += [
            (
                f"ice on {w}, grade {grade:g}%",
                w,
                base | {"where": w, "coverage": 0.25, "grade": grade},
            )
            for w in ("curve", "straight")
        ]
    for r in (None, 150, 80, 50, 30):  # steep icy curves
        for g in (0, 6, 12):
            if (r, g) != (base["radius"], base["grade"]):
                points.append(
                    (
                        "radius x grade",
                        f"{r}/{g}",
                        base | {"radius": r, "grade": g, "coverage": 1.0},
                    )
                )
    out = []
    for factor, level, p in points:
        g = generate_geometry(
            "straight" if p["radius"] is None else "sharp_curve",
            road_length_m=1000,
            sampling_interval_m=5,
            turn_radius_m=p["radius"],
            turn_angle_deg=None if p["radius"] is None else 90,
        )
        d = g.distance_m
        k = np.abs(np.gradient(np.unwrap(np.arctan2(np.gradient(g.y_m), np.gradient(g.x_m))), d))
        on = d[k > 1e-4]
        lo, hi = (on.min(), on.max()) if len(on) else (400.0, 600.0)
        state = replace(icy, surface_temperature_c=p["temp"], liquid_water_mm=p["water"])
        if p["water"] and p["temp"] < 0:
            state = replace(state, surface_temperature_c=0.0)
        n = p["coverage"] * d[-1]
        a = max(0.0, (lo + hi) / 2 - n / 2) if p["where"] == "curve" else 0.0
        a = min(a, d[-1] - n)
        if p["where"] == "straight" and n and hi > d[-1] - n:  # put ice away from the curve
            a = 0.0 if lo >= n else d[-1] - n
        cuts = sorted({0.0, a, a + n, float(d[-1])})
        pieces = [
            (x, y, state if a <= x < a + n else dry(end, p["temp"]), "asphalt")
            for x, y in zip(cuts, cuts[1:])
            if y - x > 1e-6
        ]
        stops = tuple(np.linspace(0, d[-1], p["stops"] + 2)[1:-1].round(1))
        ph = synthetic(g, flat(d, p["grade"]), pieces, weather, end, stops)
        out.append((factor, str(level), ph, mv.CONFIGS[p["config"]][:5] + (float(p["speed"]),)))
    return out


def controlled(m, pool):
    """Model and simulator side by side on the controlled grid."""
    base, levels = CONTROLLED_BASE, CONTROLLED_LEVELS
    rows, tasks = [], []
    for factor, level, ph, cfg in controlled_points(m):
        rows.append(
            dict(factor=factor, level=level, model=model_value(ph, cfg), **state_summary(ph))
        )
        tasks.append(("controlled", ph, cfg, 9000 + len(tasks)))
    for r, s in zip(rows, pool.map(mv.simulate_rate, tasks, chunksize=2)):
        r.update(s)
    grid = pd.DataFrame(rows)
    save("errors_controlled", grid)

    show = [k for k in levels if k != "config"]
    fig, axes = plt.subplots(2, 3, figsize=(10, 5.6))
    for ax, k in zip(axes.flat, show):
        g = pd.concat(
            [grid[grid.factor == "base"].assign(level=str(base[k])), grid[grid.factor == k]]
        )
        g = g.assign(x=pd.to_numeric(g.level.replace("None", np.nan), errors="coerce"))
        g = g.sort_values("x")
        ax.plot(g.x, g.sim, "o-", color="#1e293b", label="simulator")
        ax.plot(g.x, g.model, "s--", color="#2563eb", label="model")
        ax.set_title(k, fontsize=9)
        ax.set_ylim(-0.03, 1.03)
    axes.flat[0].legend(fontsize=7)
    figure("errors_controlled")
    return grid


# Route aggregation


def aggregation(m, pool):
    win, route = validation()
    rows = []
    for _, r in route[route.sim_eligible].iterrows():
        w = win[(win.route == r.route) & (win.scenario == r.scenario) & (win.config == r.config)]
        if not w.sim_eligible.all() or pd.isna(r.model_lower):
            continue
        p, q = w.sim.to_numpy(), w.model.to_numpy()
        rows.append(
            dict(
                route=r.route,
                scenario=r.scenario,
                config=r.config,
                full=r.sim,
                sim_max=p.max(),
                sim_sum=min(1, p.sum()),
                sim_indep=1 - np.prod(1 - p),
                model_max=q.max(),
                model_sum=min(1, q.sum()),
                window_mae=np.abs(q - p).mean(),
                argmax_same=int(p.argmax() == q.argmax()),
            )
        )
    a = pd.DataFrame(rows)
    se = np.sqrt(a.full * (1 - a.full) / mv.SAMPLES)
    tol = 2 * np.sqrt(2) * se  # two Monte Carlo estimates compared

    def within(lo, hi, margin):
        return float(((a.full >= lo - margin) & (a.full <= hi + margin)).mean())

    cover = {
        "simulated windows, ±2 Monte Carlo SE": within(a.sim_max, a.sim_sum, tol),
        "simulated windows, ±0.05 (Phase 10B)": within(a.sim_max, a.sim_sum, 0.05),
        "model windows, exact": within(a.model_max, a.model_sum, 0),
        "model windows, ±0.05 (Phase 10B)": within(a.model_max, a.model_sum, 0.05),
        "model windows, ±0.115 (synthetic test p95)": within(a.model_max, a.model_sum, 0.115),
        "model windows, ±0.25": within(a.model_max, a.model_sum, 0.25),
        "largest model window ±0.115": within(a.model_max, a.model_max, 0.115),
    }
    a["miss"] = np.select(
        [a.full < a.model_max, a.full > a.model_sum], ["lower above", "upper below"], "covered"
    )
    a["width"] = a.model_sum - a.model_max
    save("aggregation_routes", a)

    # Window length and boundary sensitivity on the two routes with estimates.
    variants = []
    for name in ("app_gap", "kancamagus"):
        d = m[name]["source"]["points"].distance_m
        for length in (1000.0, 1500.0, 1950.0):
            for frac in (0.0, 1 / 3, 2 / 3):
                variants.append((name, length, frac, offset_edges(d, length, frac * length)))
    rows, tasks = [], []
    for name, length, frac, edges in variants:
        wins, phs = physicals(m[name], edges=edges)
        keys = [("none", w.index) for w in wins]
        x = mi.inputs([(k, phs[k]) for k in keys], m[name]["departure"])
        for c in (0, 3):
            p = predict(x, [mv.CONFIGS[c]])[0]
            for (scenario, i), v in zip(keys, p):
                rows.append(
                    dict(
                        route=name,
                        length=length,
                        offset=frac,
                        config=c,
                        window=i,
                        model=v,
                        window_m=wins[i].end_m - wins[i].start_m,
                    )
                )
                tasks.append((f"{name}:{i}", phs[(scenario, i)], mv.CONFIGS[c], 11000 + len(tasks)))
    full = {}
    for name in ("app_gap", "kancamagus"):
        _, phs = physicals(
            m[name], edges=np.array([0, len(m[name]["source"]["points"].distance_m) - 1])
        )
        for c in (0, 3):
            full[(name, c)] = [
                (f"{name}:full", phs[("none", 0)], mv.CONFIGS[c], 12000 + 10 * c + s)
                for s in range(3)
            ]
    sims = list(
        pool.map(mv.simulate_rate, tasks + [t for v in full.values() for t in v], chunksize=2)
    )
    for r, s in zip(rows, sims):
        r.update(sim=s["sim"], sim_eligible=s["sim_eligible"])
    fulls = iter(sims[len(tasks) :])
    full_rate = {k: np.mean([next(fulls)["sim"] for _ in v]) for k, v in full.items()}
    v = pd.DataFrame(rows)
    save("aggregation_windows", v)
    sens = (
        v.groupby(["route", "config", "length", "offset"])
        .apply(
            lambda g: pd.Series(
                {
                    "windows": len(g),
                    "model_max": g.model.max(),
                    "model_sum": min(1, g.model.sum()),
                    "sim_max": g.sim.max(),
                    "sim_sum": min(1, g.sim.sum()),
                    "sim_eligible": g.sim_eligible.all(),
                }
            ),
            include_groups=False,
        )
        .reset_index()
    )
    sens["full_sim"] = [full_rate[(r.route, r.config)] for r in sens.itertuples()]
    save("aggregation_sensitivity", sens)

    fig, ax = plt.subplots(figsize=(6, 3.6))
    o = a.sort_values("full").reset_index(drop=True)
    ax.vlines(o.index, o.model_max, o.model_sum, color="#93c5fd", lw=4, label="model bounds")
    ax.vlines(
        o.index + 0.3, o.sim_max, o.sim_sum, color="#cbd5e1", lw=2, label="simulated-window bounds"
    )
    ax.scatter(o.index, o.full, s=10, color="#111827", zorder=3, label="full-route simulation")
    ax.set_xlabel("Route, scenario and vehicle (sorted)")
    ax.set_ylabel("Exceedance share")
    ax.legend(fontsize=7)
    figure("aggregation_bounds")
    pos = (a.full - a.sim_max) / (a.sim_sum - a.sim_max).replace(0, np.nan)
    return dict(
        runs=len(a),
        coverage={k: round(float(v), 3) for k, v in cover.items()},
        misses=a.miss.value_counts().to_dict(),
        full_minus_sim_max=dict(
            mean=float((a.full - a.sim_max).mean()), max=float((a.full - a.sim_max).max())
        ),
        full_minus_independence_mean=float((a.full - a.sim_indep).mean()),
        position_in_sim_bounds_median=float(pos.median()),
        model_max_error=dict(
            mae=float((a.model_max - a.full).abs().mean()),
            bias=float((a.model_max - a.full).mean()),
        ),
        sim_max_error=dict(
            mae=float((a.sim_max - a.full).abs().mean()), bias=float((a.sim_max - a.full).mean())
        ),
        argmax_agreement=float(a.argmax_same.mean()),
        sensitivity_model_max_range=keyed(sens.groupby(["route", "config"]).model_max.agg(np.ptp)),
        sensitivity_sim_max_range=keyed(sens.groupby(["route", "config"]).sim_max.agg(np.ptp)),
    )


def full_physical(m):
    d = m["source"]["points"].distance_m
    return physicals(m, edges=np.array([0, len(d) - 1]))[1][("none", 0)]


def offset_edges(d, length, offset):
    """Point indices: a first window of `offset` metres, then equal windows of at most `length`."""
    if offset < 1:
        return mi.window_edges(d, length)
    n = int(np.ceil((d[-1] - offset) / length - 1e-9))
    cuts = np.r_[0, offset + np.linspace(0, d[-1] - offset, n + 1)]
    idx = np.unique(np.searchsorted(d, cuts))
    idx[-1] = len(d) - 1
    return idx


# Simulator fallback


def fallback(m, pool):
    tasks, meta = [], []
    for name in mv.ROUTES:
        _, phs = physicals(
            m[name], edges=np.array([0, len(m[name]["source"]["points"].distance_m) - 1])
        )
        for c in (0, 3, 6):
            for n in (500, 1000, 2000):
                for seed in range(5):
                    tasks.append((f"{name}:full", phs[("none", 0)], mv.CONFIGS[c], 20000 + seed, n))
                    meta.append(dict(route=name, config=c, trials=n, seed=seed))
    mem = mv.TreeMemory()
    t = time.perf_counter()
    res = list(pool.map(mv.simulate_rate, tasks, chunksize=1))
    wall = time.perf_counter() - t
    mem.stop.set()
    f = pd.DataFrame([a | b for a, b in zip(meta, res)])
    save("fallback_runs", f)
    picks = [i for i, r in enumerate(res) if r["sim_eligible"]][::25]
    repeat = all(mv.simulate_rate(tasks[i])["sim"] == res[i]["sim"] for i in picks)

    _, phs = physicals(
        m["kancamagus"],
        edges=np.array([0, len(m["kancamagus"]["source"]["points"].distance_m) - 1]),
    )
    peak = {}
    for n in (500, 1000, 2000):
        tracemalloc.start()
        mv.simulate_rate(("mem", phs[("none", 0)], mv.CONFIGS[0], 1, n))
        peak[n] = tracemalloc.get_traced_memory()[1] / 2**20
        tracemalloc.stop()
    g = f.groupby(["route", "config", "trials"])
    var = g.agg(
        mean=("sim", "mean"),
        sd=("sim", "std"),
        runtime=("sim_s", "median"),
        eligible=("sim_eligible", "mean"),
    ).reset_index()
    var["binomial_se"] = np.sqrt(var["mean"] * (1 - var["mean"]) / var.trials)
    ref = var[var.trials == 2000].set_index(["route", "config"])["mean"]
    var["diff_from_2000"] = [abs(r.mean - ref[(r.route, r.config)]) for r in var.itertuples()]
    save("fallback_variability", var)

    unsupported = {}
    for name in mv.ROUTES:
        ph = full_physical(m[name])
        cfg = dict(zip(mv.KEYS, mv.CONFIGS[3]))
        tire = TireConfiguration(cfg["tire_type"], cfg["traction_device"])
        secs = friction_profile(
            name, ph.surface, ph.states, tire, ph.end, mode="synthetic", speed_mps=8.33
        )
        gaps = [
            s
            for s in secs
            if s.estimate.mu_traction is None and s.as_record()["condition"] != "mixed"
        ]
        unsupported[name] = dict(
            sections=len(gaps),
            length_m=round(sum(s.end_distance_m - s.start_distance_m for s in gaps), 1),
            reasons=sorted({s.estimate.uncertainty_reason for s in gaps}),
        )

    win, _ = validation()
    win = win[win.config.isin(NON_DEVICE)]
    text = win.reasons.fillna("")
    material = text.str.contains("compacted|concrete|paving").map({True: "untrained material"})
    hybrid = win.assign(
        reason=text.str.extract(r"^([a-z_]+) =", expand=False).fillna(material).fillna("")
    )
    hybrid = (
        hybrid.groupby(["status", "reason"])
        .agg(rows=("sim", "size"), sim_eligible=("sim_eligible", "mean"))
        .reset_index()
    )
    save("fallback_hybrid", hybrid)

    fig, ax = plt.subplots(1, 2, figsize=(9, 3.2))
    s = var.groupby("trials")[["sd", "binomial_se", "runtime"]].median()
    ax[0].plot(s.index, s.sd, "o-", label="seed-to-seed SD")
    ax[0].plot(s.index, s.binomial_se, "s--", label="binomial SE")
    ax[0].set_xlabel("Trials")
    ax[0].legend(fontsize=8)
    ax[1].plot(s.index, s.runtime, "o-")
    ax[1].set_xlabel("Trials")
    ax[1].set_ylabel("Median seconds per full route (one core)")
    figure("fallback")
    return dict(
        runs=len(f),
        wall_s=round(wall, 1),
        reproducible=dict(checked=len(picks), identical=bool(repeat)),
        median_runtime_s=s.runtime.round(3).to_dict(),
        median_sd=s.sd.round(4).to_dict(),
        max_sd=var.groupby("trials").sd.max().round(4).to_dict(),
        eligible_share=var.groupby("trials").eligible.mean().round(3).to_dict(),
        tracemalloc_peak_mb=peak,
        unsupported_sections=unsupported,
        memory_mb=dict(
            peak_total_incl_workers=round(mem.peak_total), peak_main=round(mem.peak_main)
        ),
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stages", nargs="*", default=list(STAGES), choices=STAGES)
    args = ap.parse_args()
    summary_path = OUT / "summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    with ProcessPoolExecutor(4) as pool:
        m = routes(pool)
        for stage in args.stages:
            t = time.perf_counter()
            summary[stage] = globals()[stage](m, pool) | {
                "stage_s": round(time.perf_counter() - t, 1)
            }
            print(stage, json.dumps(summary[stage], default=float)[:400], flush=True)
            save("summary", summary)


if __name__ == "__main__":
    main()
