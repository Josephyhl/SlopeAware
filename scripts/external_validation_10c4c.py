"""Phase 10C.4C: external validation against public winter road observations.

Level A compares the weather inputs (ERA5, the GFS model history used live, a 24 h forecast)
with RWIS and ASOS observations. Level B runs the unchanged surface reconstruction exactly as
the app does (dry start 72 h before each day) and compares it with RWIS pavement temperature
and sensor surface state. Level C has no public ground truth and is documented, not computed.

    fetch   download and cache raw public data (IEM RWIS/ASOS/COOP, Open-Meteo archives)
    match   hourly observation-forcing table per site
    surface surface reconstruction per site, forcing, scenario and day
    analyse metrics, confusion matrices, event tables
    plots   figures
"""

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import requests  # noqa: E402

from slopeaware.surface import reconstruction as rc  # noqa: E402
from slopeaware.weather import sources as src  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/external_10c4c"
OUT = ROOT / "data/experiments/external_validation_10c4c"
FIG = ROOT / "docs/figures/external_validation_10c4c"
UA = {"User-Agent": "SlopeAware/0.1 (winter road accessibility research prototype)"}
IEM = "https://mesonet.agron.iastate.edu"
OM = {
    "era5": ("https://archive-api.open-meteo.com/v1/archive", "era5_seamless", ""),
    "gfs": ("https://historical-forecast-api.open-meteo.com/v1/forecast", "gfs_seamless", ""),
    "fc24": (
        "https://previous-runs-api.open-meteo.com/v1/forecast",
        "gfs_seamless",
        "_previous_day1",
    ),
}
WINTERS = {"2024-25": ("2024-12-01", "2025-04-01"), "2025-26": ("2025-12-01", "2026-04-01")}
HISTORY_H = 72  # app: dry start 72 h before departure (pipeline.weather.HISTORY_H)
# RWIS sites: network, road, setting, nearest ASOS. Mountain passes and destination access first.
SITES = {
    "VT022": ("VT_RWIS", "VT 105, Jay", "mountain access", "EFK"),
    "VT023": ("VT_RWIS", "VT 11, Winhall", "mountain access", "RUT"),
    "VT014": ("VT_RWIS", "VT 9, Woodford", "mountain pass", "DDH"),
    "VT021": ("VT_RWIS", "VT 103, Mount Holly", "mountain access", "RUT"),
    "VT018": ("VT_RWIS", "US 2, Cabot", "rural upland", "MPV"),
    "VT001": ("VT_RWIS", "I-89, Brookfield", "highway summit", "MPV"),
    "VT026": ("VT_RWIS", "I-89, Waterbury", "valley highway", "MPV"),
    "NHFN1": ("NH_RWIS", "I-93, Franconia Notch", "mountain pass", "HIE"),
    "NHFNS": ("NH_RWIS", "I-93 S, Franconia Notch", "mountain pass", "HIE"),
    "NHLRV": ("NH_RWIS", "NH 112, Lost River", "mountain pass", "1P1"),
    "001NH": ("NH_RWIS", "I-93 Exit 33, Lincoln", "mountain access", "1P1"),
    "005NH": ("NH_RWIS", "US 3, Lancaster", "rural upland", "HIE"),
    "MA012": ("MA_RWIS", "US 20, Hancock", "upland highway", "PSF"),
    "MA013": ("MA_RWIS", "MA 2, French King Bridge", "bridge", "ORE"),
    "MA014": ("MA_RWIS", "I-91, Deerfield", "valley highway", "ORE"),
}
ASOS_NET = {"EFK": "VT", "RUT": "VT", "DDH": "VT", "MPV": "VT", "HIE": "NH", "1P1": "NH"}
ASOS_NET |= {"PSF": "MA", "ORE": "MA"}
RWIS_VARS = ("tmpf", "dwpf", "relh", "sknt", "tfs0", "tfs0_text", "tfs1", "tfs1_text", "subf")
STATE = {
    "Dry": "dry",
    "Moist": "liquid",
    "Wet": "liquid",
    "Trace Moisture": "liquid",
    "Damp": "liquid",
    "Standing Water": "liquid",
    "Moist and chemically treated": "treated",
    "Wet and chemically treated": "treated",
    "Chemically Wet": "treated",
    "Chemically Moist": "treated",
    "Snow/Ice Watch": "watch",
    "Ice Watch": "watch",
    "Snow Watch": "watch",
    "Frost": "ice",
    "Ice": "ice",
    "Ice Warning": "ice",
    "Black Ice": "ice",
    "Snow": "snow",
    "Snow Warning": "snow",
    "Slush": "snow",
    "Packed Snow": "snow",
    "Snow/Ice Warning": "snow_or_ice",
}
FROZEN_OBS = ("ice", "snow", "snow_or_ice")
FROZEN_MODEL = ("fresh_snow", "packed_snow", "ice", "slush", "mixed")


def get(url, params, path, kind="text"):
    if path.exists():
        return path.read_text()
    for attempt in range(4):
        r = requests.get(url, params=params, headers=UA, timeout=180)
        if r.status_code == 200:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(r.text)
            time.sleep(0.5)
            return r.text
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{url} {r.status_code} {r.text[:200]}")


def period(w, pad_days=0):
    a, b = (pd.Timestamp(x) for x in WINTERS[w])
    return a - pd.Timedelta(days=pad_days), b


def stations():
    """Station metadata from the IEM network tables (archive dates, coordinates, elevation)."""
    path = RAW / "stations.json"
    if path.exists():
        return json.loads(path.read_text())
    meta = {}
    for net in {n for n, *_ in SITES.values()} | {f"{s}_ASOS" for s in set(ASOS_NET.values())}:
        body = json.loads(get(f"{IEM}/geojson/network/{net}.geojson", {}, RAW / f"net_{net}.json"))
        for f in body["features"]:
            p = f["properties"]
            lon, lat = f["geometry"]["coordinates"]
            meta[p["sid"]] = dict(network=net, name=p["sname"], lat=lat, lon=lon, z=p["elevation"])
    path.write_text(json.dumps(meta))
    return meta


def fetch_rwis(sid, w):
    a, b = period(w, 4)
    q = {"network": SITES[sid][0], "stations": sid, "vars": RWIS_VARS, "what": "txt"}
    q |= {"delim": "comma", "tz": "UTC", "gis": "no"}
    for k, t in (("1", a), ("2", b)):
        q |= {f"year{k}": t.year, f"month{k}": t.month, f"day{k}": t.day}
        q |= {f"hour{k}": 0, f"minute{k}": 0}
    return get(f"{IEM}/cgi-bin/request/rwis.py", q, RAW / f"rwis_{sid}_{w}.csv")


def fetch_asos(sid, w):
    a, b = period(w, 4)
    q = {"station": sid, "data": ["tmpf", "p01i", "wxcodes", "sknt", "skyc1", "skyc2", "skyc3"]}
    q |= {"tz": "Etc/UTC", "format": "onlycomma", "latlon": "no", "missing": "empty"}
    q |= {"trace": "0.0001", "report_type": 3, "sts": f"{a:%Y-%m-%dT%H:%MZ}"}
    q |= {"ets": f"{b:%Y-%m-%dT%H:%MZ}"}
    return get(f"{IEM}/cgi-bin/request/asos.py", q, RAW / f"asos_{sid}_{w}.csv")


def fetch_om(kind, sid, w, meta):
    url, model, suffix = OM[kind]
    a, b = period(w, 4)
    hourly = ",".join(v + suffix for v in src.OM_HOURLY.split(","))
    q = src.open_meteo_params([meta[sid]["lat"]], [meta[sid]["lon"]], models=model)
    q |= {"hourly": hourly, "start_date": f"{a:%Y-%m-%d}", "end_date": f"{b:%Y-%m-%d}"}
    return get(url, q, RAW / f"om_{kind}_{sid}_{w}.json")


def coop_near(meta, sid, w):
    """Nearest COOP site within 30 km and 200 m elevation with snow depth on half the days."""
    net = SITES[sid][0][:2] + "_COOP"
    body = json.loads(get(f"{IEM}/geojson/network/{net}.geojson", {}, RAW / f"net_{net}.json"))
    s = meta[sid]
    cands = []
    for f in body["features"]:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        km = 111 * np.hypot(lat - s["lat"], (lon - s["lon"]) * np.cos(np.radians(lat)))
        if km < 30 and abs((p["elevation"] or 0) - s["z"]) < 200:
            cands.append((km, p["sid"], p["sname"], p["elevation"]))
    a, b = period(w)
    for km, cid, name, z in sorted(cands):
        rows = []
        for y in sorted({a.year, b.year}):
            q = {"station": cid, "network": net, "year": y}
            rows += json.loads(get(f"{IEM}/api/1/daily.json", q, RAW / f"coop_{cid}_{y}.json"))[
                "data"
            ]
        d = pd.DataFrame(rows)
        if d.empty:
            continue
        d["date"] = pd.to_datetime(d.date)
        d = d[(d.date >= a) & (d.date < b)]
        snowd = pd.to_numeric(d.snowd, errors="coerce")
        if snowd.notna().mean() > 0.5:
            return dict(coop=cid, coop_name=name, coop_km=round(km, 1), coop_z=z), d.assign(
                snowd_cm=snowd * 2.54, snow_cm=pd.to_numeric(d.snow, errors="coerce") * 2.54
            )[["date", "snowd_cm", "snow_cm"]]
    return None, None


def fetch(_):
    meta = stations()
    for w in WINTERS:
        for sid, (_, _, _, asos) in SITES.items():
            fetch_rwis(sid, w)
            fetch_asos(asos, w)
            for kind in OM:
                fetch_om(kind, sid, w, meta)
            coop_near(meta, sid, w)
        print(w, "fetched")


def rwis_hourly(sid, w):
    d = pd.read_csv(RAW / f"rwis_{sid}_{w}.csv", low_memory=False)
    d["t"] = pd.to_datetime(d.obtime).dt.tz_localize("UTC")
    d = d.sort_values("t")
    hours = pd.DataFrame({"t": pd.date_range(*period(w, 4), freq="h", tz="UTC")})
    m = pd.merge_asof(hours, d, on="t", direction="nearest", tolerance=pd.Timedelta(minutes=20))
    f2c = lambda x: (pd.to_numeric(x, errors="coerce") - 32) / 1.8  # noqa: E731
    out = pd.DataFrame(
        {
            "air_obs": f2c(m.tmpf),
            "dew_obs": f2c(m.dwpf),
            "wind_obs": pd.to_numeric(m.sknt, errors="coerce") * 0.514444,
            "pave_obs": f2c(m.tfs0),
            "pave2_obs": f2c(m.tfs1),
            "sub_obs": f2c(m.subf),
            "state_text": m.tfs0_text,
            "state2_text": m.tfs1_text,
        }
    ).set_index(m.t)
    out["state_obs"] = out.state_text.map(STATE)
    out["state2_obs"] = out.state2_text.map(STATE)
    return out


def asos_type(wx):
    """Present weather to a phase. Freezing fog (FZFG) is not precipitation (10C.5D fix: the
    10C.4C rule matched the substring FZ and counted -SN FZFG as freezing rain)."""
    tok = [t.lstrip("+-").removeprefix("VC") for t in wx.split()]

    def has(*p):
        return any(x in t for x in p for t in tok)

    if has("FZRA", "FZDZ"):
        return "freezing"
    if has("PL"):
        return "ice_pellets"
    if has("SN", "SG"):
        return "snow"
    return "rain" if has("RA", "DZ") else "none"


def one_site_per_airport(h):
    """Rows of the first RWIS site listed for each ASOS, so each airport hour counts once."""
    first = {}
    for sid, (*_, a) in SITES.items():
        first.setdefault(a, sid)
    return h[h.site.isin(first.values())]


def asos_hourly(sid, w):
    d = pd.read_csv(RAW / f"asos_{sid}_{w}.csv", low_memory=False)
    d["t"] = pd.to_datetime(d.valid).dt.tz_localize("UTC").dt.ceil("h")
    d = d.drop_duplicates("t", keep="last").set_index("t")
    wx = d.wxcodes.astype(object).fillna("").astype(str)
    ptype = wx.map(asos_type)
    sky = d[["skyc1", "skyc2", "skyc3"]].fillna("").astype(str).agg(" ".join, axis=1)
    return pd.DataFrame(
        {
            "asos_air": (pd.to_numeric(d.tmpf, errors="coerce") - 32) / 1.8,
            "asos_precip_mm": pd.to_numeric(d.p01i, errors="coerce") * 25.4,
            "asos_type": ptype,
            "asos_clear": ~sky.str.contains("BKN|OVC|VV"),
        },
        index=d.index,
    )


def om_hourly(kind, sid, w):
    body = json.loads((RAW / f"om_{kind}_{sid}_{w}.json").read_text())
    suffix = OM[kind][2]
    body["hourly"] = {k.removesuffix(suffix): v for k, v in body["hourly"].items()}
    f = src.parse_open_meteo(body, kind, "", reanalysis=True)
    f.index = f.index + pd.Timedelta(0)
    f.attrs["cell_z"] = body.get("elevation")
    return f


def match(_):
    meta = stations()
    OUT.mkdir(parents=True, exist_ok=True)
    tables, sites = [], []
    for sid, (net, road, setting, asos) in SITES.items():
        info = dict(site=sid, road=road, setting=setting, asos=asos) | meta[sid]
        for w in WINTERS:
            obs = rwis_hourly(sid, w).join(asos_hourly(asos, w))
            for kind in OM:
                f = om_hourly(kind, sid, w)
                info[f"{kind}_cell_z"] = f.attrs["cell_z"]
                cols = ["temperature_c", "precipitation_mm", "rain_mm", "snowfall_cm"]
                cols += ["snow_depth_cm", "wind_speed_mps", "cloud_cover_pct"]
                cols += ["shortwave_radiation_w_m2"]
                obs = obs.join(f[cols].add_prefix(f"{kind}_"))
            coop, daily = coop_near(meta, sid, w)
            info |= coop or {}
            if daily is not None:
                daily.assign(site=sid, winter=w).to_csv(OUT / f"coop_{sid}_{w}.csv", index=False)
            tables.append(obs.assign(site=sid, winter=w))
        info["asos_z"] = meta[asos]["z"]
        info["asos_km"] = round(
            111
            * np.hypot(
                meta[asos]["lat"] - info["lat"],
                (meta[asos]["lon"] - info["lon"]) * np.cos(np.radians(info["lat"])),
            ),
            1,
        )
        sites.append(info)
    pd.DataFrame(sites).to_csv(OUT / "sites.csv", index=False)
    hourly = pd.concat(tables).rename_axis("time_utc")
    hourly.to_pickle(OUT / "hourly.pkl")
    print("hourly rows", len(hourly), "sites", len(sites))


def forcing_frame(h, kind):
    """Model-format hourly rows. `obsair` swaps ERA5 air temperature for the RWIS observation."""
    base = "era5" if kind == "obsair" else kind
    df = pd.DataFrame(
        {
            "temperature_c": h[f"{base}_temperature_c"],
            "precipitation_mm": h[f"{base}_precipitation_mm"],
            "rain_mm": h[f"{base}_rain_mm"],
            "snowfall_cm": h[f"{base}_snowfall_cm"],
            "wind_speed_mps": h[f"{base}_wind_speed_mps"],
            "shortwave_radiation_w_m2": h[f"{base}_shortwave_radiation_w_m2"],
            "source": "era5" if base == "era5" else "open_meteo",
        }
    )
    if kind == "obsair":
        df["temperature_c"] = h.air_obs.interpolate(limit=2, limit_area="inside")
    return df


def surface_task(args):
    sid, w, kind, h = args
    f = rc.forcing(forcing_frame(h, kind))
    days = pd.date_range(*period(w), freq="D", tz="UTC", inclusive="left")
    rows = []
    for d in days:
        start, end = d - pd.Timedelta(hours=HISTORY_H), d + pd.Timedelta(hours=24)
        try:
            runs = rc.scenarios(f, start, end)
        except ValueError:
            continue
        for scen, fr in runs.items():
            fr = fr[fr.index > d]
            rows.append(fr.assign(site=sid, winter=w, forcing=kind, scenario=scen))
    out = pd.concat(rows)
    keep = ["surface_temperature_c", "snow_depth_cm", "ice_thickness_mm", "liquid_water_mm"]
    return out[keep + ["condition", "status", "site", "winter", "forcing", "scenario"]]


def surface(args):
    hourly = pd.read_pickle(OUT / "hourly.pkl")
    tasks = [
        (sid, w, kind, g.drop(columns=["site", "winter"]))
        for (sid, w), g in hourly.groupby(["site", "winter"])
        for kind in ("era5", "gfs", "fc24", "obsair")
    ]
    t = time.time()
    with ProcessPoolExecutor(args.workers) as pool:
        frames = list(pool.map(surface_task, tasks))
    out = pd.concat(frames).rename_axis("time_utc").reset_index()
    for c in ("condition", "status", "site", "winter", "forcing", "scenario"):
        out[c] = out[c].astype("category")
    out.to_pickle(OUT / "surface.pkl")
    print(f"surface rows {len(out)} in {time.time() - t:.0f} s")


# ---------------------------------------------------------------- analysis


def err(a, b):
    ok = a.notna() & b.notna()
    e = (a - b)[ok]
    return dict(
        n=int(ok.sum()),
        mae=e.abs().mean(),
        rmse=np.sqrt((e**2).mean()),
        bias=e.mean(),
        p95_abs=e.abs().quantile(0.95),
    )


def binary(pred, obs):
    ok = pred.notna() & obs.notna()
    p, o = pred[ok].astype(bool), obs[ok].astype(bool)
    tp, fp, fn = int((p & o).sum()), int((p & ~o).sum()), int((~p & o).sum())
    tn = int((~p & ~o).sum())
    prec = tp / (tp + fp) if tp + fp else np.nan
    rec = tp / (tp + fn) if tp + fn else np.nan
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else np.nan
    return dict(
        n=int(ok.sum()),
        obs_rate=o.mean(),
        pred_rate=p.mean(),
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=prec,
        recall=rec,
        f1=f1,
    )


def weather_level(h, sites):
    h = h.reset_index()
    z = sites.set_index("site")
    rows = []
    for kind in OM:
        for sid, g in h.groupby("site"):
            dz = z.loc[sid, f"{kind}_cell_z"] - z.loc[sid, "z"]
            r = err(g[f"{kind}_temperature_c"], g.air_obs)
            lapse = err(g[f"{kind}_temperature_c"] + 0.0065 * dz, g.air_obs)
            rows.append(
                dict(source=kind, site=sid, setting=z.loc[sid, "setting"], cell_minus_site_m=dz)
                | r
                | {"bias_lapse_adjusted": lapse["bias"], "mae_lapse_adjusted": lapse["mae"]}
            )
        r = err(h[f"{kind}_temperature_c"], h.air_obs)
        rows.append(dict(source=kind, site="all", setting="all") | r)
    air = pd.DataFrame(rows)

    # Precipitation occurrence and phase against the nearest ASOS (hour ending). Each airport
    # hour counts once: the provider cell is that of the first RWIS site using the airport.
    h = one_site_per_airport(h)
    rows, phase = [], []
    obs_wet = (h.asos_precip_mm >= 0.25) | h.asos_type.isin(
        ["snow", "rain", "freezing", "ice_pellets"]
    )
    obs_wet = obs_wet.where(h.asos_precip_mm.notna() | (h.asos_type != "none"))
    for kind in OM:
        model_wet = (h[f"{kind}_precipitation_mm"] >= 0.25).where(
            h[f"{kind}_precipitation_mm"].notna()
        )
        b = binary(model_wet, obs_wet)
        csi = b["tp"] / (b["tp"] + b["fp"] + b["fn"])
        rows.append(dict(source=kind, csi=csi, pod=b["recall"], far=1 - b["precision"]) | b)
        snow_w = h[f"{kind}_snowfall_cm"] * 10 / 7
        m_type = np.where(snow_w >= h[f"{kind}_rain_mm"], "snow", "rain")
        both = (
            obs_wet.fillna(False).astype(bool)
            & (h.asos_type != "none")
            & model_wet.fillna(False).astype(bool)
        )
        t = pd.crosstab(h.asos_type[both], pd.Series(m_type, index=h.index)[both])
        t["source"] = kind
        phase.append(t.reset_index())
        fz = both & (h.asos_type == "freezing")
        rows[-1] |= {
            "freezing_hours_obs": int((h.asos_type == "freezing").sum()),
            "freezing_hours_model_wet": int(fz.sum()),
            "freezing_model_air_below0": float((h.loc[fz, f"{kind}_temperature_c"] < 0).mean()),
            "freezing_model_snow": float((pd.Series(m_type, index=h.index)[fz] == "snow").mean()),
        }
    precip = pd.DataFrame(rows)
    phase = pd.concat(phase)

    # Daily precipitation totals (complete ASOS days only).
    h2 = h.copy()
    h2["day"] = h2.time_utc.dt.floor("D")
    cols = {f"{k}_precipitation_mm": "sum" for k in OM} | {"asos_precip_mm": ["sum", "count"]}
    d = h2.groupby(["site", "day"]).agg(cols)
    d.columns = ["_".join(c) for c in d.columns]
    d = d[d.asos_precip_mm_count >= 22]
    daily = pd.DataFrame(
        [
            dict(source=k)
            | err(d[f"{k}_precipitation_mm_sum"], d.asos_precip_mm_sum)
            | {"ratio": d[f"{k}_precipitation_mm_sum"].sum() / d.asos_precip_mm_sum.sum()}
            for k in OM
        ]
    )
    return air, precip, phase, daily


def ground_snow(h):
    """Gridded snow depth (ground) against COOP observers. Not road snow."""
    rows = []
    for p in sorted(OUT.glob("coop_*.csv")):
        c = pd.read_csv(p, parse_dates=["date"])
        sid, w = c.site[0], c.winter[0]
        g = h[(h.site == sid) & (h.winter == w)]
        at = (c.date + pd.Timedelta(hours=12)).dt.tz_localize("UTC")  # ~07 local
        for k in ("era5", "gfs"):
            m = g[f"{k}_snow_depth_cm"].reindex(at).to_numpy()
            rows.append(c.assign(source=k, model_cm=m))
    d = pd.concat(rows)
    out = []
    for k, g in d.groupby("source"):
        r = err(g.model_cm, g.snowd_cm)
        out.append(
            dict(source=k)
            | r
            | binary(
                (g.model_cm >= 2.5).where(g.model_cm.notna()),
                (g.snowd_cm >= 2.5).where(g.snowd_cm.notna()),
            )
        )
    return pd.DataFrame(out), d


def joined():
    h = pd.read_pickle(OUT / "hourly.pkl").reset_index()
    s = pd.read_pickle(OUT / "surface.pkl")
    for c in ("site", "winter"):
        s[c] = s[c].astype(str)
    return s.merge(h, on=["time_utc", "site", "winter"], how="left")


def surface_level(j, sites):
    setting = sites.set_index("site").setting
    j = j[j.status == "known"].copy()
    j["model_frozen"] = j.condition.isin(FROZEN_MODEL)
    j["model_wet"] = j.condition.eq("wet")
    j["model_bare_ice"] = (j.ice_thickness_mm >= 0.01) & (j.snow_depth_cm < 0.1)
    j["model_snow"] = j.snow_depth_cm >= 0.1
    so = j.state_obs
    j["obs_frozen"] = so.isin(FROZEN_OBS).where(so.notna() & so.ne("watch"))
    j["obs_frozen_watch"] = so.isin(FROZEN_OBS + ("watch",)).where(so.notna())
    j["obs_ice"] = so.eq("ice").where(so.notna() & so.ne("watch"))
    j["obs_liquid"] = so.isin(("liquid", "treated")).where(so.isin(("dry", "liquid", "treated")))
    night = j.era5_shortwave_radiation_w_m2.fillna(0) <= 0
    clear = (j.era5_cloud_cover_pct < 25) & (j.wind_obs < 2.5)

    temp, states, cm = [], [], []
    base = j[j.scenario == "none"]
    for kind, g in base.groupby("forcing", observed=True):
        for label, m in (
            ("all", slice(None)),
            ("day", ~night.loc[g.index]),
            ("night", night.loc[g.index]),
            ("clear calm night", (night & clear).loc[g.index]),
            ("cloudy night", (night & (j.era5_cloud_cover_pct > 75)).loc[g.index]),
        ):
            gg = g[m]
            r = err(gg.surface_temperature_c, gg.pave_obs)
            r |= {
                "obs_pave_minus_air": (gg.pave_obs - gg.air_obs).mean(),
                "model_pave_minus_forcing_air": (
                    gg.surface_temperature_c
                    - (gg.air_obs if kind == "obsair" else gg[f"{kind}_temperature_c"])
                ).mean(),
                "obs_pave_below_air_1c": ((gg.pave_obs - gg.air_obs) < -1).mean(),
                "obs_pave_le0": (gg.pave_obs <= 0)[gg.pave_obs.notna()].mean(),
                "model_pave_le0": (gg.surface_temperature_c <= 0)[gg.pave_obs.notna()].mean(),
            }
            temp.append(dict(forcing=kind, subset=label) | r)
        for state, gg in g.groupby("state_obs"):
            temp.append(
                dict(forcing=kind, subset=f"sensor state {state}")
                | err(gg.surface_temperature_c, gg.pave_obs)
            )
        for sid, gg in g.groupby("site"):
            temp.append(
                dict(forcing=kind, subset=f"site {sid} ({setting[sid]})")
                | err(gg.surface_temperature_c, gg.pave_obs)
            )
    for (kind, scen), g in j.groupby(["forcing", "scenario"], observed=True):
        for target, pred, obs in (
            ("frozen (watch excluded)", "model_frozen", "obs_frozen"),
            ("frozen (watch counted frozen)", "model_frozen", "obs_frozen_watch"),
            ("ice or frost vs model bare ice", "model_bare_ice", "obs_ice"),
            ("ice or frost vs any model frozen", "model_frozen", "obs_ice"),
            ("wet vs dry (unfrozen)", "model_wet", "obs_liquid"),
        ):
            states.append(
                dict(forcing=kind, scenario=scen, target=target)
                | binary(g[pred].where(g[obs].notna()), g[obs])
            )
        if scen == "none":
            for net, gn in g[g.state_obs.notna()].groupby(g.site.map(lambda x: SITES[x][0][:2])):
                for target, pred, obs in (
                    ("frozen (watch excluded)", "model_frozen", "obs_frozen"),
                    ("ice or frost vs any model frozen", "model_frozen", "obs_ice"),
                    ("wet vs dry (unfrozen)", "model_wet", "obs_liquid"),
                ):
                    states.append(
                        dict(forcing=kind, scenario=scen, target=f"{target} [{net}]")
                        | binary(gn[pred].where(gn[obs].notna()), gn[obs])
                    )
        if scen in ("none", "plowed_3h"):
            obs3 = so.loc[g.index].replace({"treated": "liquid", "snow_or_ice": "snow"})
            mod3 = g.condition.astype(str).replace(
                {"fresh_snow": "snow", "packed_snow": "snow", "slush": "snow", "wet": "liquid"}
            )
            t = pd.crosstab(obs3, mod3)
            t["forcing"], t["scenario"] = kind, scen
            cm.append(t.reset_index())
    return pd.DataFrame(temp), pd.DataFrame(states), pd.concat(cm), j


def onset(series):
    """Times of downward (freeze) and upward (thaw) 0 °C crossings in an hourly series."""
    s = series.dropna()
    sign = np.sign(s)
    down = s.index[1:][(sign.iloc[:-1].to_numpy() > 0) & (sign.iloc[1:].to_numpy() <= 0)]
    up = s.index[1:][(sign.iloc[:-1].to_numpy() <= 0) & (sign.iloc[1:].to_numpy() > 0)]
    return down, up


def crossings(j):
    rows = []
    base = j[(j.scenario == "none")]
    for (kind, sid, w), g in base.groupby(["forcing", "site", "winter"], observed=True):
        g = g.set_index("time_utc").sort_index()
        od, ou = onset(g.pave_obs)
        md, mu = onset(g.surface_temperature_c)
        for label, o, m in (("freeze", od, md), ("thaw", ou, mu)):
            for t in o:
                near = m[(m >= t - pd.Timedelta(hours=6)) & (m <= t + pd.Timedelta(hours=6))]
                dt = (near - t).total_seconds() / 3600
                rows.append(
                    dict(
                        forcing=kind,
                        site=sid,
                        winter=w,
                        kind=label,
                        time_utc=t,
                        matched=len(near) > 0,
                        lag_h=dt[np.argmin(np.abs(dt))] if len(near) else np.nan,
                    )
                )
    d = pd.DataFrame(rows)
    s = d.groupby(["forcing", "kind"]).agg(
        obs_crossings=("matched", "size"),
        matched_within_6h=("matched", "mean"),
        median_lag_h=("lag_h", "median"),
        mae_lag_h=("lag_h", lambda x: x.abs().mean()),
    )
    return s.reset_index()


def assumptions(j, h):
    """Effects of missing processes where the observations show them."""
    base = j[(j.scenario == "none") & (j.forcing == "era5")]
    obsair = j[(j.scenario == "none") & (j.forcing == "obsair")]
    rows = []
    # Radiative cooling: clear calm nights, pavement relative to air.
    night = base.era5_shortwave_radiation_w_m2.fillna(0) <= 0
    clear = night & (base.era5_cloud_cover_pct < 25) & (base.wind_obs < 2.5)
    for label, m in (("clear calm nights", clear), ("all nights", night)):
        g = base[m]
        o = obsair[obsair.time_utc.isin(g.time_utc)]
        rows.append(
            dict(
                assumption="no longwave cooling",
                subset=label,
                n=int(g.pave_obs.notna().sum()),
                obs_pave_minus_air=(g.pave_obs - g.air_obs).mean(),
                obs_pave_below_air_1c=((g.pave_obs - g.air_obs) < -1)[
                    g.pave_obs.notna() & g.air_obs.notna()
                ].mean(),
                obsair_model_pave_below_air_1c=((o.surface_temperature_c - o.air_obs) < -1)[
                    o.air_obs.notna()
                ].mean(),
                obsair_model_pave_minus_air=(o.surface_temperature_c - o.air_obs).mean(),
                obsair_model_pave_bias=(o.surface_temperature_c - o.pave_obs).mean(),
            )
        )
    # Frost: sensor frost or ice with no precipitation in the previous 12 h of either source.
    h = h.reset_index()
    wet12 = h.groupby(["site", "winter"]).era5_precipitation_mm.transform(
        lambda x: x.rolling(12, min_periods=1).sum()
    )
    dry = h[(wet12 < 0.1) & (h.asos_precip_mm.fillna(0) < 0.1)]
    frost = dry.state_obs.eq("ice") & dry.state_text.isin(["Frost", "Ice"])
    k = base.merge(dry.loc[frost, ["time_utc", "site"]], on=["time_utc", "site"])
    rows.append(
        dict(
            assumption="no longwave cooling",
            subset="sensor frost/ice, dry 12 h",
            n=int(frost.sum()),
            model_frozen_share=k.condition.isin(FROZEN_MODEL).mean(),
            model_bare_ice_share=k.condition.eq("ice").mean(),
        )
    )
    # Evaporation: hours after the last precipitation with pavement above 0 °C.
    rows += evaporation(base)
    # Salt: liquid on sub-freezing pavement that the sensor reports as chemically treated.
    t = base[(base.state_obs == "treated") & (base.pave_obs < -1)]
    rows.append(
        dict(
            assumption="no salt chemistry",
            subset="sensor chemically wet, pavement < -1 °C",
            n=len(t),
            model_frozen_share=t.condition.isin(FROZEN_MODEL).mean(),
            model_wet_share=t.condition.eq("wet").mean(),
        )
    )
    # Solar absorptivity is that of bare pavement even under snow (no snow albedo).
    for label, g, air in (
        ("observed air", obsair, obsair.air_obs),
        ("ERA5", base, base.era5_temperature_c),
    ):
        m = (g.snow_depth_cm >= 0.1) & (air < -5) & (g.era5_shortwave_radiation_w_m2 > 100)
        rows.append(
            dict(
                assumption="solar heating under snow",
                subset=f"{label}: model snow, air < -5 °C, sun > 100 W/m²",
                n=int(m.sum()),
                model_at_0c_share=(g.surface_temperature_c[m] > -0.05).mean(),
                obs_pave_ge_minus05_share=(g.pave_obs[m] >= -0.5)[g.pave_obs[m].notna()].mean(),
                obsair_model_pave_bias=(g.surface_temperature_c[m] - g.pave_obs[m]).mean(),
            )
        )
    # Maintenance: frozen recall/false alarms by plow scenario is in surface_states.csv; here,
    # persistence of model snow after the sensor has cleared.
    for scen in ("none", "plowed_3h", "plowed_12h"):
        g = j[(j.scenario == scen) & (j.forcing == "era5")]
        cleared = g.state_obs.isin(["dry", "liquid", "treated"])
        rows.append(
            dict(
                assumption="unknown maintenance",
                subset=f"{scen}: sensor clear",
                n=int(cleared.sum()),
                model_frozen_share=g.condition[cleared].isin(FROZEN_MODEL).mean(),
            )
        )
    return pd.DataFrame(rows)


def evaporation(base):
    rows = []
    for (sid, w), g in base.groupby(["site", "winter"], observed=True):
        g = g.set_index("time_utc").sort_index()
        wet = g.era5_precipitation_mm.fillna(0) >= 0.1
        since = (~wet).groupby(wet.cumsum()).cumsum()
        warm = g.pave_obs > 1
        rows.append(
            pd.DataFrame(
                {
                    "since": since[warm],
                    "obs_wet": g.state_obs[warm]
                    .isin(["liquid", "treated"])
                    .where(g.state_obs[warm].notna()),
                    "model_wet": g.condition[warm].eq("wet"),
                }
            )
        )
    d = pd.concat(rows)
    # Histories start dry 72-96 h before each hour, so longer gaps are not comparable.
    d["bin"] = pd.cut(d.since, [0, 3, 6, 12, 24, 48, 72], right=False)
    out = []
    for b, g in d.groupby("bin", observed=True):
        out.append(
            dict(
                assumption="no evaporation",
                subset=f"pavement > 1 °C, {b.left:g}-{b.right:g} h after precipitation",
                n=int(g.obs_wet.notna().sum()),
                obs_wet_share=g.obs_wet.mean(),
                model_wet_share=g.model_wet.mean(),
            )
        )
    return out


def bridge(j):
    """French King Bridge against the Deerfield valley site 9 km away (same model forcing)."""
    b = j[(j.scenario == "none") & (j.forcing == "era5")]
    p = b.pivot_table(
        index="time_utc", columns="site", values=["pave_obs", "air_obs", "surface_temperature_c"]
    )
    night = b[b.site == "MA013"].set_index("time_utc").era5_shortwave_radiation_w_m2.fillna(0) <= 0
    rows = []
    for label, m in (("all", slice(None)), ("night", night.reindex(p.index).fillna(False))):
        q = p[m].dropna(subset=[("pave_obs", "MA013"), ("pave_obs", "MA014")])
        rows.append(
            dict(
                subset=label,
                n=int(q[("pave_obs", "MA013")].notna().sum()),
                obs_bridge_minus_road=(q[("pave_obs", "MA013")] - q[("pave_obs", "MA014")]).mean(),
                obs_air_diff=(q[("air_obs", "MA013")] - q[("air_obs", "MA014")]).mean(),
                model_diff=(
                    q[("surface_temperature_c", "MA013")] - q[("surface_temperature_c", "MA014")]
                ).mean(),
                bridge_le0_obs=(q[("pave_obs", "MA013")] <= 0).mean(),
                road_le0_obs=(q[("pave_obs", "MA014")] <= 0).mean(),
            )
        )
    return pd.DataFrame(rows)


def sensors(h):
    """Second pavement sensor at the same site: an observation noise floor."""
    rows = []
    for sid, g in h.groupby("site"):
        if g.pave2_obs.notna().mean() < 0.2:
            continue
        r = err(g.pave_obs, g.pave2_obs)
        s = g.state_obs.notna() & g.state2_obs.notna()
        r["state_agreement"] = (g.state_obs[s] == g.state2_obs[s]).mean()
        f1, f2 = g.state_obs[s].isin(FROZEN_OBS), g.state2_obs[s].isin(FROZEN_OBS)
        r["frozen_agreement"] = (f1 == f2).mean()
        rows.append(dict(site=sid) | r)
    return pd.DataFrame(
        rows,
        columns=[
            "site",
            "n",
            "mae",
            "rmse",
            "bias",
            "p95_abs",
            "state_agreement",
            "frozen_agreement",
        ],
    )


def coverage(h, j):
    rows = []
    for sid, g in h.groupby("site"):
        rows.append(
            dict(
                site=sid,
                hours=len(g),
                air_obs=g.air_obs.notna().mean(),
                pave_obs=g.pave_obs.notna().mean(),
                state_obs=g.state_obs.notna().mean(),
                watch_share=(g.state_obs == "watch").mean(),
                unmapped_text=int((g.state_text.notna() & g.state_obs.isna()).sum()),
                asos_precip=g.asos_precip_mm.notna().mean(),
            )
        )
    k = (
        j[j.scenario == "none"]
        .groupby("forcing", observed=True)
        .status.apply(lambda s: (s == "known").mean())
    )
    return pd.DataFrame(rows), k.rename("model_known_share").reset_index()


# Chosen from event_candidates.csv (northern sites): most ASOS snow and freezing-rain hours,
# the December 2024 rain and flash freeze, and dry spells (no precipitation reports, ERA5 under
# 0.02 mm/h) with thawing, clear (under 10% cloud) or cold pavement.
EVENTS = {
    "heavy snowfall": ("2025-02-15 12:00", "2025-02-18 12:00"),
    "rain then flash freeze": ("2024-12-11 00:00", "2024-12-14 00:00"),
    "freezing rain": ("2025-12-28 12:00", "2025-12-30 12:00"),
    "freeze-thaw": ("2025-03-13 00:00", "2025-03-16 00:00"),
    "clear cold nights": ("2026-02-02 00:00", "2026-02-04 00:00"),
    "dry cold days": ("2025-01-21 00:00", "2025-01-24 00:00"),
}


def events_table(j):
    rows = []
    for name, (a, b) in EVENTS.items():
        a, b = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
        g = j[(j.time_utc > a) & (j.time_utc <= b)]
        for (kind, scen), gg in g.groupby(["forcing", "scenario"], observed=True):
            if scen not in ("none", "plowed_3h"):
                continue
            r = err(gg.surface_temperature_c, gg.pave_obs)
            fz = binary(gg.model_frozen.where(gg.obs_frozen.notna()), gg.obs_frozen)
            rows.append(
                dict(
                    event=name,
                    start=a,
                    end=b,
                    forcing=kind,
                    scenario=scen,
                    sites=gg.site.nunique(),
                    pave_mae=r["mae"],
                    pave_bias=r["bias"],
                    obs_frozen=fz["obs_rate"],
                    model_frozen=fz["pred_rate"],
                    frozen_recall=fz["recall"],
                    frozen_precision=fz["precision"],
                    obs_types=", ".join(sorted(set(gg.asos_type.dropna()) - {"none"})),
                )
            )
    return pd.DataFrame(rows)


def find_events(h):
    """Candidate dates for each event type, to justify the fixed case-study windows."""
    d = h.reset_index()
    d["day"] = d.time_utc.dt.floor("D")
    g = d.groupby("day").agg(
        freezing=("asos_type", lambda x: (x == "freezing").sum()),
        snow=("asos_type", lambda x: (x == "snow").sum()),
        rain=("asos_type", lambda x: (x == "rain").sum()),
        pave_min=("pave_obs", "min"),
        pave_max=("pave_obs", "max"),
        precip=("asos_precip_mm", "sum"),
    )
    return g


def analyse(_):
    h = pd.read_pickle(OUT / "hourly.pkl")
    sites = pd.read_csv(OUT / "sites.csv")
    air, precip, phase, daily = weather_level(h, sites)
    air.to_csv(OUT / "weather_air_temperature.csv", index=False)
    precip.to_csv(OUT / "weather_precip_occurrence.csv", index=False)
    phase.to_csv(OUT / "weather_precip_phase.csv", index=False)
    daily.to_csv(OUT / "weather_daily_precip.csv", index=False)
    snow, snow_rows = ground_snow(h)
    snow.to_csv(OUT / "weather_ground_snow.csv", index=False)
    j = joined()
    temp, states, cm, j = surface_level(j, sites)
    temp.to_csv(OUT / "surface_temperature.csv", index=False)
    states.to_csv(OUT / "surface_states.csv", index=False)
    cm.to_csv(OUT / "surface_confusion.csv", index=False)
    crossings(j).to_csv(OUT / "surface_crossings.csv", index=False)
    assumptions(j, h).to_csv(OUT / "assumptions.csv", index=False)
    bridge(j).to_csv(OUT / "bridge.csv", index=False)
    sensors(h).to_csv(OUT / "sensor_agreement.csv", index=False)
    cov, known = coverage(h, j)
    cov.to_csv(OUT / "coverage.csv", index=False)
    known.to_csv(OUT / "model_coverage.csv", index=False)
    events_table(j).to_csv(OUT / "events.csv", index=False)
    find_events(h).to_csv(OUT / "event_candidates.csv")
    j.to_pickle(OUT / "joined.pkl")
    print("analysis written")


# ---------------------------------------------------------------- figures

INK, GRID = "#1f2328", "#d0d7de"
SLOTS = ["#2a7fde", "#ef6c2e", "#1aa37a", "#8a63d2"]
STATE_COLOR = {
    "dry": "#d9d4c7",
    "liquid": "#7fb3e6",
    "treated": "#3e7cc4",
    "watch": "#f2c14e",
    "snow": "#3aa99f",
    "ice": "#c0392b",
    "snow_or_ice": "#8e44ad",
}
MODEL_COLOR = {
    "dry": "#d9d4c7",
    "wet": "#7fb3e6",
    "fresh_snow": "#3aa99f",
    "packed_snow": "#3aa99f",
    "ice": "#c0392b",
    "slush": "#3aa99f",
    "mixed": "#8e44ad",
}


def _style(ax):
    ax.grid(color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def plot_events(j):
    for name, (a, b) in EVENTS.items():
        a, b = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
        sids = ["VT022", "NHFN1", "VT014"]
        fig, axes = plt.subplots(
            2, 3, figsize=(13, 5.2), sharex=True, gridspec_kw={"height_ratios": [3, 1]}
        )
        for c, sid in enumerate(sids):
            g = j[(j.site == sid) & (j.time_utc > a) & (j.time_utc <= b) & (j.scenario == "none")]
            e5 = g[g.forcing == "era5"].set_index("time_utc").sort_index()
            oa = g[g.forcing == "obsair"].set_index("time_utc").sort_index()
            ax = axes[0, c]
            ax.plot(e5.index, e5.air_obs, color="#8c959f", lw=1, label="air, RWIS")
            ax.plot(e5.index, e5.pave_obs, color=INK, lw=1.8, label="pavement, RWIS")
            ax.plot(e5.index, e5.surface_temperature_c, color=SLOTS[0], lw=1.5, label="model, ERA5")
            ax.plot(
                oa.index,
                oa.surface_temperature_c,
                color=SLOTS[1],
                lw=1.2,
                ls="--",
                label="model, observed air",
            )
            ax.axhline(0, color=INK, lw=0.6)
            ax.set_title(f"{sid}: {SITES[sid][1]}", loc="left", fontsize=9)
            _style(ax)
            ax2 = axes[1, c]
            for y, col, cmap in ((1, "state_obs", STATE_COLOR), (0, "condition", MODEL_COLOR)):
                vals = e5[col].astype(str)
                for t, v in vals.items():
                    ax2.barh(
                        y,
                        pd.Timedelta(hours=1),
                        left=t - pd.Timedelta(hours=1),
                        color=cmap.get(v, "#ffffff00"),
                        edgecolor="none",
                        height=0.8,
                    )
            ax2.set_yticks([0, 1], ["model", "sensor"], fontsize=7)
            ax2.set_ylim(-0.5, 1.5)
            ax2.tick_params(axis="x", labelsize=7, rotation=30)
            for s in ("top", "right"):
                ax2.spines[s].set_visible(False)
        axes[0, 0].set_ylabel("Temperature (°C)")
        handles = axes[0, 0].get_legend_handles_labels()[0]
        handles += [
            plt.Rectangle((0, 0), 1, 1, fc=v, ec="#8c959f", lw=0.4)
            for v in (
                "#d9d4c7",
                "#7fb3e6",
                "#3e7cc4",
                "#f2c14e",
                "#3aa99f",
                "#c0392b",
                "#8e44ad",
                "#ffffff",
            )
        ]
        labels = axes[0, 0].get_legend_handles_labels()[1] + [
            "dry",
            "wet",
            "chemically wet",
            "snow/ice watch",
            "snow or slush",
            "ice or frost",
            "snow/ice warning or mixed",
            "no data",
        ]
        fig.legend(handles, labels, loc="lower center", ncol=7, frameon=False, fontsize=7)
        fig.suptitle(f"{name}, {a:%d %b %Y} – {b:%d %b %Y} (UTC)", x=0.01, ha="left", fontsize=10)
        fig.tight_layout(rect=(0, 0.1, 1, 0.97))
        fig.savefig(FIG / f"event_{name.replace(' ', '_')}.png", dpi=170)
        plt.close(fig)


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    j = pd.read_pickle(OUT / "joined.pkl")
    base = j[j.scenario == "none"]

    # Pavement temperature: observed against model, by forcing.
    fig, axes = plt.subplots(1, 4, figsize=(14, 3.6), sharex=True, sharey=True)
    for ax, (kind, title) in zip(
        axes,
        (
            ("era5", "ERA5"),
            ("gfs", "GFS model history"),
            ("fc24", "GFS 24 h forecast"),
            ("obsair", "ERA5 + observed air"),
        ),
        strict=True,
    ):
        g = base[base.forcing == kind].dropna(subset=["pave_obs", "surface_temperature_c"])
        ax.hexbin(
            g.pave_obs,
            g.surface_temperature_c,
            gridsize=60,
            bins="log",
            cmap="Blues",
            extent=(-30, 30, -30, 30),
            mincnt=1,
        )
        ax.plot([-30, 30], [-30, 30], color=INK, lw=0.8, ls="--")
        e = err(g.surface_temperature_c, g.pave_obs)
        ax.set_title(
            f"{title}\nMAE {e['mae']:.1f} °C, bias {e['bias']:+.1f} °C", loc="left", fontsize=9
        )
        ax.set_xlabel("Observed pavement (°C)")
        _style(ax)
    axes[0].set_ylabel("Model surface (°C)")
    fig.tight_layout()
    fig.savefig(FIG / "pavement_temperature.png", dpi=170)
    plt.close(fig)

    # Night-time pavement minus air: observed against model.
    g = base[base.forcing == "obsair"].copy()
    g["night"] = g.era5_shortwave_radiation_w_m2.fillna(0) <= 0
    g["cloud"] = pd.cut(
        g.era5_cloud_cover_pct, [-1, 25, 75, 101], labels=["clear", "partly", "overcast"]
    )
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    for ax, night in zip(axes, (True, False), strict=True):
        gg = g[g.night == night]
        for i, (c, q) in enumerate(gg.groupby("cloud", observed=True)):
            d_obs = (q.pave_obs - q.air_obs).dropna()
            d_mod = (q.surface_temperature_c - q.air_obs).dropna()
            ax.hist(
                d_obs,
                bins=np.arange(-12, 20, 0.5),
                histtype="step",
                color=SLOTS[i],
                lw=1.6,
                density=True,
                label=f"{c}, RWIS",
            )
            ax.hist(
                d_mod,
                bins=np.arange(-12, 20, 0.5),
                histtype="step",
                color=SLOTS[i],
                lw=1,
                ls="--",
                density=True,
                label=f"{c}, model",
            )
        ax.axvline(0, color=INK, lw=0.6)
        ax.set_title("Night" if night else "Day", loc="left", fontsize=10)
        ax.set_xlabel("Pavement minus observed air (°C)")
        _style(ax)
    axes[0].set_ylabel("Density")
    axes[1].legend(frameon=False, fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "pavement_minus_air.png", dpi=170)
    plt.close(fig)

    # Sensor state against model state (ERA5, no maintenance), and detection by forcing.
    c = pd.read_csv(OUT / "surface_confusion.csv")
    c = c[(c.forcing == "era5") & (c.scenario == "none")].set_index("state_obs")
    rows_ = ["dry", "liquid", "treated", "watch", "snow", "snow_or_ice", "ice"]
    cols_ = ["dry", "liquid", "snow", "mixed", "ice"]
    c = c.reindex(index=[r for r in rows_ if r in c.index], columns=cols_).fillna(0)
    share = c.div(c.sum(axis=1), axis=0)
    s = pd.read_csv(OUT / "surface_states.csv")
    s = s[s.scenario == "none"].set_index(["target", "forcing"])
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.8), gridspec_kw={"width_ratios": [1, 1.2]})
    ax = axes[0]
    ax.imshow(share, cmap="Blues", vmin=0, vmax=1, aspect="auto")
    for (i, r), (k, v) in zip(enumerate(share.index), share.iterrows(), strict=True):
        for jx, x in enumerate(v):
            ax.text(
                jx,
                i,
                f"{x:.0%}",
                ha="center",
                va="center",
                fontsize=7,
                color="white" if x > 0.55 else INK,
            )
    ax.set_xticks(
        range(len(cols_)), ["dry", "wet", "snow or slush", "mixed", "bare ice"], fontsize=8
    )
    names_ = {
        "dry": "dry",
        "liquid": "wet or chemically wet",
        "watch": "snow/ice watch",
        "snow": "snow, slush or warning",
        "ice": "ice or frost",
    }
    ax.set_yticks(
        range(len(share)),
        [f"{names_[r]} (n={int(c.loc[r].sum()):,})" for r in share.index],
        fontsize=8,
    )
    ax.set_xlabel("Model state (ERA5, no maintenance)")
    ax.set_title("Model state for each sensor state (row shares)", loc="left", fontsize=10)
    ax = axes[1]
    targets = ["frozen (watch excluded)", "ice or frost vs model bare ice", "wet vs dry (unfrozen)"]
    names = ["snow or ice", "ice or frost (bare ice)", "wet (unfrozen hours)"]
    x = np.arange(len(targets))
    for i, kind in enumerate(("era5", "gfs", "fc24", "obsair")):
        ax.bar(
            x + (i - 1.5) * 0.2,
            [s.loc[(t, kind), "recall"] for t in targets],
            0.18,
            color=SLOTS[i],
            label=f"{kind} recall",
        )
        ax.scatter(
            x + (i - 1.5) * 0.2,
            [s.loc[(t, kind), "precision"] for t in targets],
            color=INK,
            marker="_",
            s=120,
            zorder=3,
            label="precision" if i == 0 else None,
        )
    ax.set_xticks(x, names, fontsize=8)
    ax.set_ylim(0, 1)
    ax.set_ylabel("Recall (bars), precision (ticks)")
    ax.legend(frameon=False, fontsize=7, ncol=2)
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "surface_states.png", dpi=170)
    plt.close(fig)

    # Wet persistence after precipitation (evaporation).
    a = pd.read_csv(OUT / "assumptions.csv")
    e = a[a.assumption == "no evaporation"]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    x = np.arange(len(e))
    ax.bar(x - 0.2, e.obs_wet_share, 0.4, color=INK, label="RWIS wet or moist")
    ax.bar(
        x + 0.2, e.model_wet_share, 0.4, color=SLOTS[0], label="model wet (ERA5, no maintenance)"
    )
    ax.set_xticks(
        x, [s.split(", ")[1].replace(" after precipitation", "") for s in e.subset], fontsize=8
    )
    ax.set_ylim(0, 1.2)
    ax.set_xlabel("Hours since last ERA5 precipitation (pavement > 1 °C)")
    ax.set_ylabel("Share of hours wet")
    ax.legend(frameon=False, fontsize=8, loc="upper left", ncol=2)
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "wet_persistence.png", dpi=170)
    plt.close(fig)

    # Air temperature bias by site and source.
    air = pd.read_csv(OUT / "weather_air_temperature.csv")
    air = air[air.site != "all"]
    fig, ax = plt.subplots(figsize=(10, 3.6))
    order = list(SITES)
    x = np.arange(len(order))
    for i, kind in enumerate(OM):
        q = air[air.source == kind].set_index("site").reindex(order)
        ax.bar(x + (i - 1) * 0.27, q.bias, 0.27, color=SLOTS[i], label=kind)
    ax.axhline(0, color=INK, lw=0.6)
    ax.set_xticks(x, order, rotation=45, ha="right", rotation_mode="anchor", fontsize=8)
    ax.set_ylabel("Air temperature bias (°C)")
    ax.legend(frameon=False, fontsize=8, ncol=3)
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "air_temperature_bias.png", dpi=170)
    plt.close(fig)

    plot_events(j)
    print("figures in", FIG)


COMMANDS = {"fetch": fetch, "match": match, "surface": surface, "analyse": analyse, "plots": plots}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("command", choices=COMMANDS)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    COMMANDS[a.command](a)
