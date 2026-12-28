"""Real road attributes and winter maintenance evidence for the Phase 9A Stowe route.

Matches OpenStreetMap ways (one Overpass request) and VTrans road centerlines to the 5 m route
samples, joins the processed terrain from scripts/routes/real_terrain.py, and writes CSV, GeoJSON, a
JSON summary and the frontend fixture. --offline uses only cached responses.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.maps.client import GeoClient
from slopeaware.roads import osm, vtrans
from slopeaware.roads.route_attributes import (
    coverage,
    frontend_fixture,
    match_quality,
    route_attributes,
    surface_profile,
)

ROOT = Path(__file__).resolve().parents[2]
USER_AGENT = "SlopeAware/0.1 (winter road accessibility research prototype)"
FOCUS = {
    "steep_climb": (8330.0, 8800.0),
    "steep_descent": (11130.0, 11210.0),
}
UNAVAILABLE = {
    "plowing_and_treatment_events": (
        "VTrans Plow Finder (plowtrucks.vtrans.vermont.gov) shows live truck positions only. "
        "The VTrans MATS daily work report layer holds one 2019 record near the route "
        "(litter picking) and no plowing, salting or sanding entries."
    ),
    "municipal": (
        "No public Town of Stowe winter maintenance or plow route dataset was found; the "
        "Town Class 1 village section stays unknown."
    ),
    "surface_condition": "Not observed. The frontend's snow and ice values remain simulated.",
}


class Offline:
    def get(self, url, **_):
        raise RuntimeError(f"Offline mode: no cached response for {url}")


def cached_at(client, url, params):
    path = client._cache_path(url, params)
    if path is None or not path.exists():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")


def flat(row):
    v = row["vtrans_attributes"] or {}
    w = row["winter"]
    return {
        "start_m": row["start_m"],
        "end_m": row["end_m"],
        "osm_way": row["osm_way"],
        "osm_confidence": row["osm_confidence"],
        "osm_ambiguous": row["osm_ambiguous"],
        "vtrans_id": row["vtrans_id"],
        "vtrans_confidence": row["vtrans_confidence"],
        "highway": row["highway"],
        "name": row["name"],
        "ref": row["ref"],
        "surface_tag": row["surface_tag"],
        "material": row["material"],
        "material_source": row["material_source"],
        "pavement": row["pavement"],
        "pavement_source": row["pavement_source"],
        "smoothness": row["smoothness"],
        "tracktype": row["tracktype"],
        "width_m": row["width_m"],
        "lanes": row["lanes"],
        "speed_limit_mph": row["speed_limit_mph"],
        "speed_limit_source": row["speed_limit_source"],
        "vtrans_speed_limit_mph": row["vtrans_speed_limit_mph"],
        "access": row["access"],
        "access_source": row["access_source"],
        "hgv": row["hgv"],
        "maxlength_m": row["maxlength_m"],
        "oneway": row["oneway"],
        "oneway_source": row["oneway_source"],
        "bridge": row["bridge"],
        "tunnel": row["tunnel"],
        "conditional_restrictions": json.dumps(row["conditional_restrictions"]) or None,
        "jurisdiction": row["jurisdiction"],
        "vtrans_aotclass": v.get("aotclass"),
        "vtrans_surface": v.get("surface"),
        "responsibility": w["responsibility"],
        "winter_maintenance_policy": w["winter_maintenance_policy"],
        "policy_source": w["policy_source"],
        "snow_priority": w["snow_priority"],
        "snow_priority_source": w["snow_priority_source"],
        "snow_priority_confidence": w["snow_priority_confidence"],
        "plowing_events": w["plowing_events"],
        "treatment_events": w["treatment_events"],
        "seasonal_closure": w["seasonal_closure"],
        "seasonal_closure_source": w["seasonal_closure_source"],
        "osm_tags": json.dumps(row["osm_tags"], sort_keys=True),
    }


def distribution(rows, key, total):
    out = {}
    for r in rows:
        value = r[key] if not callable(key) else key(r)
        value = "unknown" if value in (None, "unknown") else str(value)
        out[value] = out.get(value, 0.0) + r["end_m"] - r["start_m"]
    return {k: {"m": round(v, 1), "share": round(v / total, 4)} for k, v in sorted(out.items())}


def section(rows, controls, terrain, start, end):
    t = terrain[(terrain.distance_m >= start) & (terrain.distance_m <= end)]
    parts = [r for r in rows if r["end_m"] > start and r["start_m"] < end]
    return {
        "start_m": start,
        "end_m": end,
        "max_grade_pct": float(t.grade_pct.max()),
        "min_grade_pct": float(t.grade_pct.min()),
        "mean_grade_pct": float(
            100
            * (t.elevation_m.iloc[-1] - t.elevation_m.iloc[0])
            / (t.distance_m.iloc[-1] - t.distance_m.iloc[0])
        ),
        "min_reliable_radius_m": float(np.nanmin(np.abs(t.reliable_radius_m)))
        if t.reliable_radius_m.notna().any()
        else None,
        "intervals": [
            {
                k: r[k]
                for k in (
                    "start_m",
                    "end_m",
                    "osm_way",
                    "osm_confidence",
                    "highway",
                    "name",
                    "material",
                    "material_source",
                    "pavement",
                    "lanes",
                    "width_m",
                    "speed_limit_mph",
                    "speed_limit_source",
                    "access",
                    "access_source",
                    "hgv",
                    "maxlength_m",
                    "bridge",
                    "jurisdiction",
                    "osm_tags",
                )
            }
            | {"winter": r["winter"], "vtrans": r["vtrans_attributes"]}
            for r in parts
        ],
        "traffic_controls": [c for c in controls if start - 50 <= c["at_m"] <= end + 50],
    }


def relevant_sections(rows, terrain, steep_pct=8.0):
    """Steep runs (by the processed 30 m grade) with the road facts that apply to them."""
    d, g = terrain.distance_m.to_numpy(), terrain.grade_pct.to_numpy()
    steep = np.abs(g) >= steep_pct
    out = []
    edges = np.flatnonzero(np.diff(np.r_[False, steep, False]))
    for a, b in zip(edges[::2], edges[1::2]):
        start, end = float(d[a]), float(d[b - 1])
        if end - start < 20:
            continue
        parts = [r for r in rows if r["end_m"] > start and r["start_m"] < end]
        facts = sorted(
            {
                f
                for r in parts
                for f in (
                    f"{r['highway']} {r['name'] or '(unnamed)'}",
                    f"material {r['material']} ({r['material_source']})",
                    f"speed limit {r['speed_limit_mph']} mph ({r['speed_limit_source']})",
                    f"maintenance responsibility {r['winter']['responsibility']}",
                    *(["hgv=no"] if r["hgv"] == "no" else []),
                    *([f"maxlength {r['maxlength_m']} m"] if r["maxlength_m"] else []),
                    *(["bridge"] if r["bridge"] else []),
                    *(
                        ["winter maintenance policy unknown"]
                        if r["winter"]["winter_maintenance_policy"] is None
                        else []
                    ),
                )
            }
        )
        out.append(
            {
                "start_m": start,
                "end_m": end,
                "direction": "uphill" if g[a:b].mean() > 0 else "downhill",
                "max_abs_grade_pct": float(np.abs(g[a:b]).max()),
                "facts": facts,
            }
        )
    return out


def geojson(route, rows, controls):
    d = route.distance_m.to_numpy()
    features = []
    for r in rows:
        m = (d >= r["start_m"] - 2.5) & (d <= r["end_m"] + 2.5)
        coords = route.loc[m, ["lon", "lat"]].round(7).values.tolist()
        if len(coords) < 2:
            continue
        props = flat(r)
        props["osm_tags"] = r["osm_tags"]
        props["conditional_restrictions"] = r["conditional_restrictions"]
        props["winter"] = r["winter"]
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords},
                "properties": props,
            }
        )
    for c in controls:
        i = int(np.searchsorted(d, c["at_m"]).clip(0, len(d) - 1))
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(route.lon[i]), float(route.lat[i])],
                },
                "properties": {"kind": "traffic_control", **c},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--route", type=Path, default=ROOT / "data/processed/stowe_route.csv")
    ap.add_argument("--terrain", type=Path, default=ROOT / "data/processed/stowe_terrain.csv")
    ap.add_argument("--cache", type=Path, default=ROOT / "data/raw/api_cache")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--fixture", type=Path, default=ROOT / "frontend/src/data/stowe_road.json")
    args = ap.parse_args()

    route = pd.read_csv(args.route)
    terrain = pd.read_csv(args.terrain)
    d = route.distance_m.to_numpy()
    total = float(d[-1])
    bbox = (
        route.lon.min() - 0.002,
        route.lat.min() - 0.002,
        route.lon.max() + 0.002,
        route.lat.max() + 0.002,
    )
    client = GeoClient(
        user_agent=USER_AGENT,
        cache_dir=args.cache,
        cache_max_age_s=None if args.offline else 30 * 86400,
        **({"session": Offline()} if args.offline else {}),
    )
    osm_body = osm.fetch(client, bbox)
    vtrans_features = vtrans.fetch(client, bbox)
    osm_time = cached_at(client, osm.OVERPASS_URL, {"data": osm.overpass_query(bbox)})
    rows, controls, om, vm = route_attributes(
        route.lat, route.lon, d, osm_body, vtrans_features, osm_time
    )
    surface_profile(rows, total)

    final_start = next(
        r["start_m"] for r in rows if r["highway"] == "service" and r["start_m"] > 10000
    )
    focus = {name: section(rows, controls, terrain, a, b) for name, (a, b) in FOCUS.items()}
    focus["resort_access"] = section(rows, controls, terrain, final_start, total)
    conflicts = {}
    for r in rows:
        if r["speed_limit_source"] == "osm" and r["vtrans_speed_limit_mph"]:
            key = f"OSM {r['speed_limit_mph']:g} mph vs VTrans {r['vtrans_speed_limit_mph']:g} mph"
            if abs(r["speed_limit_mph"] - r["vtrans_speed_limit_mph"]) >= 5:
                conflicts[key] = conflicts.get(key, 0.0) + r["end_m"] - r["start_m"]
    explicit = [
        r
        for r in rows
        if r["access_source"] == "osm"
        or r["hgv"]
        or r["maxlength_m"]
        or r["conditional_restrictions"]
    ]
    restrictions = [
        {k: r[k] for k in ("start_m", "end_m", "osm_way", "access", "hgv", "maxlength_m")}
        | {"conditional": r["conditional_restrictions"]}
        for r in explicit
    ]
    unknown_access = [
        {k: r[k] for k in ("start_m", "end_m", "osm_way", "highway", "jurisdiction")}
        for r in rows
        if r["access_source"] == "unknown"
    ]
    provenance = {
        "osm": {
            "source": "OpenStreetMap via Overpass API, © OpenStreetMap contributors, ODbL",
            "data_timestamp": osm_body.get("osm3s", {}).get("timestamp_osm_base"),
            "retrieved_utc": osm_time,
        },
        "vtrans": {
            "source": "VTrans Road Centerline (TransRoad_RDS), ALL ROADS layer",
            "url": vtrans.ROADS_URL.removesuffix("/query"),
            "retrieved_utc": cached_at(client, vtrans.ROADS_URL, vtrans.query(bbox)),
        },
        "winter_policy": vtrans.SNOW_ICE_PLAN,
        "snow_priority": {
            "source": vtrans.SNOW_ICE_PLAN_PDF,
            "document": "VTrans Snow and Ice Control Plan, version 9/25/2025, approved 10/30/2025",
            "page": 10,
            "sha256": "bd2e39b2c5d38368d3fb44a43f0dd5817f1f0acf956a37100f200a61061bda13",
            "method": "Manual reading of the raster map by route; extent from VTrans jurisdiction",
            "scale": "1:1,000,000",
            "routes": vtrans.CORRIDOR_PRIORITY,
            "note": (
                "Town Class 1 and private sections of the route have no corridor priority. "
                "Priority describes intended service, not when a road was plowed or treated."
            ),
        },
        "unavailable": UNAVAILABLE,
    }
    summary = {
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "route_length_m": total,
        "provenance": provenance,
        "coverage": coverage(rows, total),
        "match_quality": {"osm": match_quality(d, om), "vtrans": match_quality(d, vm)},
        "highway_class": distribution(rows, "highway", total),
        "material": distribution(rows, "material", total),
        "pavement": distribution(rows, "pavement", total),
        "jurisdiction": distribution(rows, "jurisdiction", total),
        "speed_limit_mph": distribution(rows, "speed_limit_mph", total),
        "winter_maintenance_policy": distribution(
            rows, lambda r: r["winter"]["winter_maintenance_policy"], total
        ),
        "maintenance_responsibility": distribution(
            rows, lambda r: r["winter"]["responsibility"], total
        ),
        "seasonal_closure": distribution(rows, lambda r: r["winter"]["seasonal_closure"], total),
        "access_restrictions": restrictions,
        "unknown_access": unknown_access,
        "speed_limit_conflicts_m": {k: round(v, 1) for k, v in conflicts.items()},
        "traffic_controls": controls,
        "bridges": [
            {k: r[k] for k in ("start_m", "end_m", "osm_way", "name")} for r in rows if r["bridge"]
        ],
        "focus_sections": focus,
        "steep_sections_with_road_facts": relevant_sections(rows, terrain),
    }

    processed = ROOT / "data/processed"
    pd.DataFrame([flat(r) for r in rows]).to_csv(
        processed / "stowe_road_attributes.csv", index=False
    )
    (processed / "stowe_road_attributes.geojson").write_text(
        json.dumps(geojson(route, rows, controls), default=float)
    )
    (processed / "stowe_road_attributes_summary.json").write_text(
        json.dumps(summary, indent=1, default=float)
    )
    if args.fixture:
        args.fixture.write_text(
            json.dumps(
                frontend_fixture(
                    rows, controls, provenance, summary["coverage"], summary["match_quality"]
                ),
                separators=(",", ":"),
                default=float,
            )
        )

    c = summary["coverage"]
    print(f"{len(rows)} intervals; OSM match {summary['match_quality']['osm']}")
    print(f"VTrans match {summary['match_quality']['vtrans']}")
    print(f"Material {summary['material']}")
    print(f"Jurisdiction {summary['jurisdiction']}")
    print(
        f"Winter policy {c['winter_maintenance_policy']}; "
        f"events {c['plowing_and_treatment_events']}"
    )
    print(f"Controls {[(x['kind'], round(x['at_m'])) for x in controls]}")
    print(f"Requests {client.stats['requests']}, cache hits {client.stats['cache_hits']}")


if __name__ == "__main__":
    main()
