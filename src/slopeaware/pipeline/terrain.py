"""USGS 3DEP elevation, grade and curvature along a route.

The same steps as scripts/routes/real_terrain.py.
"""

import numpy as np

from ..elevation.dem import sample_corridor, usgs_3dep_sources
from ..elevation.processing import process_known
from ..elevation.structures import structure_spans
from ..elevation.terrain import curvature_statistics, grade_statistics
from .corridor import structures

DATASET_KEYS = (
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


def _r(values, digits=2):
    return [None if not np.isfinite(v) else round(float(v), digits) for v in values]


def elevation(ctx, points):
    """3DEP elevation at every route point; needs nothing but the route."""
    lat, lon, d = points.lat, points.lon, points.distance_m
    bbox = (lon.min() - 0.002, lat.min() - 0.002, lon.max() + 0.002, lat.max() + 0.002)
    sources = usgs_3dep_sources(ctx.client, bbox)
    for s in sources:
        if s.url.startswith("http"):
            ctx.client.check_host(s.url)
    expected = max(1, int(np.ceil(len(d) / 120)))
    return sample_corridor(
        lon,
        lat,
        sources,
        ctx.dem_cache,
        workers=ctx.workers,
        on_window=lambda n: (ctx.check(), ctx.progress("terrain", min(0.95, n / expected))),
    )


def terrain(ctx, points, frame, osm_body, sample):
    """Processed profile and its frontend fixture. Long gaps in the DEM stay unknown."""
    lat, lon, d = points.lat, points.lon, points.distance_m
    spans = structure_spans(lat, lon, d, structures(osm_body)) if osm_body else []
    p = process_known(d, sample.elevation_m, spans)
    z, grade = p["elevation_m"], p["grade_pct"]
    _, radius = curvature_statistics(d, frame.x_m.to_numpy(), frame.y_m.to_numpy(), grade)
    known = np.isfinite(z)
    stats = grade_statistics(d[known], z[known], grade[known])
    meta = sample.metadata
    retrieved = max(
        (s["retrieved_utc"] for s in meta["sources"] if s["retrieved_utc"]), default=None
    )
    fixture = {
        "distanceM": _r(d),
        "elevationM": _r(z),
        "rawElevationM": _r(p["elevation_raw_m"]),
        "gradePct": _r(grade),
        "radiusM": _r(radius),
        "structures": [
            {k: s[k] for k in ("start_m", "end_m", "kind", "source", "name") if k in s}
            for s in p["spans"]
        ],
        "provenance": {
            "provider": "USGS 3D Elevation Program (3DEP)",
            "datasets": [{k: s.get(k) for k in DATASET_KEYS} for s in meta["sources"]],
            "retrievedUtc": retrieved,
            "interpolation": meta["interpolation"],
            "sampleSpacingM": float(np.median(np.diff(d))),
            "smoothingSigmaM": p["settings"]["smoothing_sigma_m"],
            "gradeWindowM": p["settings"]["grade_window_m"],
            "spikeSamples": int(p["elevation_spike"].sum()),
            "structureSource": "OpenStreetMap bridge ways (ODbL) and DEM dip detection",
            "crossCheck2014P95M": None,
        },
    }
    summary = {
        "coverage": 1 - meta["missing_points"] / meta["points"],
        "filled_samples": int(p["elevation_filled"].sum()),
        "windows": len(sample.windows),
        "windows_downloaded": sum(w.get("downloaded", False) for w in sample.windows),
        "windows_failed": len(meta.get("failed_windows", [])),
        "max_uphill_at_m": stats["max_uphill_at_m"],
        "max_downhill_at_m": stats["max_downhill_at_m"],
        "highest_at_m": float(d[np.nanargmax(z)]),
    }
    return {"z": z, "grade": grade, "radius": radius}, fixture, summary
