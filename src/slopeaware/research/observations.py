"""Public winter road observations (IEM RWIS and ASOS, Open-Meteo archives) used from Phase 10C.4C.

`get` caches every response under data/raw/external_10c4c; cached files are never requested again.
"""

import json
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[3]
TABLES = ROOT / "data/experiments/external_validation_10c4c"  # matched hourly tables
RAW = ROOT / "data/raw/external_10c4c"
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
