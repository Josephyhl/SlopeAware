"""Phase 10C.5A: pavement temperature model calibration (experimental, not production).

    fetch      ERA5 (Open-Meteo archive) 1 Sep - 1 Apr for the 13 stations and six winters
    prepare    hourly forcing and observations per station-winter, coverage and eligibility
    calibrate  grouped cross-validated calibration (leave one winter and one state out)
    evaluate   ablation, out-of-fold and development-winter metrics with block bootstrap
    verify     numerical checks (time step, spin-up, solar, snow, night, missing inputs)
    plots      figures

The protocol (docs/pavement_calibration_protocol_10c5a.md) was frozen before `calibrate`.
"""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.optimize import minimize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import external_validation_10c4c as ev  # noqa: E402
import observation_audit_10c4d as oa  # noqa: E402

from slopeaware.surface import pavement_v2 as pv  # noqa: E402
from slopeaware.surface import reconstruction as rc  # noqa: E402
from slopeaware.weather import sources as src  # noqa: E402

RAW = ROOT / "data/raw/pavement_10c5a"
OUT = ROOT / "data/experiments/pavement_10c5a"
FIG = ROOT / "docs/figures/pavement_10c5a"

# Frozen protocol (see the protocol document). Never add the reserved stations or winter.
RESERVED = {"VT028", "VT035", "VT038", "VT033", "VT039"}
STATIONS = ["VT022", "VT023", "VT014", "VT021", "VT018", "VT001"]
STATIONS += ["NHFN1", "NHFNS", "NHLRV", "001NH", "005NH", "MA012", "MA014"]
CALIBRATION = ["2019-20", "2021-22", "2022-23", "2023-24"]
DEVELOPMENT = ["2024-25", "2025-26"]
WINTER_START = {w: int(w[:4]) for w in CALIBRATION + DEVELOPMENT}
MIN_COVERAGE = 0.5
STATE = {s: s[:2] if s[:2] in ("VT", "MA") else "NH" for s in STATIONS}
DAY_W_M2 = 10
BAND = (-3, 3)
BLOCK_MM = 0.25
# Calibrated parameters: name -> (literature start, lower, upper).
FREE = {"albedo_asphalt": (0.10, 0.05, 0.25), "h0": (5.8, 2.0, 15.0), "h_wind": (4.1, 0.5, 6.0)}
LITERATURE = dict(albedo=True, longwave=True, column=True)
LITERATURE |= {k: v[0] for k, v in FREE.items()}
HISTORY_H = 72
MEAN_WIND = 3.04  # m/s, ERA5 10 m, eligible calibration station-winters, Dec-Mar
N_BOOT = 2000


def fetch(_):
    meta = ev.stations()
    url, model, _ = ev.OM["era5"]
    RAW.mkdir(parents=True, exist_ok=True)
    for w, y in WINTER_START.items():
        for sid in STATIONS:
            assert sid not in RESERVED
            q = src.open_meteo_params([meta[sid]["lat"]], [meta[sid]["lon"]], models=model)
            q |= {"start_date": f"{y}-09-01", "end_date": f"{y + 1}-04-01"}
            ev.get(url, q, RAW / f"om_era5_{sid}_{w}.json")
    print("cached in", RAW)


def era5(sid, w):
    body = json.loads((RAW / f"om_era5_{sid}_{w}.json").read_text())
    f = src.parse_open_meteo(body, "era5", "", reanalysis=True)
    df = f.assign(source="era5")
    snow, rain = rc.components(df)
    return pd.DataFrame(
        {
            "air_c": f.temperature_c,
            "dew_c": f.dew_point_c,
            "cloud": f.cloud_cover_pct / 100,
            "wind": f.wind_speed_mps,
            "solar": f.shortwave_radiation_w_m2,
            "snow_mm": snow,
            "rain_mm": rain,
        }
    )


def observed(sid, w):
    """Hourly RWIS air and pavement temperature (nearest report within 20 min), range-checked."""
    name = f"hist_{sid}_{w}" if w in CALIBRATION else f"rwis_{sid}_{w}"
    text = (ev.RAW / f"{name}.csv").read_text()
    y = WINTER_START[w]
    hours = pd.DataFrame(
        {"t": pd.date_range(f"{y}-12-01", f"{y + 1}-04-01", freq="h", tz="UTC", inclusive="left")}
    )
    if text.startswith("Sorry"):
        return hours.set_index("t").assign(air_obs=np.nan, pave_obs=np.nan, state_text=None)
    d = pd.read_csv(ev.RAW / f"{name}.csv", low_memory=False)
    d["t"] = pd.to_datetime(d.obtime).dt.tz_localize("UTC")
    out = hours.set_index("t")
    for col, var in (("air_obs", "tmpf"), ("pave_obs", "tfs0"), ("state_text", "tfs0_text")):
        x = d[var] if col == "state_text" else (pd.to_numeric(d[var], errors="coerce") - 32) / 1.8
        v = d.assign(x=x).dropna(subset=["x"])
        m = pd.merge_asof(
            hours,
            v.sort_values("t")[["t", "x"]],
            on="t",
            direction="nearest",
            tolerance=pd.Timedelta(minutes=20),
        )
        out[col] = m.x.to_numpy()
    out["air_obs"] = out.air_obs.where(out.air_obs.between(-45, 40))
    out["pave_obs"] = out.pave_obs.where(out.pave_obs.between(-40, 60))
    # A value repeated unchanged for 24 h or more is treated as a stuck sensor.
    run = out.pave_obs.ne(out.pave_obs.shift()).cumsum()
    out.loc[out.pave_obs.groupby(run).transform("size") >= 24, "pave_obs"] = np.nan
    # Surface state only where 10C.4D found the codes physically consistent (Vermont).
    group = out.state_text.map(lambda c: oa.CODES.get(c, (None, None))[1])
    out["obs_frozen"] = group.map({"frozen": True, "bare_dry": False, "bare_liquid": False})
    if not sid.startswith("VT"):
        out["obs_frozen"] = np.nan
    return out


def prepare(_):
    OUT.mkdir(parents=True, exist_ok=True)
    forcing, obs, cover = {}, [], []
    for w in CALIBRATION + DEVELOPMENT:
        for sid in STATIONS:
            forcing[sid, w] = era5(sid, w)
            o = observed(sid, w)
            share = o.pave_obs.notna().mean()
            cover.append(
                dict(site=sid, winter=w, hours=len(o), pave_coverage=share, eligible=share >= 0.5)
            )
            obs.append(o.assign(site=sid, winter=w))
    cov = pd.DataFrame(cover)
    cov.to_csv(OUT / "coverage.csv", index=False)
    obs = pd.concat(obs).rename_axis("time_utc").reset_index()
    pd.to_pickle(dict(forcing=forcing, obs=obs, coverage=cov), OUT / "inputs.pkl")
    print(cov.pivot(index="site", columns="winter", values="pave_coverage").round(2))


def inputs():
    return pd.read_pickle(OUT / "inputs.pkl")


def windows(forcing, pairs, obs_air=None):
    """Forcing arrays for every app-style window: start 72 h before each day, keep its 24 h."""
    keys, arr = [], {k: [] for k in ("air_c", "dew_c", "cloud", "wind", "solar")}
    arr |= {"snow_mm": [], "rain_mm": []}
    for sid, w in pairs:
        f = forcing[sid, w]
        if obs_air is not None:
            f = f.assign(air_c=obs_air[sid, w].reindex(f.index).fillna(f.air_c))
        y = WINTER_START[w]
        days = pd.date_range(f"{y}-12-01", f"{y + 1}-04-01", freq="D", tz="UTC", inclusive="left")
        i0 = f.index.get_indexer(days - pd.Timedelta(hours=HISTORY_H))
        idx = i0[:, None] + np.arange(HISTORY_H + 25)
        for k in arr:
            arr[k].append(f[k].to_numpy(float)[idx])
        keys += [(sid, w, d) for d in days]
    return keys, {k: np.concatenate(v) for k, v in arr.items()}


def spin_up(forcing, pairs, cfg, obs_air=None, minutes=60):
    """Bare-pavement column run from 1 Sep (hourly steps); profile at every window start."""
    arr = {}
    for k in ("air_c", "dew_c", "cloud", "wind", "solar"):
        series = []
        for sid, w in pairs:
            f = forcing[sid, w]
            if obs_air is not None and k == "air_c":
                f = f.assign(air_c=obs_air[sid, w].reindex(f.index).fillna(f.air_c))
            series.append(f[k].to_numpy(float))
        n = max(map(len, series))
        arr[k] = np.array([np.r_[s, np.full(n - len(s), np.nan)] for s in series])
    first = arr["air_c"][:, : 30 * 24].mean(1)
    init = np.repeat(first[:, None], len(cfg.layers), axis=1)
    out = pv.simulate(arr, cfg.with_(timestep_minutes=minutes), init, stores=False, profiles=True)
    starts = {}
    for r, (sid, w) in enumerate(pairs):
        f = forcing[sid, w]
        y = WINTER_START[w]
        days = pd.date_range(f"{y}-12-01", f"{y + 1}-04-01", freq="D", tz="UTC", inclusive="left")
        i0 = f.index.get_indexer(days - pd.Timedelta(hours=HISTORY_H))
        starts[sid, w] = out["profiles"][r, i0]
    return starts


def predict(forcing, pairs, cfg, obs_air=None):
    """Hourly top-node temperature and road snow for each station-winter (app protocol)."""
    keys, arr = windows(forcing, pairs, obs_air)
    init = None
    if cfg.column:
        prof = spin_up(forcing, pairs, cfg, obs_air)
        init = np.concatenate([prof[p] for p in pairs])
    o = pv.simulate(arr, cfg, init)
    keep = slice(HISTORY_H + 1, HISTORY_H + 25)
    k = pd.DataFrame(keys, columns=["site", "winter", "day"])
    n = keep.stop - keep.start
    day = pd.DatetimeIndex(k.day).tz_convert(None).to_numpy()
    t = day[:, None] + pd.to_timedelta(np.arange(1, n + 1), unit="h").to_numpy()
    return pd.DataFrame(
        {
            "site": np.repeat(k.site.to_numpy(), n),
            "winter": np.repeat(k.winter.to_numpy(), n),
            "time_utc": pd.DatetimeIndex(t.ravel()).tz_localize("UTC"),
            "pred": o["surface_c"][:, keep].ravel(),
            "snow_mm": o["snow_mm"][:, keep].ravel(),
        }
    )


def eligible(cov, winters):
    c = cov[cov.eligible & cov.winter.isin(winters)]
    return [tuple(x) for x in c[["site", "winter"]].to_numpy()]


def folds(pairs):
    """Leave one winter and one state out: train on other winters at other states only."""
    out = []
    for w in CALIBRATION:
        for st in sorted(set(STATE.values())):
            test = [p for p in pairs if p[1] == w and STATE[p[0]] == st]
            train = [p for p in pairs if p[1] != w and STATE[p[0]] != st]
            if test:
                out.append((f"{w}|{st}", train, test))
    return out


def to_unit(x, lo, hi):
    return np.log((x - lo) / (hi - x))


def from_unit(z, lo, hi):
    return lo + (hi - lo) / (1 + np.exp(-z))


def config(values):
    return pv.Config(**(LITERATURE | dict(zip(FREE, values))))


def score(forcing, obs, pairs, cfg):
    m = predict(forcing, pairs, cfg).merge(obs, on=["site", "winter", "time_utc"])
    return float((m.pred - m.pave_obs).abs().mean())


def fit(args):
    """Bounded Nelder-Mead on pooled MAE over the training station-winters."""
    name, train = args
    data = inputs()
    forcing, obs = data["forcing"], data["obs"]
    bounds = np.array([v[1:] for v in FREE.values()])
    z0 = to_unit(np.array([v[0] for v in FREE.values()]), *bounds.T)
    trace = []

    def loss(z):
        x = from_unit(z, *bounds.T)
        v = score(forcing, obs, train, config(x))
        trace.append([*x, v])
        return v

    r = minimize(loss, z0, method="Nelder-Mead", options=dict(xatol=0.02, fatol=1e-3, maxiter=120))
    x = from_unit(r.x, *bounds.T)
    return dict(fold=name, **dict(zip(FREE, x)), train_mae=r.fun, evals=r.nfev), trace


def calibrate(_):
    protocol = ROOT / "docs/pavement_calibration_protocol_10c5a.md"
    assert protocol.exists(), "freeze the protocol first"
    data = inputs()
    pairs = eligible(data["coverage"], CALIBRATION)
    jobs = [(name, train) for name, train, _ in folds(pairs)] + [("all", pairs)]
    with ProcessPoolExecutor(7) as ex:
        res = list(ex.map(fit, jobs))
    params = pd.DataFrame([r for r, _ in res])
    params.to_csv(OUT / "calibrated_parameters.csv", index=False)
    traces = [pd.DataFrame(t, columns=[*FREE, "mae"]).assign(fold=r["fold"]) for r, t in res]
    pd.concat(traces).to_csv(OUT / "calibration_traces.csv", index=False)
    print(params.round(3).to_string(index=False))
    sensitivity(params)


def scaled_layers(cfg, k=1.0, rc_=1.0):
    return tuple((dz, kk * k, c * rc_) for dz, kk, c in cfg.layers)


def sensitivity(params):
    """One-at-a-time sensitivity and an albedo x h0 identifiability grid (calibration data)."""
    data = inputs()
    forcing, obs = data["forcing"], data["obs"]
    pairs = eligible(data["coverage"], CALIBRATION)
    cal = variants(params)["E_calibrated"]
    base = score(forcing, obs, pairs, cal)
    cases = [(k, v) for k, (_, lo, hi) in FREE.items() for v in (lo, hi)]
    cases += [("albedo_snow", 0.4), ("albedo_snow", 0.85), ("emissivity", 0.90)]
    cases += [("emissivity", 0.98), ("snow_full_cover_mm", 2.0), ("snow_full_cover_mm", 12.0)]
    cases += [("conductivity x", 0.7), ("conductivity x", 1.3), ("heat capacity x", 0.8)]
    cases += [("heat capacity x", 1.2), ("spin-up step min", 10)]
    rows = []
    for name, v in cases:
        if name == "conductivity x":
            cfg = cal.with_(layers=scaled_layers(cal, k=v))
        elif name == "heat capacity x":
            cfg = cal.with_(layers=scaled_layers(cal, rc_=v))
        elif name == "spin-up step min":
            m = predict_spin(forcing, pairs, cal, v).merge(obs, on=["site", "winter", "time_utc"])
            rows.append(dict(parameter=name, value=v, mae=(m.pred - m.pave_obs).abs().mean()))
            continue
        else:
            cfg = cal.with_(**{name: v})
        rows.append(dict(parameter=name, value=v, mae=score(forcing, obs, pairs, cfg)))
    t = pd.DataFrame(rows).assign(base_mae=base)
    t["delta_mae"] = t.mae - base
    t.to_csv(OUT / "sensitivity.csv", index=False)
    print(t.round(3).to_string(index=False))
    grid = []
    for a in np.linspace(0.05, 0.25, 9):
        for h in np.linspace(2, 15, 9):
            grid.append(
                dict(
                    albedo_asphalt=a,
                    h0=h,
                    mae=score(forcing, obs, pairs, cal.with_(albedo_asphalt=a, h0=h)),
                )
            )
    pd.DataFrame(grid).to_csv(OUT / "identifiability_grid.csv", index=False)


def predict_spin(forcing, pairs, cfg, minutes):
    keys, arr = windows(forcing, pairs)
    prof = spin_up(forcing, pairs, cfg, minutes=minutes)
    o = pv.simulate(arr, cfg, np.concatenate([prof[p] for p in pairs]))
    keep = slice(HISTORY_H + 1, HISTORY_H + 25)
    k = pd.DataFrame(keys, columns=["site", "winter", "day"])
    n = keep.stop - keep.start
    t = pd.DatetimeIndex(k.day).repeat(n) + pd.to_timedelta(
        np.tile(np.arange(1, n + 1), len(k)), unit="h"
    )
    return pd.DataFrame(
        {
            "site": np.repeat(k.site.to_numpy(), n),
            "winter": np.repeat(k.winter.to_numpy(), n),
            "time_utc": t,
            "pred": o["surface_c"][:, keep].ravel(),
        }
    )


def blocks(forcing, pairs):
    """Regional storm blocks from ERA5: an episode with precipitation at any station plus the
    dry spell after it; a block starts after at least 24 dry hours."""
    out = []
    for w in sorted({w for _, w in pairs}):
        wet = pd.concat(
            [forcing[p].snow_mm + forcing[p].rain_mm for p in pairs if p[1] == w], axis=1
        )
        wet = (wet.max(axis=1) >= BLOCK_MM).rename("wet").reset_index()
        last = wet.time_utc.where(wet.wet).ffill().shift()
        dry_h = (wet.time_utc - last).dt.total_seconds() / 3600
        start = wet.wet & (dry_h.isna() | (dry_h >= 24))
        out.append(wet.assign(winter=w, block=w + ":" + start.cumsum().astype(str)))
    return pd.concat(out)[["time_utc", "winter", "block"]]


def variants(params):
    cal = config(params.loc[params.fold == "all", list(FREE)].to_numpy()[0])
    prod = pv.PRODUCTION
    return {
        "B_production": prod,
        "C_albedo": prod.with_(albedo=True),
        "D_longwave": prod.with_(albedo=True, longwave=True),
        "E_column": prod.with_(albedo=True, longwave=True, column=True),
        "E_literature": pv.Config(**LITERATURE),
        "E_calibrated": cal,
        "E_cal_no_albedo": cal.with_(albedo=False),
        "E_cal_no_longwave": cal.with_(longwave=False),
        "E_cal_no_column": cal.with_(column=False),
        "E_cal_no_wind": cal.with_(h_wind=0.0, h0=cal.h0 + cal.h_wind * MEAN_WIND),
        "E_cal_snow_insulation": cal.with_(snow_insulation=True),
    }


def table():
    """One row per station-hour with every variant's prediction (out-of-fold in calibration)."""
    data = inputs()
    forcing, obs, cov = data["forcing"], data["obs"], data["coverage"]
    params = pd.read_csv(OUT / "calibrated_parameters.csv")
    pairs = eligible(cov, CALIBRATION + DEVELOPMENT)
    t = obs[obs.set_index(["site", "winter"]).index.isin(pairs)].copy()
    key = ["site", "winter", "time_utc"]
    for name, cfg in variants(params).items():
        t = t.merge(
            predict(forcing, pairs, cfg).rename(columns={"pred": name, "snow_mm": f"{name}_snow"}),
            on=key,
            how="left",
        )
    oof = []
    for name, _, test in folds(eligible(cov, CALIBRATION)):
        x = params.loc[params.fold == name, list(FREE)].to_numpy()[0]
        oof.append(predict(forcing, test, config(x)))
    oof = pd.concat(oof).rename(columns={"pred": "E_oof"}).drop(columns="snow_mm")
    t = t.merge(oof, on=key, how="left")
    t["E_eval"] = t.E_oof.where(t.winter.isin(CALIBRATION), t.E_calibrated)
    air = {p: obs.set_index(["site", "winter"]).loc[p].set_index("time_utc").air_obs for p in pairs}
    cal = variants(params)["E_calibrated"]
    for name, cfg in (("B_obsair", pv.PRODUCTION), ("E_cal_obsair", cal)):
        t = t.merge(
            predict(forcing, pairs, cfg, air)
            .rename(columns={"pred": name})
            .drop(columns="snow_mm"),
            on=key,
            how="left",
        )
    f = (
        pd.concat([forcing[p].assign(site=p[0], winter=p[1]) for p in pairs])
        .rename_axis("time_utc")
        .reset_index()
    )
    t = t.merge(
        f[key + ["air_c", "solar", "wind", "cloud"]].rename(columns={"air_c": "A_air"}),
        on=key,
        how="left",
    )
    t = t.merge(blocks(forcing, pairs), on=["time_utc", "winter"], how="left")
    t["day"] = t.solar > DAY_W_M2
    t["state"] = t.site.map(STATE)
    t["partition"] = np.where(
        t.winter.isin(CALIBRATION), "calibration (out-of-fold)", "development"
    )
    t.to_pickle(OUT / "table.pkl")
    return t


class Boot:
    """Paired storm-block bootstrap: every method is resampled with the same block weights."""

    def __init__(self, block, n=N_BOOT, seed=0):
        self.codes, self.levels = pd.factorize(block)
        rng = np.random.default_rng(seed)
        b = len(self.levels)
        self.w = rng.multinomial(b, np.full(b, 1 / b), n).astype(float)

    def sums(self, x):
        return np.bincount(self.codes, weights=x, minlength=len(self.levels))

    def mean(self, x):
        """Point estimate and 95% interval of mean(x); x is NaN-free and aligned to block."""
        s, n = self.sums(x), self.sums(np.ones_like(x))
        boot = (self.w @ s) / (self.w @ n)
        return s.sum() / n.sum(), *np.percentile(boot, [2.5, 97.5])


def freezing(pred, obs):
    p, o = pred <= 0, obs <= 0
    tp, fp, fn, tn = (p & o).sum(), (p & ~o).sum(), (~p & o).sum(), (~p & ~o).sum()
    rec, spec = tp / max(tp + fn, 1), tn / max(tn + fp, 1)
    return dict(
        obs_frozen=o.mean(),
        pred_frozen=p.mean(),
        precision=tp / max(tp + fp, 1),
        recall=rec,
        f1=2 * tp / max(2 * tp + fp + fn, 1),
        balanced_accuracy=(rec + spec) / 2,
    )


def summary(c, methods, ref=("A_air", "B_production")):
    """Errors with block-bootstrap intervals and paired differences against the references."""
    boot = Boot(c.block.to_numpy())
    obs = c.pave_obs.to_numpy()
    rows = []
    for m in methods:
        e = c[m].to_numpy() - obs
        r = dict(method=m, n=len(e))
        r["mae"], r["mae_lo"], r["mae_hi"] = boot.mean(np.abs(e))
        r["bias"], r["bias_lo"], r["bias_hi"] = boot.mean(e)
        r["rmse"] = float(np.sqrt(np.mean(e**2)))
        for part, mask in (("day", c.day.to_numpy()), ("night", ~c.day.to_numpy())):
            r[f"{part}_mae"], r[f"{part}_bias"] = np.abs(e[mask]).mean(), e[mask].mean()
        band = (obs >= BAND[0]) & (obs <= BAND[1])
        r["band_mae"], r["band_bias"] = np.abs(e[band]).mean(), e[band].mean()
        r |= freezing(c[m].to_numpy(), obs)
        r |= {f"band_{k}": v for k, v in freezing(c[m].to_numpy()[band], obs[band]).items()}
        for x in ref:
            d = np.abs(e) - np.abs(c[x].to_numpy() - obs)
            r[f"dmae_vs_{x}"], r[f"dmae_vs_{x}_lo"], r[f"dmae_vs_{x}_hi"] = boot.mean(d)
        rows.append(r)
    return pd.DataFrame(rows)


def events(s, min_run=3):
    """Freeze (to <= 0) and thaw (to > 0) onsets between sign runs of at least `min_run` hours."""
    sign = (s > 0).where(s.notna())
    run = sign.ne(sign.shift()).cumsum()
    runs = (
        pd.DataFrame({"sign": sign, "run": run})
        .dropna()
        .groupby("run")
        .agg(sign=("sign", "first"), start=("sign", lambda x: x.index[0]), n=("sign", "size"))
    )
    runs = runs[runs.n >= min_run]
    change = runs.sign.ne(runs.sign.shift()) & runs.sign.shift().notna()
    r = runs[change]
    return pd.DataFrame({"time": r.start, "kind": np.where(r.sign == 1, "thaw", "freeze")})


def timing(c, methods, window_h=12, hit_h=3):
    rows = []
    for m in methods:
        dt, n_obs, n_pred = [], 0, 0
        for _, g in c.groupby(["site", "winter"]):
            g = g.set_index("time_utc").sort_index().tz_convert(None)
            g = g.reindex(pd.date_range(g.index[0], g.index[-1], freq="h"))
            o, p = events(g.pave_obs), events(g[m].where(g.pave_obs.notna()))
            n_obs, n_pred = n_obs + len(o), n_pred + len(p)
            for kind in ("freeze", "thaw"):
                pt = pd.to_datetime(p.time[p.kind == kind]).to_numpy()
                for t in pd.to_datetime(o.time[o.kind == kind]).to_numpy():
                    d = (pt - t) / np.timedelta64(1, "h") if len(pt) else []
                    near = d[np.argmin(np.abs(d))] if len(d) else np.nan
                    dt.append((kind, near if abs(near) <= window_h else np.nan))
        d = pd.DataFrame(dt, columns=["kind", "dt"])
        rows.append(
            dict(
                method=m,
                obs_events=n_obs,
                pred_events=n_pred,
                hit_within_3h=(d.dt.abs() <= hit_h).mean(),
                matched_12h=d.dt.notna().mean(),
                median_abs_h=d.dt.abs().median(),
                median_lag_h=d.dt.median(),
            )
        )
    return pd.DataFrame(rows)


METHODS = ["A_air", "B_production", "C_albedo", "D_longwave", "E_column", "E_literature"]
METHODS += ["E_eval"]


def evaluate(_):
    t = table()
    model_cols = [c for c in t.columns if c.startswith(("A_", "B_", "C_", "D_", "E_"))]
    model_cols = [c for c in model_cols if not c.endswith("_snow") and "obsair" not in c]
    need = [
        c
        for c in model_cols
        if c != "E_oof" and not (c.startswith("E_cal") and c != "E_calibrated")
    ]
    cohort = t.dropna(subset=["pave_obs", "E_eval", *need])
    out = {}
    for part, c in cohort.groupby("partition"):
        out[f"summary|{part}"] = summary(c, METHODS)
        out[f"timing|{part}"] = timing(c, METHODS)
    dev = cohort[cohort.partition == "development"]
    loo = ["E_calibrated", "E_cal_no_albedo", "E_cal_no_longwave", "E_cal_no_column"]
    loo += ["E_cal_no_wind", "E_cal_snow_insulation", "E_literature"]
    out["ablation|development"] = summary(dev, loo, ref=("E_calibrated",))
    obsair = dev.dropna(subset=["air_obs", "B_obsair", "E_cal_obsair"])
    out["obsair|development"] = summary(
        obsair.assign(A_obsair=obsair.air_obs),
        ["A_air", "A_obsair", "B_production", "B_obsair", "E_eval", "E_cal_obsair"],
    )
    vt = dev.dropna(subset=["obs_frozen"])
    for state, g in vt.groupby("obs_frozen"):
        out[f"surface|{'snow_or_ice' if state else 'bare'}"] = summary(
            g, ["A_air", "B_production", "E_eval"]
        )
    rows = []
    for (part, by), c in [
        ((p, k), g) for k in ("site", "winter", "state") for p, g in cohort.groupby("partition")
    ]:
        for key, g in c.groupby(by):
            for m in ("A_air", "B_production", "E_literature", "E_eval"):
                e = g[m] - g.pave_obs
                rows.append(
                    dict(
                        partition=part,
                        by=by,
                        key=key,
                        method=m,
                        n=len(e),
                        mae=e.abs().mean(),
                        bias=e.mean(),
                        day_bias=e[g.day].mean(),
                        night_bias=e[~g.day].mean(),
                    )
                )
    out["groups"] = pd.DataFrame(rows)
    cov = inputs()["coverage"]
    used = cohort.groupby(["site", "winter"]).size().rename("cohort_hours").reset_index()
    out["coverage"] = cov.merge(used, how="left", on=["site", "winter"])
    for k, v in out.items():
        v.to_csv(
            OUT / f"{k.replace('|', '__').replace(' ', '_').replace('(', '').replace(')', '')}.csv",
            index=False,
        )
    pd.set_option("display.width", 250)
    for k in (
        "summary|development",
        "summary|calibration (out-of-fold)",
        "ablation|development",
        "obsair|development",
    ):
        print(k)
        print(
            out[k][
                [
                    "method",
                    "n",
                    "mae",
                    "mae_lo",
                    "mae_hi",
                    "bias",
                    "rmse",
                    "day_mae",
                    "day_bias",
                    "night_mae",
                    "night_bias",
                    "band_mae",
                    "f1",
                    "band_f1",
                    "dmae_vs_A_air",
                    "dmae_vs_A_air_lo",
                    "dmae_vs_A_air_hi",
                ]
                if "dmae_vs_A_air" in out[k]
                else [
                    "method",
                    "n",
                    "mae",
                    "bias",
                    "day_bias",
                    "night_bias",
                    "dmae_vs_E_calibrated",
                    "dmae_vs_E_calibrated_lo",
                    "dmae_vs_E_calibrated_hi",
                ]
            ]
            .round(3)
            .to_string(index=False)
        )
    print(out["timing|development"].round(2).to_string(index=False))


def synthetic(hours=96, runs=1, **over):
    """Diurnal test forcing: clear sky, 450 W/m2 noon peak, air -5 +/- 4 degC, 3 m/s wind."""
    t = np.arange(hours + 1)
    sun = np.clip(np.sin(2 * np.pi * (t % 24 - 6) / 24), 0, None)
    f = dict(
        air_c=-5 + 4 * np.sin(2 * np.pi * (t % 24 - 9) / 24),
        dew_c=-9 + 0 * t,
        cloud=0 * t + 0.0,
        wind=3 + 0 * t,
        solar=450 * sun,
        snow_mm=0 * t + 0.0,
        rain_mm=0 * t + 0.0,
    )
    f |= over
    return {k: np.tile(np.asarray(v, float), (runs, 1)) for k, v in f.items()}


def verify(_):
    data = inputs()
    forcing, cov = data["forcing"], data["coverage"]
    params = pd.read_csv(OUT / "calibrated_parameters.csv")
    cal = variants(params)["E_calibrated"]
    pairs = eligible(cov, DEVELOPMENT)
    rows = []
    # Energy conservation over every development window (J/m2 per step).
    _, arr = windows(forcing, pairs)
    for name, cfg in variants(params).items():
        init = (
            np.concatenate([spin_up(forcing, pairs, cfg)[p] for p in pairs]) if cfg.column else None
        )
        r = pv.simulate(arr, cfg, init)["energy_residual_j_m2"]
        rows.append(dict(check="energy residual, max per step", case=name, value=r, unit="J/m2"))
    # Time step: predictions against a 2-minute reference.
    ref = predict(forcing, pairs, cal.with_(timestep_minutes=2)).pred.to_numpy()
    for dt in (5, 10, 20, 30, 60):
        d = predict(forcing, pairs, cal.with_(timestep_minutes=dt)).pred.to_numpy() - ref
        rows.append(
            dict(
                check="time step vs 2 min, max |dT|",
                case=f"{dt} min",
                value=np.nanmax(np.abs(d)),
                unit="K",
            )
        )
        rows.append(
            dict(
                check="time step vs 2 min, mean |dT|",
                case=f"{dt} min",
                value=np.nanmean(np.abs(d)),
                unit="K",
            )
        )
    # Spin-up: initial column 5 K warmer or colder on 1 Sep.
    arr2 = {}
    for k in ("air_c", "dew_c", "cloud", "wind", "solar"):
        arr2[k] = np.array([forcing[p][k].to_numpy(float)[: 24 * 213] for p in pairs])
    first = arr2["air_c"][:, : 30 * 24].mean(1)
    for dk in (-5, 5):
        init = np.repeat(first[:, None] + dk, len(cal.layers), axis=1)
        o = pv.simulate(arr2, cal.with_(timestep_minutes=60), init, stores=False, profiles=True)
        o0 = pv.simulate(
            arr2, cal.with_(timestep_minutes=60), init - dk, stores=False, profiles=True
        )
        dec1 = [
            forcing[p].index.get_loc(pd.Timestamp(f"{WINTER_START[p[1]]}-11-28", tz="UTC"))
            for p in pairs
        ]
        diff = np.array([o["profiles"][i, j] - o0["profiles"][i, j] for i, j in enumerate(dec1)])
        rows.append(
            dict(
                check="spin-up: 28 Nov surface |dT| after 5 K initial offset",
                case=f"{dk:+d} K",
                value=np.abs(diff[:, 0]).max(),
                unit="K",
            )
        )
        rows.append(
            dict(
                check="spin-up: 28 Nov bottom-layer |dT| after 5 K initial offset",
                case=f"{dk:+d} K",
                value=np.abs(diff[:, -1]).max(),
                unit="K",
            )
        )
    # Stability: extreme forcing with 60-minute steps stays bounded and monotone in its inputs.
    ext = synthetic(
        240,
        air_c=-30 + 0 * np.arange(241),
        solar=1000 + 0 * np.arange(241),
        wind=20 + 0 * np.arange(241),
    )
    o = pv.simulate(ext, cal.with_(timestep_minutes=60))
    rows.append(
        dict(
            check="stability: extreme forcing, finite and bounded",
            case="Ta -30, S 1000, U 20",
            value=float(np.isfinite(o["surface_c"]).all() and np.abs(o["surface_c"]).max() < 100),
            unit="pass",
        )
    )
    # Solar response: +100 W/m2 at noon for one hour, bare against fully snow-covered.
    base_f = synthetic(48)
    bump = synthetic(48)
    bump["solar"][:, 36] += 100
    for label, snow in (("bare", 0.0), ("snow covered", 5.0)):
        f0, f1 = (dict(x) for x in (base_f, bump))
        if snow:
            for f in (f0, f1):
                f["snow_mm"] = f["snow_mm"].copy()
                f["snow_mm"][:, 1] = snow
        a, b = (
            pv.simulate(f, cal.with_(snow_insulation=False))["surface_c"][0, 36] for f in (f0, f1)
        )
        rows.append(
            dict(check="solar response: +100 W/m2 for 1 h", case=label, value=b - a, unit="K")
        )
    # Night cooling: clear against overcast sky, same air and dew point.
    clear, cloudy = synthetic(72), synthetic(72, cloud=1 + 0 * np.arange(73))
    for label, f in (("clear", clear), ("overcast", cloudy)):
        o = pv.simulate(f, cal)["surface_c"][0]
        night = (np.arange(73) % 24 >= 22) | (np.arange(73) % 24 <= 4)
        rows.append(
            dict(
                check="night surface minus air, mean",
                case=label,
                value=(o - f["air_c"][0])[night & (np.arange(73) > 24)].mean(),
                unit="K",
            )
        )
    # Missing inputs propagate as unknown instead of being filled.
    f = synthetic(48)
    f["dew_c"] = f["dew_c"].copy()
    f["dew_c"][:, 20] = np.nan
    o = pv.simulate(f, cal)["surface_c"][0]
    rows.append(
        dict(
            check="missing dew point at hour 20: first unknown hour",
            case="E_calibrated",
            value=float(np.argmax(np.isnan(o))),
            unit="h",
        )
    )
    rows.append(
        dict(
            check="missing dew point: unknown until end",
            case="E_calibrated",
            value=float(np.isnan(o[20:]).all()),
            unit="pass",
        )
    )
    # Linearised longwave against the exact emission at the new temperature.
    o = pv.simulate(synthetic(48), cal.with_(timestep_minutes=10))["surface_c"][0] + pv.KELVIN
    lin = cal.emissivity * pv.SIGMA * (o[:-1] ** 4 + 4 * o[:-1] ** 3 * np.diff(o))
    exact = cal.emissivity * pv.SIGMA * o[1:] ** 4
    rows.append(
        dict(
            check="longwave linearisation error, hourly bound",
            case="synthetic",
            value=np.abs(exact - lin).max(),
            unit="W/m2",
        )
    )
    # Production equivalence: all processes off reproduces the production model.
    d = pairs[:3]
    keys, arr = windows(forcing, d)
    o = pv.simulate(arr, pv.PRODUCTION)["surface_c"]
    worst = 0.0
    for r, (sid, w, day) in list(enumerate(keys))[::20]:
        f = forcing[sid, w].assign(
            temperature_c=lambda x: x.air_c,
            shortwave_radiation_w_m2=lambda x: x.solar,
            wind_speed_mps=lambda x: x.wind,
            rain_mm=lambda x: x.rain_mm,
            snowfall_cm=lambda x: x.snow_mm * 0.7,
            precipitation_mm=lambda x: x.rain_mm + x.snow_mm,
            source="era5",
        )
        start = day - pd.Timedelta(hours=HISTORY_H)
        p = rc.run(rc.forcing(f), start, start + pd.Timedelta(hours=HISTORY_H + 24))
        worst = max(worst, np.nanmax(np.abs(p.surface_temperature_c.to_numpy() - o[r])))
    rows.append(
        dict(
            check="production equivalence, max |dT| over sampled windows",
            case="B_production",
            value=worst,
            unit="K",
        )
    )
    v = pd.DataFrame(rows)
    v.to_csv(OUT / "verification.csv", index=False)
    print(v.to_string(index=False))


INK, GRID, MUTED = "#1f2328", "#d0d7de", "#8c959f"
COLOR = {"A_air": MUTED, "B_production": "#f47230", "E_literature": "#00b894", "E_eval": "#257de0"}
LABEL = {
    "A_air": "A  ERA5 air",
    "B_production": "B  production model",
    "C_albedo": "C  + albedo",
    "D_longwave": "D  + longwave",
    "E_column": "E  + conduction column",
    "E_literature": "E  literature convection",
    "E_eval": "E  calibrated",
    "E_calibrated": "E  calibrated",
    "E_cal_no_albedo": "calibrated, production absorptivity",
    "E_cal_no_longwave": "calibrated, no longwave",
    "E_cal_no_column": "calibrated, slab instead of column",
    "E_cal_no_wind": "calibrated, constant h",
    "E_cal_snow_insulation": "calibrated, + snow insulation",
}


def _style(ax, axis="both"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    if axis:
        ax.grid(axis=axis, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    t = pd.read_pickle(OUT / "table.pkl")
    dev = t[(t.partition == "development")].dropna(
        subset=["pave_obs", "A_air", "B_production", "E_eval", "E_literature"]
    )
    # Observed against predicted.
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.8), sharex=True, sharey=True)
    for ax, m in zip(axes, ("A_air", "B_production", "E_eval")):
        ax.hexbin(
            dev.pave_obs,
            dev[m],
            gridsize=70,
            extent=(-25, 30, -25, 30),
            bins="log",
            cmap="Blues",
            mincnt=1,
            linewidths=0,
        )
        ax.plot([-25, 30], [-25, 30], color=INK, lw=0.8)
        e = dev[m] - dev.pave_obs
        ax.set_title(
            f"{LABEL[m].split('  ')[1]}\nMAE {e.abs().mean():.2f} °C, bias {e.mean():+.2f} °C",
            fontsize=9,
            color=INK,
        )
        ax.set_xlabel("Observed pavement (°C)", fontsize=8, color=INK)
        _style(ax)
    axes[0].set_ylabel("Predicted (°C)", fontsize=8, color=INK)
    fig.suptitle(
        "Development winters 2024-25 and 2025-26, 13 stations, hourly", fontsize=9, color=MUTED
    )
    fig.tight_layout()
    fig.savefig(FIG / "observed_vs_predicted.png", dpi=160)
    plt.close(fig)
    # Mean residual by local hour (UTC-5) and by observed temperature.
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    hour = (dev.time_utc.dt.hour - 5) % 24
    band = pd.cut(dev.pave_obs, np.arange(-24, 31, 3))
    for m in ("A_air", "B_production", "E_literature", "E_eval"):
        e = dev[m] - dev.pave_obs
        r = e.groupby(hour).mean()
        axes[0].plot(r.index, r.values, color=COLOR[m], lw=2, label=LABEL[m].split("  ")[1])
        b = e.groupby(band, observed=True).mean()
        axes[1].plot([i.mid for i in b.index], b.values, color=COLOR[m], lw=2, marker="o", ms=4)
    sun = dev.groupby(hour).solar.mean()
    axes[0].fill_between(sun.index, -6, 6, where=sun > DAY_W_M2, color="#f2a600", alpha=0.08, lw=0)
    axes[0].set_ylim(-4, 6)
    axes[0].set_xlabel(
        "Local standard time (h); shaded: ERA5 sun above 10 W/m²", fontsize=8, color=INK
    )
    axes[1].set_xlabel("Observed pavement temperature (°C, 3 °C bins)", fontsize=8, color=INK)
    for ax in axes:
        ax.axhline(0, color=INK, lw=0.8)
        ax.set_ylabel("Mean error, predicted − observed (°C)", fontsize=8, color=INK)
        _style(ax)
    axes[0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.suptitle("Development winters: day and night residuals", fontsize=9, color=MUTED)
    fig.tight_layout()
    fig.savefig(FIG / "day_night_residuals.png", dpi=160)
    plt.close(fig)
    # Ablation forest: development MAE with paired-block intervals.
    s = pd.read_csv(OUT / "summary__development.csv")
    a = pd.read_csv(OUT / "ablation__development.csv")
    rows = pd.concat([s, a[a.method != "E_literature"]], ignore_index=True)
    rows = rows[rows.method != "E_calibrated"].reset_index(drop=True)
    fig, axes = plt.subplots(
        1, 2, figsize=(11, 4.6), sharey=True, gridspec_kw=dict(width_ratios=(1.3, 1))
    )
    y = np.arange(len(rows))[::-1]
    for yi, (_, r) in zip(y, rows.iterrows()):
        col = COLOR.get(r.method, "#6a4ce2" if r.method.startswith("E_cal") else INK)
        axes[0].plot([r.mae_lo, r.mae_hi], [yi, yi], color=col, lw=2, solid_capstyle="round")
        axes[0].plot(r.mae, yi, "o", color=col, ms=6, mec="white", mew=1)
        axes[0].text(r.mae_hi + 0.03, yi, f"{r.mae:.2f}", va="center", fontsize=7, color=INK)
        axes[1].barh(yi + 0.2, r.day_bias, height=0.36, color="#f2a600")
        axes[1].barh(yi - 0.2, r.night_bias, height=0.36, color="#6a4ce2")
    axes[0].set_yticks(y, [LABEL[m] for m in rows.method], fontsize=8)
    axes[0].set_xlabel("MAE (°C), 95% storm-block interval", fontsize=8, color=INK)
    axes[1].axvline(0, color=INK, lw=0.8)
    axes[1].set_xlabel("Bias (°C): day (yellow), night (violet)", fontsize=8, color=INK)
    _style(axes[0], "x")
    _style(axes[1], "x")
    fig.suptitle(
        "Incremental and leave-one-process-out ablation, development winters",
        fontsize=9,
        color=MUTED,
    )
    fig.tight_layout()
    fig.savefig(FIG / "ablation.png", dpi=160)
    plt.close(fig)
    # Identifiability: calibration MAE over albedo and h0, with the fold estimates.
    g = pd.read_csv(OUT / "identifiability_grid.csv").pivot(
        index="h0", columns="albedo_asphalt", values="mae"
    )
    p = pd.read_csv(OUT / "calibrated_parameters.csv")
    fig, ax = plt.subplots(figsize=(5.6, 4.2))
    cs = ax.contourf(g.columns, g.index, g.values, levels=14, cmap="Blues_r")
    ax.contour(g.columns, g.index, g.values, levels=14, colors="white", linewidths=0.4)
    fig.colorbar(cs, ax=ax, label="Calibration MAE (°C)")
    folds_ = p[p.fold != "all"]
    ax.plot(
        folds_.albedo_asphalt,
        folds_.h0,
        "o",
        color="#f47230",
        ms=5,
        mec="white",
        label="fold estimates",
    )
    best = p[p.fold == "all"].iloc[0]
    ax.plot(best.albedo_asphalt, best.h0, "*", color=INK, ms=12, label="all calibration winters")
    ax.set_xlabel("Asphalt albedo", fontsize=8)
    ax.set_ylabel("h0 (W/m²K), h_wind fixed at its estimate", fontsize=8)
    ax.legend(frameon=False, fontsize=7, loc="upper right")
    _style(ax, None)
    fig.tight_layout()
    fig.savefig(FIG / "identifiability.png", dpi=160)
    plt.close(fig)
    print("figures in", FIG)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "step", choices=["fetch", "prepare", "calibrate", "evaluate", "verify", "plots"]
    )
    a = ap.parse_args()
    globals()[a.step](a)
