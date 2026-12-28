"""USGS 3DEP elevation along a route, read as small windows of the published DEM tiles.

The 3DEP 1 m and 1/3 arc-second tiles are Cloud-Optimized GeoTIFFs, so each route corridor
chunk costs a few HTTP range reads instead of a full-tile download or one request per point.
Windows are cached as GeoTIFFs with a manifest, which lets later runs work offline.
"""

import hashlib
import itertools
import json
import math
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import rasterio
import rasterio.errors
import shapely
from pyproj import Transformer
from rasterio.windows import Window, from_bounds
from shapely.geometry import Point, shape

from ..files import replacing, write_atomic
from ..maps.client import GeoClient

CATALOG_URL = (
    "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/query"
)
# URL fragments of the staged 3DEP products, best first.
PRODUCTS = {"1m": "/Elevation/1m/", "13": "/Elevation/13/TIFF/", "1": "/Elevation/1/TIFF/"}
NOMINAL_RESOLUTION_M = {"1m": 1.0, "13": 10.0, "1": 30.0}


# Most windows one thread reads in a row: enough to share blocks, few enough to spread the work.
GROUP_WINDOWS = 6


class DemUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class DemSource:
    name: str
    product: str
    url: str
    title: str = ""
    vertical_datum: str = ""
    acquisition_start: str = ""
    acquisition_end: str = ""
    footprint: dict | None = field(default=None, repr=False, compare=False)

    def covers(self, lon, lat):
        return self.footprint is None or shape(self.footprint).covers(Point(lon, lat))

    def covers_many(self, lon, lat):
        if self.footprint is None:
            return np.ones(len(lon), bool)
        geom = shape(self.footprint)
        shapely.prepare(geom)
        return shapely.intersects_xy(geom, lon, lat)


def _date(value):
    if value in (None, ""):
        return ""
    text = str(int(value)) if isinstance(value, (int, float)) else str(value)
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}" if len(text) == 8 else text


def usgs_3dep_sources(client: GeoClient, bbox, products=("1m", "13")):
    """Catalog entries intersecting bbox (lon/lat), newest acquisition first within a product."""
    west, south, east, north = bbox
    envelope = {"xmin": west, "ymin": south, "xmax": east, "ymax": north}
    body = client.get_json(
        CATALOG_URL,
        {
            "geometry": json.dumps({**envelope, "spatialReference": {"wkid": 4326}}),
            "geometryType": "esriGeometryEnvelope",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "Name,title,URL,VerticalDatum,StartDate,EndDate",
            "returnGeometry": "true",
            "outSR": 4326,
            "f": "json",
        },
    )
    if not isinstance(body, dict) or "features" not in body:
        raise DemUnavailableError(f"3DEP catalog returned an unexpected response: {body!r:.200}")
    sources = []
    for item in body["features"]:
        a = item.get("attributes", {})
        url = a.get("URL") or ""
        product = next((p for p, key in PRODUCTS.items() if key in url), None)
        if product not in products or not url.endswith(".tif"):
            continue
        rings = item.get("geometry", {}).get("rings")
        sources.append(
            DemSource(
                name=Path(url).stem,
                product=product,
                url=url,
                title=a.get("title") or a.get("Name") or "",
                vertical_datum=a.get("VerticalDatum") or "",
                acquisition_start=_date(a.get("StartDate")),
                acquisition_end=_date(a.get("EndDate")),
                footprint={"type": "Polygon", "coordinates": rings} if rings else None,
            )
        )
    rank = {p: i for i, p in enumerate(products)}
    sources.sort(key=lambda s: s.acquisition_end, reverse=True)
    sources.sort(key=lambda s: rank[s.product])
    return sources


def _open(path_or_url):
    path = str(path_or_url)
    return rasterio.open(f"/vsicurl/{path}" if path.startswith("http") else path)


_held = threading.local()


@contextmanager
def _holding(settings):
    """GDAL settings for this thread, with sources kept open until the block ends.

    GDAL settings belong to a thread. A tile read for several windows is opened once, and the
    blocks that neighbouring windows share are fetched once.
    """
    with rasterio.Env(**settings):
        _held.sources = {}
        try:
            yield
        finally:
            for source in _held.sources.values():
                source.close()
            _held.sources = None


@contextmanager
def _source(url):
    held = getattr(_held, "sources", None)
    if held is None:
        with _open(url) as source:
            yield source
        return
    if url not in held:
        held[url] = _open(url)
    yield held[url]


def bilinear(array, transform, x, y, nodata=None):
    """Bilinear interpolation between pixel centres; NaN if any neighbour is missing."""
    col, row = ~transform @ (np.asarray(x, float), np.asarray(y, float))
    c, r = col - 0.5, row - 0.5
    c0, r0 = np.floor(c).astype(int), np.floor(r).astype(int)
    fc, fr = c - c0, r - r0
    h, w = array.shape
    inside = (c0 >= 0) & (r0 >= 0) & (c0 + 1 < w) & (r0 + 1 < h)
    out = np.full(np.shape(c), np.nan)
    a = np.where(np.isfinite(array), array, np.nan).astype(float)
    if nodata is not None:
        a[array == nodata] = np.nan
    i, j, u, v = r0[inside], c0[inside], fr[inside], fc[inside]
    out[inside] = (
        a[i, j] * (1 - u) * (1 - v)
        + a[i, j + 1] * (1 - u) * v
        + a[i + 1, j] * u * (1 - v)
        + a[i + 1, j + 1] * u * v
    )
    return out


@dataclass
class CorridorSample:
    elevation_m: np.ndarray
    source_index: np.ndarray
    sources: list
    windows: list
    metadata: dict


def sample_corridor(
    lon,
    lat,
    sources,
    cache_dir,
    chunk_points=120,
    buffer_m=30.0,
    offline=False,
    user_agent="SlopeAware/0.1 (winter road accessibility research prototype)",
    workers=1,
    on_window=None,
):
    """Sample each point from the first covering source; fall back when a value is missing.

    `workers` reads that many windows at once; `on_window(done)` reports progress as windows
    finish and may raise to stop the remaining ones.
    """
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if len(lon) != len(lat) or len(lon) == 0:
        raise ValueError("lon and lat must be non-empty and the same length")
    if np.any(np.abs(lat) > 90) or np.any(np.abs(lon) > 180):
        raise ValueError("Coordinates out of range; expected lon, lat in degrees")
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    z = np.full(len(lon), np.nan)
    used = np.full(len(lon), -1)
    windows = []
    settings = dict(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        GDAL_HTTP_USERAGENT=user_agent,
        GDAL_HTTP_TIMEOUT="60",
        GDAL_HTTP_MAX_RETRY="3",
        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
    )

    fetched = set()  # by this call: a window that is planned again still counts as downloaded

    def read(source, idx):
        try:
            return _read_window(source, lon[idx], lat[idx], cache_dir, buffer_m, offline, fetched)
        except rasterio.errors.RasterioIOError as e:
            # Catalog entries sometimes point at removed tiles; later sources fill in.
            return {"source": source.name, "url": source.url, "error": str(e)}, None

    def chunked(idx):
        return [idx[a : a + chunk_points] for a in range(0, len(idx), chunk_points)]

    covered = {}

    def covers(j, idx):
        if j not in covered:
            covered[j] = sources[j].covers_many(lon, lat)
        return idx[covered[j][idx]]

    with _Reader(read, workers, settings) as reader:
        # Each point's first covering source nearly always has its value, so all of those windows
        # are read together. Where one does not, the sources after it start over in order.
        expected, open_points = {}, np.arange(len(lon))
        for j, source in enumerate(sources):
            if not len(open_points):
                break
            expected[j] = covers(j, open_points)
            open_points = np.setdiff1d(open_points, expected[j], assume_unique=True)
            reader.start(j, source, chunked(expected[j]))
        for j, source in enumerate(sources):
            todo = np.flatnonzero(np.isnan(z))
            if not len(todo):
                break
            todo = covers(j, todo)
            if not np.array_equal(todo, expected.get(j, ())):
                reader.start(j, source, chunked(todo))
            if len(todo) == 0:
                continue
            for idx, (record, window) in zip(chunked(todo), reader.results(j, on_window)):
                windows.append(record)
                if window is None:
                    continue
                array, transform, crs, nodata = window
                x, y = _to_crs(crs).transform(lon[idx], lat[idx])
                values = bilinear(array, transform, x, y, nodata)
                ok = np.isfinite(values) & (values > -1000) & (values < 9000)
                z[idx[ok]] = values[ok]
                used[idx[ok]] = j
    return CorridorSample(z, used, list(sources), windows, _metadata(sources, used, windows))


class _Reader:
    """Reads the windows of several sources at once, neighbouring ones on the same thread."""

    def __init__(self, read, workers, settings):
        self.read, self.settings, self.workers = read, settings, max(1, workers)
        self.pool = ThreadPoolExecutor(self.workers, thread_name_prefix="dem")
        self.stop, self.jobs, self.count = threading.Event(), {}, itertools.count(1)
        self.done = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        # After an error the running reads end on their own, without holding up the caller.
        self.stop.set()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def start(self, key, source, chunks):
        """Queue the windows of one source; replaces what was queued under the same key."""
        for future in self.jobs.pop(key, ()):
            future.cancel()
        # A short route has fewer windows than would keep every thread busy in full groups.
        size = max(1, min(GROUP_WINDOWS, math.ceil(len(chunks) / self.workers)))
        groups = [chunks[a : a + size] for a in range(0, len(chunks), size)]
        self.jobs[key] = [self.pool.submit(self._group, source, group) for group in groups]

    def _group(self, source, chunks):
        out = []
        with _holding(self.settings):
            for chunk in chunks:
                if self.stop.is_set():
                    break
                out.append(self.read(source, chunk))
                self.done = next(self.count)
        return out

    def results(self, key, on_window):
        """Windows in order; reports how many are read, of all sources, while waiting."""
        pending = set(self.jobs[key])
        while pending:
            _, pending = wait(pending, timeout=0.2)
            if on_window:
                on_window(self.done)
        return [window for future in self.jobs[key] for window in future.result()]


@lru_cache(maxsize=16)
def _to_crs(crs):
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True)


def _read_window(source, lon, lat, cache_dir, buffer_m, offline, fetched):
    """Read (or reuse) the raster window around one chunk of points.

    The cache key is the source and the chunk itself, so an offline run finds exactly the
    windows an online run wrote.
    """
    chunk = np.round(np.c_[lon, lat], 7).tobytes()
    key = hashlib.sha256(source.url.encode() + chunk + str(buffer_m).encode()).hexdigest()[:16]
    path = Path(cache_dir) / f"{source.name}_{key}.tif"
    meta = path.with_suffix(".json")
    with _guard:
        turn = _turns.setdefault(str(path), threading.Lock())
    with turn:  # analyses of the same road at the same time download a window once
        found = _cached_window(path, meta)
        if found:
            return found[0] | {"downloaded": path in fetched}, found[1]
        if offline:
            raise DemUnavailableError(f"No cached DEM window for {source.name}; run once online")
        _download_window(source, lon, lat, buffer_m, path, meta)
        fetched.add(path)
        record, window = _load_window(path, meta)
    return record | {"downloaded": True}, window


_guard = threading.Lock()
_turns = weakref.WeakValueDictionary()


def _load_window(path, meta):
    record = json.loads(meta.read_text())
    if record.get("empty"):
        return record, None
    with rasterio.open(path) as dst:
        return record, (dst.read(1), dst.transform, dst.crs, dst.nodata)


def _cached_window(path, meta):
    """The stored window, or None if there is none or it cannot be read; it is replaced then."""
    if not (path.exists() and meta.exists()):
        return None
    try:
        return _load_window(path, meta)
    except (OSError, ValueError, rasterio.errors.RasterioError):
        return None


def _download_window(source, lon, lat, buffer_m, path, meta):
    with _source(source.url) as src:
        x, y = _to_crs(src.crs).transform(lon, lat)
        pad = buffer_m + 2 * max(abs(src.res[0]), abs(src.res[1]))
        if src.crs.is_geographic:
            pad_y = pad / 111_320.0
            pad_x = pad_y / math.cos(math.radians(float(np.mean(y))))
        else:
            pad_x = pad_y = pad
        bounds = (x.min() - pad_x, y.min() - pad_y, x.max() + pad_x, y.max() + pad_y)
        win = from_bounds(*bounds, transform=src.transform).round_offsets().round_lengths()
        record = {
            "source": source.name,
            "url": source.url,
            "path": path.name,
            "crs": src.crs.to_string(),
            "resolution": list(src.res),
            "nodata": src.nodata,
            "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        try:
            win = win.intersection(Window(0, 0, src.width, src.height))
        except rasterio.errors.WindowError:
            record["empty"] = True
        else:
            array = src.read(1, window=win)
            profile = {
                "driver": "GTiff",
                "dtype": array.dtype,
                "count": 1,
                "width": array.shape[1],
                "height": array.shape[0],
                "crs": src.crs,
                "transform": src.window_transform(win),
                "nodata": src.nodata,
                "compress": "deflate",
                "predictor": 3,
            }
            with replacing(path) as partial:  # an interrupted download is never reused
                with rasterio.open(partial, "w", **profile) as dst:
                    dst.write(array, 1)
            record["shape"] = list(array.shape)
    if record.get("empty"):
        path.touch()
    write_atomic(meta, json.dumps(record, indent=1))


def _metadata(sources, used, windows):
    by_source = []
    for j, s in enumerate(sources):
        count = int((used == j).sum())
        if not count:
            continue
        w = [r for r in windows if r["source"] == s.name and "error" not in r]
        by_source.append(
            {
                **{k: v for k, v in asdict(s).items() if k != "footprint"},
                "nominal_resolution_m": NOMINAL_RESOLUTION_M.get(s.product),
                "crs": w[0]["crs"] if w else None,
                "pixel_size": w[0]["resolution"] if w else None,
                "points": count,
                "windows": len(w),
                "retrieved_utc": max((r["retrieved_utc"] for r in w), default=None),
            }
        )
    return {
        "provider": "USGS 3DEP (staged DEM tiles, Cloud-Optimized GeoTIFF windows)",
        "interpolation": "bilinear between pixel centres",
        "points": int(len(used)),
        "missing_points": int((used < 0).sum()),
        "sources": by_source,
        **({"failed_windows": failed} if (failed := [r for r in windows if "error" in r]) else {}),
    }
