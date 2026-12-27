"""Real road windows for Dataset V2 from Geofabrik OSM extracts and USGS 3DEP elevation.

New England is cut into cells of 0.5° × 0.4°. Whole cells go to train, validation or the reserved
test split, and windows are drawn only from a cell's core, 5 km inside its edges, so windows in
different cells are at least 10 km apart. Cells within 15 km of any route used so far are
development cells and supply no windows. A road corridor (OSM ref, else name) belongs to the
first split it is drawn in, and no OSM edge is used twice, so no geometry is shared or reversed.
"""

from collections import Counter, defaultdict

import numpy as np
import pandas as pd
import pyogrio
from pyproj import Geod, Transformer

from ..elevation.dem import sample_corridor, usgs_3dep_sources
from ..elevation.processing import process_profile
from ..elevation.structures import structure_spans
from ..roads.osm import length_m, material, width_basis
from ..roads.surface import SurfaceMaterial

STATES = ("vermont", "new-hampshire", "maine", "massachusetts", "connecticut", "rhode-island")
STRATA = {
    "main": ("trunk", "primary", "secondary"),
    "rural": ("tertiary", "unclassified"),
    "residential": ("residential", "living_street"),
    "private": ("service", "track"),
}
CLASSES = tuple(c for group in STRATA.values() for c in group)
# Phase 10C.3B: highways, ramps and specific road situations, as edge selectors.
LINKS = ("motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link")
EXPANDED_CLASSES = (*CLASSES, "motorway", *LINKS)
UNPAVED = ("gravel", "dirt", "compacted", "fine_gravel", "unpaved", "ground")


def _service(edge):
    return edge["tags"].get("service")


EXPANDED = {
    "motorway": lambda e: e["highway"] == "motorway",
    "ramp": lambda e: e["highway"] in LINKS,
    "main": lambda e: e["highway"] in STRATA["main"],
    "rural": lambda e: e["highway"] in STRATA["rural"],
    "residential": lambda e: e["highway"] in STRATA["residential"],
    "private": lambda e: (
        e["highway"] == "track" or (e["highway"] == "service" and _service(e) == "driveway")
    ),
    "parking": lambda e: e["highway"] == "service" and _service(e) in ("parking_aisle", "parking"),
    "unpaved": lambda e: e["tags"].get("surface", "").split(";")[0] in UNPAVED,
    "bridge": lambda e: (
        e["tags"].get("bridge", "no") != "no" or e["tags"].get("tunnel", "no") != "no"
    ),
}
SHORT = ("private", "parking", "ramp")
BOUNDS = (-73.75, 41.0, -66.75, 47.4)
NY_BOUNDS = (-79.85, 40.45, -73.75, 45.05)
CELL = (0.5, 0.4)
CORE_M = 5000.0
DEV_BUFFER_M = 15000.0
SPACING_M = 5.0
MIN_LENGTH_M = 200.0
MAX_LENGTH_M = 1950.0
GEOD = Geod(ellps="WGS84")


def parse_tags(text):
    if not isinstance(text, str) or not text:
        return {}
    out = {}
    for part in text.split('","'):
        k, _, v = part.strip('"').partition('"=>"')
        out[k] = v
    return out


def cell_table(base_seed, development, fractions=(0.7, 0.15, 0.15), bounds=BOUNDS, prefix="c"):
    """Cells with their split. development: (lon, lat) arrays of every route used so far."""
    west, south, east, north = bounds
    rows = [
        dict(
            cell=f"{prefix}{i:02d}_{j:02d}",
            west=lon,
            south=lat,
            east=lon + CELL[0],
            north=lat + CELL[1],
        )
        for i, lon in enumerate(np.arange(west, east - 1e-9, CELL[0]))
        for j, lat in enumerate(np.arange(south, north - 1e-9, CELL[1]))
    ]
    t = pd.DataFrame(rows)
    lon, lat = development
    near = []
    for r in t.itertuples():
        cx = np.clip(lon, r.west, r.east)
        cy = np.clip(lat, r.south, r.north)
        near.append(bool((GEOD.inv(lon, lat, cx, cy)[2] < DEV_BUFFER_M).any()))
    order = np.random.default_rng(base_seed).permutation(len(t))
    cut = np.cumsum(np.array(fractions) / sum(fractions)) * len(t)
    split = np.array(["train"] * len(t), dtype=object)
    split[order[int(cut[0]) : int(cut[1])]] = "validation"
    split[order[int(cut[1]) :]] = "test"
    t["split"] = np.where(near, "development", split)
    return t


def subcells(cells, parts=(2, 2), inset_m=2500.0):
    """Split each cell into parts that inherit its split; cores are inset by inset_m."""
    rows = []
    for c in cells.itertuples():
        dx, dy = (c.east - c.west) / parts[0], (c.north - c.south) / parts[1]
        for i in range(parts[0]):
            for j in range(parts[1]):
                rows.append(
                    dict(
                        cell=f"{c.cell}_{i}{j}",
                        parent=c.cell,
                        west=c.west + i * dx,
                        south=c.south + j * dy,
                        east=c.west + (i + 1) * dx,
                        north=c.south + (j + 1) * dy,
                        split=c.split,
                        core_m=inset_m,
                    )
                )
    return pd.DataFrame(rows)


def _core(cell):
    lat0 = (cell.south + cell.north) / 2
    inset = getattr(cell, "core_m", CORE_M)
    dy = inset / 111_000
    dx = inset / (111_000 * np.cos(np.radians(lat0)))
    return cell.west + dx, cell.south + dy, cell.east - dx, cell.north - dy


def read_state(path, classes=CLASSES):
    where = "highway IN ({})".format(",".join(f"'{c}'" for c in classes))
    lines = pyogrio.read_dataframe(
        path, layer="lines", where=where, columns=["osm_id", "name", "highway", "other_tags"]
    )
    points = pyogrio.read_dataframe(
        path,
        layer="points",
        where="highway IN ('stop','traffic_signals')",
        columns=["osm_id", "highway"],
    )
    return lines, points


def _key(lon, lat):
    return (round(lon * 1e7), round(lat * 1e7))


class Graph:
    """OSM ways split at shared vertices into edges, in a local metric frame."""

    def __init__(self, lines, lat0):
        self.kx = 111_320 * np.cos(np.radians(lat0))
        self.ky = 110_540
        coords = [np.asarray(g.coords) for g in lines.geometry]
        count = Counter(k for c in coords for k in {_key(*p) for p in c})
        self.edges, self.adj = [], defaultdict(list)
        for w, (c, row) in enumerate(zip(coords, lines.itertuples(), strict=True)):
            keys = [_key(*p) for p in c]
            cut = [0, *[i for i in range(1, len(c) - 1) if count[keys[i]] > 1], len(c) - 1]
            t = parse_tags(row.other_tags)
            for a, b in zip(cut, cut[1:]):
                if b <= a:
                    continue
                e = len(self.edges)
                name = row.name if isinstance(row.name, str) else None
                self.edges.append(
                    dict(
                        way=w,
                        osm_id=row.osm_id,
                        coords=c[a : b + 1],
                        highway=row.highway,
                        name=name,
                        tags=t,
                    )
                )
                self.adj[keys[a]].append((e, 1))
                self.adj[keys[b]].append((e, -1))

    def xy(self, c):
        return np.c_[c[:, 0] * self.kx, c[:, 1] * self.ky]

    def allowed(self, e, direction):
        t = self.edges[e]["tags"]
        oneway = t.get("oneway") or ("yes" if t.get("junction") == "roundabout" else "no")
        return not ((oneway == "yes" and direction < 0) or (oneway == "-1" and direction > 0))

    def oriented(self, e, direction):
        c = self.edges[e]["coords"]
        return c if direction > 0 else c[::-1]


def _heading(xy, end):
    v = xy[-1] - xy[-2] if end else xy[1] - xy[0]
    return np.arctan2(v[1], v[0])


def corridor(edge):
    t = edge["tags"]
    return t.get("ref") or edge["name"] or f"way{edge['osm_id']}"


def walk(graph, start, rng, target_m, used, core, turn_p=0.35):
    """A path of edges from start until target_m, turning at a junction with probability turn_p."""
    west, south, east, north = core
    path, length, direction = [], 0.0, 1 if rng.random() < 0.5 else -1
    e = start
    if not graph.allowed(e, direction):
        direction = -direction
    turned = False
    while True:
        if e in used or any(e == p for p, _ in path) or not graph.allowed(e, direction):
            break
        c = graph.oriented(e, direction)
        if not ((c[:, 0] > west) & (c[:, 0] < east) & (c[:, 1] > south) & (c[:, 1] < north)).all():
            break
        path.append((e, direction))
        xy = graph.xy(c)
        length += np.hypot(*np.diff(xy, axis=0).T).sum()
        if length >= target_m:
            break
        options = []
        h = _heading(xy, True)
        for nxt, d2 in graph.adj[_key(*c[-1])]:
            if nxt == e or nxt in used or not graph.allowed(nxt, d2):
                continue
            turn = abs(
                (_heading(graph.xy(graph.oriented(nxt, d2)), False) - h + np.pi) % (2 * np.pi)
                - np.pi
            )
            same = corridor(graph.edges[nxt]) == corridor(graph.edges[e])
            options.append((turn, not same, nxt, d2))
        if not options:
            break
        junctions = [o for o in options if np.radians(45) <= o[0] <= np.radians(135)]
        if junctions and not turned and rng.random() < turn_p:
            pick = junctions[int(rng.integers(len(junctions)))]
            turned = True
        else:
            pick = min(options, key=lambda o: (o[0] > np.radians(30), o[1], o[0]))
            if pick[0] > np.radians(60):
                break
        e, direction = pick[2], pick[3]
    return path, length, turned


def assemble(graph, path, target_m):
    """Resampled lon/lat, distance, attribute pieces and vertex distances, cut at target_m."""
    parts = [graph.oriented(e, direction) for e, direction in path]
    pts = np.vstack([parts[0], *[c[1:] for c in parts[1:]]])
    s = np.r_[0, np.cumsum(GEOD.inv(pts[:-1, 0], pts[:-1, 1], pts[1:, 0], pts[1:, 1])[2])]
    ends = np.cumsum([len(c) - 1 for c in parts])
    total = min(float(s[-1]), target_m)
    pieces, start = [], 0.0
    for (e, _), i in zip(path, ends, strict=True):
        end = min(float(s[i]), total)
        if end > start + 1e-6:
            pieces.append([start, end, e])
        start = end
    pieces[-1][1] = total
    grid = np.arange(0, total, SPACING_M)
    grid = np.r_[grid[:-1], total] if total - grid[-1] < SPACING_M / 2 else np.r_[grid, total]
    lon, lat = np.interp(grid, s, pts[:, 0]), np.interp(grid, s, pts[:, 1])
    vertices = [(_key(*p), float(x)) for p, x in zip(pts, s, strict=True) if x <= total]
    return grid, lon, lat, pieces, vertices


def stops_on(vertices, controls):
    """Distances of stop nodes on the path's vertices (direction tags are ignored)."""
    stop, signals = [], 0
    for k, x in vertices:
        kind = controls.get(k)
        if kind == "stop":
            stop.append(round(x, 3))
        elif kind == "traffic_signals":
            signals += 1
    return sorted(set(stop)), signals


# Phase 10C.3B: untagged surfaces on these classes are taken as asphalt and flagged, a labelled
# assumption for expanded windows only (live inference still treats them as unknown).
PAVED_CLASSES = ("motorway", "trunk", "primary", *LINKS)


def describe(edge, infer=False):
    t = edge["tags"]
    m, pavement, source = material(t)
    if (
        infer
        and m == SurfaceMaterial.UNKNOWN
        and edge["highway"] in PAVED_CLASSES
        and pavement != "unpaved"
    ):
        m, pavement, source = SurfaceMaterial.ASPHALT, "paved", "class_default"
    private = t.get("access") in ("private", "no", "customers") or t.get("service") == "driveway"
    return dict(
        material=m.value,
        pavement=pavement,
        highway=edge["highway"],
        width_m=length_m(t.get("width")) if width_basis(t) == "carriageway" else None,
        lanes=int(t["lanes"]) if t.get("lanes", "").isdigit() and int(t["lanes"]) > 0 else None,
        private=bool(private or edge["highway"] == "track"),
        bridge=t.get("bridge", "no") != "no" or t.get("tunnel", "no") != "no",
        oneway=t.get("oneway"),
        maxspeed=t.get("maxspeed"),
        **({"material_source": source} if infer else {}),
    )


def candidates(lines, points, cell, rng, wanted, corridors, split, select=None, taken=()):
    """Walk up to wanted windows per stratum in the cell core. select maps strata to edge
    predicates (default: STRATA by highway class); edges of OSM ways in taken are not reused."""
    core = _core(cell)
    west, south, east, north = core
    if "mx" not in lines:
        mid = lines.geometry.representative_point()
        lines = lines.assign(mx=mid.x, my=mid.y)
    inside = lines[(lines.mx > west) & (lines.mx < east) & (lines.my > south) & (lines.my < north)]
    if inside.empty:
        return [], Counter()
    graph = Graph(inside, (south + north) / 2)
    controls = {_key(p.x, p.y): h for p, h in zip(points.geometry, points.highway, strict=True)}
    reasons, out = Counter(), []
    used = {e for e, edge in enumerate(graph.edges) if int(edge["osm_id"]) in taken}
    by_class = defaultdict(list)
    for e, edge in enumerate(graph.edges):
        if select is None:
            by_class[next(k for k, v in STRATA.items() if edge["highway"] in v)].append(e)
        else:
            for k, keep in select.items():
                if keep(edge) and e not in used:
                    by_class[k].append(e)
    for stratum, n in wanted.items():
        pool = by_class.get(stratum, [])
        tries = 0
        made = 0
        while made < n and tries < 40 * n and pool:
            tries += 1
            start = pool[int(rng.integers(len(pool)))]
            short = stratum in SHORT
            hi = 800.0 if short else MAX_LENGTH_M
            target = float(rng.uniform(MIN_LENGTH_M if short else 400.0, hi))
            path, length, turned = walk(graph, start, rng, target, used, core)
            if length < MIN_LENGTH_M:
                reasons["too short"] += 1
                continue
            edges = [graph.edges[e] for e, _ in path]
            info = [describe(x, select is not None) for x in edges]
            if any(i["material"] == SurfaceMaterial.UNKNOWN.value for i in info):
                reasons["unknown material"] += 1
                continue
            keys = {corridor(x) for x in edges}
            if any(corridors.get(k, split) != split for k in keys):
                reasons["corridor in another split"] += 1
                continue
            d, lon, lat, pieces, vertex = assemble(graph, path, min(length, target))
            if d[-1] < MIN_LENGTH_M:
                reasons["too short"] += 1
                continue
            stops, signals = stops_on(vertex, controls)
            used.update(e for e, _ in path)
            corridors.update({k: split for k in keys})
            parts = [
                dict(
                    start_m=a,
                    end_m=b,
                    osm_id=int(graph.edges[e]["osm_id"]),
                    **describe(graph.edges[e], select is not None),
                )
                for a, b, e in pieces
            ]
            bridges = [
                dict(
                    tags={"bridge": "yes"},
                    geometry=[dict(lat=y, lon=x) for x, y in graph.oriented(e, dr)],
                )
                for (e, dr), i in zip(path, info, strict=False)
                if i["bridge"]
            ]
            out.append(
                dict(
                    cell=cell.cell,
                    split=split,
                    stratum=stratum,
                    junction_turn=turned,
                    corridors=sorted(keys),
                    distance_m=d,
                    lon=lon,
                    lat=lat,
                    pieces=parts,
                    stops=stops,
                    traffic_signals=signals,
                    bridges=bridges,
                )
            )
            made += 1
        reasons[f"{stratum} made"] += made
    return out, reasons


def terrain(window, sources, cache_dir, workers=4):
    """Processed elevation along a window, the steps of the live terrain stage."""
    lat, lon, d = window["lat"], window["lon"], window["distance_m"]
    sample = sample_corridor(lon, lat, sources, cache_dir, workers=workers)
    spans = structure_spans(lat, lon, d, window["bridges"]) if window["bridges"] else []
    p = process_profile(d, sample.elevation_m, spans)
    return p["elevation_m"], sample.metadata


def projected(window):
    lon0, lat0 = float(np.mean(window["lon"])), float(np.mean(window["lat"]))
    t = Transformer.from_crs(
        "EPSG:4326", f"+proj=aeqd +lat_0={lat0} +lon_0={lon0} +datum=WGS84", always_xy=True
    )
    return t.transform(window["lon"], window["lat"])


def dem_sources(client, windows, pad=0.002):
    """3DEP sources for the bounding box of a cell's windows (deterministic, so cached)."""
    lon = np.concatenate([w["lon"] for w in windows])
    lat = np.concatenate([w["lat"] for w in windows])
    bbox = (lon.min() - pad, lat.min() - pad, lon.max() + pad, lat.max() + pad)
    return usgs_3dep_sources(client, bbox)
