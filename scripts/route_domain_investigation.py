"""Where a live route's out-of-domain grade and curvature come from.

Replays a saved live analysis from the HTTP cache (no network), recomputes the window inputs
and locates each extreme along the route: raw DEM against the smoothed profile, the map line
at every smoothing, road classes, junctions and the route ends.

    python scripts/route_domain_investigation.py b959b088eb130691 --fixture stowe_driveway

--fixture also writes the open_meteo window inputs (no places or coordinates) as a
regression case under tests/fixtures/route_domain.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer

from slopeaware.api.app import make_client
from slopeaware.api.config import Settings
from slopeaware.elevation.dem import bilinear
from slopeaware.maps.client import GeoClient
from slopeaware.maps.route import GEOD
from slopeaware.ml import frozen
from slopeaware.pipeline import Context, analyze
from slopeaware.pipeline import model as mi
from slopeaware.terrain.curvature import point_curvature
from slopeaware.terrain.features import interval_grades

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed/route_domain"
FIXTURES = ROOT / "tests/fixtures/route_domain"


class Replay(GeoClient):
    def _get_json(self, url, params, max_age_s=...):
        return super()._get_json(url, params, None)


def replay(route_id):
    route = json.loads((ROOT / f"data/api/routes/{route_id}.json").read_text())
    job = next(
        json.loads(p.read_text())
        for p in sorted((ROOT / "data/api/analyses").glob("*.json"))
        if json.loads(p.read_text())["request"]["route_id"] == route_id
    )
    s = Settings(offline=True)
    client = make_client(s)
    client.__class__ = Replay
    lat = [c[1] for c in route["coordinates"]]
    lon = [c[0] for c in route["coordinates"]]
    ctx = Context(client=client, dem_cache=s.dem_cache, workers=4)
    res = analyze(ctx, lat, lon, job["request"]["departure_utc"], now=job["created_utc"])
    if res["errors"] or client.stats.get("requests"):
        raise RuntimeError(f"Replay incomplete: {res['errors']} {dict(client.stats)}")
    return route, res


def cached_dem(lon, lat, prefix="USGS_1M_"):
    """Bilinear samples from cached 1 m lidar windows (30 m buffer) that hold every point."""
    for path in sorted(Settings().dem_cache.glob(prefix + "*.tif")):
        with rasterio.open(path) as dst:
            x, y = Transformer.from_crs("EPSG:4326", dst.crs, always_xy=True).transform(lon, lat)
            z = bilinear(dst.read(1), dst.transform, x, y, dst.nodata)
        if np.isfinite(z).all():
            return z, path.name
    raise RuntimeError("No cached lidar window covers the offset line")


def offsets(points, start_m, shifts=(-5.0, -2.5, 0.0, 2.5, 5.0)):
    """Driveway grades with the map line moved sideways: how much a few metres of position
    error on a side slope changes the profile."""
    d = points.distance_m
    sel = d >= start_m
    lat, lon, x = points.lat[sel], points.lon[sel], d[sel]
    az = GEOD.inv(lon[:-1], lat[:-1], lon[1:], lat[1:])[0]
    az = np.append(az, az[-1])
    out = {}
    for s in shifts:
        lo, la, _ = GEOD.fwd(lon, lat, az + 90, np.full(len(lon), s))
        z, tile = cached_dem(lo, la)
        g20 = (np.interp(x[:-4] + 20, x, z) - z[:-4]) / 20 * 100
        out[str(s)] = dict(
            tile=tile,
            rise_m=float(z[-1] - z[0]),
            mean_pct=float((z[-1] - z[0]) / (x[-1] - x[0]) * 100),
            max_5m_pct=float(np.max(np.diff(z) / np.diff(x) * 100)),
            max_20m_pct=float(g20.max()),
        )
    return out


def extremes(m, sigma):
    """Per window: max 5 m uphill grade and min radius with their route positions."""
    src = m["source"]
    d = src["points"].distance_m
    spacing = float(np.median(np.diff(d)))
    x, y = mi.smoothed(src["frame"].x_m.to_numpy(), src["frame"].y_m.to_numpy(), spacing, sigma)
    rows = []
    for w in m["windows"]:
        i, j = np.searchsorted(d, [w.start_m, w.end_m])
        idx = mi.window_index(d, i, j, spacing)
        dw = d[idx] - d[i]
        geo = mi.geometry(dw, x[idx], y[idx])
        k = point_curvature(geo)
        g = interval_grades(mi.RoadProfile(dw, src["z"][idx]))
        a, b = int(np.argmax(g)), int(np.argmax(abs(k)))
        rows.append(
            dict(
                window=w.index,
                start_m=w.start_m,
                end_m=w.end_m,
                sigma_m=sigma,
                max_uphill_pct=float(g[a]),
                max_uphill_at_m=float(d[idx][a]),
                min_radius_m=float(1 / abs(k[b])) if k[b] else np.inf,
                min_radius_at_m=float(d[idx][b]),
                radius_from_end_m=float(d[-1] - d[idx][b]),
            )
        )
    return rows


def fixture(name, m):
    rows = m["rows"].xs("open_meteo", level="provider", drop_level=False).reset_index()
    out = dict(
        windows=[
            dict(index=w.index, start_m=w.start_m, end_m=w.end_m, info=w.info) for w in m["windows"]
        ],
        rows=json.loads(rows.to_json(orient="split", index=False)),
    )
    FIXTURES.mkdir(parents=True, exist_ok=True)
    (FIXTURES / f"{name}.json").write_text(json.dumps(out, separators=(",", ":")))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("route_id")
    ap.add_argument("--fixture", help="name for the regression fixture")
    args = ap.parse_args()
    route_id = args.route_id
    route, res = replay(route_id)
    m = res["model_inputs"]
    src = m["source"]
    base = m["rows"].xs(("open_meteo", 10.0), level=("provider", "smoothing_m"))
    dom = frozen.domain()
    info = {w.index: w.info for w in m["windows"]}
    flagged = []
    for (scenario, w), row in base.iterrows():
        _, reasons = frozen.check(row, info[w], dom)
        flagged += [
            dict(scenario=scenario, window=w, **r) for r in reasons if r["status"] == "outside"
        ]
    ext = pd.DataFrame([r for s in mi.SMOOTHING_M for r in extremes(m, s)])
    d = src["points"].distance_m
    t = res["terrain"]
    raw = np.array([np.nan if v is None else v for v in t["rawElevationM"]], float)
    tail = d >= d[-1] - 200
    head = d <= 200
    out = dict(
        route=dict(
            id=route_id,
            snap_m=route["snap_m"],
            length_m=float(d[-1]),
            osrm_vertices=len(route["coordinates"]),
        ),
        outside=pd.DataFrame(flagged)
        .drop_duplicates(["window", "feature", "message"])
        .to_dict("records"),
        extremes=ext.to_dict("records"),
        roads=[
            {k: r[k] for k in ("start_m", "end_m", "highway", "name", "material", "osm_way")}
            for r in res["road"]["intervals"]
            if r["end_m"] > d[-1] - 4000
        ],
        tail=dict(
            raw_rise_m=float(raw[tail][-1] - raw[tail][0]),
            smoothed_rise_m=float(src["z"][tail][-1] - src["z"][tail][0]),
            raw_max_5m_grade_pct=float(np.nanmax(np.diff(raw[tail]) / np.diff(d[tail]) * 100)),
        ),
        head=dict(raw_rise_m=float(raw[head][-1] - raw[head][0])),
        lateral_offsets=offsets(src["points"], d[-1] - 145),
        window_features=base.xs("none", level="scenario")[
            [
                "max_uphill_grade_pct",
                "min_turn_radius_m",
                "max_abs_curvature_per_m",
            ]
        ]
        .reset_index()
        .to_dict("records"),
    )
    if args.fixture:
        fixture(args.fixture, m)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{route_id}.json").write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()
