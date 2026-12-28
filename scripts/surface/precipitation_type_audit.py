"""Precipitation-type audit before Phase 10C.5D. Audit only: nothing here changes the app.

    fetch     Open-Meteo ERA5, GFS history and 24 h GFS forecast at the ASOS points
    fetch-explicit, explicit
              explicit model types (HRRR CFRZR, ECMWF IFS ptype, NBM type probabilities)
    audit     truth classes, provider types against our rain/snow split, error sources
    surface   10C.4C surface model on freezing-rain days with three phase sources
    plots     figures

Truth is the present weather of routine ASOS METARs (IEM), already fetched in 10C.4C.
Provider data at the RWIS cells comes from the 10C.4C cache; at the ASOS points it is new.
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from slopeaware.research import observations
from slopeaware.surface import reconstruction as rc
from slopeaware.weather import sources as src

ROOT = Path(__file__).resolve().parents[2]

RAW = ROOT / "data/raw/precipitation_type_audit"
OUT = ROOT / "data/experiments/precipitation_type_audit"
FIG = ROOT / "docs/figures/precipitation_type_audit"
PRODUCTS = tuple(observations.OM)  # era5, gfs, fc24
LABEL = {"era5": "ERA5", "gfs": "GFS/HRRR history", "fc24": "GFS/HRRR 24 h forecast"}
WET_MM = 0.1  # provider hour counted as precipitating
ASOS = sorted(set(observations.ASOS_NET) | {a for *_, a in observations.SITES.values()})
CLASSES = ["freezing_rain", "ice_pellets", "rain_snow", "snow", "rain", "unknown", "none"]
N_BOOT = 2000


def fetch(_):
    meta = observations.stations()
    RAW.mkdir(parents=True, exist_ok=True)
    for sid in ASOS:
        for w in observations.WINTERS:
            for kind in PRODUCTS:
                url, model, suffix = observations.OM[kind]
                a, b = observations.period(w, 4)
                hourly = ",".join(v + suffix for v in src.OM_HOURLY.split(","))
                q = src.open_meteo_params([meta[sid]["lat"]], [meta[sid]["lon"]], models=model)
                q |= {"hourly": hourly, "start_date": f"{a:%Y-%m-%d}", "end_date": f"{b:%Y-%m-%d}"}
                observations.get(url, q, RAW / f"om_{kind}_{sid}_{w}.json")


# Explicit types served by the Open-Meteo historical-forecast API (not used by the app).
EXPLICIT = {
    "hrrr": (
        "ncep_hrrr_conus",
        "temperature_2m,precipitation,rain,showers,snowfall,weather_code,categorical_freezing_rain",
    ),
    "ifs": ("ecmwf_ifs025", "temperature_2m,precipitation,precipitation_type"),
    "nbm": (
        "ncep_nbm_conus",
        "temperature_2m,precipitation,freezing_rain_probability,ice_pellets_probability,"
        "snowfall_probability,rain_probability",
    ),
}
EXPLICIT_LABEL = {
    "hrrr": "HRRR categorical freezing rain",
    "ifs": "ECMWF IFS precipitation type",
    "nbm": "NBM most likely type",
}
# ECMWF code table 4.201 as used for ptype.
IFS_TYPE = {
    0: "none",
    1: "rain",
    3: "freezing_rain",
    5: "snow",
    6: "snow",
    7: "rain_snow",
    8: "ice_pellets",
    12: "freezing_rain",
}
NBM_TYPE = {
    "freezing_rain_probability": "freezing_rain",
    "ice_pellets_probability": "ice_pellets",
    "snowfall_probability": "snow",
    "rain_probability": "rain",
}


def fetch_explicit(_):
    meta = observations.stations()
    url = observations.OM["gfs"][0]
    for sid in ASOS:
        for w in observations.WINTERS:
            a, b = observations.period(w, 4)
            for kind, (model, hourly) in EXPLICIT.items():
                q = src.open_meteo_params([meta[sid]["lat"]], [meta[sid]["lon"]], models=model)
                q |= {"hourly": hourly, "start_date": f"{a:%Y-%m-%d}", "end_date": f"{b:%Y-%m-%d}"}
                observations.get(url, q, RAW / f"om_{kind}_{sid}_{w}.json")


def explicit_frame(kind, sid, w):
    body = json.loads((RAW / f"om_{kind}_{sid}_{w}.json").read_text())
    h = dict(body["hourly"])
    idx = pd.DatetimeIndex(pd.to_datetime(h.pop("time"))).tz_localize("UTC")
    d = pd.DataFrame({k: pd.to_numeric(pd.Series(v), errors="coerce") for k, v in h.items()})
    d.index = idx
    wet = d.precipitation >= WET_MM
    if kind == "hrrr":
        f = src.parse_open_meteo(body, "hrrr", "", reanalysis=True)
        df = f[["temperature_c", "precipitation_mm", "rain_mm", "snowfall_cm"]].assign(
            source="open_meteo"
        )
        snow, rain = rc.components(df)
        split = pd.Series(np.where(snow.to_numpy() >= rain.to_numpy(), "snow", "rain"), idx)
        typ = split.where(d.categorical_freezing_rain < 1, "freezing_rain")
    elif kind == "ifs":
        typ = d.precipitation_type.map(IFS_TYPE).fillna("unknown")
    else:
        p = d[list(NBM_TYPE)]
        typ = p.idxmax(axis=1).map(NBM_TYPE).where(p.notna().all(axis=1), "unknown")
    typ = typ.where(wet, "none").where(d.precipitation.notna(), "unknown")
    return pd.DataFrame({"air": d.temperature_2m, "precip": d.precipitation, "type": typ})


PHASE = {"freezing_rain": "liquid", "rain": "liquid", "snow": "solid", "ice_pellets": "solid"}


def explicit(_):
    """Score explicit provider types against ASOS at the ASOS point."""
    rows = []
    for st in ASOS:
        for w in observations.WINTERS:
            t = asos(st, w)
            for kind in EXPLICIT:
                t = t.join(explicit_frame(kind, st, w).add_prefix(f"{kind}:"))
            rows.append(t)
    t = pd.concat(rows).rename_axis("time_utc").reset_index()
    t["day"] = t.time_utc.dt.floor("D")
    known = t[t.truth.isin(["freezing_rain", "snow", "rain", "none"])]
    obs = (known.truth == "freezing_rain").to_numpy()
    det, ph, fzr, mix = [], [], [], []
    for kind in EXPLICIT:
        c = f"{kind}:"
        ok = known[f"{c}type"] != "unknown"
        k, o = known[ok], obs[ok.to_numpy()]
        for name, pred in (
            ("explicit type", k[f"{c}type"] == "freezing_rain"),
            (
                "liquid at air ≤ 0 °C",
                k[f"{c}type"].isin(["rain", "freezing_rain"]) & (k[f"{c}air"] <= 0),
            ),
        ):
            p = pred.to_numpy()
            tp, fp, fn = (o & p).sum(), (~o & p).sum(), (o & ~p).sum()
            det.append(
                dict(
                    product=kind,
                    method=name,
                    obs=int(o.sum()),
                    pred=int(p.sum()),
                    tp=int(tp),
                    pod=tp / max(tp + fn, 1),
                    far=fp / max(tp + fp, 1),
                    csi=tp / max(tp + fp + fn, 1),
                )
            )
        g = t[t.truth.isin(["freezing_rain", "snow", "rain"]) & t[f"{c}type"].isin(PHASE)]
        want = np.where(g.truth == "snow", "solid", "liquid")
        hit = (g[f"{c}type"].map(PHASE) == want).to_numpy(float)
        share, lo, hi = boot_share(hit, g.day)
        ph.append(dict(product=kind, hours=len(g), phase_correct=share, lo=lo, hi=hi))
        for cls in ("freezing_rain", "rain", "snow"):
            h = g[g.truth == cls]
            s, lo, hi = boot_share((h[f"{c}type"] == cls).to_numpy(float), h.day)
            ph.append(dict(product=kind, truth=cls, hours=len(h), type_named=s, lo=lo, hi=hi))
        fz = t[t.truth == "freezing_rain"]
        mix.append(
            fz[f"{c}type"]
            .value_counts()
            .rename_axis("type")
            .rename("hours")
            .reset_index()
            .assign(product=kind)
        )
        for hrs in (0, 1, 3):
            hit = n = 0
            for _, gg in t.groupby(["station", "winter"]):
                gg = gg.set_index("time_utc").sort_index()
                named = (gg[f"{c}type"] == "freezing_rain").astype(float)
                win = named.rolling(2 * hrs + 1, center=True, min_periods=1).max() > 0
                f = gg.truth == "freezing_rain"
                hit += int(win[f].sum())
                n += int(f.sum())
            fzr.append(dict(product=kind, hours=hrs, fz=n, named=hit, named_share=hit / max(n, 1)))
    out = {
        "explicit_detection": pd.DataFrame(det),
        "explicit_phase": pd.DataFrame(ph),
        "explicit_tolerance": pd.DataFrame(fzr),
        "explicit_fzra_types": pd.concat(mix),
    }
    pd.set_option("display.width", 250)
    for k, v in out.items():
        v.to_csv(OUT / f"{k}.csv", index=False)
        print(k)
        print(v.round(3).to_string(index=False))


def truth_class(wx):
    """Present weather of one METAR to a class; freezing fog and mist are not precipitation."""
    tok = [t.lstrip("+-").removeprefix("VC") for t in wx.split()]
    has = lambda *p: any(any(x in t for x in p) for t in tok)  # noqa: E731
    if has("FZRA", "FZDZ"):
        return "freezing_rain"
    if has("PL"):
        return "ice_pellets"
    solid, liquid = has("SN", "SG"), has("RA", "DZ")
    if solid and liquid:
        return "rain_snow"
    if solid:
        return "snow"
    if liquid:
        return "rain"
    if has("UP"):
        return "unknown"
    return "none"


def old_class(wx):
    """The 10C.4C rule (substring FZ|PL first)."""
    if any(p in wx for p in ("FZ", "PL")):
        return "freezing"
    if any(p in wx for p in ("SN", "SG")):
        return "snow"
    return "rain" if any(p in wx for p in ("RA", "DZ")) else "none"


def asos(sid, w):
    d = pd.read_csv(observations.RAW / f"asos_{sid}_{w}.csv", low_memory=False)
    d["t"] = pd.to_datetime(d.valid).dt.tz_localize("UTC").dt.ceil("h")
    d = d.drop_duplicates("t", keep="last").set_index("t")
    wx = d.wxcodes.astype(object).fillna("").astype(str)
    a, b = (pd.Timestamp(x).tz_localize("UTC") for x in observations.period(w))
    keep = (d.index >= a) & (d.index < b)
    return pd.DataFrame(
        {
            "station": sid,
            "winter": w,
            "wx": wx,
            "truth": wx.map(truth_class),
            "old": wx.map(old_class),
            "fzfg": wx.str.contains("FZFG"),
            "asos_air": (pd.to_numeric(d.tmpf, errors="coerce") - 32) / 1.8,
            "asos_mm": pd.to_numeric(d.p01i, errors="coerce") * 25.4,
        },
        index=d.index,
    )[keep]


def provider(path, kind):
    body = json.loads(path.read_text())
    suffix = observations.OM[kind][2]
    body["hourly"] = {k.removesuffix(suffix): v for k, v in body["hourly"].items()}
    f = src.parse_open_meteo(body, kind, "", reanalysis=True)
    code = np.array([np.nan if v is None else v for v in body["hourly"]["weather_code"]], float)
    df = f[["temperature_c", "precipitation_mm", "rain_mm", "snowfall_cm"]].assign(
        source="era5" if kind == "era5" else "open_meteo", code=code
    )
    snow, rain = rc.components(df)
    return pd.DataFrame(
        {
            "air": df.temperature_c,
            "precip": df.precipitation_mm,
            "snow_w": snow,
            "rain": rain,
            "code": code,
            "om_type": [src.wmo_type(c) for c in code],
        },
        index=f.index,
    )


def delivered(p):
    """What the surface model receives: majority phase of the hour (10C.4C convention)."""
    return np.where(p.precip.isna(), "unknown", np.where(p.snow_w >= p.rain, "solid", "liquid"))


def table():
    """One row per ASOS station-hour with every provider at the ASOS point and, for the RWIS
    sites that use that ASOS, at the RWIS cell (first site in SITES order)."""
    site_of = {}
    for sid, (*_, a) in observations.SITES.items():
        site_of.setdefault(a, sid)
    rows = []
    for st in ASOS:
        for w in observations.WINTERS:
            t = asos(st, w)
            for kind in PRODUCTS:
                p = provider(RAW / f"om_{kind}_{st}_{w}.json", kind)
                p["delivered"] = delivered(p)
                t = t.join(p.add_prefix(f"{kind}:"))
                if st in site_of:
                    q = provider(observations.RAW / f"om_{kind}_{site_of[st]}_{w}.json", kind)
                    q["delivered"] = delivered(q)
                    t = t.join(q.add_prefix(f"{kind}@rwis:"))
            rows.append(t)
    t = pd.concat(rows).rename_axis("time_utc").reset_index()
    t["day"] = t.time_utc.dt.floor("D")
    return t


def ten_c_four_c(t):
    """Reproduce 10C.4C: site-hours (every RWIS site with its ASOS), RWIS cells, old classes."""
    out = []
    for sid, (*_, a) in observations.SITES.items():
        for w in observations.WINTERS:
            o = asos(a, w)
            for kind in PRODUCTS:
                q = provider(observations.RAW / f"om_{kind}_{sid}_{w}.json", kind)
                j = o.join(q)
                wet = (j.precip >= 0.25) & (j.old != "none")
                fz = wet & (j.old == "freezing")
                out.append(
                    dict(
                        site=sid,
                        winter=w,
                        product=kind,
                        site_hours=int((j.old == "freezing").sum()),
                        wet=int(fz.sum()),
                        solid=int((fz & (j.snow_w >= j.rain)).sum()),
                        fzra=int((fz & (j.truth == "freezing_rain")).sum()),
                        fzra_solid=int(
                            (fz & (j.truth == "freezing_rain") & (j.snow_w >= j.rain)).sum()
                        ),
                    )
                )
    d = pd.DataFrame(out)
    return d.groupby("product")[["site_hours", "wet", "solid", "fzra", "fzra_solid"]].sum()


def boot_share(hit, day, n=N_BOOT, seed=0):
    """Share and 95% interval, resampling whole days (station-days stay together)."""
    hit = np.asarray(hit, float)
    if not len(hit):
        return np.nan, np.nan, np.nan
    codes, lv = pd.factorize(np.asarray(day))
    s = np.bincount(codes, weights=hit, minlength=len(lv))
    c = np.bincount(codes, minlength=len(lv)).astype(float)
    w = np.random.default_rng(seed).multinomial(len(lv), np.full(len(lv), 1 / len(lv)), n)
    draws = (w @ s) / np.maximum(w @ c, 1)
    return s.sum() / c.sum(), *np.percentile(draws, [2.5, 97.5])


def phase_scores(t, where=""):
    """On ASOS hours with precipitation of a known type and a wet provider hour: does the surface
    model get liquid (rain, freezing rain) or solid (snow) water, and does the provider's own
    type name the class?"""
    rows = []
    for kind in PRODUCTS:
        c = f"{kind}{where}:"
        if f"{c}precip" not in t:
            continue
        g = t[t.truth.isin(["freezing_rain", "snow", "rain"]) & (t[f"{c}precip"] >= WET_MM)]
        for cls, want in (("freezing_rain", "liquid"), ("rain", "liquid"), ("snow", "solid")):
            h = g[g.truth == cls]
            ok = (h[f"{c}delivered"] == want).to_numpy()
            typ = {"freezing_rain": "freezing_rain", "rain": "rain", "snow": "snow"}[cls]
            named = (h[f"{c}om_type"] == typ).to_numpy()
            # Phase from the provider type (freezing rain and rain liquid, snow solid); our
            # split where the type is none.
            ty = h[f"{c}om_type"]
            t2 = np.where(ty.isin(["freezing_rain", "rain"]), "liquid", "solid")
            t2 = np.where(ty.isin(["none", "unknown"]), h[f"{c}delivered"], t2)
            with_type = t2 == want
            r = dict(product=kind, location="RWIS cell" if where else "ASOS point", truth=cls)
            r["hours"] = len(h)
            r["ours_correct"], r["ours_lo"], r["ours_hi"] = boot_share(ok, h.day)
            r["type_named"], r["named_lo"], r["named_hi"] = boot_share(named, h.day)
            r["with_type_correct"], r["wt_lo"], r["wt_hi"] = boot_share(with_type, h.day)
            r["air_below0"] = float((h[f"{c}air"] < 0).mean()) if len(h) else np.nan
            rows.append(r)
    return pd.DataFrame(rows)


def detection(t):
    """Freezing-rain detection by provider type over all ASOS hours with a known class."""
    rows = []
    known = t[t.truth != "unknown"]
    obs = (known.truth == "freezing_rain").to_numpy()
    for kind in PRODUCTS:
        for name, pred in (
            ("provider weather_code", known[f"{kind}:om_type"] == "freezing_rain"),
            (
                "liquid at air ≤ 0 °C (what the surface model would glaze)",
                (known[f"{kind}:delivered"] == "liquid")
                & (known[f"{kind}:precip"] >= WET_MM)
                & (known[f"{kind}:air"] <= 0),
            ),
        ):
            p = pred.to_numpy()
            tp, fp, fn = (obs & p).sum(), (~obs & p).sum(), (obs & ~p).sum()
            rows.append(
                dict(
                    product=kind,
                    method=name,
                    obs=int(obs.sum()),
                    pred=int(p.sum()),
                    tp=int(tp),
                    pod=tp / max(tp + fn, 1),
                    far=fp / max(tp + fp, 1),
                    csi=tp / max(tp + fp + fn, 1),
                )
            )
    return pd.DataFrame(rows)


def decompose(t):
    """Unique ASOS freezing-rain hours split by where the phase is lost (ASOS point)."""
    rows = []
    fz = t[t.truth == "freezing_rain"]
    for kind in PRODUCTS:
        c = f"{kind}:"
        wet = fz[f"{c}precip"] >= WET_MM
        sol = fz[f"{c}delivered"] == "solid"
        named = fz[f"{c}om_type"] == "freezing_rain"
        r = dict(product=kind, hours=len(fz))
        r["no_precip_in_provider"] = int((~wet).sum())
        r["wet_delivered_liquid"] = int((wet & ~sol).sum())
        r["wet_solid_type_says_freezing"] = int((wet & sol & named).sum())
        r["wet_solid_type_says_other"] = int((wet & sol & ~named).sum())
        r["air_above0_when_wet"] = int((wet & (fz[f"{c}air"] > 0)).sum())
        rows.append(r)
    return pd.DataFrame(rows)


def tolerance(t, hours=(0, 1, 2, 3)):
    """Freezing-rain hours where the provider is wet and liquid within +-h hours (same station)."""
    rows = []
    for kind in PRODUCTS:
        for h in hours:
            hit, n = 0, 0
            for (st, w), g in t.groupby(["station", "winter"]):
                g = g.set_index("time_utc").sort_index()
                liq = (g[f"{kind}:precip"] >= WET_MM) & (g[f"{kind}:delivered"] == "liquid")
                named = g[f"{kind}:om_type"] == "freezing_rain"
                win = liq.rolling(2 * h + 1, center=True, min_periods=1).max().astype(bool)
                win_n = named.rolling(2 * h + 1, center=True, min_periods=1).max().astype(bool)
                fz = g.truth == "freezing_rain"
                hit += int(win[fz].sum())
                n += int(fz.sum())
                rows.append(
                    dict(
                        product=kind,
                        hours=h,
                        station=st,
                        winter=w,
                        fz=int(fz.sum()),
                        liquid=int(win[fz].sum()),
                        named=int(win_n[fz].sum()),
                    )
                )
    d = pd.DataFrame(rows)
    return (
        d.groupby(["product", "hours"])[["fz", "liquid", "named"]]
        .sum()
        .assign(liquid_share=lambda x: x.liquid / x.fz, named_share=lambda x: x.named / x.fz)
    )


def overall(t):
    """Liquid-or-solid delivery over rain, snow and freezing-rain hours: our split against the
    provider type (paired, day-block bootstrap of the difference)."""
    rows = []
    for kind in PRODUCTS:
        c = f"{kind}:"
        g = t[t.truth.isin(["freezing_rain", "snow", "rain"]) & (t[f"{c}precip"] >= WET_MM)]
        want = np.where(g.truth == "snow", "solid", "liquid")
        ours = (g[f"{c}delivered"] == want).to_numpy(float)
        ty = g[f"{c}om_type"]
        t2 = np.where(ty.isin(["freezing_rain", "rain"]), "liquid", "solid")
        t2 = np.where(ty.isin(["none", "unknown"]), g[f"{c}delivered"], t2)
        typ = (t2 == want).astype(float)
        r = dict(product=kind, hours=len(g))
        r["ours"] = boot_share(ours, g.day)[0]
        r["provider_type"] = boot_share(typ, g.day)[0]
        r["diff"], r["diff_lo"], r["diff_hi"] = boot_share(typ - ours, g.day)
        r["type_none_share"] = float(ty.isin(["none", "unknown"]).mean())
        rows.append(r)
    return pd.DataFrame(rows)


def unknown_precip(t):
    """ASOS 'UP' hours: what the providers deliver and the air temperature."""
    u = t[t.truth == "unknown"]
    rows = []
    for kind in PRODUCTS:
        c = f"{kind}:"
        wet = u[f"{c}precip"] >= WET_MM
        rows.append(
            dict(
                product=kind,
                up_hours=len(u),
                wet=int(wet.sum()),
                liquid=int((wet & (u[f"{c}delivered"] == "liquid")).sum()),
                asos_air_below0=float((u.asos_air <= 0).mean()),
                liquid_at_asos_air_below0=int(
                    (wet & (u[f"{c}delivered"] == "liquid") & (u.asos_air <= 0)).sum()
                ),
            )
        )
    return pd.DataFrame(rows)


def audit(_):
    OUT.mkdir(parents=True, exist_ok=True)
    t = table()
    t.to_pickle(OUT / "hours.pkl")
    out = {}
    old = t[t.old == "freezing"]
    out["old_class_breakdown"] = (
        old.assign(fzfg_only=old.fzfg & (old.truth != "freezing_rain"))
        .groupby(["truth", "fzfg_only"])
        .size()
        .rename("asos_hours")
        .reset_index()
    )
    out["truth_counts"] = t.truth.value_counts().rename_axis("truth").rename("hours").reset_index()
    out["reproduce_10c4c"] = ten_c_four_c(t).reset_index()
    out["phase"] = pd.concat([phase_scores(t), phase_scores(t, "@rwis")])
    out["detection"] = detection(t)
    out["decompose"] = decompose(t)
    out["tolerance"] = tolerance(t).reset_index()
    out["overall"] = overall(t)
    out["unknown_precip"] = unknown_precip(t)
    fz = t[t.truth == "freezing_rain"]
    out["freezing_hours"] = fz[
        ["station", "winter", "time_utc", "wx", "asos_air"]
        + [f"{k}:{c}" for k in PRODUCTS for c in ("air", "precip", "rain", "snow_w", "code")]
    ]
    for k, v in out.items():
        v.to_csv(OUT / f"{k}.csv", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    for k in (
        "old_class_breakdown",
        "truth_counts",
        "reproduce_10c4c",
        "phase",
        "detection",
        "decompose",
        "tolerance",
        "overall",
        "unknown_precip",
    ):
        print(k)
        print(out[k].round(3).to_string(index=False))


VARIANTS = ("existing split", "provider type", "ASOS phase (oracle)")
FROZEN_SENSOR = ("ice", "snow", "snow_or_ice")


def rephase(df, by):
    """Move each hour's whole precipitation to liquid or solid where `by` names a phase."""
    df = df.copy()
    total = df.precipitation_mm
    liquid = by.isin(["freezing_rain", "rain"]).reindex(df.index, fill_value=False)
    solid = (by == "snow").reindex(df.index, fill_value=False)
    df.loc[liquid, "rain_mm"] = total[liquid]
    df.loc[liquid, "snowfall_cm"] = 0.0
    df.loc[solid, "rain_mm"] = 0.0
    df.loc[solid, "snowfall_cm"] = total[solid] * 0.7
    return df


def surface_task(args):
    sid, w, kind, h, days, code_type, truth = args
    base = observations.forcing_frame(h, kind)
    frames = {
        VARIANTS[0]: base,
        VARIANTS[1]: rephase(base, code_type),
        VARIANTS[2]: rephase(base, truth),
    }
    rows = []
    for name, df in frames.items():
        f = rc.forcing(df)
        for d in days:
            try:
                r = rc.run(
                    f, d - pd.Timedelta(hours=observations.HISTORY_H), d + pd.Timedelta(hours=24)
                )
            except ValueError:
                continue
            r = r[r.index > d][["condition", "ice_thickness_mm", "snow_depth_cm"]]
            rows.append(r.assign(site=sid, winter=w, product=kind, variant=name))
    return pd.concat(rows) if rows else None


def surface(_):
    """Surface model on every day with ASOS freezing rain (and the day after) with the phase
    from our split, from the provider's weather_code, or from the ASOS report."""
    from concurrent.futures import ProcessPoolExecutor

    hourly = pd.read_pickle(observations.TABLES / "hourly.pkl")
    tasks = []
    for (sid, w), h in hourly.groupby(["site", "winter"]):
        a = observations.SITES[sid][3]
        truth = asos(a, w).truth
        fz = truth[truth == "freezing_rain"].index.floor("D").unique()
        days = sorted(set(fz) | set(fz + pd.Timedelta(days=1)))
        if not days:
            continue
        for kind in PRODUCTS:
            p = provider(observations.RAW / f"om_{kind}_{sid}_{w}.json", kind)
            tasks.append((sid, w, kind, h.drop(columns=["site", "winter"]), days, p.om_type, truth))
    with ProcessPoolExecutor(7) as pool:
        out = pd.concat([x for x in pool.map(surface_task, tasks) if x is not None])
    out = out.rename_axis("time_utc").reset_index()
    out.to_pickle(OUT / "surface_variants.pkl")
    j = out.merge(
        hourly.reset_index()[["time_utc", "site", "winter", "state_obs"]],
        on=["time_utc", "site", "winter"],
        how="left",
    )
    tr = []
    for sid, (*_, a) in observations.SITES.items():
        for w in observations.WINTERS:
            tr.append(asos(a, w)[["truth"]].assign(site=sid, winter=w))
    tr = pd.concat(tr).rename_axis("time_utc").reset_index()
    j = j.merge(tr, on=["time_utc", "site", "winter"], how="left")
    j["model_frozen"] = ~j.condition.isin(["dry", "wet", "unknown"])
    j["model_ice"] = j.ice_thickness_mm > 0
    j["sensor_frozen"] = j.state_obs.isin(FROZEN_SENSOR)
    j["sensor_ice"] = j.state_obs == "ice"
    known = j.state_obs.notna() & (j.condition != "unknown")
    rows = []
    for (kind, var, sub), g in pd.concat(
        [
            j[known].assign(subset="all hours on freezing-rain days"),
            j[known & (j.truth == "freezing_rain")].assign(subset="freezing-rain hours"),
        ]
    ).groupby(["product", "variant", "subset"]):
        r = dict(product=kind, variant=var, subset=sub, hours=len(g))
        for m, o in (("frozen", "sensor_frozen"), ("ice", "sensor_ice")):
            p, q = g[f"model_{m}"], g[o]
            r[f"{m}_model_share"] = p.mean()
            r[f"{m}_sensor_share"] = q.mean()
            r[f"{m}_recall"] = (p & q).sum() / max(q.sum(), 1)
            r[f"{m}_precision"] = (p & q).sum() / max(p.sum(), 1)
        r["mean_ice_mm"] = g.ice_thickness_mm.mean()
        rows.append(r)
    res = pd.DataFrame(rows)
    piv = j[known].pivot_table(
        index=["product", "site", "winter", "time_utc"],
        columns="variant",
        values="condition",
        aggfunc="first",
    )
    changed = {
        (k, v): float((piv.loc[k][v] != piv.loc[k][VARIANTS[0]]).mean())
        for k in PRODUCTS
        for v in VARIANTS[1:]
    }
    res["condition_changed_vs_existing"] = [
        changed.get((r.product, r.variant), 0.0) for r in res.itertuples()
    ]
    res.to_csv(OUT / "surface_variants.csv", index=False)
    pd.set_option("display.width", 250)
    print(res.round(3).to_string(index=False))


INK, GRID, MUTED = "#1f2328", "#d0d7de", "#8c959f"


def _style(ax, grid="x"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(MUTED)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.6)
        ax.set_axisbelow(True)


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    names = [LABEL[k] for k in PRODUCTS]
    # 1. What the 10C.4C "freezing" site-hours were.
    r = pd.read_csv(OUT / "reproduce_10c4c.csv").set_index("product").loc[list(PRODUCTS)]
    parts = {
        "snow with freezing fog, delivered as snow (correct)": r.solid - r.fzra_solid,
        "snow with freezing fog, delivered as liquid": (r.wet - r.fzra) - (r.solid - r.fzra_solid),
        "freezing rain, delivered as snow (error)": r.fzra_solid,
        "freezing rain, delivered as liquid (correct)": r.fzra - r.fzra_solid,
    }
    colors = ["#b0a4ef", "#e2e0f5", "#f47230", "#257de0"]
    fig, ax = plt.subplots(figsize=(9, 2.8))
    left = np.zeros(len(r))
    for (lab, v), col in zip(parts.items(), colors):
        ax.barh(names, v, left=left, color=col, height=0.55, label=lab, edgecolor="white", lw=1.5)
        left += v.to_numpy()
    for i, (k, row) in enumerate(r.iterrows()):
        ax.text(
            left[i] + 4,
            i,
            f"reported {row.solid / row.wet:.0%} as snow; "
            f"real freezing rain {row.fzra_solid / row.fzra:.0%}",
            va="center",
            fontsize=7.5,
            color=INK,
        )
    ax.invert_yaxis()
    ax.set_xlim(0, left.max() * 1.6)
    ax.set_xlabel("10C.4C wet 'freezing' site-hours (RWIS cell, ASOS type)", fontsize=8)
    ax.legend(frameon=False, fontsize=7, loc="upper center", bbox_to_anchor=(0.45, -0.32), ncol=2)
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "reproduce_10c4c.png", dpi=160)
    plt.close(fig)
    # 2. Unique ASOS freezing-rain hours at the ASOS point, and the temporal tolerance.
    d = pd.read_csv(OUT / "decompose.csv").set_index("product").loc[list(PRODUCTS)]
    tol = pd.read_csv(OUT / "tolerance.csv")
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.2), gridspec_kw=dict(width_ratios=(1.4, 1)))
    parts = {
        "provider liquid (surface model can glaze)": d.wet_delivered_liquid,
        "provider wet but snow": d.wet_solid_type_says_other + d.wet_solid_type_says_freezing,
        "provider dry this hour": d.no_precip_in_provider,
    }
    left = np.zeros(len(d))
    for (lab, v), col in zip(parts.items(), ["#257de0", "#f47230", "#d9d9d9"]):
        axes[0].barh(
            names, v, left=left, color=col, height=0.55, label=lab, edgecolor="white", lw=1.5
        )
        left += v.to_numpy()
    axes[0].invert_yaxis()
    axes[0].set_xlabel(
        f"ASOS freezing-rain hours (n = {int(d.hours.iloc[0])}), provider at the ASOS point",
        fontsize=8,
    )
    axes[0].legend(
        frameon=False, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=3
    )
    _style(axes[0])
    pal = {"era5": "#257de0", "gfs": "#6a4ce2", "fc24": "#00b894"}
    for k in PRODUCTS:
        g = tol[tol["product"] == k]
        axes[1].plot(
            g.hours,
            g.liquid_share,
            marker="o",
            ms=4,
            color=pal[k],
            lw=1.6,
            label=f"{LABEL[k]}: liquid",
        )
        if g.named_share.max() > 0:
            axes[1].plot(
                g.hours,
                g.named_share,
                marker="s",
                ms=4,
                color=pal[k],
                lw=1.2,
                ls="--",
                label=f"{LABEL[k]}: weather_code says freezing rain",
            )
    axes[1].set_xlabel("Allowed timing offset (± hours)", fontsize=8)
    axes[1].set_ylabel("Share of ASOS freezing-rain hours", fontsize=8)
    axes[1].set_xticks([0, 1, 2, 3])
    axes[1].set_ylim(0, 1)
    axes[1].legend(frameon=False, fontsize=6.5, loc="lower right")
    _style(axes[1], "y")
    fig.tight_layout()
    fig.savefig(FIG / "freezing_rain_hours.png", dpi=160)
    plt.close(fig)
    # 3. Surface model with the three phase sources.
    v = pd.read_csv(OUT / "surface_variants.csv")
    v = v[v.subset == "all hours on freezing-rain days"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.0), sharey=True)
    y = np.arange(len(PRODUCTS))[::-1]
    marks = {VARIANTS[0]: ("o", INK), VARIANTS[1]: ("s", "#6a4ce2"), VARIANTS[2]: ("D", "#f47230")}
    for off, var in zip((0.18, 0, -0.18), VARIANTS):
        g = v[v.variant == var].set_index("product").loc[list(PRODUCTS)]
        mk, col = marks[var]
        axes[0].scatter(g.frozen_precision, y + off, marker=mk, color=col, s=28, label=var)
        axes[1].scatter(g.frozen_recall, y + off, marker=mk, color=col, s=28)
    axes[0].set_yticks(y, names, fontsize=8)
    axes[0].set_title("Frozen precision against RWIS sensors", fontsize=9, color=INK)
    axes[1].set_title("Frozen recall against RWIS sensors", fontsize=9, color=INK)
    for ax in axes:
        ax.set_xlim(0, 1)
        _style(ax)
    axes[0].legend(frameon=False, fontsize=7, loc="lower right")
    fig.suptitle(
        f"Surface model on freezing-rain days ({int(v.hours.iloc[0])} site-hours): "
        "phase from our split, the provider type, or the ASOS report",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(FIG / "surface_variants.png", dpi=160)
    plt.close(fig)
    # 4. Freezing-rain detection, performance diagram (success ratio = 1 - FAR).
    d = pd.concat(
        [
            pd.read_csv(OUT / "detection.csv").assign(
                label=lambda x: (
                    x["product"].map(LABEL)
                    + np.where(
                        x.method.str.startswith("provider"), ": weather_code", ": liquid ≤ 0 °C"
                    )
                )
            ),
            pd.read_csv(OUT / "explicit_detection.csv").assign(
                label=lambda x: np.where(
                    x.method == "explicit type",
                    x["product"].map(EXPLICIT_LABEL),
                    x["product"].map({"hrrr": "HRRR", "ifs": "ECMWF IFS", "nbm": "NBM"})
                    + ": liquid ≤ 0 °C",
                )
            ),
        ]
    )
    d = d[d.pred > 0]
    fig, ax = plt.subplots(figsize=(11, 4.6))
    sr, pod = np.meshgrid(np.linspace(0.01, 1, 200), np.linspace(0.01, 1, 200))
    csi = 1 / (1 / sr + 1 / pod - 1)
    cs = ax.contour(sr, pod, csi, levels=[0.1, 0.2, 0.3, 0.5], colors=GRID, linewidths=0.8)
    pos = [(0.55, 1 / (1 / c - 1 / 0.55 + 1)) for c in (0.1, 0.2, 0.3)]
    ax.clabel(cs, fmt="CSI %.1f", fontsize=7, manual=pos[:1] + [(0.5, 0.235), (0.5, 0.375)])
    d = d.assign(provider_type=d.method.isin(["explicit type", "provider weather_code"]))
    d = d.sort_values("pod", ascending=False).reset_index(drop=True)
    for flag, mk, col in ((True, "s", "#f47230"), (False, "o", "#257de0")):
        g = d[d.provider_type == flag]
        ax.scatter(
            1 - g.far,
            g.pod,
            marker=mk,
            color=col,
            s=36,
            zorder=3,
            label="provider type" if flag else "liquid at air ≤ 0 °C",
        )
    # Numbered points with a key: several products score almost the same.
    seen = []
    for n, r in enumerate(d.itertuples(), 1):
        close = sum(abs(1 - r.far - x) < 0.02 and abs(r.pod - y) < 0.03 for x, y in seen)
        seen.append((1 - r.far, r.pod))
        ax.annotate(
            str(n),
            (1 - r.far, r.pod),
            fontsize=7,
            color=INK,
            xytext=(6 + 12 * close, 3),
            textcoords="offset points",
        )
    key = "\n".join(
        f"{n}  {r.label}  (POD {r.pod:.2f}, FAR {r.far:.2f})"
        for n, r in enumerate(d.itertuples(), 1)
    )
    ax.text(1.03, 0.5, key, transform=ax.transAxes, fontsize=7, color=INK, va="center")
    ax.set_xlim(0, 0.6)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Success ratio (1 − false-alarm ratio)", fontsize=8)
    ax.set_ylabel("Probability of detection", fontsize=8)
    ax.set_title(
        f"ASOS freezing-rain hours (n = {int(d.obs.iloc[0])}), provider at the ASOS point",
        fontsize=9,
        color=INK,
    )
    ax.legend(frameon=False, fontsize=7, loc="upper right")
    _style(ax, None)
    fig.tight_layout()
    fig.savefig(FIG / "freezing_rain_detection.png", dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    for name in ("fetch", "audit", "surface", "plots"):
        sub.add_parser(name).set_defaults(fn=globals()[name])
    sub.add_parser("fetch-explicit").set_defaults(fn=fetch_explicit)
    sub.add_parser("explicit").set_defaults(fn=explicit)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
