"""Phase 10C.5B: surface water, evaporation and road drying.

    ablate     fixed-parameter ablation A-E, selection on calibration winters
    calibrate  physically constrained refit of the adopted model (grouped cross-validation)
    evaluate   final comparison, time since precipitation, drying, maintenance attribution
    verify     runtime and time-step convergence on real forcing
    plots      figures

Reuses the 10C.5A and 10C.5A.1 inputs; protocol in docs/surface_water_protocol_10c5b.md.
"""

import argparse
import itertools
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pavement_calibration_10c5a as pc
import pavement_night_10c5a1 as pn
from scipy.optimize import minimize

from slopeaware.research import figures, observations, pavement_protocol
from slopeaware.surface import pavement_v2 as pv
from slopeaware.surface import surface_water as sw

ROOT = Path(__file__).resolve().parents[1]

OUT = ROOT / "data/experiments/surface_water_10c5b"
FIG = ROOT / "docs/figures/surface_water_10c5b"
# Frozen protocol values (see the protocol document).
THRESHOLD_MM = 0.01  # production store threshold; NTCIP dry/moist boundary
PRECIP_MM = 0.1  # ERA5 hour counted as precipitating
QUIET_H = 6  # dry hours that end a precipitation episode
HORIZON_H = 72
BINS = [(0, 1), (1, 3), (3, 6), (6, 12), (12, 24), (24, 48), (48, 72)]
BIN_LABELS = [f"{a}–{b} h" for a, b in BINS] + ["> 72 h"]
CAPACITY_MM = 0.5
HISTORY_H = 720
REF = "B_5A1"
NEUTRAL_K = 0.02  # temperature MAE may not rise by more than this (upper 95% bound)
WORKERS = 7


def baseline():
    """10C.5A.1 recommended model: Prata, terrain, column, refitted parameters."""
    sel = json.loads((pn.OUT / "selection.json").read_text())
    refit = pd.read_csv(pn.OUT / "refit.csv")
    best = refit[(refit.fold == "all") & (refit.part == "all")].iloc[0]
    return pn.lit().with_(sky=sel["sky"], **{k: float(best[k]) for k in pavement_protocol.FREE})


_F = {}


def forcing(terrain=True):
    if terrain not in _F:
        f = pn.frames(terrain)
        meta = observations.stations()
        _F[terrain] = {
            k: v.assign(pressure=float(sw.pressure_hpa(meta[k[0]]["z"]))) for k, v in f.items()
        }
    return _F[terrain]


def run(
    pairs,
    cfg,
    moisture=None,
    store_h=72,
    history_h=HISTORY_H,
    terrain=True,
    minutes=None,
    treatment=None,
    events=None,
):
    """Hourly states for every day: stores start dry `store_h` before the day; the column
    starts from the climatological profile `history_h` before it and runs bare until the
    stores start. Only weather before each predicted hour is used. With a treatment,
    `events[(site, winter)]` holds hourly `plow` and `salt_g_m2` aligned to the forcing."""
    forc = forcing(terrain)
    if minutes:
        cfg = cfg.with_(timestep_minutes=minutes)
    out = []
    for chunk in itertools.batched(pairs, 12):
        extra = ("plow", "salt_g_m2") if treatment is not None else ()
        keys, arr = (
            [],
            {k: [] for k in (*pavement_protocol.KEYS, *extra, "sky_view", "pressure_hpa")},
        )
        for sid, w in chunk:
            f = forc[sid, w]
            days = pavement_protocol.days_of(w)
            i0 = f.index.get_indexer(days - pd.Timedelta(hours=store_h))
            idx = i0[:, None] + np.arange(store_h + 25)
            for k in pavement_protocol.KEYS:
                arr[k].append(f[k].to_numpy(float)[idx])
            for k in extra:
                arr[k].append(events[sid, w][k].reindex(f.index).to_numpy(float)[idx])
            arr["sky_view"].append(np.full(len(days), f.svf.iloc[0]))
            arr["pressure_hpa"].append(np.full(len(days), f.pressure.iloc[0]))
            keys += [(sid, w, d) for d in days]
        arr = {k: np.concatenate(v) for k, v in arr.items()}
        init = None
        if cfg.column:
            if history_h > store_h:
                init = pn.column_history(forc, list(chunk), cfg, history_h, "climatology", store_h)
            else:
                start = [d - pd.Timedelta(hours=store_h) for *_, d in keys]
                init = np.concatenate(
                    [pn.climate_profile(s, [t], cfg) for (s, *_), t in zip(keys, start)]
                )
        o = pv.simulate(arr, cfg, init, moisture=moisture, treatment=treatment)
        k = pd.DataFrame(keys, columns=["site", "winter", "day"])
        keep = slice(store_h + 1, store_h + 25)
        t = pd.DatetimeIndex(k.day).repeat(24) + pd.to_timedelta(
            np.tile(np.arange(1, 25), len(k)), unit="h"
        )
        out.append(
            pd.DataFrame(
                {
                    "site": np.repeat(k.site.to_numpy(), 24),
                    "winter": np.repeat(k.winter.to_numpy(), 24),
                    "time_utc": t,
                    "pred": o["surface_c"][:, keep].ravel(),
                    "water": o["water_mm"][:, keep].ravel(),
                    "ice": o["ice_mm"][:, keep].ravel(),
                    "snow": o["snow_mm"][:, keep].ravel(),
                }
                | ({"salt": o["salt_g_m2"][:, keep].ravel()} if treatment is not None else {})
            )
        )
    return pd.concat(out, ignore_index=True)


def since_precipitation(pairs):
    """Hours since the last ERA5 precipitating hour (0 while precipitating) and its kind."""
    rows = []
    for sid, w in pairs:
        f = forcing(False)[sid, w]
        p = (f.snow_mm + f.rain_mm).to_numpy()
        wet = p >= PRECIP_MM
        idx = np.where(wet, np.arange(len(p)), -1)
        last = np.maximum.accumulate(idx)
        since = np.where(last >= 0, np.arange(len(p)) - last, np.nan)
        snowy = np.where(last >= 0, f.snow_mm.to_numpy()[np.maximum(last, 0)] > 0, False)
        rows.append(
            pd.DataFrame(
                {
                    "site": sid,
                    "winter": w,
                    "time_utc": f.index,
                    "since_h": since,
                    "last_kind": np.where(snowy, "snow", "rain"),
                    "precip_mm": p,
                    "snow_now": f.snow_mm.to_numpy() > 0,
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


def table(partition):
    t, pairs = pn.base_table(partition)
    t = t.merge(since_precipitation(pairs), on=["site", "winter", "time_utc"], how="left")
    t["bin"] = pd.cut(
        t.since_h.fillna(1e6),
        [-0.5, *[b for _, b in BINS], np.inf],
        labels=BIN_LABELS,
    )
    return t, pairs


def attach(t, name, r):
    r = r.rename(columns={c: f"{name}:{c}" for c in ("pred", "water", "ice", "snow")})
    return t.merge(r, on=["site", "winter", "time_utc"], how="left")


def state(t, m):
    """Model surface class with the production threshold: frozen, bare_liquid or bare_dry."""
    frozen = (t[f"{m}:ice"] + t[f"{m}:snow"]) >= THRESHOLD_MM
    liquid = ~frozen & (t[f"{m}:water"] >= THRESHOLD_MM)
    return pd.Series(
        np.where(frozen, "frozen", np.where(liquid, "bare_liquid", "bare_dry")), index=t.index
    )


def boot_stat(boot, fn, /, **cols):
    """Point estimate and 95% interval of fn(sums) from storm-block sums of indicators."""
    s = {k: boot.sums(np.asarray(v, float)) for k, v in cols.items()}
    point = fn({k: v.sum() for k, v in s.items()})
    draws = fn({k: boot.w @ v for k, v in s.items()})
    return point, *np.percentile(draws, [2.5, 97.5])


def _ba(s, p):
    tpr = s[f"{p}tp"] / np.maximum(s[f"{p}tp"] + s[f"{p}fn"], 1)
    tnr = s[f"{p}tn"] / np.maximum(s[f"{p}tn"] + s[f"{p}fp"], 1)
    return (tpr + tnr) / 2


def _f1(s, p):
    return 2 * s[f"{p}tp"] / np.maximum(2 * s[f"{p}tp"] + s[f"{p}fp"] + s[f"{p}fn"], 1)


def surface_counts(obs, st, prefix=""):
    """Indicators for frozen-vs-bare, wet-vs-dry on bare hours, and false frozen alarms."""
    bare = obs.isin(["bare_dry", "bare_liquid"]).to_numpy()
    o_fz, p_fz = (obs == "frozen").to_numpy(), (st == "frozen").to_numpy()
    o_wet, p_wet = (obs == "bare_liquid").to_numpy(), (st != "bare_dry").to_numpy()
    return {
        f"{prefix}tp": o_fz & p_fz,
        f"{prefix}fp": ~o_fz & p_fz,
        f"{prefix}fn": o_fz & ~p_fz,
        f"{prefix}tn": ~o_fz & ~p_fz,
        f"{prefix}wtp": bare & o_wet & p_wet,
        f"{prefix}wfp": bare & ~o_wet & p_wet,
        f"{prefix}wfn": bare & o_wet & ~p_wet,
        f"{prefix}wtn": bare & ~o_wet & ~p_wet,
        f"{prefix}bare": bare,
        f"{prefix}false": bare & p_fz,
        f"{prefix}pwet": bare & p_wet,
        f"{prefix}owet": bare & o_wet,
    }


SURFACE = {
    "false_frozen_rate": lambda s, p="": s[f"{p}false"] / np.maximum(s[f"{p}bare"], 1),
    "frozen_precision": lambda s, p="": s[f"{p}tp"] / np.maximum(s[f"{p}tp"] + s[f"{p}fp"], 1),
    "frozen_recall": lambda s, p="": s[f"{p}tp"] / np.maximum(s[f"{p}tp"] + s[f"{p}fn"], 1),
    "frozen_f1": lambda s, p="": _f1(s, p),
    "frozen_ba": lambda s, p="": _ba(s, p),
    "wet_ba": lambda s, p="": _ba(s, p + "w"),
    "wet_accuracy": lambda s, p="": (s[f"{p}wtp"] + s[f"{p}wtn"]) / np.maximum(s[f"{p}bare"], 1),
    "model_wet_share": lambda s, p="": s[f"{p}pwet"] / np.maximum(s[f"{p}bare"], 1),
    "obs_wet_share": lambda s, p="": s[f"{p}owet"] / np.maximum(s[f"{p}bare"], 1),
}
PAIRED = ("false_frozen_rate", "frozen_f1", "frozen_ba", "wet_ba")


def score_surface(t, methods, ref=REF):
    """Vermont surface codes (dry, liquid, frozen; alert and unknown excluded)."""
    v = t[t.surface.isin(["bare_dry", "bare_liquid", "frozen"])]
    v = v.dropna(subset=[f"{m}:water" for m in methods])
    boot = pavement_protocol.Boot(v.block.to_numpy())
    rows = []
    for m in methods:
        c = surface_counts(v.surface, state(v, m))
        r = dict(method=m, n=len(v))
        for k, fn in SURFACE.items():
            r[k], r[f"{k}_lo"], r[f"{k}_hi"] = boot_stat(boot, fn, **c)
        if m != ref and ref in methods:
            both = c | surface_counts(v.surface, state(v, ref), "r_")
            for k in PAIRED:
                fn = SURFACE[k]
                r[f"d_{k}"], r[f"d_{k}_lo"], r[f"d_{k}_hi"] = boot_stat(
                    boot, lambda s, fn=fn: fn(s) - fn(s, "r_"), **both
                )
        rows.append(r)
    return pd.DataFrame(rows)


def score_temperature(t, methods, ref=REF):
    c = t.dropna(subset=["pave_obs", *[f"{m}:pred" for m in methods]])
    boot = pavement_protocol.Boot(c.block.to_numpy())
    obs = c.pave_obs.to_numpy()
    day = c.day.to_numpy()
    band = (obs >= pavement_protocol.BAND[0]) & (obs <= pavement_protocol.BAND[1])
    rows = []
    for m in methods:
        p = c[f"{m}:pred"].to_numpy()
        e = p - obs
        r = dict(method=m, n=len(e))
        r["mae"], r["mae_lo"], r["mae_hi"] = boot.mean(np.abs(e))
        r["bias"], r["bias_lo"], r["bias_hi"] = boot.mean(e)
        r |= dict(
            rmse=np.sqrt(np.mean(e**2)),
            day_mae=np.abs(e[day]).mean(),
            day_bias=e[day].mean(),
            night_mae=np.abs(e[~day]).mean(),
            night_bias=e[~day].mean(),
            band_mae=np.abs(e[band]).mean(),
        )
        f = pavement_protocol.freezing(p, obs)
        r |= {k: f[k] for k in ("precision", "recall", "f1")}
        r["false_freeze_per_1000"] = 1000 * ((p <= 0) & (obs > 0)).sum() / max((obs > 0).sum(), 1)
        if m != ref and ref in methods:
            d = np.abs(e) - np.abs(c[f"{ref}:pred"].to_numpy() - obs)
            r["dmae"], r["dmae_lo"], r["dmae_hi"] = boot.mean(d)
            dd = np.where(day, d, 0)
            r["dmae_day"] = boot_stat(boot, lambda s: s["d"] / np.maximum(s["n"], 1), d=dd, n=day)[
                0
            ]
        rows.append(r)
    return pd.DataFrame(rows)


def adopt(temp, surf, name, ref):
    """Frozen rule: temperature no worse than NEUTRAL_K (upper bound) and a surface metric
    better with its interval excluding zero, none significantly worse."""
    tr = temp.set_index("method").loc[name]
    sr = surf.set_index("method").loc[name]
    neutral = tr.dmae_hi <= NEUTRAL_K
    better = sr.d_false_frozen_rate_hi < 0 or sr.d_wet_ba_lo > 0 or sr.d_frozen_ba_lo > 0
    worse = sr.d_false_frozen_rate_lo > 0 or sr.d_wet_ba_hi < 0 or sr.d_frozen_ba_hi < 0
    return bool(neutral and better and not worse), ref


def variants(base, moisture):
    return {
        "E_dew_frost": moisture.with_(condensation=True),
        "E_sublimation": moisture.with_(sublimation=True),
        "E_both": moisture.with_(condensation=True, sublimation=True),
    }


def ablate(_):
    OUT.mkdir(parents=True, exist_ok=True)
    base = baseline()
    wc = sw.WaterConfig()
    drain = wc.with_(drainage="overflow", capacity_mm=CAPACITY_MM)
    fixed = {
        "A_production": (pv.PRODUCTION, None, False),
        REF: (base, None, True),
        "C_evaporation": (base, wc, True),
        "D_drainage": (base, drain, True),
    }
    sensitivity = {
        f"D_capacity_{c:g}": (base, drain.with_(capacity_mm=c), True) for c in (0.2, 1.0)
    }
    decisions, tables = {}, {}
    for part in ("calibration", "development"):
        t, pairs = table(part)
        for name, (cfg, m, ter) in (fixed | sensitivity).items():
            hist = HISTORY_H if cfg.column else 72
            t = attach(t, name, run(pairs, cfg, m, history_h=hist, terrain=ter))
        tables[part] = (t, pairs)
    t, _ = tables["calibration"]
    names = list(fixed)
    temp, surf = score_temperature(t, names), score_surface(t, names)
    c_ok = (
        temp.set_index("method").loc["C_evaporation"].dmae_lo <= 0
        and surf.set_index("method").loc["C_evaporation"].d_false_frozen_rate_lo <= 0
    )
    surf_cd = score_surface(t, ["C_evaporation", "D_drainage"], ref="C_evaporation")
    temp_cd = score_temperature(t, ["C_evaporation", "D_drainage"], ref="C_evaporation")
    d_ok = adopt(temp_cd, surf_cd, "D_drainage", "C_evaporation")[0]
    current = drain if d_ok else wc
    if not c_ok:
        raise SystemExit("evaporation failed its rule; stop and report before continuing")
    stem = "D_drainage" if d_ok else "C_evaporation"
    decisions |= dict(C_adopted=bool(c_ok), D_adopted=bool(d_ok), E_base=stem)
    extra = variants(base, current)
    for part in ("calibration", "development"):
        t, pairs = tables[part]
        for name, m in extra.items():
            t = attach(t, name, run(pairs, base, m))
        tables[part] = (t, pairs)
    t, _ = tables["calibration"]
    te = score_temperature(t, [stem, *extra], ref=stem)
    se = score_surface(t, [stem, *extra], ref=stem)
    for name in extra:
        decisions[f"{name}_adopted"] = adopt(te, se, name, stem)[0]
    chosen = [n for n in ("E_dew_frost", "E_sublimation") if decisions[f"{n}_adopted"]]
    if len(chosen) == 2:
        chosen = ["E_both"] if adopt(te, se, "E_both", stem)[0] else chosen[:1]
    decisions["adopted"] = chosen[0] if chosen else stem
    final = {**dict(fixed), **{k: (base, v, True) for k, v in extra.items()}}
    m = final[decisions["adopted"]][1]
    decisions["moisture"] = dict(m.__dict__)
    (OUT / "selection.json").write_text(json.dumps(decisions, indent=1))
    methods = [*fixed, *sensitivity, *extra]
    for part, (t, _) in tables.items():
        score_temperature(t, methods).to_csv(OUT / f"ablation_temperature_{part}.csv", index=False)
        score_surface(t, methods).to_csv(OUT / f"ablation_surface_{part}.csv", index=False)
        t.to_pickle(OUT / f"ablation_{part}.pkl")
    pd.concat([temp_cd, te]).to_csv(OUT / "ablation_stepwise_temperature.csv", index=False)
    pd.concat([surf_cd, se]).to_csv(OUT / "ablation_stepwise_surface.csv", index=False)
    print(json.dumps(decisions, indent=1))
    pd.set_option("display.width", 250)
    for part in tables:
        cols = ["method", "mae", "dmae", "dmae_lo", "dmae_hi", "day_bias", "night_bias"]
        print(part)
        print(pd.read_csv(OUT / f"ablation_temperature_{part}.csv")[cols].round(3).to_string())
        cols = ["method", "false_frozen_rate", "d_false_frozen_rate_lo", "d_false_frozen_rate_hi"]
        cols += ["frozen_f1", "frozen_ba", "wet_ba", "model_wet_share", "obs_wet_share"]
        print(pd.read_csv(OUT / f"ablation_surface_{part}.csv")[cols].round(3).to_string())


def adopted_moisture():
    d = json.loads((OUT / "selection.json").read_text())
    return sw.WaterConfig(**d["moisture"])


_OBS = {}


def fit(args):
    """Bounded Nelder-Mead in the 10C.5A logit coordinates (same bounds and start)."""
    name, train, moisture = args
    if "obs" not in _OBS:
        _OBS["obs"] = pc.inputs()["obs"][["site", "winter", "time_utc", "pave_obs"]]
    obs = _OBS["obs"]
    base = baseline()
    bounds = np.array([v[1:] for v in pavement_protocol.FREE.values()])
    z0 = pavement_protocol.to_unit(
        np.array([v[0] for v in pavement_protocol.FREE.values()]), *bounds.T
    )

    def loss(z):
        cfg = base.with_(
            **dict(zip(pavement_protocol.FREE, pavement_protocol.from_unit(z, *bounds.T)))
        )
        m = run(train, cfg, moisture).merge(obs, on=["site", "winter", "time_utc"])
        return float((m.pred - m.pave_obs).abs().mean())

    r = minimize(loss, z0, method="Nelder-Mead", options=dict(xatol=0.02, fatol=1e-3, maxiter=120))
    x = pavement_protocol.from_unit(r.x, *bounds.T)
    return dict(fold=name, **dict(zip(pavement_protocol.FREE, x)), train_mae=r.fun, evals=r.nfev)


def calibrate(_):
    data = pc.inputs()
    pairs = pavement_protocol.eligible(data["coverage"], pavement_protocol.CALIBRATION)
    m = adopted_moisture()
    jobs = [(name, train, m) for name, train, _ in pavement_protocol.folds(pairs)] + [
        ("all", pairs, m)
    ]
    with ProcessPoolExecutor(WORKERS) as ex:
        res = pd.DataFrame(list(ex.map(fit, jobs)))
    res.to_csv(OUT / "refit.csv", index=False)
    print(res.round(3).to_string(index=False))


def drying(t, methods, horizon=HORIZON_H):
    """Post-precipitation drying in Vermont: hours from the end of an ERA5 episode (last
    precipitating hour followed by QUIET_H dry hours) until the first of two consecutive dry
    hours. Censored at the next precipitation or the horizon."""
    rows = []
    v = t[t.site.str.startswith("VT")]
    for (sid, w), g in v.groupby(["site", "winter"]):
        g = g.set_index("time_utc").sort_index()
        g = g.reindex(pd.date_range(g.index[0], g.index[-1], freq="h"))
        wet = (g.precip_mm >= PRECIP_MM).to_numpy()
        n = len(g)
        ends = [i for i in range(n - QUIET_H) if wet[i] and not wet[i + 1 : i + 1 + QUIET_H].any()]
        obs_dry = (g.surface == "bare_dry").to_numpy()
        obs_known = g.surface.isin(["bare_dry", "bare_liquid", "frozen"]).to_numpy()
        series = {"obs": obs_dry}
        for m in methods:
            series[m] = (
                (g[f"{m}:ice"] + g[f"{m}:snow"] < THRESHOLD_MM) & (g[f"{m}:water"] < THRESHOLD_MM)
            ).to_numpy()
        for i in ends:
            nxt = np.flatnonzero(wet[i + 1 :])
            stop = min(horizon, nxt[0] + 1 if len(nxt) else horizon, n - 1 - i)
            seg = slice(i + 1, i + 1 + stop)
            if obs_known[seg].mean() < 0.8 or stop < 2:
                continue
            r = dict(
                site=sid,
                winter=w,
                end=g.index[i],
                window_h=stop,
                kind="snow" if g.snow_now.iloc[i] else "rain",
                start_state=g.surface.iloc[i + 1] if obs_known[i + 1] else None,
            )
            for k, s in series.items():
                x = s[seg]
                hit = np.flatnonzero(x[:-1] & x[1:])
                r[k] = hit[0] + 1 if len(hit) else np.nan
            rows.append(r)
    return pd.DataFrame(rows)


def drying_scores(ev_, methods, ref=REF):
    e = ev_.dropna(subset=["obs"])
    blocks = e.block.to_numpy()
    boot = pavement_protocol.Boot(blocks)
    rows = []
    for m in methods:
        both = e[m].notna().to_numpy()
        err = np.where(both, e[m].to_numpy() - e.obs.to_numpy(), 0)
        ab = np.abs(err)
        r = dict(method=m, events=len(e), dried_in_window=both.mean())
        r["mae_h"] = boot_stat(boot, lambda s: s["a"] / np.maximum(s["n"], 1), a=ab, n=both)[0]
        r["median_error_h"] = float(np.median(err[both])) if both.any() else np.nan
        for h in (1, 3, 6):
            r[f"within_{h}h"], r[f"within_{h}h_lo"], r[f"within_{h}h_hi"] = boot_stat(
                boot, lambda s: s["k"] / s["n"], k=both & (ab <= h), n=np.ones(len(e))
            )
        if m != ref:
            rb = e[ref].notna().to_numpy()
            ar = np.abs(np.where(rb, e[ref].to_numpy() - e.obs.to_numpy(), 0))
            r["d_within_3h"], r["d_within_3h_lo"], r["d_within_3h_hi"] = boot_stat(
                boot,
                lambda s: (s["k"] - s["kr"]) / s["n"],
                k=both & (ab <= 3),
                kr=rb & (ar <= 3),
                n=np.ones(len(e)),
            )
        rows.append(r)
    return pd.DataFrame(rows)


def by_bin(t, methods):
    rows = []
    for b, g in t.groupby("bin", observed=True):
        for m in methods:
            e = (g[f"{m}:pred"] - g.pave_obs).dropna()
            r = dict(bin=b, method=m, n_temp=len(e), mae=e.abs().mean(), bias=e.mean())
            v = g[g.surface.isin(["bare_dry", "bare_liquid", "frozen"])].dropna(
                subset=[f"{m}:water"]
            )
            if len(v):
                s = {k: x.sum() for k, x in surface_counts(v.surface, state(v, m)).items()}
                r |= {k: float(fn(s)) for k, fn in SURFACE.items()}
                r["n_surface"] = len(v)
                liq = v.surface == "bare_liquid"
                r["obs_liquid_below_minus2"] = float(
                    (liq & (v.pave_obs <= -2)).sum() / max(liq.sum(), 1)
                )
            rows.append(r)
    return pd.DataFrame(rows)


def attribution(t, m):
    """Vermont false frozen alarms by model store and by what the sensor reports."""
    v = t[t.surface.isin(["bare_dry", "bare_liquid"])].dropna(subset=[f"{m}:water"])
    fz = state(v, m) == "frozen"
    a = v[fz]
    store = np.where(a[f"{m}:snow"] >= THRESHOLD_MM, "snow on road", "ice from refrozen water")
    chem = (a.surface == "bare_liquid") & (a.pave_obs <= 0)
    cause = np.select(
        [chem, a.since_h <= 6, store == "snow on road"],
        [
            "sensor liquid at or below 0 °C (chemical treatment likely)",
            "within 6 h of precipitation",
            "snow persisting after the storm (plowing likely)",
        ],
        "ice from refrozen water, sensor bare",
    )
    out = pd.DataFrame({"method": m, "store": store, "sensor": a.surface, "cause": cause})
    out = out.value_counts().rename("hours").reset_index()
    out["share_of_alarms"] = out.hours / max(fz.sum(), 1)
    out["alarm_rate"] = fz.mean()
    return out


def evaluate(_):
    base = baseline()
    sel = json.loads((OUT / "selection.json").read_text())
    m = adopted_moisture()
    refit = pd.read_csv(OUT / "refit.csv")
    best = refit[refit.fold == "all"].iloc[0]
    cal = base.with_(**{k: float(best[k]) for k in pavement_protocol.FREE})
    final = "F_recalibrated"
    out = {}
    for part in ("development", "calibration"):
        t = pd.read_pickle(OUT / f"ablation_{part}.pkl")
        _, pairs = pn.base_table(part)
        adopted = sel["adopted"]
        if part == "development":
            t = attach(t, final, run(pairs, cal, m))
            t = attach(t, "F_stores_30d", run(pairs, cal, m, store_h=HISTORY_H))
            t = attach(t, "B_stores_30d", run(pairs, base, None, store_h=HISTORY_H))
        else:
            oof = []
            for name, _, test in pavement_protocol.folds(pairs):
                r = refit[refit.fold == name].iloc[0]
                oof.append(
                    run(test, base.with_(**{k: float(r[k]) for k in pavement_protocol.FREE}), m)
                )
            t = attach(t, final, pd.concat(oof))
        methods = ["A_production", REF, adopted, final]
        methods += ["F_stores_30d", "B_stores_30d"] if part == "development" else []
        methods = list(dict.fromkeys(methods))
        out[f"temperature_{part}"] = score_temperature(t, methods)
        out[f"surface_{part}"] = score_surface(t, methods)
        out[f"bins_{part}"] = by_bin(t, methods)
        ev_ = drying(t, methods)
        ev_ = ev_.merge(
            pavement_protocol.blocks(pc.inputs()["forcing"], pairs).rename(
                columns={"time_utc": "end"}
            ),
            on=["end", "winter"],
            how="left",
        )
        ev_.to_csv(OUT / f"drying_events_{part}.csv", index=False)
        dm = [x for x in methods if not x.endswith("30d")]
        rows = [drying_scores(ev_, dm).assign(kind="all")]
        for kind, g in ev_.groupby("kind"):
            rows.append(drying_scores(g, dm).assign(kind=kind))
        out[f"drying_{part}"] = pd.concat(rows)
        out[f"attribution_{part}"] = pd.concat([attribution(t, x) for x in (REF, adopted, final)])
        if part == "development":
            te = score_temperature(t, [adopted, final], ref=adopted)
            su = score_surface(t, [adopted, final], ref=adopted)
            r, q = te.set_index("method").loc[final], su.set_index("method").loc[final]
            s30 = score_temperature(t, [adopted, "F_stores_30d"], ref=adopted)
            decision = dict(
                recalibrated_preferred=bool(r.dmae_hi < 0 and q.d_false_frozen_rate_lo <= 0),
                dmae_recalibrated_vs_fixed=[r.dmae, r.dmae_lo, r.dmae_hi],
                albedo_at_bound=bool(best.albedo_asphalt >= 0.245),
                refit_all=dict(best[list(pavement_protocol.FREE)].astype(float)),
            )
            decision["recommended"] = final if decision["recalibrated_preferred"] else adopted
            decision["stores_30d_mae_vs_72h"] = float(
                s30.set_index("method").loc["F_stores_30d"].dmae
            )
        out[f"timing_{part}"] = pavement_protocol.timing(
            t.rename(columns={f"{x}:pred": x for x in methods}).dropna(subset=["pave_obs"]),
            methods,
        )
        groups = []
        for by in ("site", "winter"):
            for key, g in t.dropna(subset=["pave_obs"]).groupby(by):
                for x in methods:
                    e = g[f"{x}:pred"] - g.pave_obs
                    groups.append(dict(by=by, key=key, method=x, mae=e.abs().mean(), bias=e.mean()))
        out[f"groups_{part}"] = pd.DataFrame(groups)
        t.to_pickle(OUT / f"evaluation_{part}.pkl")
    for k, v in out.items():
        v.to_csv(OUT / f"eval_{k}.csv", index=False)
    (OUT / "final.json").write_text(json.dumps(decision, indent=1))
    print(json.dumps(decision, indent=1))
    pd.set_option("display.width", 250)
    for k in ("temperature_development", "surface_development", "drying_development"):
        print(k)
        print(out[k].round(3).to_string(index=False))


def verify(_):
    """Runtime per location and time-step convergence on real development forcing."""
    base = baseline()
    m = adopted_moisture()
    pairs = pavement_protocol.eligible(pc.inputs()["coverage"], pavement_protocol.DEVELOPMENT)
    vt = [p for p in pairs if p[0].startswith("VT")][:2]
    ref = run(vt, base, m, minutes=1)
    rows = []
    for minutes in (2, 5, 10, 20, 30):
        r = run(vt, base, m, minutes=minutes)
        dry = lambda x: (x.water + x.ice + x.snow) < THRESHOLD_MM  # noqa: E731
        rows.append(
            dict(
                minutes=minutes,
                temp_max_abs_k=float((r.pred - ref.pred).abs().max()),
                temp_mean_abs_k=float((r.pred - ref.pred).abs().mean()),
                water_mean_abs_mm=float((r.water - ref.water).abs().mean()),
                ice_mean_abs_mm=float((r.ice - ref.ice).abs().mean()),
                dry_state_agreement=float((dry(r) == dry(ref)).mean()),
            )
        )
    conv = pd.DataFrame(rows)
    conv.to_csv(OUT / "timestep_convergence.csv", index=False)
    forc = forcing(True)
    pair = vt[0]
    times = []
    for label, cfg, mo, store_h in (
        ("10C.5A.1, 72 h stores", base, None, 72),
        ("evaporation, 72 h stores", base, m, 72),
        ("evaporation, 30 d stores", base, m, HISTORY_H),
    ):
        best = np.inf
        for _ in range(5):
            t0 = time.perf_counter()
            f = forc[pair]
            i = f.index.get_loc(
                pd.Timestamp(f"{pavement_protocol.WINTER_START[pair[1]]}-12-31", tz="UTC")
            )
            arr = {
                k: f[k].to_numpy(float)[None, i - HISTORY_H : i + 25]
                for k in pavement_protocol.KEYS
            }
            arr |= dict(
                sky_view=np.array([f.svf.iloc[0]]), pressure_hpa=np.array([f.pressure.iloc[0]])
            )
            spin = HISTORY_H - store_h
            init = pn.climate_profile(pair[0], [f.index[i - HISTORY_H]], cfg)
            if spin:
                head = {k: (v[:, : spin + 1] if v.ndim == 2 else v) for k, v in arr.items()}
                init = pv.simulate(head, cfg.with_(timestep_minutes=60), init, stores=False)[
                    "column_c"
                ]
            tail = {k: (v[:, spin:] if v.ndim == 2 else v) for k, v in arr.items()}
            pv.simulate(tail, cfg, init, moisture=mo)
            best = min(best, time.perf_counter() - t0)
        times.append(dict(setup=label, seconds_per_location=best))
    pd.DataFrame(times).to_csv(OUT / "runtime.csv", index=False)
    print(conv.round(4).to_string(index=False))
    print(pd.DataFrame(times).round(3).to_string(index=False))


INK, GRID, MUTED = figures.INK, figures.GRID, figures.MUTED


COLOR = {
    "A_production": "#f47230",
    REF: "#257de0",
    "C_evaporation": "#7fd8c4",
    "D_drainage": "#00b894",
    "E_dew_frost": "#b0a4ef",
    "E_sublimation": "#e2a14c",
    "F_recalibrated": "#6a4ce2",
    "obs": INK,
}
LABEL = {
    "A_production": "A  production",
    REF: "B  10C.5A.1 model",
    "C_evaporation": "C  + evaporation",
    "D_drainage": "D  + overflow drainage",
    "E_dew_frost": "E  + dew and frost",
    "E_sublimation": "E  + sublimation",
    "F_recalibrated": "F  D recalibrated",
    "obs": "Vermont sensor",
}


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    style = figures.style
    order = ["A_production", REF, "C_evaporation", "D_drainage", "E_dew_frost", "E_sublimation"]
    # Ablation: temperature MAE, false frozen alarms, wet/dry balanced accuracy.
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6), sharey=True)
    y = np.arange(len(order))[::-1]
    for part, mk, off in (("calibration", "o", 0.14), ("development", "s", -0.14)):
        te = pd.read_csv(OUT / f"ablation_temperature_{part}.csv").set_index("method").loc[order]
        su = pd.read_csv(OUT / f"ablation_surface_{part}.csv").set_index("method").loc[order]
        for ax, d, k in (
            (axes[0], te, "mae"),
            (axes[1], su, "false_frozen_rate"),
            (axes[2], su, "wet_ba"),
        ):
            ax.errorbar(
                d[k],
                y + off,
                xerr=[d[k] - d[f"{k}_lo"], d[f"{k}_hi"] - d[k]],
                fmt=mk,
                ms=5,
                color=INK if part == "calibration" else MUTED,
                ecolor=GRID,
                capsize=0,
                label=f"{part} winters",
            )
    titles = (
        "Pavement temperature MAE (°C), 13 stations",
        "False frozen alarms: model frozen on\nVermont dry or wet hours (share)",
        "Wet/dry balanced accuracy on\nVermont bare hours",
    )
    for ax, title in zip(axes, titles):
        ax.set_title(title, fontsize=9, color=INK)
        style(ax, "x")
    axes[0].set_yticks(y, [LABEL[m] for m in order], fontsize=8)
    axes[2].legend(frameon=False, fontsize=7, loc="center left")
    fig.tight_layout()
    fig.savefig(FIG / "ablation.png", dpi=160)
    plt.close(fig)
    # Time since precipitation.
    b = pd.read_csv(OUT / "eval_bins_development.csv")
    ms = ["A_production", REF, "D_drainage", "F_recalibrated"]
    b = b[b.method.isin(ms)]
    x = np.arange(len(BIN_LABELS))
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
    obs = b[b.method == REF].set_index("bin").reindex(BIN_LABELS)
    axes[0].plot(x, obs.obs_wet_share, color=INK, lw=2, marker="o", ms=4, label=LABEL["obs"])
    for m in ms:
        g = b[b.method == m].set_index("bin").reindex(BIN_LABELS)
        kw = dict(color=COLOR[m], lw=1.6, marker="o", ms=3, label=LABEL[m])
        axes[0].plot(x, g.model_wet_share, **kw)
        axes[1].plot(x, g.false_frozen_rate, **kw)
        axes[2].plot(x, g.bias, **kw)
    axes[0].set_title("Share of Vermont bare hours that are wet", fontsize=9, color=INK)
    axes[1].set_title("False frozen alarms (share of bare hours)", fontsize=9, color=INK)
    axes[2].set_title("Pavement temperature bias (°C), 13 stations", fontsize=9, color=INK)
    axes[2].axhline(0, color=INK, lw=0.8)
    for ax in axes:
        ax.set_xticks(x, BIN_LABELS, fontsize=7, rotation=30)
        ax.set_xlabel("Hours since ERA5 precipitation", fontsize=8)
        style(ax, "y")
    axes[0].legend(frameon=False, fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "time_since_precipitation.png", dpi=160)
    plt.close(fig)
    # Drying-time distributions after rain.
    e = pd.read_csv(OUT / "drying_events_development.csv")
    e = e[(e.kind == "rain") & e.obs.notna()]
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    grid = np.arange(0, HORIZON_H + 1)
    for m in ["obs", *ms]:
        v = e[m].to_numpy()
        share = [(v <= g_).sum() / len(v) for g_ in grid]
        label = LABEL[m] + ("" if np.isfinite(v).any() else " (never dries)")
        lw = 2 if m == "obs" else 1.5
        ax.step(grid, share, where="post", color=COLOR[m], lw=lw, label=label)
    ax.set_xlabel("Hours after the end of rain", fontsize=8)
    ax.set_ylabel("Share of episodes dry", fontsize=8)
    ax.set_title(
        f"Drying after rain, Vermont development winters ({len(e)} episodes)",
        fontsize=9,
        color=INK,
    )
    ax.set_xlim(0, 48)
    ax.legend(frameon=False, fontsize=7, loc="center right")
    style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "drying_after_rain.png", dpi=160)
    plt.close(fig)
    # Attribution of the remaining false frozen alarms.
    a = pd.read_csv(OUT / "eval_attribution_development.csv")
    a = a.groupby(["method", "cause"]).hours.sum().unstack(fill_value=0)
    a = a.loc[[REF, "D_drainage", "F_recalibrated"]]
    causes = list(a.columns)
    shades = ["#257de0", "#7fd8c4", "#f47230", "#6a4ce2"]
    fig, ax = plt.subplots(figsize=(9, 2.6))
    left = np.zeros(len(a))
    for c, col in zip(causes, shades):
        ax.barh(
            range(len(a)),
            a[c],
            left=left,
            color=col,
            height=0.55,
            label=c,
            edgecolor="white",
            linewidth=1.5,
        )
        left += a[c].to_numpy()
    ax.set_yticks(range(len(a)), [LABEL[m] for m in a.index], fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("False frozen-alarm hours, Vermont development winters", fontsize=8)
    ax.legend(frameon=False, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.32), ncol=2)
    style(ax, "x")
    fig.tight_layout()
    fig.savefig(FIG / "false_alarm_attribution.png", dpi=160)
    plt.close(fig)
    # Fitted parameters by fold, before and after evaporation.
    old = pd.read_csv(pn.OUT / "refit.csv")
    old = old[old.part == "all"].assign(model="10C.5A.1 (no evaporation)")
    new = pd.read_csv(OUT / "refit.csv").assign(model="10C.5B (evaporation, drainage)")
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2))
    for ax, k in zip(axes, pavement_protocol.FREE):
        lo, hi = pavement_protocol.FREE[k][1:]
        for j, (d, col) in enumerate(((old, "#257de0"), (new, "#6a4ce2"))):
            folds = d[d.fold != "all"]
            ax.scatter(folds[k], np.full(len(folds), j), color=col, s=18, alpha=0.6)
            ax.scatter(
                d.loc[d.fold == "all", k], [j], color=col, s=70, marker="D", edgecolor="white"
            )
        for v in (lo, hi):
            ax.axvline(v, color=MUTED, lw=0.8, ls="--")
        ax.set_yticks([0, 1], ["10C.5A.1", "10C.5B"], fontsize=8)
        ax.set_ylim(-0.6, 1.6)
        ax.set_title(
            {"albedo_asphalt": "Asphalt albedo", "h0": "h0 (W/m²K)", "h_wind": "h_wind (W·s/m³K)"}[
                k
            ],
            fontsize=9,
            color=INK,
        )
        style(ax, "x")
    fig.suptitle(
        "Refitted parameters: folds (dots), all winters (diamond), bounds (dashed)",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(FIG / "refit_parameters.png", dpi=160)
    plt.close(fig)
    example()


def example():
    """One Vermont rain episode: sensor code against modelled stores and temperature."""
    t = pd.read_pickle(OUT / "evaluation_development.pkl")
    e = pd.read_csv(OUT / "drying_events_development.csv", parse_dates=["end"])
    e = e[(e.kind == "rain") & e.obs.between(4, 14) & e[REF].isna() & e.D_drainage.notna()]
    e = e.sort_values("window_h", ascending=False)
    if e.empty:
        return
    ep = e.iloc[0]
    g = t[(t.site == ep.site) & (t.winter == ep.winter)].set_index("time_utc").sort_index()
    g = g.loc[ep.end - pd.Timedelta(hours=12) : ep.end + pd.Timedelta(hours=60)]
    hrs = (g.index - ep.end) / pd.Timedelta(hours=1)
    fig, axes = plt.subplots(
        3, 1, figsize=(9, 6), sharex=True, gridspec_kw=dict(height_ratios=(0.5, 1.2, 1.2))
    )
    code = {"bare_dry": 0, "bare_liquid": 1, "frozen": 2}
    cols = {0: "#d9d9d9", 1: "#257de0", 2: "#6a4ce2"}
    for h, s_ in zip(hrs, g.surface):
        if s_ in code:
            axes[0].axvspan(h - 0.5, h + 0.5, color=cols[code[s_]], lw=0)
    axes[0].set_yticks([])
    axes[0].set_title(
        f"{ep.site}, rain ending {ep.end:%Y-%m-%d %H:00} UTC. Sensor: grey dry, blue wet, "
        "purple frozen",
        fontsize=9,
        color=INK,
    )
    for m in (REF, "D_drainage"):
        axes[1].plot(hrs, g[f"{m}:water"], color=COLOR[m], lw=1.6, label=f"{LABEL[m]}: water")
        axes[1].plot(hrs, g[f"{m}:ice"], color=COLOR[m], lw=1.2, ls="--", label=f"{LABEL[m]}: ice")
        axes[2].plot(hrs, g[f"{m}:pred"], color=COLOR[m], lw=1.6, label=LABEL[m])
    axes[2].plot(hrs, g.pave_obs, color=INK, lw=2, label="observed pavement")
    axes[2].axhline(0, color=MUTED, lw=0.8)
    axes[1].set_ylabel("mm", fontsize=8)
    axes[2].set_ylabel("°C", fontsize=8)
    axes[2].set_xlabel("Hours after the end of rain (ERA5)", fontsize=8)
    for ax in axes[1:]:
        ax.legend(frameon=False, fontsize=7, ncol=2)
        figures.style(ax, "y")
    fig.tight_layout()
    fig.savefig(FIG / "example_episode.png", dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    for name in ("ablate", "calibrate", "evaluate", "verify", "plots"):
        sub.add_parser(name).set_defaults(fn=globals()[name])
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
