"""Phase 10C.5A.1: night bias, identifiability, longwave and terrain, thermal initialisation.

    fetch      ERA5 direct/diffuse shortwave, 2009-2019 daily climatology, 3DEP horizons
    night      night-error decomposition and strata
    identify   sensitivity profiles, parameter correlations, selection and refit
    init       thermal initialisation experiments
    evaluate   final comparison with block bootstrap
    plots      figures

Reuses the 10C.5A inputs and functions; protocol in docs/pavement_night_protocol_10c5a1.md.
"""

import argparse
import itertools
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import rasterio  # noqa: E402
from rasterio.merge import merge  # noqa: E402
from scipy.optimize import minimize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import external_validation_10c4c as ev  # noqa: E402
import pavement_calibration_10c5a as pc  # noqa: E402

from slopeaware.surface import pavement_v2 as pv  # noqa: E402
from slopeaware.weather import sources as src  # noqa: E402

RAW = ROOT / "data/raw/pavement_10c5a1"
OUT = ROOT / "data/experiments/pavement_10c5a1"
FIG = ROOT / "docs/figures/pavement_10c5a1"
DEM = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current"
AZIMUTHS = np.arange(0, 360, 5)
RANGE_M = (90, 20000)
EARTH_R = 6.371e6


def fetch(_):
    RAW.mkdir(parents=True, exist_ok=True)
    meta = ev.stations()
    url, model, _ = ev.OM["era5"]
    for sid in pc.STATIONS:
        assert sid not in pc.RESERVED
        loc = src.open_meteo_params([meta[sid]["lat"]], [meta[sid]["lon"]], models=model)
        for w, y in pc.WINTER_START.items():
            q = loc | {"hourly": "direct_radiation,diffuse_radiation,shortwave_radiation"}
            q |= {"start_date": f"{y}-09-01", "end_date": f"{y + 1}-04-01"}
            ev.get(url, q, RAW / f"om_rad_{sid}_{w}.json")
        q = {k: v for k, v in loc.items() if k != "hourly"} | {"daily": "temperature_2m_mean"}
        q |= {"start_date": "2009-01-01", "end_date": "2019-08-31"}
        ev.get(url, q, RAW / f"om_clim_{sid}.json")
    rows = [horizon(sid, meta[sid]) for sid in pc.STATIONS]
    pd.DataFrame(rows).to_csv(RAW / "horizons.csv", index=False)
    print(pd.DataFrame(rows)[["site", "svf", "max_horizon_deg", "dem_z", "iem_z"]])


def dem_window(lat, lon, pad=0.32):
    """1 arc-second 3DEP mosaic around a point, cached as a GeoTIFF."""
    path = RAW / f"dem_{lat:.4f}_{lon:.4f}.tif"
    if not path.exists():
        tiles = {
            (int(np.ceil(a)), int(np.ceil(-b)))
            for a in (lat - pad, lat + pad)
            for b in (lon - pad, lon + pad)
        }
        bounds = (lon - pad, lat - pad, lon + pad, lat + pad)
        env = dict(GDAL_HTTP_USERAGENT=ev.UA["User-Agent"])
        with rasterio.Env(**env):
            srcs = [
                rasterio.open(f"/vsicurl/{DEM}/n{n}w{w:03d}/USGS_1_n{n}w{w:03d}.tif")
                for n, w in tiles
            ]
            arr, tr = merge(srcs, bounds=bounds)
            profile = srcs[0].profile | dict(
                height=arr.shape[1], width=arr.shape[2], transform=tr, driver="GTiff"
            )
            for s in srcs:
                s.close()
        with rasterio.open(path, "w", **profile) as d:
            d.write(arr)
    with rasterio.open(path) as d:
        return d.read(1).astype(float), d.transform


def horizon(sid, m):
    """Horizon elevation (deg) per azimuth from the DEM, and the sky-view factor."""
    z, tr = dem_window(m["lat"], m["lon"])
    inv = ~tr

    def height(lat, lon):
        c, r = inv * (lon, lat)
        c, r = c - 0.5, r - 0.5
        c0, r0 = np.floor(c).astype(int), np.floor(r).astype(int)
        fc, fr = c - c0, r - r0
        g = lambda i, j: z[r0 + i, c0 + j]  # noqa: E731
        return (g(0, 0) * (1 - fc) + g(0, 1) * fc) * (1 - fr) + (
            g(1, 0) * (1 - fc) + g(1, 1) * fc
        ) * fr

    z0 = float(height(np.array([m["lat"]]), np.array([m["lon"]]))[0])
    d = np.arange(RANGE_M[0], RANGE_M[1], 30.0)
    hz = []
    for az in np.radians(AZIMUTHS):
        lat = m["lat"] + d * np.cos(az) / 111_320
        lon = m["lon"] + d * np.sin(az) / (111_320 * np.cos(np.radians(m["lat"])))
        rise = height(lat, lon) - z0 - d**2 / (2 * EARTH_R)
        hz.append(max(0.0, np.degrees(np.arctan(rise / d)).max()))
    hz = np.array(hz)
    svf = float(np.mean(np.cos(np.radians(hz)) ** 2))
    out = dict(site=sid, svf=svf, max_horizon_deg=hz.max(), dem_z=z0, iem_z=m["z"])
    return out | {f"h{a:03d}": h for a, h in zip(AZIMUTHS, hz)}


def effective_solar(sid, w, meta, hz):
    """Shortwave on the road: direct beam only while the sun clears the terrain horizon
    (six sub-steps per hour, cosine weighted), diffuse scaled by the sky-view factor."""
    body = json.loads((RAW / f"om_rad_{sid}_{w}.json").read_text())
    h = body["hourly"]
    t = pd.DatetimeIndex(pd.to_datetime(h["time"])).tz_localize("UTC")
    direct = np.array(h["direct_radiation"], float)
    diffuse = np.array(h["diffuse_radiation"], float)
    sub = np.array([-55, -45, -35, -25, -15, -5])
    ts = t.tz_convert(None).to_numpy()[:, None] + sub.astype("timedelta64[m]")
    elev, az = pv.solar_position(ts.ravel(), meta["lat"], meta["lon"])
    edge = np.interp(az, np.r_[AZIMUTHS, 360], np.r_[hz, hz[0]])
    weight = np.clip(np.sin(np.radians(elev)), 0, None)
    lit = (weight * (elev > edge)).reshape(ts.shape).sum(1)
    total = weight.reshape(ts.shape).sum(1)
    frac = np.where(total > 0, lit / np.where(total > 0, total, 1), 1.0)
    svf = float(np.mean(np.cos(np.radians(hz)) ** 2))
    return pd.Series(direct * frac + diffuse * svf, index=t), frac


def frames(terrain=False, observed=False):
    """10C.5A forcing per station-winter, optionally with terrain and observed air and dew."""
    data = pc.inputs()
    meta = ev.stations()
    hzs = pd.read_csv(RAW / "horizons.csv").set_index("site")
    obs = data["obs"].set_index(["site", "winter"])
    dew = dew_observed()
    out = {}
    for (sid, w), f in data["forcing"].items():
        f = f.copy()
        hz = hzs.loc[sid, [f"h{a:03d}" for a in AZIMUTHS]].to_numpy(float)
        f["svf"] = float(np.mean(np.cos(np.radians(hz)) ** 2)) if terrain else 1.0
        if terrain:
            f["solar"] = effective_solar(sid, w, meta[sid], hz)[0].reindex(f.index)
        if observed:
            o = obs.loc[(sid, w)].set_index("time_utc")
            f["air_c"] = o.air_obs.reindex(f.index).fillna(f.air_c)
            d = dew.get((sid, w))
            if d is not None:
                f["dew_c"] = np.minimum(d.reindex(f.index).fillna(f.dew_c), f.air_c)
        out[sid, w] = f
    return out


def dew_observed():
    """Hourly RWIS dew point (nearest report within 20 min), cached alongside the inputs."""
    path = OUT / "dew_obs.pkl"
    if path.exists():
        return pd.read_pickle(path)
    out = {}
    for w in pc.CALIBRATION + pc.DEVELOPMENT:
        y = pc.WINTER_START[w]
        hours = pd.DataFrame(
            {
                "t": pd.date_range(
                    f"{y}-12-01", f"{y + 1}-04-01", freq="h", tz="UTC", inclusive="left"
                )
            }
        )
        for sid in pc.STATIONS:
            name = f"hist_{sid}_{w}" if w in pc.CALIBRATION else f"rwis_{sid}_{w}"
            text = (ev.RAW / f"{name}.csv").read_text()
            if text.startswith("Sorry"):
                continue
            d = pd.read_csv(ev.RAW / f"{name}.csv", low_memory=False)
            d["t"] = pd.to_datetime(d.obtime).dt.tz_localize("UTC")
            d["x"] = (pd.to_numeric(d.dwpf, errors="coerce") - 32) / 1.8
            d = d[d.x.between(-50, 30)].dropna(subset=["x"]).sort_values("t")
            m = pd.merge_asof(
                hours,
                d[["t", "x"]],
                on="t",
                direction="nearest",
                tolerance=pd.Timedelta(minutes=20),
            )
            out[sid, w] = pd.Series(m.x.to_numpy(), index=pd.DatetimeIndex(m.t))
    OUT.mkdir(parents=True, exist_ok=True)
    pd.to_pickle(out, path)
    return out


KEYS = ("air_c", "dew_c", "cloud", "wind", "solar", "snow_mm", "rain_mm")


def days_of(w):
    y = pc.WINTER_START[w]
    return pd.date_range(f"{y}-12-01", f"{y + 1}-04-01", freq="D", tz="UTC", inclusive="left")


def climatology(sid):
    """Annual harmonic of 2009-2019 ERA5 daily mean air temperature: mean, amplitude, phase."""
    d = json.loads((RAW / f"om_clim_{sid}.json").read_text())["daily"]
    t = pd.to_datetime(d["time"])
    y = np.array(d["temperature_2m_mean"], float)
    x = 2 * np.pi * t.day_of_year.to_numpy() / 365.25
    a = np.c_[np.ones_like(x), np.sin(x), np.cos(x)]
    ok = np.isfinite(y)
    c = np.linalg.lstsq(a[ok], y[ok], rcond=None)[0]
    return c[0], np.hypot(c[1], c[2]), np.arctan2(c[2], c[1])


def climate_profile(sid, when, cfg):
    """Conduction solution of the annual harmonic: damped and lagged with depth."""
    mean, amp, phase = climatology(sid)
    dz, k, rc = np.array(cfg.layers, float).T
    omega = 2 * np.pi / (365.25 * 86400)
    depth = np.sqrt(2 * k / rc / omega)
    edges = np.r_[0, np.cumsum(dz / depth)]
    x = (edges[:-1] + edges[1:]) / 2
    doy = 2 * np.pi * pd.DatetimeIndex(when).day_of_year.to_numpy()[:, None] / 365.25
    return mean + amp * np.exp(-x) * np.sin(doy + phase - x)


def column_history(forc, pairs, cfg, start_offset_h, init, end_offset_h):
    """Bare-pavement column run (hourly steps) over [day - start_offset, day - end_offset]
    for every day; returns the profile at day - end_offset. Only data before the day is used."""
    keys, arr = [], {k: [] for k in KEYS[:5]}
    svf = []
    for sid, w in pairs:
        f = forc[sid, w]
        days = days_of(w)
        i0 = f.index.get_indexer(days - pd.Timedelta(hours=start_offset_h))
        idx = i0[:, None] + np.arange(start_offset_h - end_offset_h + 1)
        for k in arr:
            arr[k].append(f[k].to_numpy(float)[idx])
        svf.append(np.full(len(days), f.svf.iloc[0]))
        keys += [(sid, w, d) for d in days]
    arr = {k: np.concatenate(v) for k, v in arr.items()}
    arr["sky_view"] = np.concatenate(svf)
    n = len(cfg.layers)
    if init == "first_air":
        init_ = np.repeat(arr["air_c"][:, :1], n, axis=1)
    elif init == "mean_air":
        init_ = np.repeat(np.nanmean(arr["air_c"], axis=1)[:, None], n, axis=1)
    else:
        start = [d - pd.Timedelta(hours=start_offset_h) for _, _, d in keys]
        init_ = np.concatenate([climate_profile(s, [t], cfg) for (s, _, _), t in zip(keys, start)])
    o = pv.simulate(arr, cfg.with_(timestep_minutes=60), init_, stores=False)
    return o["column_c"]


def full_profiles(forc, pairs, cfg, offset_h):
    """Season run from 1 Sep (10C.5A spin-up) sampled at day - offset_h for every day."""
    arr = {}
    for k in KEYS[:5]:
        series = [forc[p][k].to_numpy(float) for p in pairs]
        n = max(map(len, series))
        arr[k] = np.array([np.r_[x, np.full(n - len(x), np.nan)] for x in series])
    arr["sky_view"] = np.array([forc[p].svf.iloc[0] for p in pairs])
    first = arr["air_c"][:, : 30 * 24].mean(1)
    init = np.repeat(first[:, None], len(cfg.layers), axis=1)
    o = pv.simulate(arr, cfg.with_(timestep_minutes=60), init, stores=False, profiles=True)
    prof = []
    for r, (sid, w) in enumerate(pairs):
        i0 = forc[sid, w].index.get_indexer(days_of(w) - pd.Timedelta(hours=offset_h))
        prof.append(o["profiles"][r, i0])
    return np.concatenate(prof)


def predict(forc, pairs, cfg, history_h=72, init="full", cache_days=0):
    """App protocol: surface stores start dry min(history, 72 h) before each day; the column
    starts from the chosen initialisation. Returns hourly predictions for each day."""
    window = min(history_h, pc.HISTORY_H)
    keys, arr, svf = [], {k: [] for k in KEYS}, []
    for sid, w in pairs:
        f = forc[sid, w]
        days = days_of(w)
        i0 = f.index.get_indexer(days - pd.Timedelta(hours=window))
        idx = i0[:, None] + np.arange(window + 25)
        for k in arr:
            arr[k].append(f[k].to_numpy(float)[idx])
        svf.append(np.full(len(days), f.svf.iloc[0]))
        keys += [(sid, w, d) for d in days]
    arr = {k: np.concatenate(v) for k, v in arr.items()}
    arr["sky_view"] = np.concatenate(svf)
    init_ = None
    if cfg.column:
        if init == "full":
            init_ = full_profiles(forc, pairs, cfg, window + 24 * cache_days)
        elif history_h > window:
            init_ = column_history(forc, pairs, cfg, history_h, init, window)
        elif init == "first_air":
            init_ = None
        elif init == "mean_air":
            init_ = np.repeat(
                np.nanmean(arr["air_c"][:, : window + 1], axis=1)[:, None], len(cfg.layers), axis=1
            )
        else:
            start = [d - pd.Timedelta(hours=window) for _, _, d in keys]
            init_ = np.concatenate(
                [climate_profile(s, [t], cfg) for (s, _, _), t in zip(keys, start)]
            )
    o = pv.simulate(arr, cfg, init_)
    k = pd.DataFrame(keys, columns=["site", "winter", "day"])
    n = 24
    t = pd.DatetimeIndex(k.day).repeat(n) + pd.to_timedelta(
        np.tile(np.arange(1, n + 1), len(k)), unit="h"
    )
    keep = slice(window + 1, window + 25)
    return pd.DataFrame(
        {
            "site": np.repeat(k.site.to_numpy(), n),
            "winter": np.repeat(k.winter.to_numpy(), n),
            "time_utc": t,
            "pred": o["surface_c"][:, keep].ravel(),
        }
    )


def cal_5a():
    return pc.variants(pd.read_csv(pc.OUT / "calibrated_parameters.csv"))["E_calibrated"]


def lit():
    return pv.Config(**pc.LITERATURE)


def base_table(partition):
    """Observed hours with strata: day/night, ERA5 cloud, ASOS sky, Vermont surface group."""
    data = pc.inputs()
    winters = pc.DEVELOPMENT if partition == "development" else pc.CALIBRATION
    pairs = pc.eligible(data["coverage"], winters)
    t = data["obs"][data["obs"].set_index(["site", "winter"]).index.isin(pairs)].copy()
    f = pd.concat([data["forcing"][p].assign(site=p[0], winter=p[1]) for p in pairs])
    f = f.rename_axis("time_utc").reset_index()
    t = t.merge(f[["site", "winter", "time_utc", "air_c", "solar", "cloud", "wind"]], how="left")
    t = t.merge(pc.blocks(data["forcing"], pairs), on=["time_utc", "winter"], how="left")
    t["day"] = t.solar > pc.DAY_W_M2
    group = t.state_text.map(lambda c: pc.oa.CODES.get(c, (None, None))[1])
    t["surface"] = group.where(t.site.str.startswith("VT"))
    if partition == "development":
        a = pd.read_pickle(ev.OUT / "hourly.pkl").reset_index()[["time_utc", "site", "asos_clear"]]
        t = t.merge(a, on=["time_utc", "site"], how="left")
    return t, pairs


def add(t, name, pred):
    return t.merge(
        pred.rename(columns={"pred": name}), on=["site", "winter", "time_utc"], how="left"
    )


def stats(c, methods, boot=None, ref=None):
    boot = boot or pc.Boot(c.block.to_numpy())
    rows = []
    for m in methods:
        e = (c[m] - c.pave_obs).to_numpy()
        r = dict(method=m, n=len(e))
        r["mae"], r["mae_lo"], r["mae_hi"] = boot.mean(np.abs(e))
        r["bias"], r["bias_lo"], r["bias_hi"] = boot.mean(e)
        if ref:
            d = np.abs(e) - np.abs(c[ref] - c.pave_obs).to_numpy()
            r["dmae"], r["dmae_lo"], r["dmae_hi"] = boot.mean(d)
        rows.append(r)
    return pd.DataFrame(rows)


def night(_):
    OUT.mkdir(parents=True, exist_ok=True)
    t, pairs = base_table("development")
    cal = cal_5a()
    runs = {}
    cached = OUT / "night_table.pkl"
    for terrain in (False, True) if not cached.exists() else ():
        for observed in (False, True):
            forc = frames(terrain, observed)
            for sky in ("brutsaert", "prata", "dilley"):
                runs[
                    f"{'obs' if observed else 'era5'}|{sky}|{'terrain' if terrain else 'flat'}"
                ] = predict(forc, pairs, cal.with_(sky=sky))
            if not terrain and not observed:
                runs["era5|brutsaert|flat|init72_first_air"] = predict(
                    forc, pairs, cal, init="first_air"
                )
                runs["era5|brutsaert|flat|init72_climatology"] = predict(
                    forc, pairs, cal, init="climatology"
                )
                for label, kk, cc in (
                    ("k_x0.7", 0.7, 1),
                    ("k_x1.3", 1.3, 1),
                    ("C_x0.8", 1, 0.8),
                    ("C_x1.2", 1, 1.2),
                ):
                    runs[f"era5|brutsaert|flat|{label}"] = predict(
                        forc, pairs, cal.with_(layers=pc.scaled_layers(cal, kk, cc))
                    )
                runs["era5|brutsaert|flat|flux+10"] = predict(
                    forc, pairs, cal.with_(extra_flux_w_m2=10.0)
                )
    for k, v in runs.items():
        t = add(t, k, v)
    t["A_air"] = t.air_c
    t["A_obsair"] = t.air_obs
    if runs:
        t.to_pickle(cached)
    t = pd.read_pickle(cached)
    cols = [c for c in t.columns if c.count("|") >= 2]
    c = t[~t.day].dropna(subset=["pave_obs", "air_obs", *cols])
    boot = pc.Boot(c.block.to_numpy())
    table = stats(c, ["A_air", "A_obsair", *cols], boot, ref="era5|brutsaert|flat")
    table.to_csv(OUT / "night_runs.csv", index=False)
    # Shapley attribution over forcing, longwave formula and terrain (night bias and MAE).
    factors = {
        "forcing": ("era5", "obs"),
        "longwave": ("brutsaert", "dilley"),
        "terrain": ("flat", "terrain"),
    }
    val = table.set_index("method")
    rows = []
    for metric in ("bias", "mae"):
        f = lambda on: val.loc["|".join(factors[k][on[k]] for k in factors), metric]  # noqa: E731
        for k in factors:
            others = [o for o in factors if o != k]
            phi = 0.0
            for r in range(len(others) + 1):
                for sub in itertools.combinations(others, r):
                    wgt = (
                        math.factorial(r)
                        * math.factorial(len(factors) - r - 1)
                        / math.factorial(len(factors))
                    )
                    on = {o: int(o in sub) for o in others}
                    phi += wgt * (f(on | {k: 1}) - f(on | {k: 0}))
            rows.append(dict(metric=metric, factor=k, contribution=phi))
    shap = pd.DataFrame(rows)
    shap.to_csv(OUT / "night_shapley.csv", index=False)
    slope = (
        val.loc["era5|brutsaert|flat|flux+10", "bias"] - val.loc["era5|brutsaert|flat", "bias"]
    ) / 10
    implied = []
    for m in (
        "era5|brutsaert|flat",
        "obs|dilley|terrain",
        "obs|prata|terrain",
        "era5|dilley|terrain",
    ):
        implied.append(
            dict(
                model=m,
                night_bias=val.loc[m, "bias"],
                k_per_w_m2=slope,
                implied_flux_w_m2=-val.loc[m, "bias"] / slope,
            )
        )
    pd.DataFrame(implied).to_csv(OUT / "night_implied_flux.csv", index=False)
    # Strata.
    strata = []
    defs = {
        "ERA5 cloud": pd.cut(
            c.cloud, [-0.01, 0.3, 0.7, 1.0], labels=["clear (<0.3)", "partly", "overcast (>0.7)"]
        ),
        "ASOS sky": c.asos_clear.map({True: "clear", False: "cloudy"}),
        "Vermont surface": c.surface,
        "ERA5 wind": pd.cut(c.wind, [-0.1, 2, 5, 40], labels=["< 2 m/s", "2-5 m/s", "> 5 m/s"]),
    }
    for name, lab in defs.items():
        for level, g in c.groupby(lab, observed=True):
            if len(g) < 200:
                continue
            for m in (
                "A_air",
                "era5|brutsaert|flat",
                "obs|brutsaert|flat",
                "era5|dilley|terrain",
                "obs|dilley|terrain",
            ):
                e = g[m] - g.pave_obs
                strata.append(
                    dict(
                        stratum=name,
                        level=level,
                        method=m,
                        n=len(g),
                        mae=e.abs().mean(),
                        bias=e.mean(),
                        era5_air_minus_obs=(g.air_c - g.air_obs).mean(),
                        obs_pave_minus_air=(g.pave_obs - g.air_obs).mean(),
                    )
                )
    pd.DataFrame(strata).to_csv(OUT / "night_strata.csv", index=False)
    pd.set_option("display.width", 220)
    print(table.round(3).to_string(index=False))
    print(shap.round(3).to_string(index=False))
    print(pd.DataFrame(implied).round(2).to_string(index=False))
    print(
        pd.DataFrame(strata)
        .pivot_table(index=["stratum", "level"], columns="method", values="bias")
        .round(2)
        .to_string()
    )


_FORC = {}


def forc_cached(terrain):
    if terrain not in _FORC:
        _FORC[terrain] = frames(terrain)
    return _FORC[terrain]


def joined(terrain, pairs, cfg, **kw):
    obs = pc.inputs()["obs"]
    m = predict(forc_cached(terrain), pairs, cfg, **kw).merge(
        obs, on=["site", "winter", "time_utc"]
    )
    f = pd.concat(
        [
            forc_cached(False)[p].solar.rename("solar0").to_frame().assign(site=p[0], winter=p[1])
            for p in pairs
        ]
    )
    m = m.merge(f.rename_axis("time_utc").reset_index(), on=["site", "winter", "time_utc"])
    return m.dropna(subset=["pred", "pave_obs"])


def mae(m, part="all"):
    e = (m.pred - m.pave_obs).abs()
    if part == "day":
        e = e[m.solar0 > pc.DAY_W_M2]
    elif part == "night":
        e = e[m.solar0 <= pc.DAY_W_M2]
    return float(e.mean())


def fit(args):
    """Bounded Nelder-Mead (10C.5A bounds, logit coordinates) for one fold."""
    name, train, base, terrain, part = args
    bounds = np.array([v[1:] for v in pc.FREE.values()])
    z0 = pc.to_unit(np.array([v[0] for v in pc.FREE.values()]), *bounds.T)

    def loss(z):
        x = pc.from_unit(z, *bounds.T)
        return mae(joined(terrain, train, base.with_(**dict(zip(pc.FREE, x)))), part)

    r = minimize(loss, z0, method="Nelder-Mead", options=dict(xatol=0.02, fatol=1e-3, maxiter=120))
    x = pc.from_unit(r.x, *bounds.T)
    return dict(
        fold=name,
        part=part,
        terrain=terrain,
        sky=base.sky,
        **dict(zip(pc.FREE, x)),
        train_mae=r.fun,
    )


def jacobian_corr(terrain, pairs, cfg, names):
    """Parameter correlations from the Gauss-Newton covariance (J'J)^-1 of hourly residuals."""
    steps = {
        "albedo_asphalt": 0.01,
        "h0": 0.5,
        "h_wind": 0.2,
        "albedo_snow": 0.02,
        "emissivity": 0.01,
    }
    steps |= {"k_scale": 0.05, "c_scale": 0.05}
    base = joined(terrain, pairs, cfg)
    cols = []
    for n in names:
        if n in ("k_scale", "c_scale"):
            c = cfg.with_(
                layers=pc.scaled_layers(
                    cfg, *((1 + steps[n], 1) if n == "k_scale" else (1, 1 + steps[n]))
                )
            )
        else:
            c = cfg.with_(**{n: getattr(cfg, n) + steps[n]})
        m = joined(terrain, pairs, c)
        cols.append((m.pred.to_numpy() - base.pred.to_numpy()) / steps[n])
    j = np.c_[cols].T
    cov = np.linalg.pinv(j.T @ j)
    sd = np.sqrt(np.diag(cov))
    return pd.DataFrame(cov / np.outer(sd, sd), index=names, columns=names)


def identify(_):
    OUT.mkdir(parents=True, exist_ok=True)
    data = pc.inputs()
    cal_pairs = pc.eligible(data["coverage"], pc.CALIBRATION)
    literature = lit()
    # 1. Longwave formulation and terrain chosen on calibration winters, literature parameters.
    t, _ = base_table("calibration")
    names = []
    for terrain in (False, True):
        for sky in ("brutsaert", "prata", "dilley"):
            name = f"{sky}|{'terrain' if terrain else 'flat'}"
            t = add(t, name, predict(forc_cached(terrain), cal_pairs, literature.with_(sky=sky)))
            names.append(name)
    c = t.dropna(subset=["pave_obs", *names])
    boot = pc.Boot(c.block.to_numpy())
    sel = stats(c, names, boot, ref="brutsaert|flat")
    for name in names:
        sky, ter = name.split("|")
        if ter == "terrain":
            d = np.abs(c[name] - c.pave_obs) - np.abs(c[f"{sky}|flat"] - c.pave_obs)
            m, lo, hi = boot.mean(d.to_numpy())
            sel.loc[sel.method == name, ["dmae_terrain", "dmae_terrain_lo", "dmae_terrain_hi"]] = (
                m,
                lo,
                hi,
            )
    for part, mask in (("day", c.day), ("night", ~c.day)):
        sel[f"{part}_bias"] = [float((c[n] - c.pave_obs)[mask].mean()) for n in names]
    sel.to_csv(OUT / "selection_calibration.csv", index=False)
    print(sel.round(3).to_string(index=False))
    flat = sel[sel.method.str.endswith("flat")].sort_values("mae").iloc[0]
    sky = flat.method.split("|")[0] if (sky_ok := flat.dmae_hi < 0) else "brutsaert"
    row = sel[sel.method == f"{sky}|terrain"].iloc[0]
    terrain = bool(row.dmae_terrain_hi < 0)
    choice = dict(sky=sky, sky_adopted=bool(sky_ok), terrain=terrain)
    (OUT / "selection.json").write_text(json.dumps(choice))
    print("selected", choice)
    new_lit = literature.with_(sky=sky)
    # 2. Sensitivity profiles (beyond bounds: diagnostic only) and parameter correlations.
    cal5 = cal_5a()
    prof = []
    grid = {
        "albedo_asphalt": np.linspace(0, 0.6, 13),
        "h0": np.linspace(0, 40, 11),
        "h_wind": np.linspace(0, 8, 9),
    }
    for label, cfg, ter in (
        ("10C.5A calibrated", cal5, False),
        ("literature, selected physics", new_lit, terrain),
    ):
        for p_, values in grid.items():
            for v in values:
                m = joined(ter, cal_pairs, cfg.with_(**{p_: float(v)}))
                prof.append(
                    dict(
                        model=label,
                        parameter=p_,
                        value=v,
                        mae=mae(m),
                        day=mae(m, "day"),
                        night=mae(m, "night"),
                    )
                )
    pd.DataFrame(prof).to_csv(OUT / "profiles.csv", index=False)
    names_ = ["albedo_asphalt", "h0", "h_wind", "albedo_snow", "emissivity", "k_scale", "c_scale"]
    corr = []
    for label, cfg, ter in (("literature", literature, False), ("10C.5A calibrated", cal5, False)):
        cm = jacobian_corr(ter, cal_pairs, cfg, names_)
        corr.append(cm.stack().rename("corr").reset_index().assign(point=label))
    pd.concat(corr).to_csv(OUT / "correlations.csv", index=False)
    # 3. Day-only and night-only fits (diagnostic), then grouped CV of the selected physics.
    jobs = [("all", cal_pairs, literature, False, part) for part in ("day", "night")]
    folds = pc.folds(cal_pairs)
    jobs += [(n, tr, new_lit, terrain, "all") for n, tr, _ in folds] + [
        ("all", cal_pairs, new_lit, terrain, "all")
    ]
    with ProcessPoolExecutor(7) as ex:
        res = pd.DataFrame(list(ex.map(fit, jobs)))
    res.to_csv(OUT / "refit.csv", index=False)
    print(res.round(3).to_string(index=False))


HISTORIES = {"24 h": 24, "72 h": 72, "7 d": 168, "14 d": 336, "30 d": 720, "92 d": 2208}


def runtime(cfg, forc, pair, history_h, repeats=5):
    """Wall time for one location: hourly bare column over the extra history, then the
    10-minute window with stores (the app's per-location cost)."""
    f = forc[pair]
    i = f.index.get_loc(pd.Timestamp(f"{pc.WINTER_START[pair[1]]}-12-31", tz="UTC"))
    window = min(history_h, pc.HISTORY_H)
    spin = history_h - window
    arr = {k: f[k].to_numpy(float)[None, i - history_h : i + 25] for k in KEYS}
    best = np.inf
    for _ in range(repeats):
        t0 = time.perf_counter()
        init = None
        if spin:
            head = {k: v[:, : spin + 1] for k, v in arr.items()}
            init = pv.simulate(head, cfg.with_(timestep_minutes=60), stores=False)["column_c"]
        pv.simulate({k: v[:, spin:] for k, v in arr.items()}, cfg, init)
        best = min(best, time.perf_counter() - t0)
    return best


def init(_):
    data = pc.inputs()
    pairs = pc.eligible(data["coverage"], pc.DEVELOPMENT)
    cal = cal_5a()
    forc = forc_cached(False)
    t, _ = base_table("development")
    runs = {"full season": predict(forc, pairs, cal)}
    for label, h in HISTORIES.items():
        for how in ("first_air", "mean_air", "climatology"):
            runs[f"{label}|{how}"] = predict(forc, pairs, cal, history_h=h, init=how)
    for k in (1, 3, 7, 14, 30):
        runs[f"cache {k} d old|72 h"] = predict(forc, pairs, cal, init="full", cache_days=k)
    for k, v in runs.items():
        t = add(t, k, v)
    names = list(runs)
    c = t.dropna(subset=["pave_obs", *names])
    boot = pc.Boot(c.block.to_numpy())
    res = stats(c, names, boot, ref="full season")
    ref = c["full season"].to_numpy()
    for n in names:
        d = np.abs(c[n].to_numpy() - ref)
        res.loc[res.method == n, ["warmup_mean_k", "warmup_p95_k"]] = d.mean(), np.percentile(d, 95)
        res.loc[res.method == n, "night_bias"] = float((c[n] - c.pave_obs)[~c.day].mean())
    pair = pairs[0]
    times = {
        "full season": runtime(
            cal,
            forc,
            pair,
            int(
                (pd.Timestamp(f"{pc.WINTER_START[pair[1]]}-12-31", tz="UTC") - forc[pair].index[0])
                / pd.Timedelta(hours=1)
            ),
        )
    }
    times |= {label: runtime(cal, forc, pair, h) for label, h in HISTORIES.items()}
    res["runtime_s"] = res.method.map(
        lambda m: times.get(m.split("|")[0], times.get("72 h") if m.startswith("cache") else np.nan)
    )
    res.to_csv(OUT / "initialisation.csv", index=False)
    pd.set_option("display.width", 220)
    print(res.round(3).to_string(index=False))


def timing(c, methods, hits=(1, 3, 6), window_h=12):
    rows = []
    for m in methods:
        dt, n_pred = [], 0
        for _, g in c.groupby(["site", "winter"]):
            g = g.set_index("time_utc").sort_index().tz_convert(None)
            g = g.reindex(pd.date_range(g.index[0], g.index[-1], freq="h"))
            o, p = pc.events(g.pave_obs), pc.events(g[m].where(g.pave_obs.notna()))
            n_pred += len(p)
            for kind in ("freeze", "thaw"):
                pt = pd.to_datetime(p.time[p.kind == kind]).to_numpy()
                for t0 in pd.to_datetime(o.time[o.kind == kind]).to_numpy():
                    d = (pt - t0) / np.timedelta64(1, "h") if len(pt) else np.array([np.nan])
                    near = d[np.nanargmin(np.abs(d))] if np.isfinite(d).any() else np.nan
                    dt.append(near if abs(near) <= window_h else np.nan)
        d = np.abs(np.array(dt))
        r = dict(method=m, obs_events=len(d), pred_events=n_pred)
        r |= {f"within_{h}h": float(np.mean(d <= h)) for h in hits}
        rows.append(r)
    return pd.DataFrame(rows)


def scores(c, methods, ref):
    boot = pc.Boot(c.block.to_numpy())
    out = stats(c, methods, boot, ref=ref)
    obs = c.pave_obs.to_numpy()
    band = (obs >= pc.BAND[0]) & (obs <= pc.BAND[1])
    for i, m in enumerate(methods):
        p = c[m].to_numpy()
        e = p - obs
        f = pc.freezing(p, obs)
        fp = ((p <= 0) & (obs > 0)).sum()
        extra = dict(
            rmse=np.sqrt(np.mean(e**2)),
            day_bias=e[c.day].mean(),
            night_bias=e[~c.day].mean(),
            day_mae=np.abs(e[c.day]).mean(),
            night_mae=np.abs(e[~c.day]).mean(),
            band_mae=np.abs(e[band]).mean(),
            precision=f["precision"],
            recall=f["recall"],
            f1=f["f1"],
            false_freeze_per_1000=1000 * fp / max((obs > 0).sum(), 1),
        )
        for k, v in extra.items():
            out.loc[i, k] = v
        for x in ("A_air", "B_production", "E_5A", "E_5A_oof", "N_literature"):
            if x != m and x in c:
                d = np.abs(e) - np.abs(c[x].to_numpy() - obs)
                out.loc[i, [f"dmae_vs_{x}", f"dmae_vs_{x}_lo", f"dmae_vs_{x}_hi"]] = boot.mean(d)
    return out


def evaluate(_):
    sel = json.loads((OUT / "selection.json").read_text())
    refit = pd.read_csv(OUT / "refit.csv")
    new_lit = lit().with_(sky=sel["sky"])
    ter = sel["terrain"]
    best = refit[(refit.fold == "all") & (refit.part == "all")].iloc[0]
    new_cal = new_lit.with_(**{k: float(best[k]) for k in pc.FREE})
    init_choice = json.loads((OUT / "init_choice.json").read_text())
    out = {}
    for part in ("development", "calibration"):
        t, pairs = base_table(part)
        forc = forc_cached(ter)
        t["A_air"] = t.air_c
        t = add(t, "B_production", predict(forc_cached(False), pairs, pv.PRODUCTION))
        t = add(t, "E_5A", predict(forc_cached(False), pairs, cal_5a()))
        t = add(t, "N_literature", predict(forc, pairs, new_lit))
        if part == "development":
            t = add(t, "N_calibrated", predict(forc, pairs, new_cal))
            t = add(
                t,
                "N_calibrated_practical",
                predict(
                    forc,
                    pairs,
                    new_cal,
                    history_h=init_choice["history_h"],
                    init=init_choice["init"],
                ),
            )
            for flux in (5.0, 10.0, 20.0):
                t = add(
                    t,
                    f"hyp_flux_{flux:g}",
                    predict(forc, pairs, new_cal.with_(extra_flux_w_m2=flux)),
                )
            for cut in (0.1, 0.2):
                f2 = {k: v.assign(svf=v.svf - cut) for k, v in forc.items()}
                t = add(t, f"hyp_svf_minus_{cut:g}", predict(f2, pairs, new_cal))
        else:
            oof = []
            for name, _, test in pc.folds(pairs):
                r = refit[(refit.fold == name) & (refit.part == "all")].iloc[0]
                oof.append(predict(forc, test, new_lit.with_(**{k: float(r[k]) for k in pc.FREE})))
            t = add(t, "N_calibrated", pd.concat(oof))
            old = pd.read_pickle(pc.OUT / "table.pkl")[["site", "winter", "time_utc", "E_oof"]]
            t = t.merge(old.rename(columns={"E_oof": "E_5A_oof"}), how="left")
        methods = ["A_air", "B_production", "E_5A", "N_literature", "N_calibrated"]
        methods.append("N_calibrated_practical" if part == "development" else "E_5A_oof")
        c = t.dropna(subset=["pave_obs", *methods])
        out[part] = scores(c, methods, ref="E_5A")
        out[f"timing_{part}"] = timing(c, methods)
        rows = []
        for by in ("site", "winter"):
            for key, g in c.groupby(by):
                for m in methods:
                    e = g[m] - g.pave_obs
                    rows.append(
                        dict(
                            by=by,
                            key=key,
                            method=m,
                            n=len(g),
                            mae=e.abs().mean(),
                            night_bias=e[~g.day].mean(),
                            day_bias=e[g.day].mean(),
                        )
                    )
        out[f"groups_{part}"] = pd.DataFrame(rows)
        if part == "development":
            hyp = [m for m in t.columns if m.startswith("hyp_")]
            out["hypothetical"] = scores(
                c.dropna(subset=hyp), ["N_calibrated", *hyp], ref="N_calibrated"
            )
            c.to_pickle(OUT / "evaluation_table.pkl")
    for k, v in out.items():
        v.to_csv(OUT / f"eval_{k}.csv", index=False)
    pd.set_option("display.width", 250)
    for k in ("development", "calibration", "timing_development", "hypothetical"):
        print(k)
        print(out[k].round(3).to_string(index=False))


INK, GRID, MUTED = pc.INK, pc.GRID, pc.MUTED
COLOR = {"A_air": MUTED, "B_production": "#f47230", "E_5A": "#257de0", "N_literature": "#00b894"}
COLOR |= {"N_calibrated": "#6a4ce2", "N_calibrated_practical": "#e24d8b", "E_5A_oof": "#257de0"}
LABEL = {
    "A_air": "ERA5 air",
    "B_production": "production model",
    "E_5A": "10C.5A calibrated",
    "N_literature": "Prata + terrain, literature",
    "N_calibrated": "Prata + terrain, calibrated",
    "N_calibrated_practical": "calibrated, 30-day start",
    "E_5A_oof": "10C.5A calibrated, out-of-fold",
}


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    style = pc._style
    # Night decomposition: Shapley steps and strata.
    runs = pd.read_csv(OUT / "night_runs.csv").set_index("method")
    shap = pd.read_csv(OUT / "night_shapley.csv")
    sh = shap[shap.metric == "bias"].set_index("factor").contribution
    start = runs.loc["era5|brutsaert|flat", "bias"]
    steps = [("10C.5A model\n(ERA5, Brutsaert)", start, None)]
    level = start
    for f, lab in (
        ("forcing", "observed air\nand dew point"),
        ("longwave", "Dilley instead\nof Brutsaert"),
        ("terrain", "terrain\nsky view"),
    ):
        steps.append((lab, level, sh[f]))
        level += sh[f]
    steps.append(("remaining", level, None))
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), gridspec_kw=dict(width_ratios=(1.2, 1)))
    ax = axes[0]
    for i, (lab, lv, d) in enumerate(steps):
        if d is None:
            ax.bar(i, lv, color="#6a4ce2" if i else "#257de0", width=0.6)
            ax.text(i, -0.05, f"{lv:+.2f}", ha="center", va="top", fontsize=8, color="white")
        else:
            ax.bar(i, d, bottom=lv, color="#00b894", width=0.6)
            ax.text(i, lv + d + 0.05, f"{d:+.2f}", ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(range(len(steps)), [s_[0] for s_ in steps], fontsize=7)
    ax.axhline(0, color=INK, lw=0.8)
    ax.set_ylabel("Night bias, predicted − observed (°C)", fontsize=8)
    ax.set_title(
        "Night bias, development winters (Shapley order-free attribution)", fontsize=9, color=INK
    )
    style(ax, "y")
    st = pd.read_csv(OUT / "night_strata.csv")
    st = st[st.stratum.isin(["ASOS sky", "Vermont surface", "ERA5 wind"]) & (st.level != "alert")]
    keys = st[["stratum", "level"]].drop_duplicates().reset_index(drop=True)
    y = np.arange(len(keys))[::-1]
    for m, col, off in (
        ("era5|brutsaert|flat", "#257de0", 0.2),
        ("obs|dilley|terrain", "#00b894", -0.2),
    ):
        v = keys.merge(st[st.method == m], on=["stratum", "level"]).bias
        axes[1].barh(
            y + off,
            v,
            height=0.36,
            color=col,
            label={
                "era5|brutsaert|flat": "10C.5A model",
                "obs|dilley|terrain": "observed air + Dilley + terrain",
            }[m],
        )
    names = {"bare_dry": "dry", "bare_liquid": "wet", "frozen": "snow or ice"}
    axes[1].set_yticks(y, [f"{a}: {names.get(b, b)}" for a, b in keys.to_numpy()], fontsize=7)
    axes[1].axvline(0, color=INK, lw=0.8)
    axes[1].set_xlabel("Night bias (°C)", fontsize=8)
    axes[1].legend(frameon=False, fontsize=7, loc="lower left")
    style(axes[1], "x")
    fig.tight_layout()
    fig.savefig(FIG / "night_decomposition.png", dpi=160)
    plt.close(fig)
    # Sensitivity profiles with the 10C.5A bounds.
    prof = pd.read_csv(OUT / "profiles.csv")
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    for ax, (p_, (_, lo, hi)) in zip(axes, pc.FREE.items()):
        ax.axvspan(lo, hi, color="#f2a600", alpha=0.12, lw=0)
        for (model, part), g in (
            prof[prof.parameter == p_]
            .melt(
                id_vars=["model", "parameter", "value"],
                value_vars=["day", "night"],
                var_name="part",
                value_name="err",
            )
            .groupby(["model", "part"])
        ):
            ax.plot(
                g.value,
                g.err,
                color="#257de0" if model.startswith("10C") else "#00b894",
                ls="-" if part == "day" else "--",
                lw=1.8,
                label=f"{model}, {part}",
            )
        ax.set_xlabel(p_, fontsize=8)
        style(ax)
    axes[0].set_ylabel("Calibration-winter MAE (°C)", fontsize=8)
    axes[0].legend(frameon=False, fontsize=6.5)
    fig.suptitle(
        "Day (solid) and night (dashed) MAE against each parameter; shaded: physical bounds",
        fontsize=9,
        color=MUTED,
    )
    fig.tight_layout()
    fig.savefig(FIG / "sensitivity_profiles.png", dpi=160)
    plt.close(fig)
    # Parameter correlations.
    cor = pd.read_csv(OUT / "correlations.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    for ax, (point, g) in zip(axes, cor.groupby("point")):
        mat = g.pivot(index="level_0", columns="level_1", values="corr")
        order = [
            "albedo_asphalt",
            "h0",
            "h_wind",
            "albedo_snow",
            "emissivity",
            "k_scale",
            "c_scale",
        ]
        mat = mat.loc[order, order]
        im = ax.imshow(mat.values, cmap="RdBu_r", vmin=-1, vmax=1)
        for i in range(len(order)):
            for j in range(len(order)):
                ax.text(
                    j,
                    i,
                    f"{mat.values[i, j]:.2f}",
                    ha="center",
                    va="center",
                    fontsize=6.5,
                    color=INK,
                )
        ax.set_xticks(range(len(order)), order, rotation=45, ha="right", fontsize=7)
        ax.set_yticks(range(len(order)), order, fontsize=7)
        ax.set_title(f"At the {point} parameters", fontsize=9, color=INK)
    fig.colorbar(im, ax=axes, shrink=0.8, label="Correlation of estimates")
    fig.savefig(FIG / "parameter_correlations.png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    # Initialisation.
    ini = pd.read_csv(OUT / "initialisation.csv")
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    hours = {k: v / 24 for k, v in HISTORIES.items()}
    for how, col in (("first_air", "#f47230"), ("mean_air", MUTED), ("climatology", "#00b894")):
        g = ini[ini.method.str.endswith(how)]
        x = [hours[m.split("|")[0]] for m in g.method]
        axes[0].plot(
            x,
            g.warmup_mean_k,
            "o-",
            color=col,
            lw=2,
            ms=4,
            label=f"uniform, {how.replace('_', ' ')}"
            if how != "climatology"
            else "climatological profile",
        )
        axes[1].plot(x, g.dmae, "o-", color=col, lw=2, ms=4)
    cache = ini[ini.method.str.startswith("cache")]
    cx = [int(m.split()[1]) for m in cache.method]
    axes[0].plot(
        cx,
        cache.warmup_mean_k,
        "s--",
        color="#6a4ce2",
        lw=1.5,
        ms=4,
        label="72 h after a cached full-season state, by cache age",
    )
    axes[1].plot(cx, cache.dmae, "s--", color="#6a4ce2", lw=1.5, ms=4)
    axes[0].axhline(0.1, color=INK, lw=0.8, ls=":")
    axes[1].axhline(0, color=INK, lw=0.8)
    for ax, lab in zip(axes, ("Mean |T − T_full season| (K)", "MAE change vs full season (°C)")):
        ax.set_xscale("log")
        ax.set_xlabel("History or cache age (days, log scale)", fontsize=8)
        ax.set_ylabel(lab, fontsize=8)
        style(ax)
    axes[0].legend(frameon=False, fontsize=7)
    fig.suptitle("Thermal initialisation, development winters", fontsize=9, color=MUTED)
    fig.tight_layout()
    fig.savefig(FIG / "initialisation.png", dpi=160)
    plt.close(fig)
    # Final comparison and diurnal residuals.
    ev_ = pd.read_csv(OUT / "eval_development.csv")
    c = pd.read_pickle(OUT / "evaluation_table.pkl")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), gridspec_kw=dict(width_ratios=(1, 1.2)))
    y = np.arange(len(ev_))[::-1]
    for yi, (_, r) in zip(y, ev_.iterrows()):
        col = COLOR[r.method]
        axes[0].plot([r.mae_lo, r.mae_hi], [yi, yi], color=col, lw=2, solid_capstyle="round")
        axes[0].plot(r.mae, yi, "o", color=col, ms=6, mec="white", mew=1)
        axes[0].text(r.mae_hi + 0.03, yi, f"{r.mae:.2f}", va="center", fontsize=7, color=INK)
    axes[0].set_yticks(y, [LABEL[m] for m in ev_.method], fontsize=8)
    axes[0].set_xlabel("MAE (°C), 95% storm-block interval", fontsize=8)
    style(axes[0], "x")
    hour = (c.time_utc.dt.hour - 5) % 24
    for m in ev_.method:
        r = (c[m] - c.pave_obs).groupby(hour).mean()
        axes[1].plot(r.index, r.values, color=COLOR[m], lw=2, label=LABEL[m])
    axes[1].axhline(0, color=INK, lw=0.8)
    axes[1].set_ylim(-4, 6)
    axes[1].set_xlabel("Local standard time (h)", fontsize=8)
    axes[1].set_ylabel("Mean error (°C)", fontsize=8)
    axes[1].legend(frameon=False, fontsize=7, loc="upper left")
    style(axes[1])
    fig.suptitle("Development winters 2024-25 and 2025-26, 13 stations", fontsize=9, color=MUTED)
    fig.tight_layout()
    fig.savefig(FIG / "evaluation.png", dpi=160)
    plt.close(fig)
    print("figures in", FIG)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["fetch", "night", "identify", "init", "evaluate", "plots"])
    a = ap.parse_args()
    globals()[a.step](a)
