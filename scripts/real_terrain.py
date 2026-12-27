"""Real elevation and terrain analysis for the Phase 9A Stowe route.

Reads data/processed/stowe_route.csv (5 m samples) from scripts/demo_real_route.py, samples
USGS 3DEP elevation, removes bridge and spike artifacts, and writes CSV, GeoJSON, a JSON
summary, diagnostic plots and the frontend fixture. --offline uses only cached responses.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from slopeaware.elevation.dem import sample_corridor, usgs_3dep_sources  # noqa: E402
from slopeaware.elevation.processing import (  # noqa: E402
    GRADE_WINDOWS_M,
    process_profile,
    window_grade,
)
from slopeaware.elevation.structures import overpass_structures, structure_spans  # noqa: E402
from slopeaware.elevation.terrain import (  # noqa: E402
    combined_sections,
    compare_windows,
    curvature_statistics,
    grade_statistics,
)
from slopeaware.maps.client import GEOD, GeoClient  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "SlopeAware/0.1 (winter road accessibility research prototype)"


class Offline:
    def get(self, url, **_):
        raise RuntimeError(f"Offline mode: no cached response for {url}")


def lateral_offsets(lat, lon, offset_m):
    """Points offset_m to the left and right of the route direction at each sample."""
    az = GEOD.inv(lon[:-1], lat[:-1], lon[1:], lat[1:])[0]
    az = np.r_[az, az[-1]]
    left = GEOD.fwd(lon, lat, az - 90, np.full(len(lat), offset_m))
    right = GEOD.fwd(lon, lat, az + 90, np.full(len(lat), offset_m))
    return (left[0], left[1]), (right[0], right[1])


def round_floats(value, digits=3):
    if isinstance(value, float):
        return round(value, digits) if np.isfinite(value) else None
    if isinstance(value, dict):
        return {k: round_floats(v, digits) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [round_floats(v, digits) for v in value]
    if isinstance(value, np.generic):
        return round_floats(value.item(), digits)
    return value


def cross_checks(df, sources, cache, offline, d, z_raw, processed):
    settings = {
        k: processed["settings"][k]
        for k in ("smoothing_sigma_m", "grade_window_m", "spike_threshold_m", "max_step_grade_pct")
    }
    """Agreement with an older lidar survey, the 10 m seamless DEM and terrain beside the road."""
    out = {}
    road = ~processed["elevation_structure"]
    for label, keep in {
        "lidar_2014_1m": lambda s: s.product == "1m" and "2014" in s.name,
        "seamless_1_3_arcsec": lambda s: s.product == "13",
    }.items():
        chosen = [s for s in sources if keep(s)]
        other = sample_corridor(df.lon, df.lat, chosen, cache, offline=offline).elevation_m
        diff = (other - z_raw)[road]
        alt = process_profile(d, other, processed["spans"], **settings)
        grade_diff = np.abs(alt["grade_pct"] - processed["grade_pct"])
        out[label] = {
            "sources": sorted({s.name for s in chosen}),
            "coverage": float(np.isfinite(other).mean()),
            "median_diff_m": float(np.nanmedian(diff)),
            "p95_abs_diff_m": float(np.nanpercentile(np.abs(diff), 95)),
            "p95_abs_30m_grade_diff_pct": float(np.percentile(grade_diff, 95)),
            "max_abs_30m_grade_diff_pct": float(grade_diff.max()),
            "max_abs_30m_grade_diff_at_m": float(d[grade_diff.argmax()]),
            "elevation_gain_m": float(np.diff(alt["elevation_m"]).clip(min=0).sum()),
            "elevation_m": other,
        }
    primary = [s for s in sources if s.product == "1m" and "2014" not in s.name]
    left, right = lateral_offsets(df.lat.values, df.lon.values, 4.0)
    zl = sample_corridor(*left, primary, cache, offline=offline).elevation_m
    zr = sample_corridor(*right, primary, cache, offline=offline).elevation_m
    cross = 100 * (zl - zr) / 8.0
    side = np.abs(z_raw - (zl + zr) / 2)
    out["lateral_4m"] = {
        "median_abs_cross_slope_pct": float(np.nanmedian(np.abs(cross[road]))),
        "p95_abs_cross_slope_pct": float(np.nanpercentile(np.abs(cross[road]), 95)),
        "share_centre_off_mean_by_over_0_5m": float(np.nanmean(side[road] > 0.5)),
        "cross_slope_pct": cross,
    }
    return out


def plot(path, d, p, checks, spans, highlights):
    fig, axes = plt.subplots(4, 1, figsize=(13, 13), sharex=True, constrained_layout=True)
    km = d / 1000
    ax = axes[0]
    ax.plot(km, p["elevation_raw_m"], color="#9ca3af", lw=1, label="Raw 3DEP 1 m (bilinear)")
    ax.plot(km, p["elevation_m"], color="#2563eb", lw=1.4, label="Processed")
    for s in spans:
        ax.axvspan(s["start_m"] / 1000, s["end_m"] / 1000, color="#f59e0b", alpha=0.25, lw=0)
    ax.set_ylabel("Elevation (m, NAVD88)")
    ax.legend(loc="upper left")
    ax.set_title("Stowe route: USGS 3DEP elevation, raw and processed (orange: bridges)")

    ax = axes[1]
    ax.plot(km, p["elevation_raw_m"] - p["elevation_m"], color="#6b7280", lw=0.8)
    ax.set_ylabel("Raw − processed (m)")
    ax.axhline(0, color="black", lw=0.5)

    ax = axes[2]
    for w, color in ((10, "#d1d5db"), (30, "#2563eb"), (100, "#111827")):
        g = window_grade(d, p["elevation_m"], w)
        ax.plot(km, g, lw=1.4 if w == 30 else 0.9, color=color, label=f"{w} m window")
    raw_step = np.clip(p["raw_step_grade_pct"], -40, 40)
    ax.plot(km, raw_step, lw=0.5, color="#ef4444", alpha=0.5, label="Raw 5 m steps (clipped ±40)")
    for t in (8, -8):
        ax.axhline(t, color="#f59e0b", lw=0.6, ls="--")
    for h in highlights:
        ax.annotate(h["label"], (h["at_m"] / 1000, h["grade"]), fontsize=8)
    ax.set_ylim(-20, 20)
    ax.set_ylabel("Grade (%)")
    ax.legend(loc="upper left", ncol=4, fontsize=8)

    ax = axes[3]
    for key, color in (("lidar_2014_1m", "#7c3aed"), ("seamless_1_3_arcsec", "#059669")):
        ax.plot(
            km,
            checks[key]["elevation_m"] - p["elevation_raw_m"],
            lw=0.8,
            color=color,
            label=f"{key} − 2023 lidar",
        )
    ax.set_ylim(-6, 6)
    ax.axhline(0, color="black", lw=0.5)
    ax.set_ylabel("Difference (m)")
    ax.set_xlabel("Distance along route (km)")
    ax.legend(loc="upper left", fontsize=8)
    fig.savefig(path, dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(1, len(spans), figsize=(4 * len(spans), 3.2), constrained_layout=True)
    for ax, s in zip(np.atleast_1d(axes), spans):
        m = (d >= s["start_m"] - 60) & (d <= s["end_m"] + 60)
        ax.plot(d[m], p["elevation_raw_m"][m], ".-", color="#9ca3af", ms=3, label="Raw")
        ax.plot(d[m], p["elevation_corrected_m"][m], color="#f59e0b", label="Bridged")
        ax.plot(d[m], p["elevation_m"][m], color="#2563eb", label="Processed")
        ax.set_title(
            f"{s['kind']} {s['start_m']:.0f}–{s['end_m']:.0f} m ({s['source']})", fontsize=9
        )
        ax.set_xlabel("Distance (m)")
    np.atleast_1d(axes)[0].set_ylabel("Elevation (m)")
    np.atleast_1d(axes)[0].legend(fontsize=8)
    fig.savefig(path.with_name(path.stem + "_structures.png"), dpi=130)
    plt.close(fig)


def segments_geojson(df, d, z, grade, radius, length_m=100):
    features = []
    for start in np.arange(0, d[-1], length_m):
        m = (d >= start) & (d <= start + length_m)
        idx = np.flatnonzero(m)
        if len(idx) < 2:
            continue
        r = np.abs(radius[idx])
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": df.loc[idx, ["lon", "lat"]].round(7).values.tolist(),
                },
                "properties": {
                    "kind": "segment",
                    "start_m": float(d[idx[0]]),
                    "end_m": float(d[idx[-1]]),
                    "elevation_start_m": float(z[idx[0]]),
                    "elevation_end_m": float(z[idx[-1]]),
                    "mean_grade_pct": float(
                        100 * (z[idx[-1]] - z[idx[0]]) / (d[idx[-1]] - d[idx[0]])
                    ),
                    "max_abs_grade_pct": float(np.abs(grade[idx]).max()),
                    "min_reliable_radius_m": float(np.nanmin(r)) if np.isfinite(r).any() else None,
                },
            }
        )
    return features


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--route", type=Path, default=ROOT / "data/processed/stowe_route.csv")
    ap.add_argument("--cache", type=Path, default=ROOT / "data/raw")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--products", default="1m,13", help="3DEP products, best first")
    ap.add_argument("--grade-window", type=float, default=30.0)
    ap.add_argument("--smoothing-sigma", type=float, default=5.0)
    ap.add_argument("--no-osm-structures", action="store_true")
    ap.add_argument("--fixture", type=Path, default=ROOT / "frontend/src/data/stowe_terrain.json")
    args = ap.parse_args()

    df = pd.read_csv(args.route)
    d = df.distance_m.to_numpy()
    bbox = (df.lon.min() - 0.002, df.lat.min() - 0.002, df.lon.max() + 0.002, df.lat.max() + 0.002)
    client = GeoClient(
        user_agent=USER_AGENT,
        cache_dir=args.cache / "api_cache",
        cache_max_age_s=None if args.offline else 30 * 86400,
        **({"session": Offline()} if args.offline else {}),
    )
    dem_cache = args.cache / "dem_cache"
    sources = usgs_3dep_sources(client, bbox, products=tuple(args.products.split(",")))
    primary = [s for s in sources if not (s.product == "1m" and "2014" in s.name)]
    sample = sample_corridor(df.lon, df.lat, primary, dem_cache, offline=args.offline)
    if sample.metadata["missing_points"]:
        print(f"Warning: {sample.metadata['missing_points']} samples have no DEM value")

    spans = []
    if not args.no_osm_structures:
        spans = structure_spans(df.lat, df.lon, d, overpass_structures(client, bbox))
    p = process_profile(
        d,
        sample.elevation_m,
        spans,
        smoothing_sigma_m=args.smoothing_sigma,
        grade_window_m=args.grade_window,
    )
    z, grade = p["elevation_m"], p["grade_pct"]
    stats = grade_statistics(d, z, grade)
    raw_stats = grade_statistics(d, p["elevation_raw_m"], window_grade(d, p["elevation_raw_m"], 5))
    windows = compare_windows(d, z)
    curves, radius = curvature_statistics(d, df.x_m.to_numpy(), df.y_m.to_numpy(), grade)
    combined = combined_sections(d, grade, radius)
    checks = cross_checks(df, sources, dem_cache, args.offline, d, p["elevation_raw_m"], p)

    out = pd.DataFrame(
        {
            "index": df["index"],
            "lat": df.lat,
            "lon": df.lon,
            "distance_m": d,
            "x_m": df.x_m,
            "y_m": df.y_m,
            "dem_source": [primary[i].name if i >= 0 else "" for i in sample.source_index],
            "elevation_raw_m": p["elevation_raw_m"],
            "elevation_corrected_m": p["elevation_corrected_m"],
            "elevation_m": z,
            "filled": p["elevation_filled"],
            "spike": p["elevation_spike"],
            "structure": p["elevation_structure"],
            "raw_step_grade_pct": p["raw_step_grade_pct"],
            "grade_pct": grade,
            **{f"grade_{w}m_pct": window_grade(d, z, w) for w in GRADE_WINDOWS_M},
            "reliable_radius_m": radius,
            "cross_slope_4m_pct": checks["lateral_4m"]["cross_slope_pct"],
            "elevation_2014_lidar_m": checks["lidar_2014_1m"]["elevation_m"],
            "elevation_1_3_arcsec_m": checks["seamless_1_3_arcsec"]["elevation_m"],
        }
    )
    processed = ROOT / "data/processed"
    out.round(4).to_csv(processed / "stowe_terrain.csv", index=False)

    sharpest = curves["sharpest_reliable_curves"][0] if curves["sharpest_reliable_curves"] else None
    key = {
        "steepest_uphill": {
            "at_m": stats["max_uphill_at_m"],
            "grade_pct": stats["max_uphill_grade_pct"],
        },
        "steepest_downhill": {
            "at_m": stats["max_downhill_at_m"],
            "grade_pct": stats["max_downhill_grade_pct"],
        },
        "longest_steep_uphill": stats["longest_steep_uphill"],
        "longest_steep_downhill": stats["longest_steep_downhill"],
        "sharpest_reliable_curve": sharpest,
        "combined_sections": combined,
    }
    retrieved = max(
        (s["retrieved_utc"] for s in sample.metadata["sources"] if s["retrieved_utc"]), default=None
    )
    for k in ("lidar_2014_1m", "seamless_1_3_arcsec", "lateral_4m"):
        checks[k].pop("elevation_m", None)
        checks[k].pop("cross_slope_pct", None)
    summary = round_floats(
        {
            "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "route": str(args.route.relative_to(ROOT)),
            "elevation": {
                **sample.metadata,
                "retrieved_utc": retrieved,
                "vertical_units": "metres",
                "surface": "bare-earth terrain, not road deck",
            },
            "structures": {
                "source": "OpenStreetMap bridge/tunnel ways via Overpass, plus DEM dips",
                "spans": p["spans"],
            },
            "processing": {
                **p["settings"],
                "missing_samples": int(p["elevation_filled"].sum()),
                "spike_samples": int(p["elevation_spike"].sum()),
                "spike_at_m": d[p["elevation_spike"]].tolist(),
                "structure_samples": int(p["elevation_structure"].sum()),
                "raw_discontinuity_intervals": int(len(p["raw_discontinuities"])),
                "raw_discontinuity_at_m": d[p["raw_discontinuities"]].tolist(),
                "remaining_discontinuity_intervals": int(len(p["remaining_discontinuities"])),
            },
            "terrain": stats,
            "raw_profile_for_comparison": {
                k: raw_stats[k]
                for k in (
                    "elevation_gain_m",
                    "elevation_loss_m",
                    "max_uphill_grade_pct",
                    "max_downhill_grade_pct",
                )
            },
            "grade_windows": windows,
            "curvature": curves,
            "key_locations": key,
            "cross_checks": checks,
        }
    )
    (processed / "stowe_terrain_summary.json").write_text(json.dumps(summary, indent=1))

    features = segments_geojson(df, d, z, grade, radius)
    for s in p["spans"]:
        m = (d >= s["start_m"]) & (d <= s["end_m"])
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": df.loc[m, ["lon", "lat"]].round(7).values.tolist(),
                },
                "properties": {**s, "kind": s["kind"]},
            }
        )
    for name, item in key.items():
        for entry in item if isinstance(item, list) else [item]:
            if not entry:
                continue
            at = entry.get("at_m", entry.get("peak_at_m", entry.get("start_m")))
            i = int(np.searchsorted(d, at))
            features.append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [df.lon[i], df.lat[i]]},
                    "properties": {"kind": name, **entry},
                }
            )
    (processed / "stowe_terrain.geojson").write_text(
        json.dumps(round_floats({"type": "FeatureCollection", "features": features}, 7))
    )

    outputs = ROOT / "outputs"
    outputs.mkdir(exist_ok=True)
    highlights = [
        {
            "label": "steepest up",
            "at_m": stats["max_uphill_at_m"],
            "grade": stats["max_uphill_grade_pct"],
        },
        {
            "label": "steepest down",
            "at_m": stats["max_downhill_at_m"],
            "grade": stats["max_downhill_grade_pct"],
        },
    ]
    plot(
        outputs / "stowe_elevation_diagnostics.png",
        d,
        p,
        {
            k: {"elevation_m": out[c].to_numpy()}
            for k, c in (
                ("lidar_2014_1m", "elevation_2014_lidar_m"),
                ("seamless_1_3_arcsec", "elevation_1_3_arcsec_m"),
            )
        },
        p["spans"],
        highlights,
    )

    if args.fixture:
        fixture = round_floats(
            {
                "distanceM": d.tolist(),
                "elevationM": z.tolist(),
                "rawElevationM": p["elevation_raw_m"].tolist(),
                "gradePct": grade.tolist(),
                "radiusM": [float(r) if np.isfinite(r) else None for r in radius],
                "structures": [
                    {k: s[k] for k in ("start_m", "end_m", "kind", "source", "name") if k in s}
                    for s in p["spans"]
                ],
                "provenance": {
                    "provider": "USGS 3D Elevation Program (3DEP)",
                    "datasets": [
                        {
                            k: s[k]
                            for k in (
                                "title",
                                "product",
                                "acquisition_start",
                                "acquisition_end",
                                "vertical_datum",
                                "crs",
                                "nominal_resolution_m",
                                "points",
                                "url",
                            )
                        }
                        for s in sample.metadata["sources"]
                    ],
                    "retrievedUtc": retrieved,
                    "interpolation": sample.metadata["interpolation"],
                    "sampleSpacingM": float(np.median(np.diff(d))),
                    "smoothingSigmaM": args.smoothing_sigma,
                    "gradeWindowM": args.grade_window,
                    "spikeSamples": int(p["elevation_spike"].sum()),
                    "structureSource": "OpenStreetMap bridge ways (ODbL) and DEM dip detection",
                    "crossCheck2014P95M": checks["lidar_2014_1m"]["p95_abs_diff_m"],
                },
            },
            2,
        )
        args.fixture.write_text(json.dumps(fixture, separators=(",", ":")))

    t = summary["terrain"]
    print(
        f"Elevation {t['min_elevation_m']}–{t['max_elevation_m']} m, "
        f"gain {t['elevation_gain_m']} m, "
        f"loss {t['elevation_loss_m']} m, net grade {t['net_grade_pct']}%"
    )
    print(
        f"Steepest uphill {t['max_uphill_grade_pct']}% at {t['max_uphill_at_m']} m; "
        f"downhill {t['max_downhill_grade_pct']}% at {t['max_downhill_at_m']} m"
    )
    print(
        f"Sharpest reliable curve {sharpest}; bridges {len(p['spans'])}; "
        f"spikes {int(p['elevation_spike'].sum())}; requests {client.stats['requests']}, "
        f"cache hits {client.stats['cache_hits']}"
    )


if __name__ == "__main__":
    main()
