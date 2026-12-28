"""Phase 10C.4D: RWIS observation quality audit, baseline error decomposition and benchmarks.

Reuses the observations and surface runs cached by scripts/external_validation_10c4c.py.
The simulator and its parameters are not changed; nothing is calibrated.

    history  fetch surface-state codes and temperatures for earlier winters (audit only)
    audit    station inventory, code fingerprints, harmonisation table, history consistency
    errors   error decomposition and baselines with storm-block bootstrap intervals
    plots    figures
"""

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import external_validation_10c4c as ev  # noqa: E402

OUT = ROOT / "data/experiments/observation_audit_10c4d"
FIG = ROOT / "docs/figures/observation_audit_10c4d"
HIST = {f"{y}-{str(y + 1)[2:]}": (f"{y}-12-01", f"{y + 1}-04-01") for y in range(2019, 2024)}


def fetch_history(_):
    for w, (a, b) in HIST.items():
        a, b = pd.Timestamp(a), pd.Timestamp(b)
        for sid, (net, *_) in ev.SITES.items():
            q = {"network": net, "stations": sid, "vars": ("tmpf", "dwpf", "tfs0", "tfs0_text")}
            q |= {"what": "txt", "delim": "comma", "tz": "UTC", "gis": "no"}
            for k, t in (("1", a), ("2", b)):
                q |= {f"year{k}": t.year, f"month{k}": t.month, f"day{k}": t.day}
                q |= {f"hour{k}": 0, f"minute{k}": 0}
            ev.get(f"{ev.IEM}/cgi-bin/request/rwis.py", q, ev.RAW / f"hist_{sid}_{w}.csv")
    print("history cached in", ev.RAW)


# MADIS road-state enumeration (madis.ncep.noaa.gov/sfc_notes.shtml, note 17), copied verbatim by
# IEM. Code -> (label, harmonised class, evaluation group, evidence). "direct": the sensor measures
# it (water film); "inferred": derived from film, temperature and chemical concentration;
# "alert": a warning, not a state. MADIS documents the range as 0-17, so its validity check
# rejects Slush (18) although IEM keeps it.
MADIS = {
    1: ("Dry", "dry", "bare_dry", "direct"),
    2: ("Moist", "moist", "bare_liquid", "direct"),
    3: ("Moist and chemically treated", "chemically_moist", "bare_liquid", "inferred"),
    4: ("Wet", "wet", "bare_liquid", "direct"),
    5: ("Wet and chemically treated", "chemically_wet", "bare_liquid", "inferred"),
    6: ("Ice", "ice", "frozen", "inferred"),
    7: ("Frost", "frost", "frozen", "inferred"),
    8: ("Snow", "snow", "frozen", "inferred"),
    9: ("Snow/Ice Watch", "snow_ice_watch", "alert", "alert"),
    10: ("Snow/Ice Warning", "snow_or_ice", "frozen", "inferred"),
    11: ("Wet Above Freezing", "wet", "bare_liquid", "direct"),
    12: ("Wet Below Freezing", "wet_below_freezing", "bare_liquid", "inferred"),
    13: ("Absorption", "absorption", "bare_liquid", "inferred"),
    14: ("Absorption at Dewpoint", "absorption", "bare_liquid", "inferred"),
    15: ("Dew", "dew", "bare_liquid", "direct"),
    16: ("Black Ice Warning", "black_ice_warning", "alert", "alert"),
    17: ("Other", "unknown", None, "none"),
    18: ("Slush", "slush", "frozen", "inferred"),
}
CODES = {label: rest for label, *rest in MADIS.values()}
CODE_NUM = {label: k for k, (label, *_) in MADIS.items()}
GROUPS = ("bare_dry", "bare_liquid", "frozen", "alert")
SEMANTICS = {"VT": "consistent", "NH": "inconsistent", "MA": "none at the sites used"}
NETWORK = {
    "VT": dict(jurisdiction="VTrans", sensor="Vaisala network; sensor model not published"),
    "NH": dict(
        jurisdiction="NHDOT", sensor="SSI originally, now Vaisala and Lufft; per site unknown"
    ),
    "MA": dict(jurisdiction="MassDOT", sensor="not published"),
}
# Winter level of service at each site. NH: PLOW_LEVEL of the NHDOT plow-route layer (1: >= 15,000
# vehicles/day class ... 4: < 1,000). VT: corridor tier reported by VTDigger (28 Jan 2020).
SERVICE = {
    "VT001": "VT tier 1 (interstate)",
    "VT026": "VT tier 1 (interstate)",
    "VT014": "VT tier 2",
    "VT021": "VT tier 2",
    "NHFN1": "NH plow level 1",
    "NHFNS": "NH plow level 1",
    "001NH": "NH plow level 1",
    "005NH": "NH plow level 2",
    "NHLRV": "NH plow level 3",
}


def net(site):
    return "NH" if "NH" in site else site[:2]


def hourly():
    """10C.4C hourly table with precipitation timing, day/night and harmonised codes."""
    h = pd.read_pickle(ev.OUT / "hourly.pkl").reset_index().sort_values(["site", "time_utc"])
    h["net"] = h.site.map(net)
    precip = (h.asos_precip_mm >= 0.25) | h.asos_type.isin(["snow", "rain", "freezing"])
    h["precip"] = precip.where(h.asos_precip_mm.notna() | h.asos_type.notna())
    last = h.time_utc.where(h.precip.fillna(False).astype(bool))
    h["since_h"] = (h.time_utc - last.groupby(h.site).ffill()).dt.total_seconds() / 3600
    h["since"] = pd.cut(
        h.since_h,
        [-1, 0.5, 6, 24, 72, np.inf],
        labels=["precipitating", "1-6 h", "6-24 h", "1-3 d", "> 3 d"],
    )
    h["day"] = h.era5_shortwave_radiation_w_m2.fillna(0) > 10
    h["code"] = h.state_text.astype(object)
    h["group"] = h.code.map(lambda c: CODES.get(c, (None, None))[1])
    return h


def raw_rwis(prefix="rwis", winters=ev.WINTERS):
    frames = []
    for w in winters:
        for sid in ev.SITES:
            d = pd.read_csv(ev.RAW / f"{prefix}_{sid}_{w}.csv", low_memory=False)
            d["t"] = pd.to_datetime(d.obtime)
            a, b = winters[w]
            frames.append(d[(d.t >= a) & (d.t < b)].assign(site=sid, winter=w))
    d = pd.concat(frames, ignore_index=True)
    for c in ("tmpf", "dwpf", "tfs0"):
        d[c[:-1] if c != "tfs0" else "pave"] = (pd.to_numeric(d[c], errors="coerce") - 32) / 1.8
    return d.rename(columns={"tmp": "air", "dwp": "dew"}).sort_values(["site", "t"])


def temperature_qc(d):
    """Per-station pavement temperature completeness and simple sensor-fault indicators."""
    rows = []
    for (sid, w), g in d.groupby(["site", "winter"]):
        g = g.dropna(subset=["pave"])
        a, b = (pd.Timestamp(x) for x in ev.WINTERS[w])
        hours = g.t.dt.floor("h").nunique()
        dt = g.t.diff().dt.total_seconds() / 60
        jump = g.pave.diff().abs()
        run = (g.pave.diff() != 0).cumsum()
        t = g.groupby(run).t
        span = (t.transform("max") - t.transform("min")).dt.total_seconds() / 3600
        rows.append(
            dict(
                site=sid,
                winter=w,
                reports=len(g),
                interval_min=dt.median(),
                pave_hour_coverage=hours / ((b - a).total_seconds() / 3600),
                longest_gap_days=dt.max() / 1440,
                flatline_6h_share=(span >= 6).mean(),
                jump_gt5c_per_1000=1000 * ((jump > 5) & (dt <= 20)).sum() / len(g),
                out_of_range=int(((g.pave < -40) | (g.pave > 50)).sum()),
            )
        )
    return pd.DataFrame(rows)


def inventory(d, h, qc):
    sites = pd.read_csv(ev.OUT / "sites.csv").set_index("site")
    meta = {}
    for n in ("VT", "NH", "MA"):
        for f in pd.read_json(ev.RAW / f"net_{n}_RWIS.json").features:
            meta[f["properties"]["sid"]] = f["properties"]
    rows = []
    for sid, s in sites.iterrows():
        m, g, x = meta[sid], d[d.site == sid], h[h.site == sid]
        road = s.road.split(",")[0]
        rows.append(
            dict(
                site=sid,
                road=s.road,
                road_class="Interstate"
                if road.startswith("I-")
                else "US route"
                if road.startswith("US")
                else "state route",
                setting=s.setting,
                lat=s.lat,
                lon=s.lon,
                elevation_m=s.z,
                county=m.get("county"),
                jurisdiction=NETWORK[net(sid)]["jurisdiction"],
                service_level=SERVICE.get(sid, "not found"),
                sensor=NETWORK[net(sid)]["sensor"],
                archive_begin=m.get("archive_begin"),
                online=m.get("online"),
                codes=", ".join(sorted(g.tfs0_text.dropna().unique())),
                code_semantics=SEMANTICS[net(sid)],
                state_hour_coverage=x.code.notna().mean(),
                air_hour_coverage=x.air_obs.notna().mean(),
                dew_hour_coverage=x.dew_obs.notna().mean(),
                pave_hour_coverage=x.pave_obs.notna().mean(),
                second_sensor=bool(x.pave2_obs.notna().any()),
                subsurface=bool(x.sub_obs.notna().any()),
            )
            | qc[qc.site == sid][["interval_min", "flatline_6h_share", "jump_gt5c_per_1000"]]
            .mean()
            .round(4)
            .to_dict()
        )
    return pd.DataFrame(rows)


def fingerprints(h):
    """How each original code behaves: temperature, moisture and precipitation timing."""
    x = h[h.code.notna()]
    rows = []
    for (n, c), g in x.groupby(["net", "code"]):
        rows.append(
            dict(
                network=n,
                code=c,
                harmonised=CODES[c][0],
                hours=len(g),
                pave_median=g.pave_obs.median(),
                pave_above_3c=(g.pave_obs > 3).mean(),
                pave_at_or_below_dew=(g.pave_obs <= g.dew_obs).mean(),
                rh_median=(
                    100
                    * np.exp(17.62 * g.dew_obs / (243.12 + g.dew_obs))
                    / np.exp(17.62 * g.air_obs / (243.12 + g.air_obs))
                ).median(),
                precipitating=(g.since == "precipitating").mean(),
                after_3d_dry=(g.since == "> 3 d").mean(),
                daytime=g.day.mean(),
            )
        )
    t = pd.DataFrame(rows)
    t["share_of_network"] = t.hours / t.groupby("network").hours.transform("sum")
    return t


def matched(h):
    """Code shares under the same conditions in both networks."""
    x = h[h.code.notna() & h.net.isin(["VT", "NH"])]
    tabs = []
    for label, m in (
        ("precipitating", x.since == "precipitating"),
        ("1-6 h after precipitation", x.since == "1-6 h"),
        ("> 3 d dry, sunny, pavement > 5 C", (x.since == "> 3 d") & x.day & (x.pave_obs > 5)),
        ("> 3 d dry, night, pavement < -5 C", (x.since == "> 3 d") & ~x.day & (x.pave_obs < -5)),
    ):
        t = x[m].groupby("net").code.value_counts(normalize=True).rename("share").reset_index()
        tabs.append(t.assign(condition=label, hours=t.net.map(x[m].net.value_counts())))
    return pd.concat(tabs)


def harmonisation(fp):
    rows = []
    for (n, c), g in fp.set_index(["network", "code"]).iterrows():
        cls, group, kind = CODES[c]
        rows.append(
            dict(
                network=n,
                madis_code=CODE_NUM[c],
                original_code=c,
                harmonised_class=cls,
                evaluation_group=group,
                evidence=kind,
                network_semantics=SEMANTICS[n],
                usable_for_frozen=SEMANTICS[n] == "consistent" and group != "alert",
                usable_for_ice=False,
                usable_for_wet_vs_dry=SEMANTICS[n] == "consistent" and group.startswith("bare"),
                hours=g.hours,
            )
        )
    t = pd.DataFrame(rows).astype({"madis_code": "Int64"})
    supported = {n: {CODES[c][0] for c in fp[fp.network == n].code} for n in ("VT", "NH")}
    gaps = [
        dict(
            network=n,
            original_code="(never reported)",
            harmonised_class=cls,
            evaluation_group="unsupported",
            evidence="none",
            network_semantics=SEMANTICS[n],
        )
        for n in ("VT", "NH")
        for cls in sorted({v[0] for v in CODES.values()} - supported[n])
    ]
    return pd.concat([t, pd.DataFrame(gaps)], ignore_index=True)


def history_table():
    winters = HIST | ev.WINTERS
    rows = []
    for w in winters:
        for sid in ev.SITES:
            p = ev.RAW / (f"hist_{sid}_{w}.csv" if w in HIST else f"rwis_{sid}_{w}.csv")
            if p.read_text().startswith("Sorry"):  # IEM: no archive for that period
                rows.append(dict(winter=w, site=sid, reports=0))
                continue
            d = pd.read_csv(p, low_memory=False)
            pave = (pd.to_numeric(d.tfs0, errors="coerce") - 32) / 1.8
            air = (pd.to_numeric(d.tmpf, errors="coerce") - 32) / 1.8
            grp = d.tfs0_text.map(lambda c: CODES.get(c, (None, None))[1])
            n = len(d)
            rows.append(
                dict(
                    winter=w,
                    site=sid,
                    reports=n,
                    pave_share=pave.notna().mean() if n else np.nan,
                    state_share=d.tfs0_text.notna().mean() if n else np.nan,
                    codes="; ".join(sorted(d.tfs0_text.dropna().unique())),
                    unmapped="; ".join(sorted(set(d.tfs0_text.dropna()) - set(CODES))),
                    dry=(grp == "bare_dry").sum() / grp.notna().sum()
                    if grp.notna().any()
                    else np.nan,
                    frozen=(grp == "frozen").sum() / grp.notna().sum()
                    if grp.notna().any()
                    else np.nan,
                    frozen_above_3c=((grp == "frozen") & (pave > 3)).sum()
                    / max((grp == "frozen").sum(), 1),
                    pave_minus_air_median=(pave - air).median(),
                )
            )
    return pd.DataFrame(rows)


def holdout_candidates():
    """Online stations never downloaded in 10C.4C/D. Metadata only: no observations are read."""
    used = pd.read_csv(ev.OUT / "sites.csv")
    rows = []
    for n in ("VT", "NH", "MA"):
        for f in pd.read_json(ev.RAW / f"net_{n}_RWIS.json").features:
            p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
            if p["sid"] in ev.SITES or not p["online"]:
                continue
            km = 6371 * np.hypot(
                np.radians(used.lat - lat), np.radians(used.lon - lon) * np.cos(np.radians(lat))
            )
            rows.append(
                dict(
                    network=n,
                    site=p["sid"],
                    name=p["sname"].strip(),
                    lat=lat,
                    lon=lon,
                    elevation_m=p["elevation"],
                    archive_begin=p["archive_begin"],
                    nearest_used=used.site[km.idxmin()],
                    nearest_used_km=round(km.min(), 1),
                    state_codes=SEMANTICS[n],
                )
            )
    return pd.DataFrame(rows).sort_values(["network", "elevation_m"], ascending=[True, False])


def audit(_):
    OUT.mkdir(parents=True, exist_ok=True)
    d, h = raw_rwis(), hourly()
    qc = temperature_qc(d)
    qc.to_csv(OUT / "temperature_qc.csv", index=False)
    inventory(d, h, qc).to_csv(OUT / "station_inventory.csv", index=False)
    fp = fingerprints(h)
    fp.to_csv(OUT / "code_fingerprints.csv", index=False)
    matched(h).to_csv(OUT / "matched_conditions.csv", index=False)
    harmonisation(fp).to_csv(OUT / "harmonisation.csv", index=False)
    history_table().to_csv(OUT / "history.csv", index=False)
    holdout_candidates().to_csv(OUT / "holdout_candidates.csv", index=False)
    print("audit tables in", OUT)


# ---------------------------------------------------------------- errors and baselines

FORCINGS = ("era5", "gfs", "fc24", "obsair")
TEMP_BANDS = [-np.inf, -15, -10, -5, -2, 0, 2, 5, np.inf]
SNOW_12H_CM = 0.2  # precipitation baseline, fixed before looking at results
MIN_SITE_HOURS = 100


def storm_blocks(h):
    """Resampling blocks: a regional precipitation episode plus the dry spell after it.

    A block starts at the first precipitating hour (any site) after at least 24 dry hours.
    All sites share the blocks, so storms seen by several stations are resampled together.
    """
    r = h.groupby(["winter", "time_utc"]).precip.max().fillna(0).astype(bool).reset_index()
    out = []
    for w, g in r.groupby("winter"):
        wet_t = g.time_utc.where(g.precip).ffill().shift()
        dry_h = (g.time_utc - wet_t).dt.total_seconds() / 3600
        start = g.precip & (dry_h.isna() | (dry_h >= 24))
        out.append(g.assign(block=w + ":" + start.cumsum().astype(str)))
    return pd.concat(out)[["time_utc", "winter", "block"]]


def frame():
    """One row per site-hour: observations, factors, model and baseline predictions."""
    h = hourly()
    h = h.merge(storm_blocks(h), on=["time_utc", "winter"])
    j = pd.read_pickle(ev.OUT / "joined.pkl")
    j = j[j.scenario.isin(["none", "plowed_3h"])]
    j = j.assign(
        key=j.forcing.astype(str) + np.where(j.scenario == "none", "", "_plowed3h"),
        frozen=j.condition.isin(ev.FROZEN_MODEL),
    )
    m = j.pivot_table(
        index=["time_utc", "site"],
        columns="key",
        values=["surface_temperature_c", "frozen"],
        aggfunc="first",
        observed=True,
    )
    m.columns = [
        f"{'temp' if v.startswith('surface') else 'frozen'}_model_{k}" for v, k in m.columns
    ]
    d = h.merge(m.reset_index(), on=["time_utc", "site"], how="left")
    for f in FORCINGS:
        air = d.air_obs if f == "obsair" else d[f"{'era5' if f == 'obsair' else f}_temperature_c"]
        snow = d[f"{'era5' if f == 'obsair' else f}_snowfall_cm"]
        d[f"temp_air_{f}"] = air
        d[f"frozen_air_{f}"] = (air <= 0).where(air.notna())
        snow12 = snow.groupby(d.site).transform(lambda s: s.rolling(12, min_periods=12).sum())
        d[f"frozen_precip_{f}"] = ((snow12 >= SNOW_12H_CM) & (air <= 0)).where(
            snow12.notna() & air.notna()
        )
    frozen_obs = d.group.map({"frozen": True, "bare_dry": False, "bare_liquid": False})
    # Persistence: the last valid observation at or before t - lag (rows are gap-free hourly).
    by = [d.site, d.winter]
    last_state = frozen_obs.groupby(by).ffill(limit=12)
    last_pave = d.pave_obs.groupby(by).ffill(limit=3)
    for lag in (1, 3, 24):
        d[f"frozen_persist_{lag}h"] = last_state.groupby(by).shift(lag)
        d[f"temp_persist_{lag}h"] = last_pave.groupby(by).shift(lag)
    d["obs_frozen"] = frozen_obs
    d["band"] = pd.cut(d.air_obs, TEMP_BANDS).astype(str)
    d["ptype"] = np.where(d.since == "precipitating", d.asos_type.fillna("unknown"), "none")
    d["surface_obs"] = d.group.fillna("unknown")
    d["ground_snow"] = np.where(d.era5_snow_depth_cm >= 2.5, "snow on ground", "bare ground")
    d["maintenance"] = np.select(
        [d.net.ne("NH"), d.code.astype(str).str.contains("chemically")],
        ["not reported (VT, MA)", "chemical flag (NH)"],
        "no chemical flag (NH)",
    )
    return d


def suff(pred, obs, kind):
    if kind == "temp":
        e = (pred - obs).to_numpy(float)
        return np.c_[np.ones_like(e), np.abs(e), e, e**2]
    p, o = pred.astype(bool).to_numpy(), obs.astype(bool).to_numpy()
    return np.c_[p & o, p & ~o, ~p & o, ~p & ~o].astype(float)


def metrics(s, kind):
    with np.errstate(invalid="ignore", divide="ignore"):
        if kind == "temp":
            n = s[..., 0]
            return dict(n=n, mae=s[..., 1] / n, bias=s[..., 2] / n, rmse=np.sqrt(s[..., 3] / n))
        tp, fp, fn, tn = (s[..., i] for i in range(4))
        prec, rec, spec = tp / (tp + fp), tp / (tp + fn), tn / (tn + fp)
        return dict(
            n=tp + fp + fn + tn,
            obs_rate=(tp + fn) / (tp + fp + fn + tn),
            pred_rate=(tp + fp) / (tp + fp + fn + tn),
            precision=prec,
            recall=rec,
            f1=2 * tp / (2 * tp + fp + fn),
            balanced_accuracy=(rec + spec) / 2,
        )


class Boot:
    """Storm-block bootstrap shared by every table, so intervals are comparable."""

    def __init__(self, blocks, sites, n, seed=0):
        self.blocks = pd.Index(sorted(blocks))
        self.sites = pd.Index(sorted(sites))
        rng = np.random.default_rng(seed)
        self.w = rng.multinomial(
            len(self.blocks), np.full(len(self.blocks), 1 / len(self.blocks)), n
        )

    def __call__(self, g, pred, obs, kind):
        ok = g[pred].notna() & g[obs].notna()
        g = g[ok]
        if g.empty:
            return {}
        s = suff(g[pred], g[obs], kind)
        bi = self.blocks.get_indexer(g.block)
        si = self.sites.get_indexer(g.site)
        k = s.shape[1]
        sb = np.zeros((len(self.blocks), len(self.sites), k))
        np.add.at(sb, (bi, si), s)
        point, boot = (
            metrics(sb.sum((0, 1)), kind),
            metrics(np.einsum("rb,bk->rk", self.w, sb.sum(1)), kind),
        )
        site_s = sb.sum(0)
        enough = site_s[:, 0] + (site_s[:, 1:].sum(1) if kind != "temp" else 0) >= MIN_SITE_HOURS
        macro = metrics(site_s[enough], kind)
        macro_boot = metrics(np.einsum("rb,bsk->rsk", self.w, sb[:, enough]), kind)
        out = dict(n=int(point["n"]), sites=int(enough.sum()), blocks=int(np.unique(bi).size))
        for m, v in point.items():
            if m == "n":
                continue
            lo, hi = np.nanpercentile(boot[m], [2.5, 97.5])
            out |= {m: float(v), f"{m}_lo": lo, f"{m}_hi": hi}
            if m in ("mae", "bias", "f1", "balanced_accuracy", "precision", "recall"):
                mb = np.nanmean(macro_boot[m], axis=1)
                out |= {f"{m}_macro": float(np.nanmean(macro[m]))}
                out |= dict(
                    zip((f"{m}_macro_lo", f"{m}_macro_hi"), np.nanpercentile(mb, [2.5, 97.5]))
                )
        return out


FACTORS = (
    "network",
    "site",
    "winter",
    "day",
    "band",
    "ptype",
    "since",
    "surface_obs",
    "ground_snow",
    "maintenance",
)


def decompose(d, boot, kind, method, mask):
    pred, obs = f"{kind}_{method}", "pave_obs" if kind == "temp" else "obs_frozen"
    rows = [dict(factor="all", level="all") | boot(d[mask], pred, obs, kind)]
    for f in FACTORS:
        col = "net" if f == "network" else f
        for lv, g in d[mask].groupby(col, observed=True):
            rows.append(dict(factor=f, level=str(lv)) | boot(g, pred, obs, kind))
    return pd.DataFrame(rows).assign(method=method)


def baselines(d, boot, kind, mask):
    methods = [f"model_{f}" for f in FORCINGS] + ["model_era5_plowed3h"]
    methods += [f"air_{f}" for f in FORCINGS] + [f"persist_{lag}h" for lag in (1, 3, 24)]
    if kind == "frozen":
        methods += [f"precip_{f}" for f in FORCINGS]
    obs = "pave_obs" if kind == "temp" else "obs_frozen"
    cols = [f"{kind}_{m}" for m in methods]
    common = mask & d[cols + [obs]].notna().all(axis=1)
    rows = []
    for m in methods:
        own = mask & d[[f"{kind}_{m}", obs]].notna().all(axis=1)
        rows.append(
            dict(method=m, coverage=own.sum() / (mask & d[obs].notna()).sum())
            | boot(d[common], f"{kind}_{m}", obs, kind)
        )
    full = d.loc[mask, obs].dropna()
    return pd.DataFrame(rows).assign(
        common_cohort_hours=int(common.sum()),
        all_target_hours=len(full),
        all_target_mean=full.astype(float).mean(),
    )


def attribution(d):
    """Where the ERA5 model's frozen false alarms and misses fall (Vermont)."""
    x = d[(d.net == "VT") & d.obs_frozen.notna() & d.frozen_model_era5.notna()].copy()
    p, o = x.frozen_model_era5.astype(bool), x.obs_frozen.astype(bool)
    x["outcome"] = np.select(
        [p & o, p & ~o, ~p & o], ["hit", "false alarm", "miss"], "correct bare"
    )
    j = pd.read_pickle(ev.OUT / "joined.pkl")
    j = j[(j.forcing == "era5") & (j.scenario == "none")][["time_utc", "site", "condition"]]
    x = x.merge(j, on=["time_utc", "site"], how="left")
    rows = []
    for f in ("since", "day", "code", "condition", "band", "ground_snow"):
        t = x.groupby(["outcome", f], observed=True).size().rename("hours").reset_index()
        t["share_of_outcome"] = t.hours / t.groupby("outcome").hours.transform("sum")
        rows.append(t.rename(columns={f: "level"}).assign(factor=f))
    return pd.concat(rows)


def ambiguity(d, boot):
    """Frozen metrics for ERA5 under alternative readings of ambiguous codes."""
    rows = []
    vt = d.net == "VT"
    for label, obs in (
        ("watch excluded (primary)", d.obs_frozen),
        ("watch counted as frozen", d.obs_frozen.where(d.group != "alert", True)),
        ("watch counted as bare", d.obs_frozen.where(d.group != "alert", False)),
        ("slush counted as bare", d.obs_frozen.where(d.code != "Slush", False)),
    ):
        g = d[vt].assign(target=obs[vt])
        rows.append(
            dict(network="VT", reading=label) | boot(g, "frozen_model_era5", "target", "frozen")
        )
    g = d[d.net == "NH"]
    rows.append(
        dict(network="NH", reading="as reported (codes unverified)")
        | boot(g, "frozen_model_era5", "obs_frozen", "frozen")
    )
    return pd.DataFrame(rows)


def confusion(d):
    j = pd.read_pickle(ev.OUT / "joined.pkl")
    j = j[(j.forcing == "era5") & (j.scenario == "none")][["time_utc", "site", "condition"]]
    x = d[d.code.notna()].merge(j, on=["time_utc", "site"])
    t = x.groupby(["net", "code", "condition"], observed=True).size().rename("hours").reset_index()
    return t.pivot_table(index=["net", "code"], columns="condition", values="hours", fill_value=0)


def errors(a):
    OUT.mkdir(parents=True, exist_ok=True)
    d = frame()
    boot = Boot(d.block.unique(), d.site.unique(), a.boot)
    temp = d.pave_obs.notna()
    vt = (d.net == "VT") & d.obs_frozen.notna()
    nh = (d.net == "NH") & d.obs_frozen.notna()
    t = pd.concat([decompose(d, boot, "temp", f"model_{f}", temp) for f in FORCINGS])
    t.to_csv(OUT / "errors_temperature.csv", index=False)
    c = pd.concat(
        [
            decompose(d, boot, "frozen", f"model_{f}", vt).assign(network_scope="VT")
            for f in FORCINGS
        ]
        + [decompose(d, boot, "frozen", "model_era5", nh).assign(network_scope="NH (unverified)")]
    )
    c.to_csv(OUT / "errors_frozen.csv", index=False)
    baselines(d, boot, "temp", temp).to_csv(OUT / "baselines_temperature.csv", index=False)
    pd.concat(
        [baselines(d, boot, "temp", temp & (d.day == v)).assign(day=v) for v in (False, True)]
    ).to_csv(OUT / "baselines_temperature_daynight.csv", index=False)
    baselines(d, boot, "frozen", vt).to_csv(OUT / "baselines_frozen.csv", index=False)
    attribution(d).to_csv(OUT / "attribution.csv", index=False)
    ambiguity(d, boot).to_csv(OUT / "ambiguity.csv", index=False)
    confusion(d).to_csv(OUT / "confusion_era5.csv")
    blk = d.groupby("block").agg(start=("time_utc", "min"), end=("time_utc", "max"))
    blk.to_csv(OUT / "blocks.csv")
    iid = []
    for m, kind, mask in (("model_era5", "temp", temp), ("model_era5", "frozen", vt)):
        g = d[mask & d[f"{kind}_{m}"].notna()]
        if kind == "temp":
            e = (g.temp_model_era5 - g.pave_obs).abs()
            iid.append(dict(metric="mae", iid_half=1.96 * e.std() / np.sqrt(len(e))))
        else:
            p = g[g.frozen_model_era5.astype(bool)].obs_frozen.astype(float)
            iid.append(dict(metric="precision", iid_half=1.96 * p.std() / np.sqrt(len(p))))
    pd.DataFrame(iid).to_csv(OUT / "iid_halfwidths.csv", index=False)
    print(f"{len(blk)} storm blocks; tables in {OUT}")


# ---------------------------------------------------------------- figures

INK, GRID, MUTED = "#1f2328", "#d0d7de", "#8c959f"
CODE_COLOR = {
    "Dry": "#d9d4c7",
    "Moist": "#a9cdf0",
    "Wet": "#5b9bd9",
    "Moist and chemically treated": "#2f6fb3",
    "Wet and chemically treated": "#1d4f86",
    "Slush": "#3aa99f",
    "Snow": "#3aa99f",
    "Frost": "#e07b6a",
    "Ice": "#c0392b",
    "Snow/Ice Warning": "#8e44ad",
    "Snow/Ice Watch": "#f2c14e",
}
FAMILY = {"model": "#2a7fde", "air": MUTED, "precip": "#1aa37a", "persist": "#ef6c2e"}


def _style(ax, axis="x"):
    ax.grid(axis=axis, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def plot_codes():
    h = hourly()
    x = h[h.code.notna() & h.net.isin(["VT", "NH"])].copy()
    x["band"] = pd.cut(x.air_obs, [-30, -10, -5, -2, 0, 2, 5, 25])
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.2), gridspec_kw={"width_ratios": [1, 1.3]})
    for n, ls in (("VT", "-"), ("NH", "--")):
        g = x[x.net == n].groupby("band", observed=True).group
        a1.plot(
            range(7),
            g.apply(lambda s: (s == "frozen").mean()).to_numpy(),
            ls,
            color=INK,
            marker="o",
            ms=5,
            lw=1.6,
            label=f"{n}_RWIS",
        )
    a1.set_xticks(range(7), ["< −10", "−10…−5", "−5…−2", "−2…0", "0…2", "2…5", "> 5"], fontsize=8)
    a1.set_xlabel("RWIS air temperature (°C)")
    a1.set_ylabel("Share of hours with a frozen code")
    a1.set_title("Frozen codes against air temperature", loc="left", fontsize=10)
    a1.legend(frameon=False, fontsize=8, loc="center right", handlelength=3)
    a1.text(
        0.0,
        -0.3,
        "Frozen: snow, slush, frost, ice, snow/ice warning",
        transform=a1.transAxes,
        fontsize=7,
        color=MUTED,
    )
    _style(a1, "y")
    m = pd.read_csv(OUT / "matched_conditions.csv")
    conds = m.condition.unique()
    rows = [(c, n) for c in conds for n in ("VT", "NH")]
    for i, (c, n) in enumerate(rows):
        g = m[(m.condition == c) & (m.net == n)].set_index("code").share
        left = 0
        for code, col in CODE_COLOR.items():
            v = g.get(code, 0)
            if v:
                a2.barh(i, v, left=left, color=col, height=0.75, edgecolor="white", lw=0.5)
                left += v
    a2.set_yticks(
        range(len(rows)), [f"{n} · {c}".replace(" C", " °C") for c, n in rows], fontsize=8
    )
    a2.invert_yaxis()
    a2.set_xlim(0, 1)
    a2.set_xlabel("Share of hours")
    a2.set_title("Reported codes under the same conditions", loc="left", fontsize=10)
    used = [c for c in CODE_COLOR if c in set(m.code) and c != "Snow"]
    a2.legend(
        [plt.Rectangle((0, 0), 1, 1, fc=CODE_COLOR[c]) for c in used],
        [c.replace("chemically treated", "chem.") for c in used],
        frameon=False,
        fontsize=7,
        ncol=3,
        loc="upper center",
        bbox_to_anchor=(0.45, -0.17),
    )
    _style(a2)
    fig.tight_layout()
    fig.savefig(FIG / "code_plausibility.png", dpi=170)
    plt.close(fig)


def _forest(ax, t, metric, label):
    t = t.sort_values(metric, ascending=metric == "mae").reset_index(drop=True)
    for i, r in t.iterrows():
        col = FAMILY[r.method.split("_")[0]]
        ax.plot(
            [r[f"{metric}_lo"], r[f"{metric}_hi"]], [i, i], color=col, lw=2, solid_capstyle="round"
        )
        ax.plot(r[metric], i, "o", color=col, ms=6, mec="white", mew=1)
    names = t.method.str.replace("air_obsair", "air_observed").str.replace("obsair", "observed air")
    names = names.str.replace("_", " ")
    ax.set_yticks(range(len(t)), names.str.replace("plowed3h", "(plowed 3 h)"), fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel(label)
    _style(ax)


def plot_baselines():
    t = pd.read_csv(OUT / "baselines_temperature.csv")
    f = pd.read_csv(OUT / "baselines_frozen.csv")
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.6))
    _forest(axes[0], t, "mae", "Pavement temperature MAE (°C)")
    axes[0].set_title(
        f"Temperature, all networks ({t.common_cohort_hours[0]:,} h)", loc="left", fontsize=10
    )
    _forest(axes[1], f, "balanced_accuracy", "Balanced accuracy")
    axes[1].set_title(
        f"Frozen vs bare, Vermont ({f.common_cohort_hours[0]:,} h)", loc="left", fontsize=10
    )
    _forest(axes[2], f, "f1", "F1 (frozen)")
    axes[2].set_title("Frozen vs bare, Vermont", loc="left", fontsize=10)
    handles = [plt.Line2D([], [], color=c, marker="o", lw=2) for c in FAMILY.values()]
    fig.legend(
        handles,
        ["surface model", "air temperature", "precipitation rule", "persistence"],
        loc="lower center",
        ncol=4,
        frameon=False,
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(FIG / "baselines.png", dpi=170)
    plt.close(fig)


def plot_decomposition():
    t = pd.read_csv(OUT / "errors_temperature.csv")
    t = t[t.method == "model_era5"]
    c = pd.read_csv(OUT / "errors_frozen.csv")
    c = c[(c.method == "model_era5") & (c.network_scope == "VT")]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.2))
    rows = [("day", "False", "night"), ("day", "True", "day")]
    bands = [
        "(-inf, -15.0]",
        "(-15.0, -10.0]",
        "(-10.0, -5.0]",
        "(-5.0, -2.0]",
        "(-2.0, 0.0]",
        "(0.0, 2.0]",
        "(2.0, 5.0]",
        "(5.0, inf]",
    ]
    names = ["< −15", "−15…−10", "−10…−5", "−5…−2", "−2…0", "0…2", "2…5", "> 5"]
    rows += [("band", b, f"air {n} °C") for b, n in zip(bands, names)]
    for i, (f, lv, lab) in enumerate(rows):
        r = t[(t.factor == f) & (t.level == lv)].iloc[0]
        a1.plot([r.bias_lo, r.bias_hi], [i, i], color=FAMILY["model"], lw=2)
        a1.plot(r.bias, i, "o", color=FAMILY["model"], ms=6, mec="white")
        a1.plot(r.mae, i, "s", color=INK, ms=4)
    a1.axvline(0, color=INK, lw=0.6)
    a1.set_yticks(range(len(rows)), [lab for *_, lab in rows], fontsize=8)
    a1.invert_yaxis()
    a1.set_xlabel("Pavement temperature error, model − RWIS (°C)")
    a1.set_title("ERA5 surface model: bias (dot, 95% CI) and MAE (square)", loc="left", fontsize=10)
    _style(a1)
    order = ["precipitating", "1-6 h", "6-24 h", "1-3 d", "> 3 d"]
    s = c[c.factor == "since"].set_index("level").loc[order]
    x = np.arange(len(order))
    for m, col, off in (("precision", FAMILY["model"], -0.12), ("recall", FAMILY["persist"], 0.12)):
        a2.errorbar(
            x + off,
            s[m],
            yerr=[s[m] - s[f"{m}_lo"], s[f"{m}_hi"] - s[m]],
            fmt="o",
            color=col,
            ms=6,
            capsize=0,
            lw=2,
            label=m,
        )
    a2.plot(x, s.obs_rate, "s", color=INK, ms=4, label="observed frozen rate")
    a2.set_xticks(x, order, fontsize=8)
    a2.set_ylim(0, 1)
    a2.set_xlabel("Time since precipitation at the nearest airport")
    a2.set_title("Vermont frozen detection by time since precipitation", loc="left", fontsize=10)
    a2.legend(frameon=False, fontsize=8)
    _style(a2, "y")
    fig.tight_layout()
    fig.savefig(FIG / "error_decomposition.png", dpi=170)
    plt.close(fig)


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    plot_codes()
    plot_baselines()
    plot_decomposition()
    print("figures in", FIG)


COMMANDS = {
    "history": fetch_history,
    "audit": audit,
    "errors": errors,
    "plots": plots,
}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("command", choices=COMMANDS)
    p.add_argument("--boot", type=int, default=1000)
    a = p.parse_args()
    COMMANDS[a.command](a)
