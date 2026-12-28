"""Frozen protocol of the pavement phases (10C.5A-10C.5C): stations, winters, folds, bootstrap."""

import numpy as np
import pandas as pd

# Frozen protocol (see the protocol document). Never add the reserved stations or winter.
RESERVED = {"VT028", "VT035", "VT038", "VT033", "VT039"}
STATIONS = ["VT022", "VT023", "VT014", "VT021", "VT018", "VT001"]
STATIONS += ["NHFN1", "NHFNS", "NHLRV", "001NH", "005NH", "MA012", "MA014"]
CALIBRATION = ["2019-20", "2021-22", "2022-23", "2023-24"]
DEVELOPMENT = ["2024-25", "2025-26"]
WINTER_START = {w: int(w[:4]) for w in CALIBRATION + DEVELOPMENT}
STATE = {s: s[:2] if s[:2] in ("VT", "MA") else "NH" for s in STATIONS}
DAY_W_M2 = 10
BAND = (-3, 3)
BLOCK_MM = 0.25
# Calibrated parameters: name -> (literature start, lower, upper).
FREE = {"albedo_asphalt": (0.10, 0.05, 0.25), "h0": (5.8, 2.0, 15.0), "h_wind": (4.1, 0.5, 6.0)}
HISTORY_H = 72
N_BOOT = 2000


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


KEYS = ("air_c", "dew_c", "cloud", "wind", "solar", "snow_mm", "rain_mm")


def days_of(w):
    y = WINTER_START[w]
    return pd.date_range(f"{y}-12-01", f"{y + 1}-04-01", freq="D", tz="UTC", inclusive="left")


def timing(c, methods, hits=(1, 3, 6), window_h=12):
    rows = []
    for m in methods:
        dt, n_pred = [], 0
        for _, g in c.groupby(["site", "winter"]):
            g = g.set_index("time_utc").sort_index().tz_convert(None)
            g = g.reindex(pd.date_range(g.index[0], g.index[-1], freq="h"))
            o, p = events(g.pave_obs), events(g[m].where(g.pave_obs.notna()))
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
