"""Phase 10C.5C: winter maintenance and road salt.

    scenarios    explicit maintenance scenarios and the frequency, delay and dose grid
    history      surface-store history (72 h, 7 d, 30 d) with and without maintenance
    uncertainty  assumed-parameter ranges, joint sampling and per-fold metric surfaces
    evaluate     scores, post-storm recovery, timing, time since precipitation, attribution
    diagnose     post-hoc: why salt changes the temperature (not used in any decision)
    verify       mass balances, runtime and time-step convergence on real forcing
    plots        figures

Baseline: the final 10C.5B model (D_drainage). Treatment events are scenario assumptions built
from ERA5 precipitation by one rule at every station; nothing is inferred from road class or
maintenance priority, and no schedule parameter is fitted to sensor outcomes. Protocol in
docs/winter_maintenance_protocol_10c5c.md.
"""

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pavement_calibration_10c5a as pc
import surface_water_10c5b as s
from scipy.stats import qmc, spearmanr

from slopeaware.research import figures, pavement_protocol
from slopeaware.surface import pavement_v2 as pv
from slopeaware.surface import winter_maintenance as wm

ROOT = Path(__file__).resolve().parents[2]

OUT = ROOT / "data/experiments/winter_maintenance_10c5c"
FIG = ROOT / "docs/figures/winter_maintenance_10c5c"
# Frozen protocol values (see the protocol document).
PRECIP_MM = s.PRECIP_MM  # ERA5 hour counted as precipitating
WINTER_AIR_C = 1.0  # rain at or below this air temperature triggers treatment
STORM_SNOW_MM = 1.0  # snow water in the 24 h before a storm end for recovery events
QUIET_H = s.QUIET_H
HORIZON_H = s.HORIZON_H
NEUTRAL_K = s.NEUTRAL_K
FALSE_MARGIN = 0.01  # false frozen-alarm rate may not rise by more than this (upper bound)
REF = "M0_none"
PARTS = ("calibration", "development")
GROUPS = ["bare_dry", "bare_liquid", "frozen"]
WORKERS = 7
LANE_MILE_M2 = 1609.344 * 3.6576  # one mile of a 12 ft lane
LB_G = 453.59237


def per_lane_mile(lb):
    return lb * LB_G / LANE_MILE_M2


@dataclass(frozen=True)
class Scenario:
    """Assumed treatment schedule; every station gets the same rule."""

    plow: bool = False
    salt_lb: float = 0.0  # dry NaCl per pass, lb per lane-mile
    period_h: int = 2  # pass interval while a storm is active (VTrans: about 2 h routes)
    delay_h: int = 1  # response delay after the first winter-precipitation hour
    gap_h: int = 3  # hours without winter precipitation that end a storm
    min_air_c: float = -9.4  # no salt below this ERA5 air temperature (15 F)
    cleanup: bool = True  # one more pass once the storm is over
    pretreat_lb: float = 0.0  # anti-icing (dry equivalent) before onset: perfect forecast
    lead_h: int = 6

    def with_(self, **kw):
        return replace(self, **kw)


CENTRAL = Scenario(plow=True, salt_lb=200.0)
TREATMENT = wm.TreatmentConfig()
MAIN = {
    REF: None,
    "M1_plow": CENTRAL.with_(salt_lb=0.0),
    "M2_salt": CENTRAL.with_(plow=False),
    "M3_plow_salt": CENTRAL,
    "M4_anti_icing": CENTRAL.with_(pretreat_lb=80.0),
}
PERIODS, DELAYS, DOSES = (2, 3, 4, 6), (0, 1, 3, 6), (100.0, 200.0, 400.0)
# Assumed-parameter ranges (low, central, high); literature in the protocol.
RANGES = {
    "residual_snow_mm": (0.1, TREATMENT.residual_snow_mm, 2.0),
    "scatter_fraction": (0.06, TREATMENT.scatter_fraction, 0.45),
    "loss_wet_per_hour": (0.05, TREATMENT.loss_wet_per_hour, 1.5),
    "loss_dry_per_hour": (0.005, TREATMENT.loss_dry_per_hour, 0.06),
}
SCHEDULE_RANGES = {
    "period_h": (2, 6),
    "delay_h": (0, 6),
    "salt_lb": (100.0, 400.0),
    "min_air_c": (-12.2, -6.7),
}
N_SAMPLES = 48


def grid():
    g = {f"G_P{p}_D{d}": CENTRAL.with_(period_h=p, delay_h=d) for p in PERIODS for d in DELAYS}
    g |= {f"G_dose{x:g}": CENTRAL.with_(salt_lb=x) for x in DOSES if x != CENTRAL.salt_lb}
    return g


def one_at_a_time():
    out = {}
    for k, (lo, _, hi) in RANGES.items():
        for tag, v in (("lo", lo), ("hi", hi)):
            out[f"T_{k}_{tag}"] = (CENTRAL, TREATMENT.with_(**{k: v}))
    return out


def samples(n=N_SAMPLES, seed=0):
    """Joint Latin hypercube over the assumed schedule and treatment parameters."""
    names = [*SCHEDULE_RANGES, *RANGES]
    lo = np.array([SCHEDULE_RANGES.get(k, RANGES.get(k))[0] for k in names], float)
    hi = np.array([SCHEDULE_RANGES.get(k, RANGES.get(k))[-1] for k in names], float)
    u = qmc.LatinHypercube(d=len(names), seed=seed).random(n)
    x = lo + u * (hi - lo)
    rows = []
    for i, v in enumerate(x):
        d = dict(zip(names, v))
        sc = CENTRAL.with_(
            period_h=int(round(d["period_h"])),
            delay_h=int(round(d["delay_h"])),
            salt_lb=float(d["salt_lb"]),
            min_air_c=float(d["min_air_c"]),
        )
        tr = TREATMENT.with_(**{k: float(d[k]) for k in RANGES})
        rows.append((f"S{i:02d}", sc, tr, d))
    return rows


def winter_precip(f):
    return wm.winter_precipitation(f.snow_mm, f.rain_mm, f.air_c, PRECIP_MM, WINTER_AIR_C)


def schedule(f, sc):
    """Hourly scenario events aligned to a forcing frame (rule in winter_maintenance.schedule)."""
    plow, salt = wm.schedule(
        f.snow_mm,
        f.rain_mm,
        f.air_c,
        plow=sc.plow,
        dose_g_m2=per_lane_mile(sc.salt_lb),
        period_h=sc.period_h,
        delay_h=sc.delay_h,
        gap_h=sc.gap_h,
        min_air_c=sc.min_air_c,
        cleanup=sc.cleanup,
        pretreat_g_m2=per_lane_mile(sc.pretreat_lb),
        lead_h=sc.lead_h,
    )
    return pd.DataFrame({"plow": plow, "salt_g_m2": salt}, index=f.index)


def events(pairs, sc):
    forc = s.forcing(True)
    return {p: schedule(forc[p], sc) for p in pairs}


def baseline():
    return s.baseline(), s.adopted_moisture()


def simulate(args):
    """One scenario on a set of pairs; module-level for the process pool."""
    name, part, pairs, sc, tr, store_h = args
    cfg, moisture = baseline()
    if sc is None:
        r = s.run(pairs, cfg, moisture, store_h=store_h, history_h=max(s.HISTORY_H, store_h))
    else:
        r = s.run(
            pairs,
            cfg,
            moisture,
            store_h=store_h,
            history_h=max(s.HISTORY_H, store_h),
            treatment=tr,
            events=events(pairs, sc),
        )
    return name, part, r


def run_all(jobs):
    with ProcessPoolExecutor(WORKERS) as ex:
        return list(ex.map(simulate, jobs))


_TABLES = {}


def table(part):
    if part not in _TABLES:
        t, pairs = s.table(part)
        forc = s.forcing(True)
        wp = pd.concat(
            [
                pd.DataFrame(
                    {
                        "site": p[0],
                        "winter": p[1],
                        "time_utc": forc[p].index,
                        "winter_precip": winter_precip(forc[p]),
                        "snow_mm": forc[p].snow_mm.to_numpy(),
                    }
                )
                for p in pairs
            ]
        )
        _TABLES[part] = (t.merge(wp, on=["site", "winter", "time_utc"], how="left"), pairs)
    return _TABLES[part]


COLS = ("pred", "water", "ice", "snow", "salt")


def attach(t, name, r):
    r = r.rename(columns={c: f"{name}:{c}" for c in COLS if c in r})
    return t.merge(r, on=["site", "winter", "time_utc"], how="left")


def subzero_liquid(t, methods, ref=REF):
    """Vermont liquid-coded hours at or below 0 C that the model also keeps liquid."""
    v = t[(t.surface == "bare_liquid") & (t.pave_obs <= 0)].dropna(
        subset=[f"{m}:water" for m in methods]
    )
    boot = pavement_protocol.Boot(v.block.to_numpy())
    rows = []
    for m in methods:
        hit = (s.state(v, m) == "bare_liquid").to_numpy()
        r = dict(method=m, n=len(v))
        r["recall"], r["recall_lo"], r["recall_hi"] = boot.mean(hit.astype(float))
        if m != ref and ref in methods:
            d = hit.astype(float) - (s.state(v, ref) == "bare_liquid").to_numpy()
            r["d_recall"], r["d_recall_lo"], r["d_recall_hi"] = boot.mean(d)
        rows.append(r)
    return pd.DataFrame(rows)


def recovery(t, methods, target="bare", horizon=HORIZON_H):
    """Vermont post-storm recovery: hours from the end of a snow storm (last winter-precipitation
    hour followed by QUIET_H hours without, at least STORM_SNOW_MM snow water in the 24 h before)
    to the first of two consecutive bare hours (target 'bare') or dry hours ('dry'). Censored at
    the next winter precipitation or the horizon."""
    rows = []
    v = t[t.site.str.startswith("VT")]
    for (sid, w), g in v.groupby(["site", "winter"]):
        g = g.set_index("time_utc").sort_index()
        g = g.reindex(pd.date_range(g.index[0], g.index[-1], freq="h"))
        wp = g.winter_precip.fillna(False).to_numpy(bool)
        snow24 = g.snow_mm.fillna(0).rolling(24, min_periods=1).sum().to_numpy()
        n = len(g)
        ends = [
            i
            for i in range(n - QUIET_H)
            if wp[i] and not wp[i + 1 : i + 1 + QUIET_H].any() and snow24[i] >= STORM_SNOW_MM
        ]
        known = g.surface.isin(GROUPS).to_numpy()
        ok = (
            g.surface.isin(["bare_dry", "bare_liquid"])
            if target == "bare"
            else (g.surface == "bare_dry")
        )
        series = {"obs": ok.to_numpy()}
        for m in methods:
            st = s.state(g.fillna({f"{m}:{c}": 0 for c in ("water", "ice", "snow")}), m)
            series[m] = (st != "frozen" if target == "bare" else st == "bare_dry").to_numpy()
        for i in ends:
            nxt = np.flatnonzero(wp[i + 1 :])
            stop = min(horizon, nxt[0] + 1 if len(nxt) else horizon, n - 1 - i)
            seg = slice(i + 1, i + 1 + stop)
            if stop < 2 or known[seg].mean() < 0.8:
                continue
            r = dict(
                site=sid,
                winter=w,
                end=g.index[i],
                window_h=stop,
                snow_24h_mm=snow24[i],
                start_state=g.surface.iloc[i + 1] if known[i + 1] else None,
                air_c=g.air_c.iloc[i + 1],
            )
            for k, x in series.items():
                x = x[seg]
                hit = np.flatnonzero(x[:-1] & x[1:])
                r[k] = hit[0] + 1 if len(hit) else np.nan
            rows.append(r)
    return pd.DataFrame(rows)


def compact(t, m):
    """Point metrics for sampled runs."""
    c = t.dropna(subset=["pave_obs", f"{m}:pred"])
    e = c[f"{m}:pred"] - c.pave_obs
    v = t[t.surface.isin(GROUPS)].dropna(subset=[f"{m}:water"])
    k = {a: b.sum() for a, b in s.surface_counts(v.surface, s.state(v, m)).items()}
    out = dict(
        mae=e.abs().mean(),
        bias=e.mean(),
        night_bias=e[~c.day.astype(bool)].mean(),
        false_freeze_per_1000=1000
        * ((c[f"{m}:pred"] <= 0) & (c.pave_obs > 0)).sum()
        / max((c.pave_obs > 0).sum(), 1),
    )
    out |= {x: float(s.SURFACE[x](k)) for x in ("false_frozen_rate", "frozen_ba", "wet_ba")}
    out["frozen_recall"] = float(s.SURFACE["frozen_recall"](k))
    return out


def scenarios(_):
    """Main scenarios and the frequency, delay and dose grid on both partitions (72 h stores)."""
    OUT.mkdir(parents=True, exist_ok=True)
    named = MAIN | grid()
    jobs = []
    for part in PARTS:
        _, pairs = table(part)
        jobs += [(n, part, pairs, sc, TREATMENT, 72) for n, sc in named.items()]
        jobs += [(n, part, pairs, sc, tr, 72) for n, (sc, tr) in one_at_a_time().items()]
    res = run_all(jobs)
    for part in PARTS:
        t, _ = table(part)
        for name, p, r in res:
            if p == part:
                t = attach(t, name, r)
        t.to_pickle(OUT / f"scenarios_{part}.pkl")
    sched = []
    for part in PARTS:
        _, pairs = table(part)
        for name, sc in MAIN.items():
            if sc is None:
                continue
            for (sid, w), e in events(pairs, sc).items():
                days = pavement_protocol.days_of(w)
                e = e.loc[days[0] : days[-1] + pd.Timedelta(hours=24)]
                sched.append(
                    dict(
                        part=part,
                        scenario=name,
                        site=sid,
                        winter=w,
                        passes=int((e.plow > 0).sum()),
                        salt_events=int((e.salt_g_m2 > 0).sum()),
                        salt_g_m2=float(e.salt_g_m2.sum()),
                        days=len(days),
                    )
                )
    pd.DataFrame(sched).to_csv(OUT / "schedules.csv", index=False)
    (OUT / "scenarios.json").write_text(
        json.dumps(
            {
                "central": asdict(CENTRAL),
                "treatment": asdict(TREATMENT),
                "main": {k: v and asdict(v) for k, v in MAIN.items()},
                "salt_g_m2_per_pass": per_lane_mile(CENTRAL.salt_lb),
                "table_source": wm.TABLE_SOURCE,
            },
            indent=1,
        )
    )


HISTORIES = {"72 h": 72, "7 d": 168, "30 d": 720}
HISTORY_METHODS = (REF, "M1_plow", "M3_plow_salt")


def history(_):
    """The same scenarios with surface stores started 72 h, 7 d and 30 d before each day."""
    jobs = []
    for part in PARTS:
        _, pairs = table(part)
        for m in HISTORY_METHODS:
            for label, h in HISTORIES.items():
                if h != 72:
                    jobs.append((f"{m}@{label}", part, pairs, MAIN[m], TREATMENT, h))
    res = run_all(jobs)
    for part in PARTS:
        t = pd.read_pickle(OUT / f"scenarios_{part}.pkl")
        t = t[[c for c in t.columns if "@" not in c]]
        for name, p, r in res:
            if p == part:
                t = attach(t, name, r)
        t.to_pickle(OUT / f"history_{part}.pkl")


def uncertainty(_):
    """Joint sample of assumed parameters on both partitions; point metrics only, per fold."""
    rows = samples()
    jobs = []
    for part in PARTS:
        _, pairs = table(part)
        jobs += [(n, part, pairs, sc, tr, 72) for n, sc, tr, _ in rows]
    res = run_all(jobs)
    params = {n: d for n, _, _, d in rows}
    out = []
    for part in PARTS:
        t, pairs = table(part)
        for name, p, r in res:
            if p != part:
                continue
            x = attach(t, name, r)
            out.append(dict(part=part, sample=name, fold="all", **params[name], **compact(x, name)))
    pd.DataFrame(out).to_csv(OUT / "samples.csv", index=False)
    # Metric surfaces over the schedule grid on each calibration fold's training pairs.
    t = pd.read_pickle(OUT / "scenarios_calibration.pkl")
    _, pairs = table("calibration")
    surf = []
    names = [REF, *MAIN, *grid()]
    names = list(dict.fromkeys(names))
    for fold, train, _ in pavement_protocol.folds(pairs):
        key = t.set_index(["site", "winter"]).index
        sub = t[key.isin(train)]
        for n in names:
            surf.append(dict(fold=fold, method=n, **compact(sub, n)))
    pd.DataFrame(surf).to_csv(OUT / "fold_surfaces.csv", index=False)


def identifiability():
    f = pd.read_csv(OUT / "fold_surfaces.csv")
    g = f[f.method.str.startswith("G_P") | (f.method == "M3_plow_salt")]
    rows = []
    for metric, best in (
        ("mae", "min"),
        ("false_frozen_rate", "min"),
        ("frozen_ba", "max"),
        ("wet_ba", "max"),
    ):
        arg = g.loc[
            g.groupby("fold")[metric].idxmin()
            if best == "min"
            else g.groupby("fold")[metric].idxmax()
        ]
        spread = g.groupby("fold")[metric].agg(lambda x: x.max() - x.min())
        top = arg.method.value_counts()
        rows.append(
            dict(
                metric=metric,
                folds=len(arg),
                modal_argmin=top.index[0],
                modal_share=top.iloc[0] / len(arg),
                distinct_argmins=len(top),
                median_range_over_grid=float(spread.median()),
            )
        )
    s_ = pd.read_csv(OUT / "samples.csv")
    corr = []
    for part, d in s_.groupby("part"):
        for metric in ("mae", "false_frozen_rate", "frozen_ba", "wet_ba", "night_bias"):
            for p in [*SCHEDULE_RANGES, *RANGES]:
                rho = spearmanr(d[p], d[metric]).statistic
                corr.append(dict(part=part, metric=metric, parameter=p, spearman=rho))
    return pd.DataFrame(rows), pd.DataFrame(corr)


def decide(temp, surf, name, ref=REF):
    tr = temp.set_index("method").loc[name]
    sr = surf.set_index("method").loc[name]
    return dict(
        better=bool(
            sr.d_false_frozen_rate_hi < 0 and sr.d_frozen_ba_hi >= 0 and tr.dmae_hi <= NEUTRAL_K
        ),
        dmae=[tr.dmae, tr.dmae_lo, tr.dmae_hi],
        d_false=[sr.d_false_frozen_rate, sr.d_false_frozen_rate_lo, sr.d_false_frozen_rate_hi],
        d_frozen_ba=[sr.d_frozen_ba, sr.d_frozen_ba_lo, sr.d_frozen_ba_hi],
        d_wet_ba=[sr.d_wet_ba, sr.d_wet_ba_lo, sr.d_wet_ba_hi],
    )


def not_worse(temp, surf, name, ref):
    tr = temp.set_index("method").loc[name]
    sr = surf.set_index("method").loc[name]
    return dict(
        not_worse=bool(tr.dmae_hi <= NEUTRAL_K and sr.d_false_frozen_rate_hi <= FALSE_MARGIN),
        dmae=[tr.dmae, tr.dmae_lo, tr.dmae_hi],
        d_false=[sr.d_false_frozen_rate, sr.d_false_frozen_rate_lo, sr.d_false_frozen_rate_hi],
    )


def evaluate(_):
    out, decision = {}, {}
    main = list(MAIN)
    for part in PARTS:
        t = pd.read_pickle(OUT / f"history_{part}.pkl")
        named = [*MAIN, *grid(), *one_at_a_time()]
        out[f"temperature_{part}"] = s.score_temperature(t, named, ref=REF)
        out[f"surface_{part}"] = s.score_surface(t, named, ref=REF)
        out[f"subzero_liquid_{part}"] = subzero_liquid(t, main)
        out[f"bins_{part}"] = s.by_bin(t, main)
        out[f"attribution_{part}"] = pd.concat([s.attribution(t, m) for m in main])
        blocks = pavement_protocol.blocks(pc.inputs()["forcing"], table(part)[1]).rename(
            columns={"time_utc": "end"}
        )
        for target in ("bare", "dry"):
            ev_ = recovery(t, main, target).merge(blocks, on=["end", "winter"], how="left")
            ev_.to_csv(OUT / f"recovery_{target}_events_{part}.csv", index=False)
            rows = [s.drying_scores(ev_, main, ref=REF).assign(subset="all")]
            fz = ev_[ev_.start_state == "frozen"]
            if len(fz):
                rows.append(s.drying_scores(fz, main, ref=REF).assign(subset="frozen at end"))
            out[f"recovery_{target}_{part}"] = pd.concat(rows)
        c = t.rename(columns={f"{m}:pred": m for m in main}).dropna(subset=["pave_obs"])
        out[f"timing_{part}"] = pavement_protocol.timing(c, main)
        night = []
        for m in main:
            n = c[~c.day.astype(bool)].dropna(subset=[m])
            p, o = n[m].to_numpy(), n.pave_obs.to_numpy()
            fz = pavement_protocol.freezing(p, o)
            night.append(
                dict(
                    method=m,
                    hours=len(o),
                    bias=float((p - o).mean()),
                    mae=float(np.abs(p - o).mean()),
                    precision=fz["precision"],
                    recall=fz["recall"],
                    false_freeze_per_1000=1000 * ((p <= 0) & (o > 0)).sum() / max((o > 0).sum(), 1),
                )
            )
        out[f"night_{part}"] = pd.DataFrame(night)
        hist = []
        for m in HISTORY_METHODS:
            names = [m if h == 72 else f"{m}@{lb}" for lb, h in HISTORIES.items()]
            te = s.score_temperature(t, names, ref=m)
            su = s.score_surface(t, names, ref=m)
            for lb, nm in zip(HISTORIES, names):
                r = dict(method=m, history=lb)
                r |= te.set_index("method").loc[nm].to_dict()
                r |= su.set_index("method").loc[nm].add_prefix("s_").to_dict()
                hist.append(r)
            decision[f"{part}:{m}:30d_not_worse"] = not_worse(te, su, f"{m}@30 d", m)
        out[f"history_{part}"] = pd.DataFrame(hist)
        te, su = out[f"temperature_{part}"], out[f"surface_{part}"]
        for m in main[1:]:
            decision[f"{part}:{m}_vs_M0"] = decide(te, su, m)
        groups = []
        for (st, w), g in t.dropna(subset=["pave_obs"]).groupby(
            [t.site.map(pavement_protocol.STATE), "winter"]
        ):
            for m in main:
                e = g[f"{m}:pred"] - g.pave_obs
                groups.append(dict(state=st, winter=w, method=m, mae=e.abs().mean(), bias=e.mean()))
        out[f"groups_{part}"] = pd.DataFrame(groups)
    ident, corr = identifiability()
    out["identifiability"], out["sensitivity"] = ident, corr
    for k, v in out.items():
        v.to_csv(OUT / f"eval_{k}.csv", index=False)
    cal = decision["calibration:M3_plow_salt_vs_M0"]["better"]
    dev = decision["development:M3_plow_salt_vs_M0"]["better"]
    decision["maintenance_improves"] = dict(calibration=cal, development=dev)
    decision["truncation_unnecessary_with_M3"] = all(
        decision[f"{p}:M3_plow_salt:30d_not_worse"]["not_worse"] for p in PARTS
    )
    (OUT / "decision.json").write_text(json.dumps(decision, indent=1, default=float))
    print(json.dumps(decision, indent=1, default=float))
    pd.set_option("display.width", 250)
    for k in ("temperature_development", "surface_development", "recovery_bare_development"):
        print(k)
        print(out[k].round(3).to_string(index=False))


def diagnose(_):
    """Post-hoc, not part of any decision: the salt temperature penalty with evaporation or
    the brine water activity switched off (development winters, salting only)."""
    t, pairs = table("development")
    cfg, moisture = baseline()
    ev_ = events(pairs, MAIN["M2_salt"])
    dry = moisture.with_(evaporation=False)
    setups = {
        "M0 (10C.5B)": (moisture, None),
        "M2 salting only": (moisture, TREATMENT),
        "M2 without brine water activity": (moisture, TREATMENT.with_(brine_activity=False)),
        "M0 without evaporation": (dry, None),
        "M2 without evaporation": (dry, TREATMENT),
    }
    rows = []
    for name, (mo, tr) in setups.items():
        r = s.run(pairs, cfg, mo, treatment=tr, events=ev_ if tr else None)
        x = t.merge(r[["site", "winter", "time_utc", "pred"]], on=["site", "winter", "time_utc"])
        x = x.dropna(subset=["pave_obs", "pred"])
        e = x.pred - x.pave_obs
        night = ~x.day.astype(bool)
        rows.append(dict(setup=name, mae=e.abs().mean(), bias=e.mean(), night_bias=e[night].mean()))
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "diagnostic_salt_cooling.csv", index=False)
    print(out.round(3).to_string(index=False))


def balances(pairs, sc, tr, hours=24 * 90):
    """Full-season runs straight through simulate: largest water, salt and energy residuals."""
    cfg, moisture = baseline()
    forc = s.forcing(True)
    rows = []
    for p in pairs:
        f = forc[p]
        i = f.index.get_loc(pd.Timestamp(f"{pavement_protocol.WINTER_START[p[1]]}-12-01", tz="UTC"))
        sl = slice(i, i + hours + 1)
        arr = {k: f[k].to_numpy(float)[None, sl] for k in pavement_protocol.KEYS}
        e = schedule(f, sc)
        arr |= {k: e[k].to_numpy(float)[None, sl] for k in ("plow", "salt_g_m2")}
        arr |= dict(sky_view=np.array([f.svf.iloc[0]]), pressure_hpa=np.array([f.pressure.iloc[0]]))
        o = pv.simulate(arr, cfg, None, moisture=moisture, treatment=tr)
        rows.append(
            dict(
                site=p[0],
                winter=p[1],
                water_residual_mm=float(np.abs(o["water_residual_mm"]).max()),
                salt_residual_g_m2=float(np.abs(o["salt_residual_g_m2"]).max()),
                energy_residual_j_m2=float(o["energy_residual_j_m2"]),
                precipitation_mm=float(o["precipitation_mm"][0]),
                plowed_mm=float(o["plowed_mm"][0]),
                salt_applied_g_m2=float(o["salt_applied_g_m2"][0]),
                salt_washed_g_m2=float(o["salt_washed_g_m2"][0]),
                salt_traffic_g_m2=float(o["salt_traffic_g_m2"][0]),
                salt_scattered_g_m2=float(o["salt_scattered_g_m2"][0]),
            )
        )
    return pd.DataFrame(rows)


def verify(_):
    """Mass balances, runtime and time-step convergence on real development forcing."""
    _, pairs = table("development")
    vt = [p for p in pairs if p[0].startswith("VT")]
    bal = balances(vt, CENTRAL, TREATMENT)
    bal.to_csv(OUT / "balances.csv", index=False)
    cfg, moisture = baseline()
    two = vt[:2]
    ev_ = events(two, CENTRAL)
    ref = s.run(two, cfg, moisture, minutes=1, treatment=TREATMENT, events=ev_)
    rows = []
    for minutes in (2, 5, 10, 20, 30):
        r = s.run(two, cfg, moisture, minutes=minutes, treatment=TREATMENT, events=ev_)
        rows.append(
            dict(
                minutes=minutes,
                temp_mean_abs_k=float((r.pred - ref.pred).abs().mean()),
                temp_max_abs_k=float((r.pred - ref.pred).abs().max()),
                water_mean_abs_mm=float((r.water - ref.water).abs().mean()),
                snow_mean_abs_mm=float((r.snow - ref.snow).abs().mean()),
                salt_mean_abs_g_m2=float((r.salt - ref.salt).abs().mean()),
                frozen_state_agreement=float(
                    (((r.ice + r.snow) >= s.THRESHOLD_MM) == ((ref.ice + ref.snow) >= 0.01)).mean()
                ),
            )
        )
    pd.DataFrame(rows).to_csv(OUT / "timestep_convergence.csv", index=False)
    times = []
    for label, sc in (("10C.5B, no maintenance", None), ("plow and salt", CENTRAL)):
        best = np.inf
        for _ in range(3):
            t0 = time.perf_counter()
            if sc is None:
                s.run(vt[:1], cfg, moisture)
            else:
                s.run(vt[:1], cfg, moisture, treatment=TREATMENT, events=events(vt[:1], sc))
            best = min(best, time.perf_counter() - t0)
        times.append(dict(setup=label, seconds_per_station_winter=best))
    pd.DataFrame(times).to_csv(OUT / "runtime.csv", index=False)
    print(bal.round(6).to_string(index=False))
    print(pd.DataFrame(rows).round(4).to_string(index=False))
    print(pd.DataFrame(times).round(3).to_string(index=False))


INK, GRID, MUTED = figures.INK, figures.GRID, figures.MUTED
COLOR = {
    REF: "#00b894",
    "M1_plow": "#257de0",
    "M2_salt": "#e2a14c",
    "M3_plow_salt": "#6a4ce2",
    "M4_anti_icing": "#f47230",
    "obs": INK,
}
LABEL = {
    REF: "M0  no maintenance (10C.5B)",
    "M1_plow": "M1  plowing only",
    "M2_salt": "M2  salting only",
    "M3_plow_salt": "M3  plowing and salting",
    "M4_anti_icing": "M4  M3 + anti-icing (perfect forecast)",
    "obs": "Vermont sensor",
}


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    style = figures.style
    main = list(MAIN)
    # Main scenarios on both partitions.
    fig, axes = plt.subplots(1, 4, figsize=(14, 3.4), sharey=True)
    y = np.arange(len(main))[::-1]
    for part, mk, off in (("calibration", "o", 0.14), ("development", "s", -0.14)):
        te = pd.read_csv(OUT / f"eval_temperature_{part}.csv").set_index("method").loc[main]
        su = pd.read_csv(OUT / f"eval_surface_{part}.csv").set_index("method").loc[main]
        for ax, d, k in (
            (axes[0], te, "mae"),
            (axes[1], su, "false_frozen_rate"),
            (axes[2], su, "frozen_ba"),
            (axes[3], su, "wet_ba"),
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
        "Pavement temperature MAE (°C)\n13 stations",
        "False frozen alarms\n(share of Vermont bare hours)",
        "Frozen vs bare balanced accuracy\n(Vermont)",
        "Wet vs dry balanced accuracy\n(Vermont bare hours)",
    )
    for ax, title in zip(axes, titles):
        ax.set_title(title, fontsize=9, color=INK)
        style(ax, "x")
    axes[0].set_yticks(y, [LABEL[m] for m in main], fontsize=8)
    axes[3].legend(frameon=False, fontsize=7, loc="lower left")
    fig.tight_layout()
    fig.savefig(FIG / "scenarios.png", dpi=160)
    plt.close(fig)
    # Frequency and delay grid (development).
    su = pd.read_csv(OUT / "eval_surface_development.csv").set_index("method")
    te = pd.read_csv(OUT / "eval_temperature_development.csv").set_index("method")
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.4))
    for ax, (d, k, title, cmap) in zip(
        axes,
        (
            (su, "false_frozen_rate", "False frozen alarms", "Purples"),
            (su, "frozen_ba", "Frozen vs bare balanced accuracy", "Purples"),
            (te, "mae", "Temperature MAE (°C)", "Purples"),
        ),
    ):
        z = np.array([[d.loc[f"G_P{p}_D{dl}", k] for dl in DELAYS] for p in PERIODS])
        lo, hi = min(z.min(), d.loc[REF, k]), max(z.max(), d.loc[REF, k])
        im = ax.imshow(z, cmap=cmap, aspect="auto", vmin=lo, vmax=hi)
        for i in range(len(PERIODS)):
            for j in range(len(DELAYS)):
                ax.text(
                    j,
                    i,
                    f"{z[i, j]:.3f}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white" if (z[i, j] - lo) > 0.6 * (hi - lo) else INK,
                )
        ax.set_xticks(range(len(DELAYS)), [f"{d} h" for d in DELAYS], fontsize=8)
        ax.set_yticks(range(len(PERIODS)), [f"every {p} h" for p in PERIODS], fontsize=8)
        ax.set_xlabel("Response delay", fontsize=8)
        ax.set_title(f"{title}\nreference M0 {d.loc[REF, k]:.3f}", fontsize=9, color=INK)
        fig.colorbar(im, ax=ax, shrink=0.8).ax.tick_params(labelsize=7)
    fig.suptitle(
        "Plow-and-salt frequency and delay, development winters (assumed schedules; "
        "colour scale spans M0 to the grid)",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(FIG / "frequency_delay.png", dpi=160)
    plt.close(fig)
    # Store history.
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.4))
    x = np.arange(len(HISTORIES))
    for part, ls in (("calibration", "--"), ("development", "-")):
        h = pd.read_csv(OUT / f"eval_history_{part}.csv")
        for m in HISTORY_METHODS:
            g = h[h.method == m].set_index("history").loc[list(HISTORIES)]
            kw = dict(color=COLOR[m], ls=ls, marker="o", ms=4, lw=1.6)
            axes[0].plot(x, g.mae, label=LABEL[m] if part == "development" else None, **kw)
            axes[1].plot(x, g.s_false_frozen_rate, **kw)
    axes[0].set_title("Temperature MAE (°C), 13 stations", fontsize=9, color=INK)
    fig.suptitle(
        "Solid: development winters. Dashed: calibration winters.", fontsize=8, color=MUTED
    )
    axes[1].set_title("False frozen alarms (share of bare hours)", fontsize=9, color=INK)
    for ax in axes:
        ax.set_xticks(x, [f"stores from {k}" for k in HISTORIES], fontsize=8)
        style(ax, "y")
    axes[0].legend(frameon=False, fontsize=6.5)
    fig.tight_layout()
    fig.savefig(FIG / "store_history.png", dpi=160)
    plt.close(fig)
    # Post-storm recovery.
    e = pd.read_csv(OUT / "recovery_bare_events_development.csv")
    e = e[e.obs.notna()]
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    grid_h = np.arange(0, HORIZON_H + 1)
    for m in ["obs", *main]:
        v = e[m].to_numpy()
        share = [(v <= g).sum() / len(v) for g in grid_h]
        ax.step(
            grid_h, share, where="post", color=COLOR[m], lw=2 if m == "obs" else 1.5, label=LABEL[m]
        )
    ax.set_xlabel("Hours after the end of a snow storm (ERA5)", fontsize=8)
    ax.set_ylabel("Share of storms with bare pavement", fontsize=8)
    ax.set_title(
        f"Post-storm recovery, Vermont development winters ({len(e)} storms)",
        fontsize=9,
        color=INK,
    )
    ax.set_xlim(0, 48)
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "post_storm_recovery.png", dpi=160)
    plt.close(fig)
    # Sampled assumptions.
    smp = pd.read_csv(OUT / "samples.csv")
    smp = smp[smp.part == "development"]
    ref_te = pd.read_csv(OUT / "eval_temperature_development.csv").set_index("method")
    ref_su = pd.read_csv(OUT / "eval_surface_development.csv").set_index("method")
    fig, axes = plt.subplots(1, 4, figsize=(14, 3.2))
    for ax, (k, src, title) in zip(
        axes,
        (
            ("mae", ref_te, "Temperature MAE (°C)"),
            ("false_frozen_rate", ref_su, "False frozen alarms"),
            ("frozen_ba", ref_su, "Frozen vs bare BA"),
            ("wet_ba", ref_su, "Wet vs dry BA"),
        ),
    ):
        ax.hist(smp[k], bins=14, color="#b0a4ef", edgecolor="white", linewidth=1)
        for m in (REF, "M3_plow_salt"):
            ax.axvline(src.loc[m, k], color=COLOR[m], lw=2, label=LABEL[m])
        ax.set_title(title, fontsize=9, color=INK)
        style(ax, "y")
    axes[0].legend(frameon=False, fontsize=7)
    fig.suptitle(
        f"{len(smp)} joint samples of assumed schedule and salt parameters, development winters",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(FIG / "assumption_samples.png", dpi=160)
    plt.close(fig)
    attribution_plot()
    example()


def attribution_plot():
    a = pd.read_csv(OUT / "eval_attribution_development.csv")
    a = a.groupby(["method", "cause"]).hours.sum().unstack(fill_value=0)
    main = [m for m in MAIN if m in a.index]
    a = a.loc[main]
    shades = ["#257de0", "#7fd8c4", "#f47230", "#6a4ce2"]
    fig, ax = plt.subplots(figsize=(9, 3.0))
    left = np.zeros(len(a))
    for c, col in zip(a.columns, shades):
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
    ax.legend(frameon=False, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.3), ncol=2)
    figures.style(ax, "x")
    fig.tight_layout()
    fig.savefig(FIG / "false_alarm_attribution.png", dpi=160)
    plt.close(fig)


def example():
    """One Vermont snow storm: sensor code against M0 and M3 stores, salt and temperature."""
    t = pd.read_pickle(OUT / "history_development.pkl")
    e = pd.read_csv(OUT / "recovery_bare_events_development.csv", parse_dates=["end"])
    e = e[(e.start_state == "frozen") & e.obs.between(2, 24) & e.M3_plow_salt.notna()]
    e = e.assign(gap=(e.M3_plow_salt - e.obs).abs()).sort_values(
        ["gap", "snow_24h_mm"], ascending=[True, False]
    )
    if e.empty:
        return
    ep = e.iloc[0]
    g = t[(t.site == ep.site) & (t.winter == ep.winter)].set_index("time_utc").sort_index()
    g = g.loc[ep.end - pd.Timedelta(hours=24) : ep.end + pd.Timedelta(hours=48)]
    hrs = (g.index - ep.end) / pd.Timedelta(hours=1)
    fig, axes = plt.subplots(
        4, 1, figsize=(9, 7.4), sharex=True, gridspec_kw=dict(height_ratios=(0.45, 1.1, 0.8, 1.1))
    )
    code = {"bare_dry": "#d9d9d9", "bare_liquid": "#257de0", "frozen": "#6a4ce2"}
    for h, s_ in zip(hrs, g.surface):
        if s_ in code:
            axes[0].axvspan(h - 0.5, h + 0.5, color=code[s_], lw=0)
    axes[0].set_yticks([])
    axes[0].set_title(
        f"{ep.site}, snow storm ending {ep.end:%Y-%m-%d %H:00} UTC. Sensor: grey dry, blue wet, "
        "purple frozen",
        fontsize=9,
        color=INK,
    )
    for m in (REF, "M3_plow_salt"):
        axes[1].plot(
            hrs,
            g[f"{m}:snow"] + g[f"{m}:ice"],
            color=COLOR[m],
            lw=1.6,
            label=f"{LABEL[m]}: snow + ice",
        )
        axes[1].plot(
            hrs, g[f"{m}:water"], color=COLOR[m], lw=1.2, ls="--", label=f"{LABEL[m]}: liquid"
        )
        axes[3].plot(hrs, g[f"{m}:pred"], color=COLOR[m], lw=1.6, label=LABEL[m])
    axes[2].plot(
        hrs,
        g["M3_plow_salt:salt"],
        color=COLOR["M3_plow_salt"],
        lw=1.6,
        label="M3 salt on the road (assumed schedule)",
    )
    axes[3].plot(hrs, g.pave_obs, color=INK, lw=2, label="observed pavement")
    axes[3].axhline(0, color=MUTED, lw=0.8)
    axes[1].set_ylabel("mm water equivalent", fontsize=8)
    axes[2].set_ylabel("g/m²", fontsize=8)
    axes[3].set_ylabel("°C", fontsize=8)
    axes[3].set_xlabel("Hours after the end of the storm (ERA5)", fontsize=8)
    for ax in axes[1:]:
        ax.legend(frameon=False, fontsize=7, ncol=2)
        figures.style(ax, "y")
    fig.tight_layout()
    fig.savefig(FIG / "example_storm.png", dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    names = ("scenarios", "history", "uncertainty", "evaluate", "diagnose", "verify", "plots")
    for name in names:
        sub.add_parser(name).set_defaults(fn=globals()[name])
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
