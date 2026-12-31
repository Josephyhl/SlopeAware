"""Nominatim geocoding and OSRM routing with rate limiting and a local response cache.

The public servers are shared community resources. Their policies allow at most one request
per second, require an identifying User-Agent, require client-side caching and forbid bulk or
autocomplete use: https://operations.osmfoundation.org/policies/nominatim/ and
https://routing.openstreetmap.de/about.html. Point the endpoints at your own instances for
anything heavier than occasional interactive use.
"""

import hashlib
import json
import math
import re
import threading
import time
from collections import Counter, deque
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import requests
from pyproj import Geod

from ..files import write_atomic

GEOD = Geod(ellps="WGS84")
DEFAULT_USER_AGENT = "SlopeAware/0.1 (winter road accessibility research prototype)"
NOMINATIM_URL = "https://nominatim.openstreetmap.org"
OSRM_URL = "https://router.project-osrm.org"
_COORDS = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*[,;\s]\s*([-+]?\d+(?:\.\d+)?)\s*$")


class GeoServiceError(RuntimeError):
    pass


class LocationNotFoundError(GeoServiceError):
    pass


class AmbiguousLocationError(GeoServiceError):
    def __init__(self, query, candidates):
        self.candidates = candidates
        lines = "\n".join(f"  {c.lat:.6f},{c.lon:.6f}  {c.label}" for c in candidates)
        super().__init__(f"{query!r} matches places far apart; pass coordinates:\n{lines}")


class RouteNotFoundError(GeoServiceError):
    pass


@dataclass(frozen=True)
class LatLon:
    lat: float
    lon: float

    def __post_init__(self):
        lat, lon = float(self.lat), float(self.lon)
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ValueError("Coordinates must be finite")
        if not -90 <= lat <= 90:
            raise ValueError(f"Latitude {lat} outside [-90, 90]; coordinates are lat,lon")
        if not -180 <= lon <= 180:
            raise ValueError(f"Longitude {lon} outside [-180, 180]")
        object.__setattr__(self, "lat", lat)
        object.__setattr__(self, "lon", lon)

    @classmethod
    def from_lonlat(cls, pair):
        lon, lat = pair
        return cls(lat, lon)

    def osrm(self):
        return f"{self.lon:.7f},{self.lat:.7f}"

    def distance_to(self, other):
        return GEOD.inv(self.lon, self.lat, other.lon, other.lat)[2]


@dataclass(frozen=True)
class Place(LatLon):
    label: str = ""
    query: str = ""
    source: str = "coordinates"
    category: str = ""
    kind: str = ""
    osm: str = ""


def parse_coordinates(text):
    """Return a Place for 'lat,lon' text, or None if the text is not a coordinate pair."""
    match = _COORDS.match(text)
    if not match:
        return None
    return Place(float(match[1]), float(match[2]), label=text.strip(), query=text)


@dataclass
class GeoClient:
    nominatim_url: str = NOMINATIM_URL
    osrm_url: str = OSRM_URL
    profile: str = "driving"
    user_agent: str = DEFAULT_USER_AGENT
    timeout_s: float = 20.0
    retries: int = 0
    retry_backoff_s: float = 2.0
    min_interval_s: float = 1.0
    cache_dir: Path | None = None
    cache_max_age_s: float | None = 30 * 86400
    ambiguity_m: float = 1000.0
    allowed_hosts: frozenset | None = None
    host_min_interval_s: dict = field(default_factory=dict)
    host_overlap: dict = field(default_factory=dict)
    """How many requests to a host may be open at once; one unless listed. The interval then
    separates the starts of requests rather than the end of one and the start of the next."""
    session: requests.Session = field(default_factory=requests.Session)
    clock: object = time.monotonic
    sleep: object = time.sleep
    stats: Counter = field(default_factory=Counter)
    log: deque = field(default_factory=lambda: deque(maxlen=10_000))

    def __post_init__(self):
        if self.min_interval_s < 1 and any(
            host in url
            for host in ("openstreetmap.org", "project-osrm.org", "openstreetmap.de")
            for url in (self.nominatim_url, self.osrm_url)
        ):
            raise ValueError("Public OSM services allow at most one request per second")
        self._last = {}
        self._guard = threading.Lock()
        self._host_locks = {}
        self._inflight = {}

    def _cache_path(self, url, params):
        if self.cache_dir is None:
            return None
        key = json.dumps([url, sorted(params.items())], separators=(",", ":"))
        return Path(self.cache_dir) / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"

    def fetched_at(self, url, params=None):
        """When the cached response for this request was written (UTC ISO), if cached."""
        path = self._cache_path(url, dict(params or {}))
        if path is None or not path.exists():
            return None
        stamp = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        return stamp.isoformat(timespec="seconds")

    def check_host(self, url):
        host = urlsplit(url).hostname or ""
        if self.allowed_hosts is not None and host not in self.allowed_hosts:
            raise GeoServiceError(f"Requests to {host or url!r} are not allowed")
        return host

    def get_json(self, url, params=None, max_age_s=...):
        """Cached GET. Concurrent calls for the same request share one network round trip."""
        params = dict(params or {})
        self.check_host(url)
        key = json.dumps([url, sorted(params.items())], separators=(",", ":"), default=str)
        with self._guard:
            pending = self._inflight.get(key)
            if pending is None:
                self._inflight[key] = mine = Future()
        if pending is not None:
            self.stats["deduplicated"] += 1
            return pending.result()
        try:
            body = self._get_json(url, params, max_age_s)
        except BaseException as error:
            mine.set_exception(error)
            raise
        else:
            mine.set_result(body)
            return body
        finally:
            with self._guard:
                self._inflight.pop(key, None)

    def _get_json(self, url, params, max_age_s=...):
        path = self._cache_path(url, params)
        limit = self.cache_max_age_s if max_age_s is ... else max_age_s
        if path is not None and path.exists():
            age = time.time() - path.stat().st_mtime
            if limit is None or age <= limit:
                try:
                    body = json.loads(path.read_text())["body"]
                except (OSError, ValueError, KeyError, TypeError):
                    # A damaged entry counts as missing; the new response replaces it.
                    self.stats["cache_corrupt"] += 1
                else:
                    self.stats["cache_hits"] += 1
                    self.log.append(("cache", url))
                    return body

        host = urlsplit(url).netloc
        with self._guard:
            open_requests = self._host_locks.setdefault(
                host, threading.Semaphore(max(1, self.host_overlap.get(host, 1)))
            )
        with open_requests:
            response = self._send(url, params, host)
        response.encoding = None  # found from the content, which may start with a byte order mark
        try:
            body = response.json()
        except ValueError:
            body = None
        # OSRM answers 400 with a JSON code such as NoRoute or InvalidQuery.
        if response.status_code != 200 and not (isinstance(body, dict) and "code" in body):
            raise GeoServiceError(f"{host} returned HTTP {response.status_code}")
        if body is None:
            raise GeoServiceError(f"{host} returned a response that is not JSON")
        if path is not None and response.status_code == 200:
            write_atomic(path, json.dumps({"url": url, "params": params, "body": body}))
        return body

    def _wait_for_turn(self, host):
        """Sleep until the host may be asked again, and take that turn."""
        interval = self.host_min_interval_s.get(host, self.min_interval_s)
        with self._guard:
            now = self.clock()
            start = max(now, self._last.get(host, -math.inf) + interval)
            if self.host_overlap.get(host, 1) > 1:
                self._last[host] = start
        if start > now:
            self.sleep(start - now)

    def _send(self, url, params, host):
        response = None
        for attempt in range(self.retries + 1):
            self._wait_for_turn(host)
            self.stats["requests"] += 1
            self.log.append(("network", url))
            try:
                response = self.session.get(
                    url,
                    params=params,
                    timeout=self.timeout_s,
                    headers={"User-Agent": self.user_agent, "Accept": "application/json"},
                )
            except requests.RequestException as error:
                if attempt == self.retries:
                    raise GeoServiceError(f"Request to {host} failed: {error}") from error
                response = None
            finally:
                if self.host_overlap.get(host, 1) <= 1:
                    self._last[host] = self.clock()
            if response is not None and response.status_code not in (429, 500, 502, 503, 504):
                break
            if attempt < self.retries:
                self.stats["retries"] += 1
                self.sleep(self.retry_backoff_s * 2**attempt)
        return response

    def geocode(self, query, limit=5, countrycodes=None):
        params = {"q": query, "format": "jsonv2", "limit": limit}
        if countrycodes:
            params["countrycodes"] = countrycodes
        body = self.get_json(f"{self.nominatim_url.rstrip('/')}/search", params)
        if not isinstance(body, list):
            raise GeoServiceError("Nominatim returned an unexpected response")
        places = []
        for item in body:
            try:
                places.append(
                    Place(
                        float(item["lat"]),
                        float(item["lon"]),
                        label=item.get("display_name", ""),
                        query=query,
                        source="nominatim",
                        category=item.get("category") or item.get("class", ""),
                        kind=item.get("type", ""),
                        osm=f"{item.get('osm_type', '')}/{item.get('osm_id', '')}",
                    )
                )
            except (KeyError, TypeError, ValueError) as error:
                raise GeoServiceError(f"Nominatim returned an invalid place: {error}") from error
        return places

    def resolve(self, text, countrycodes=None):
        """Accept 'lat,lon' coordinates or an address; addresses must resolve unambiguously."""
        if isinstance(text, LatLon):
            return text
        place = parse_coordinates(text)
        if place is not None:
            return place
        if not text.strip():
            raise ValueError("Empty location")
        places = self.geocode(text, countrycodes=countrycodes)
        if not places:
            raise LocationNotFoundError(f"No match for {text!r}")
        far = [p for p in places[1:] if places[0].distance_to(p) > self.ambiguity_m]
        if far:
            raise AmbiguousLocationError(text, places)
        return places[0]

    def route_request(self, origin, destination, alternatives=True):
        coords = f"{origin.osrm()};{destination.osrm()}"
        url = f"{self.osrm_url.rstrip('/')}/route/v1/{self.profile}/{coords}"
        params = {
            "overview": "full",
            "geometries": "geojson",
            "alternatives": str(bool(alternatives)).lower(),
            "steps": "false",
        }
        return url, params

    def route(self, origin, destination, alternatives=True):
        body = self.get_json(*self.route_request(origin, destination, alternatives))
        code = body.get("code") if isinstance(body, dict) else None
        if code in ("NoRoute", "NoSegment"):
            raise RouteNotFoundError(f"OSRM {code}: {body.get('message', 'no route')}")
        if code != "Ok":
            raise GeoServiceError(f"OSRM {code}: {body.get('message', 'invalid response')}")
        if not body.get("routes") or len(body.get("waypoints", [])) != 2:
            raise GeoServiceError("OSRM response lacks routes or waypoints")
        return body
