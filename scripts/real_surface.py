"""Road surface reconstruction along the Stowe route from the Phase 9E weather.

Runs the existing single-layer surface model on real hourly weather for the December 2026
snapshot and two past events, under explicit maintenance scenarios and sensitivity
variants, and checks the real-route features against the v1.0 training split. Writes CSV,
GeoJSON, JSON, plots and the frontend fixture. Run scripts/real_weather.py first.
--offline uses cached responses only.
"""

import argparse
import json
import time
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from slopeaware.dataset.features import SPATIAL  # noqa: E402
from slopeaware.maps.client import GeoClient  # noqa: E402
from slopeaware.ml.readiness import compatibility  # noqa: E402
from slopeaware.roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile  # noqa: E402
from slopeaware.roads.features import surface_route_features  # noqa: E402
from slopeaware.roads.maintenance import MaintenanceObservation, MaintenancePolicy  # noqa: E402
from slopeaware.roads.route_attributes import ROAD_TYPES  # noqa: E402
from slopeaware.roads.surface import SurfaceMaterial  # noqa: E402
from slopeaware.surface import reconstruction as rc  # noqa: E402
from slopeaware.surface.features import surface_state_features  # noqa: E402
from slopeaware.surface.state import SurfaceState  # noqa: E402
from slopeaware.terrain.geometry import RoadGeometry  # noqa: E402
from slopeaware.terrain.profile import RoadProfile  # noqa: E402
from slopeaware.weather import sources as src  # noqa: E402
from slopeaware.weather.features import weather_features  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "SlopeAware/0.1 (winter road accessibility research prototype)"
PROCESSED = ROOT / "data/processed"
FIGS = ROOT / "outputs"
LOCATIONS = {
    "Stowe village": (0.0, 200.0),
    "Steep climb (8.33–8.80 km)": (8330.0, 8800.0),
    "Steep descent (11.13–11.21 km)": (11130.0, 11210.0),
    "Resort access road (private)": (11870.0, 12337.64),
}
HISTORIES = (24, 48, 72, 168)
BASE_HISTORY = 72
# Standard-atmosphere lapse rate, used only as a labelled sensitivity bound.
LAPSE_C_PER_M = -0.0065
INITIAL = {
    "thin_ice": dict(ice_swe_mm=0.5),
    "packed_snow": dict(packed_snow_swe_mm=5.0),
}


class Offline:
    def get(self, url, **_):
        raise RuntimeError(f"--offline: {url} is not cached")


def load_weather():
    hourly = pd.read_csv(PROCESSED / "stowe_weather_hourly.csv")
    hourly["time_utc"] = pd.to_datetime(hourly.time_utc, utc=True)
    summary = json.loads((PROCESSED / "stowe_weather_summary.json").read_text())
    return hourly, summary


def table(hourly, **match):
    rows = hourly
    for k, v in match.items():
        rows = rows[rows[k] == v]
    return rows.set_index("time_utc").sort_index()


def extended(client, cells, analysis, events, offline):
    """168 h histories: Open-Meteo for the snapshot cells, ERA5 for each event."""
    params = src.open_meteo_params(
        [c[0] for c in cells],
        [c[1] for c in cells],
        models="gfs_seamless",
        past_days=8,
        forecast_days=1,
    )
    bodies = client.get_json(src.OPEN_METEO, params)
    bodies = bodies if isinstance(bodies, list) else [bodies]
    om = [
        src.parse_open_meteo(b, "Open-Meteo GFS/HRRR", analysis.isoformat(), split_at=analysis)
        .assign(source="open_meteo")
        .loc[: analysis.floor("h")]
        for b in bodies
    ]
    era5 = {}
    for key, ev in events.items():
        a = pd.Timestamp(ev["analysis_utc"])
        p = src.open_meteo_params(
            [44.466],
            [-72.686],
            models="era5_seamless",
            start_date=str((a - pd.Timedelta(days=8)).date()),
            end_date=str((a + pd.Timedelta(days=2)).date()),
        )
        body = client.get_json(src.OPEN_METEO_ARCHIVE, p)
        era5[key] = src.parse_open_meteo(body, "ERA5", a.isoformat(), reanalysis=True).assign(
            source="era5"
        )
    return om, era5


def at_time(frame, t):
    r = frame.loc[t]
    return {
        k: r[k]
        for k in ("snow_depth_cm", "ice_thickness_mm", "liquid_water_mm", "condition", "status")
    }


def with_initial(f, start, kind):
    air = f.profile.air_temperature_c[f.profile.timestamp.searchsorted(start)]
    base = SurfaceState.dry(start, air, rc.TRAINING)
    return SurfaceState(
        start,
        air,
        INITIAL[kind].get("fresh_snow_swe_mm", 0),
        INITIAL[kind].get("packed_snow_swe_mm", 0),
        0,
        INITIAL[kind].get("ice_swe_mm", 0),
        parameters=base.parameters,
    )


def sensitivity(
    experiment,
    label,
    f,
    start,
    end,
    times,
    *,
    rmse,
    snow_factors,
    lapse,
    extended_f=None,
    alternatives=(),
):
    """Rows of (variant, time) results. Each variant changes one input against the base."""
    rows = []

    def add(group, variant, frame, note=""):
        for t in times:
            if t not in frame.index:
                continue
            rows.append(
                dict(
                    experiment=experiment,
                    location=label,
                    group=group,
                    variant=variant,
                    time_utc=t,
                    note=note,
                    **at_time(frame, t),
                )
            )

    base = rc.run(f, start, end)
    add("base", f"{BASE_HISTORY} h history, dry start, no maintenance", base)
    for h in HISTORIES:
        source = f if h <= BASE_HISTORY else extended_f
        first = times[0] - pd.Timedelta(hours=h)
        if source is None or first < source.profile.timestamp[0]:
            continue
        add(
            "history",
            f"{h} h history",
            rc.run(source, first, min(end, source.profile.timestamp[-1])),
        )
    if extended_f is not None and extended_f is not f:
        add(
            "history",
            f"{BASE_HISTORY} h history, 168 h data pull",
            rc.run(extended_f, start, min(end, extended_f.profile.timestamp[-1])),
            "Same window from the later, longer request",
        )
    for kind in INITIAL:
        add(
            "initial",
            kind.replace("_", " "),
            rc.run(f, start, end, initial=with_initial(f, start, kind)),
            "Assumed initial store; no road observation exists",
        )
    for sign in (-1, 1):
        add(
            "temperature",
            f"air {sign * rmse:+.1f} °C",
            rc.run(rc.perturb(f, temperature_c=sign * rmse), start, end),
            "± station-versus-grid RMSE",
        )
    for factor in snow_factors:
        add(
            "snowfall",
            f"snowfall ×{factor:.2f}",
            rc.run(rc.perturb(f, snowfall_factor=factor), start, end),
            "Observed-to-reanalysis ratios from the two events",
        )
    add(
        "elevation",
        f"lapse {lapse:+.1f} °C",
        rc.run(rc.perturb(f, temperature_c=lapse), start, end),
        "6.5 °C/km over the grid-to-road elevation difference; sensitivity only",
    )
    for name, alt in alternatives:
        add("provider", name, rc.run(alt, start, end))
    add(
        "compaction",
        "compaction 2 %/h",
        rc.run(f, start, end, params=replace(rc.TRAINING, hourly_compaction_fraction=0.02)),
        "Model default instead of the training value 0",
    )
    for k in rc.PLOW_HOURS:
        add("maintenance", f"plowed {k} h before", rc.plowed(f, base, k).loc[times[0] :])
    salted = rc.plowed(f, base, 1, salt=True).loc[times[0] :]
    add(
        "maintenance",
        "plowed and salted 1 h before",
        salted,
        "Salt has no modelled effect on freezing, so this equals plowing alone",
    )
    return rows


def surface_profile(road, d_end, stops):
    parts = []
    for r in road.itertuples():
        private = {"private": True, "state": False, "municipal": False}.get(r.responsibility)
        policy = None if pd.isna(r.winter_maintenance_policy) else bool(r.winter_maintenance_policy)
        parts.append(
            RoadInterval(
                r.start_m,
                r.end_m,
                SurfaceMaterial(r.material),
                RoadAttributes(
                    r.highway if r.highway in ROAD_TYPES else "unknown",
                    None if pd.isna(r.width_m) else r.width_m,
                    None if pd.isna(r.lanes) else int(r.lanes),
                    private,
                    {"yes": True, "no": False}.get(r.oneway),
                    None,
                ),
                MaintenancePolicy(policy, r.responsibility),
                MaintenanceObservation(),
            )
        )
    return SurfaceProfile(d_end, tuple(parts), tuple(stops))


def readiness(terrain, road, stops, f, analysis, states):
    d = terrain.distance_m.to_numpy()
    surface = surface_profile(road, float(d[-1]), stops)
    profile = RoadProfile(d, terrain.elevation_m.to_numpy())
    # Shrink x/y by 5e-5 so 0.1 mm CSV rounding cannot make a chord exceed its 5 m step.
    shrink = 1 - 5e-5
    geometry = RoadGeometry(d, terrain.x_m.to_numpy() * shrink, terrain.y_m.to_numpy() * shrink)
    values = surface_route_features(surface, profile, geometry) | weather_features(
        f.profile, analysis
    )
    values["snowfall_since_plowing_cm"] = np.nan
    values["is_straight"] = int(values["max_abs_curvature_per_m"] == 0)
    _, est = surface_state_features(
        surface, profile, geometry, states, segment_length_m=surface.road_length_m
    )
    for key, name in (
        ("snow_depth_cm", "snow_depth_cm"),
        ("ice_thickness_mm", "ice_thickness_mm"),
        ("surface_temperature_c", "surface_temperature_c"),
        ("water_mm", "surface_water_mm"),
    ):
        values["estimated_" + key] = est["avg_" + name]
    values.update({k: est[k] for k in SPATIAL})
    for key in ("dry", "wet", "snow_covered", "icy", "slush", "unknown_surface_state"):
        values[f"estimated_{key}_ratio"] = est[key + "_distance_m"] / surface.road_length_m
    values["has_curve"] = 1 - values["is_straight"]
    values["has_stop"] = int(values["stop_sign_count"] > 0)
    values["plowing_unknown"] = int(values["unknown_plowing_ratio"] > 0)
    values["plow_age_available"] = int(np.isfinite(values["avg_hours_since_plowing"]))

    folder = ROOT / "data/datasets/large_v1"
    schema = json.loads((ROOT / "artifacts/releases/v1.0/feature_schema.json").read_text())
    splits = pd.read_csv(folder / "splits.csv", usecols=["scenario_id", "split"])
    train_ids = set(splits.scenario_id[splits.split == "train"])
    feats = pd.read_csv(folder / "features.csv")
    feats = feats[feats.scenario_id.isin(train_ids)]
    feats = feats.assign(
        has_curve=1 - feats.is_straight,
        has_stop=(feats.stop_sign_count > 0).astype(int),
        plowing_unknown=(feats.unknown_plowing_ratio > 0).astype(int),
        plow_age_available=feats.avg_hours_since_plowing.notna().astype(int),
    )[schema["inputs"]]
    scenario = [k for k in schema["inputs"] if k.startswith("estimated_") or k in SPATIAL]
    report = compatibility(values, feats, set(schema["used"]), scenario)
    return report, len(feats)


def segments(d, lat, lon, cuts, props):
    feats = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        m = (d >= a) & (d <= b)
        coords = np.c_[lon[m], lat[m]].round(6).tolist()
        if len(coords) < 2:
            continue
        feats.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords},
                "properties": {"start_m": round(a, 1), "end_m": round(b, 1), **props(a, b)},
            }
        )
    return {"type": "FeatureCollection", "features": feats}


def plot_location(path, title, runs, analysis, kinds=("none", "plowed_1h", "plowed_6h")):
    fig, ax = plt.subplots(3, 1, figsize=(10, 7), sharex=True)
    styles = {"none": "-", "plowed_1h": "--", "plowed_3h": "-.", "plowed_6h": ":"}
    for k in kinds:
        fr = runs[k]
        t = fr.index.tz_convert("America/New_York").tz_localize(None)
        ax[0].plot(t, fr.snow_depth_cm, styles.get(k, "-"), label=k.replace("_", " "))
        ax[1].plot(t, fr.ice_thickness_mm, styles.get(k, "-"))
        ax[2].plot(t, fr.liquid_water_mm, styles.get(k, "-"))
    for a in ax:
        a.axvline(analysis.tz_convert("America/New_York").tz_localize(None), color="r", lw=0.8)
        a.grid(alpha=0.3)
    ax[0].set_ylabel("Road snow cm")
    ax[1].set_ylabel("Ice mm")
    ax[2].set_ylabel("Water mm")
    ax[0].legend(fontsize=8)
    ax[0].set_title(title + " (estimated, single-layer model)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--cache", type=Path, default=ROOT / "data/raw/api_cache")
    ap.add_argument(
        "--events",
        type=Path,
        default=ROOT / "data/maintenance/stowe_custom_events.csv",
        help="maintenance events for the custom scenario; a missing file disables it",
    )
    ap.add_argument("--fixture", type=Path, default=ROOT / "frontend/src/data/stowe_surface.json")
    args = ap.parse_args()
    t0 = time.perf_counter()

    hourly, summary = load_weather()
    analysis = pd.Timestamp(summary["analysis_utc"])
    now = analysis.floor("h")
    terrain = pd.read_csv(PROCESSED / "stowe_terrain.csv")
    road = pd.read_csv(PROCESSED / "stowe_road_attributes.csv")
    # The terrain CSV rounds distance to 0.1 mm; both describe the same route end.
    terrain.loc[terrain.index[-1], "distance_m"] = road.end_m.iloc[-1]
    road_fixture = json.loads((ROOT / "frontend/src/data/stowe_road.json").read_text())
    stops = [c["at_m"] for c in road_fixture["controls"] if c["kind"] == "stop"]
    d = terrain.distance_m.to_numpy()
    samples = summary["locations"]
    unit_of, keys = rc.units(samples)
    route_unit, nearest = rc.assign(d, samples, unit_of)

    client = GeoClient(
        user_agent=USER_AGENT,
        cache_dir=args.cache,
        retries=2,
        cache_max_age_s=None,
        **({"session": Offline()} if args.offline else {}),
    )
    cells = list(dict.fromkeys(tuple(s["open_meteo_cell"]) for s in samples))
    events = rc.load_events(args.events) if args.events.exists() else None
    om_ext, era5 = extended(client, cells, analysis, summary["events"], args.offline)

    # Current snapshot: Open-Meteo history and forecast, or NWS for forecast hours.
    cur = hourly[hourly.scenario == "current"]
    hours = pd.DatetimeIndex(sorted(cur.time_utc.unique()))
    start, end = hours[0], hours[-1]
    forcings, runs, unit_info = {}, {}, []
    for u, key in enumerate(keys):
        s = samples[unit_of.index(u)]
        om = table(cur, source="open_meteo", location=s["label"])
        nws = table(cur, source="nws", location=s["label"])
        mixed = pd.concat([om.loc[:now], nws.loc[now + pd.Timedelta(hours=1) :]])
        forcings[u] = {
            "open_meteo": rc.forcing(om),
            "nws": rc.forcing(mixed, solar=om.shortwave_radiation_w_m2),
        }
        runs[u] = {p: rc.scenarios(f, start, end) for p, f in forcings[u].items()}
        if events is not None:
            for p, f in forcings[u].items():
                runs[u][p]["custom"] = rc.custom(f, start, end, events)
        unit_info.append(
            dict(
                id=u,
                openMeteoCell=s["open_meteo_cell"],
                nwsGrid=s["nws_grid"],
                openMeteoElevationM=s["open_meteo_grid_elevation_m"],
                nwsElevationM=s["nws_grid_elevation_m"],
                samples=[x["label"] for x, k in zip(samples, unit_of) if k == u],
            )
        )
    rc.mask_spin_up([fr for u in runs for p in runs[u] for fr in runs[u][p].values()], start)

    # Station versus grid temperature at the village: the temperature uncertainty bound.
    village = table(cur, source="open_meteo", location="Stowe village").temperature_c
    station = table(cur, source="nws_station").temperature_c
    both = pd.concat([village, station], axis=1, keys=["grid", "obs"]).dropna().loc[:now]
    rmse_cur = float(np.sqrt(((both.grid - both.obs) ** 2).mean()))
    ratios = []
    for ev in summary["events"].values():
        days = [r for r in ev["daily_comparison"] if r["station"] == "US1VTLM0001"]
        obs = sum(r["snowfall_cm"] or 0 for r in days)
        model = sum(r["era5_village_snowfall_cm"] or 0 for r in days)
        if model > 0:
            ratios.append(obs / model)
    snow_factors = (min(ratios), max(ratios))

    ext_by_cell = {tuple(c): f for c, f in zip(cells, om_ext)}
    morning = now + pd.Timedelta(hours=16)
    sens_rows, loc_rows = [], []
    for label, (a, b) in LOCATIONS.items():
        mid = (a + b) / 2
        s = samples[nearest[np.abs(d - mid).argmin()]]
        u = route_unit[np.abs(d - mid).argmin()]
        f = forcings[u]["open_meteo"]
        road_z = float(np.interp(mid, d, terrain.elevation_m))
        lapse = LAPSE_C_PER_M * (road_z - s["open_meteo_grid_elevation_m"])
        ext = rc.forcing(ext_by_cell[tuple(s["open_meteo_cell"])])
        sens_rows += sensitivity(
            "2026-12 snapshot",
            label,
            f,
            now - pd.Timedelta(hours=BASE_HISTORY),
            end,
            [now, morning],
            rmse=rmse_cur,
            snow_factors=snow_factors,
            lapse=lapse,
            extended_f=ext,
            alternatives=[("NWS forecast hours", forcings[u]["nws"])],
        )
    for key, ev in summary["events"].items():
        a = pd.Timestamp(ev["analysis_utc"])
        e5 = era5[key]
        f = rc.forcing(e5)
        isd = table(hourly, scenario=key, source="ncei_isd")
        aligned = pd.concat(
            [e5.temperature_c, isd.temperature_c], axis=1, keys=["grid", "obs"]
        ).dropna()
        rmse = float(np.sqrt(((aligned.grid - aligned.obs) ** 2).mean()))
        station_t = e5.assign(temperature_c=isd.temperature_c.reindex(e5.index))
        scaled = e5.copy()
        for r in ev["daily_comparison"]:
            if r["station"] != "US1VTLM0001" or not r["era5_village_snowfall_cm"]:
                continue
            w_end = pd.Timestamp(r["window_end_utc"])
            w = (scaled.index > w_end - pd.Timedelta(hours=24)) & (scaled.index <= w_end)
            factor = (r["snowfall_cm"] or 0) / r["era5_village_snowfall_cm"]
            scaled.loc[w, "snowfall_cm"] *= factor
        alternatives = [
            ("KMVL observed temperature", rc.forcing(station_t)),
            ("ERA5 snowfall scaled to CoCoRaHS days", rc.forcing(scaled)),
        ]
        for label, (lo, hi) in LOCATIONS.items():
            road_z = float(np.interp((lo + hi) / 2, d, terrain.elevation_m))
            lapse = LAPSE_C_PER_M * (road_z - 470.0)
            sens_rows += sensitivity(
                ev["title"],
                label,
                f,
                a - pd.Timedelta(hours=BASE_HISTORY),
                a + pd.Timedelta(hours=12),
                [a],
                rmse=rmse,
                snow_factors=snow_factors,
                lapse=lapse,
                extended_f=f,
                alternatives=alternatives,
            )
        base = rc.scenarios(f, a - pd.Timedelta(hours=BASE_HISTORY), a + pd.Timedelta(hours=24))
        plot_location(FIGS / f"stowe_surface_{key}.png", ev["title"], base, a)
        for k, fr in base.items():
            loc_rows.append(fr.assign(experiment=key, provider="era5", unit="era5", scenario=k))
    sens = pd.DataFrame(sens_rows)

    for u in runs:
        for p, scen in runs[u].items():
            for k, fr in scen.items():
                loc_rows.append(fr.assign(experiment="current", provider=p, unit=u, scenario=k))
    long = pd.concat(loc_rows).reset_index()
    long.to_csv(PROCESSED / "stowe_surface_hourly.csv", index=False)
    sens.to_csv(PROCESSED / "stowe_surface_sensitivity.csv", index=False)

    # Range over maintenance scenarios, by section, at the snapshot hour.
    cuts = sorted(
        set(road.start_m)
        | set(road.end_m)
        | set(d[np.flatnonzero(np.diff(route_unit)) + 1])
        | {float(d[-1])}
    )
    unknown_range = {
        u: rc.envelope([fr for k, fr in runs[u]["open_meteo"].items() if k != "custom"])
        for u in runs
    }

    def props(a, b):
        u = int(route_unit[np.searchsorted(d, (a + b) / 2)])
        r = road[(road.start_m <= (a + b) / 2) & (road.end_m > (a + b) / 2)].iloc[0]
        none = runs[u]["open_meteo"]["none"].loc[now]
        rng = unknown_range[u].loc[now]
        return dict(
            unit=u,
            material=r.material,
            responsibility=r.responsibility,
            bridge=bool(r.bridge),
            condition_no_maintenance=none.condition,
            snow_depth_cm=none.snow_depth_cm,
            ice_thickness_mm=none.ice_thickness_mm,
            water_mm=none.liquid_water_mm,
            snow_depth_cm_min=rng.snow_depth_cm_min,
            snow_depth_cm_max=rng.snow_depth_cm_max,
            ice_thickness_mm_min=rng.ice_thickness_mm_min,
            ice_thickness_mm_max=rng.ice_thickness_mm_max,
            conditions_any_scenario=rng.conditions,
            status=none.status if r.material != "unknown" else "unknown_material",
        )

    geo = segments(d, terrain.lat.to_numpy(), terrain.lon.to_numpy(), cuts, props)
    (PROCESSED / "stowe_surface_segments.geojson").write_text(
        json.dumps(geo, default=lambda x: None if pd.isna(x) else x)
    )

    # Model readiness on the no-maintenance state at the snapshot hour.
    road_intervals = surface_profile(road, float(d[-1]), stops).intervals
    states = {}
    for part in road_intervals:
        u = int(route_unit[np.searchsorted(d, (part.start_distance_m + part.end_distance_m) / 2)])
        states[part.start_distance_m] = runs[u]["open_meteo"]["none"].attrs["states"].get(now)
    states = {k: v for k, v in states.items() if v is not None}
    village_f = forcings[route_unit[0]]["open_meteo"]
    report, n_train = readiness(terrain, road, stops, village_f, now, states)
    report.to_csv(PROCESSED / "stowe_model_readiness.csv", index=False)
    counts = report[report.in_model].status.value_counts().to_dict()

    for u in (route_unit[0], route_unit[-1]):
        plot_location(
            FIGS / f"stowe_surface_current_unit{u}.png",
            f"December 2026 snapshot, unit {u}",
            {k: fr for k, fr in runs[u]["open_meteo"].items() if k != "custom"},
            analysis,
        )

    audit = {}
    for name, rows in (
        ("open_meteo", cur[cur.source == "open_meteo"]),
        ("era5", pd.concat(e.reset_index() for e in era5.values())),
        ("nws", cur[cur.source == "nws"]),
    ):
        rows = rows.dropna(subset=["precipitation_mm"])
        snow, rain = rc.components(rows.assign(source=name))
        capped = rows.snowfall_cm * 10 / rc.RATIO[name] > rows.precipitation_mm + 1e-9
        audit[name] = dict(
            snow_capped_hours=int(capped.sum()) if name == "nws" else 0,
            hours=len(rows),
            snow_to_liquid_ratio=rc.RATIO[name],
            max_abs_residual_mm=round(float((rows.precipitation_mm - snow - rain).abs().max()), 4),
            ice_accumulation_added=False,
        )

    salt_equal = bool(
        np.allclose(
            sens[sens.variant == "plowed and salted 1 h before"][
                ["snow_depth_cm", "ice_thickness_mm"]
            ].to_numpy(float),
            sens[sens.variant == "plowed 1 h before"][
                ["snow_depth_cm", "ice_thickness_mm"]
            ].to_numpy(float),
            equal_nan=True,
        )
    )

    custom_events = [
        {
            "timeUtc": r.time_utc.isoformat(),
            "action": r.action,
            "source": r.source,
            "note": "" if pd.isna(r.note) else r.note,
        }
        for r in (events.itertuples() if events is not None else [])
    ]
    out = {
        "analysis_utc": analysis.isoformat(),
        "model": "Single-layer surface model (docs/surface_model.md) with the v1.0 training "
        "parameters: no compaction, 10 min steps, dry start",
        "precipitation_audit": audit,
        "temperature_rmse_c": {"current_village_vs_KMVL": round(rmse_cur, 2)},
        "snowfall_factors": [round(x, 3) for x in snow_factors],
        "salted_equals_plowed": salt_equal,
        "custom_events": custom_events,
        "units": unit_info,
        "readiness": {"train_rows": n_train, "model_inputs": counts},
        "requests": dict(client.stats),
        "runtime_s": round(time.perf_counter() - t0, 1),
    }
    (PROCESSED / "stowe_surface_summary.json").write_text(json.dumps(out, indent=2, default=str))

    fixture = {
        "validTimeUtc": analysis.isoformat(),
        "hours": [t.isoformat() for t in hours],
        "minHistoryHours": rc.MIN_HISTORY_H,
        "plowHours": list(rc.PLOW_HOURS),
        "customEvents": custom_events,
        "conditions": list(rc.CONDITIONS),
        "units": unit_info,
        "intervals": [
            {
                "startM": float(a),
                "endM": float(b),
                "unit": int(route_unit[np.searchsorted(d, (a + b) / 2)]),
                "bridge": bool(road[(road.start_m <= (a + b) / 2)].iloc[-1].bridge),
            }
            for a, b in zip(cuts[:-1], cuts[1:])
        ],
        "runs": {
            str(u): {
                p: {k: rc.run_json(fr) for k, fr in scen.items()} for p, scen in runs[u].items()
            }
            for u in runs
        },
        "sensitivity": [
            {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()}
            | {"time_utc": pd.Timestamp(r["time_utc"]).isoformat()}
            for r in sens[sens.experiment == "2026-12 snapshot"].to_dict("records")
        ],
        "events": [
            {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()}
            | {"time_utc": pd.Timestamp(r["time_utc"]).isoformat()}
            for r in sens[
                (sens.experiment != "2026-12 snapshot")
                & sens.group.isin(["base", "maintenance", "provider", "history"])
            ].to_dict("records")
        ],
        "readiness": {
            "trainRows": n_train,
            "counts": counts,
            "outOfDistribution": report[
                report.in_model & (report.status == "out_of_distribution")
            ].feature.tolist(),
            "missing": report[report.in_model & (report.status == "missing")].feature.tolist(),
        },
        "audit": audit,
        "temperatureRmseC": round(rmse_cur, 2),
        "snowfallFactors": [round(x, 3) for x in snow_factors],
    }
    args.fixture.write_text(json.dumps(fixture, separators=(",", ":"), default=str))
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
