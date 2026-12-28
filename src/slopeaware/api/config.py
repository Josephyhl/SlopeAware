"""Backend settings from SLOPEAWARE_* environment variables."""

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

# Every outbound request goes to one of these hosts (GeoClient and DEM reads check it).
PROVIDER_HOSTS = frozenset(
    {
        "nominatim.openstreetmap.org",
        "photon.komoot.io",
        "geocoding.geo.census.gov",
        "router.project-osrm.org",
        "overpass-api.de",
        "elevation.nationalmap.gov",
        "prd-tnm.s3.amazonaws.com",
        "maps.vtrans.vermont.gov",
        "api.weather.gov",
        "api.open-meteo.com",
    }
)


def _env(name, default):
    return os.environ.get(f"SLOPEAWARE_{name}", default)


def _hosts(*urls):
    from urllib.parse import urlsplit

    return {urlsplit(u).hostname for u in urls if u}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", ROOT / "data/api")))
    cache_dir: Path = field(
        default_factory=lambda: Path(_env("CACHE_DIR", ROOT / "data/raw/api_cache"))
    )
    dem_cache: Path = field(
        default_factory=lambda: Path(_env("DEM_CACHE", ROOT / "data/raw/dem_cache"))
    )
    geocoder: str = field(default_factory=lambda: _env("GEOCODER", "nominatim"))
    nominatim_url: str = field(
        default_factory=lambda: _env("NOMINATIM_URL", "https://nominatim.openstreetmap.org")
    )
    photon_url: str = field(default_factory=lambda: _env("PHOTON_URL", "https://photon.komoot.io"))
    osrm_url: str = field(
        default_factory=lambda: _env("OSRM_URL", "https://router.project-osrm.org")
    )
    max_route_km: float = field(default_factory=lambda: float(_env("MAX_ROUTE_KM", 500)))
    job_timeout_s: float = field(default_factory=lambda: float(_env("JOB_TIMEOUT_S", 600)))
    request_timeout_s: float = field(default_factory=lambda: float(_env("REQUEST_TIMEOUT_S", 30)))
    max_jobs: int = field(default_factory=lambda: int(_env("MAX_JOBS", 2)))
    workers: int = field(default_factory=lambda: int(_env("WORKERS", 4)))
    # Start the workers and load the model with the server instead of with the first request.
    warm_start: bool = field(default_factory=lambda: _env("WARM_START", "1") == "1")
    keep_jobs: int = field(default_factory=lambda: int(_env("KEEP_JOBS", 200)))
    # Newest analyses whose result and model inputs stay in memory.
    keep_inputs: int = field(default_factory=lambda: int(_env("KEEP_INPUTS", 20)))
    # Disk limits of the two download caches; 0 keeps everything. The default folders also hold
    # what the research scripts downloaded, so nothing is deleted there unless a limit is set.
    cache_max_mb: float = field(default_factory=lambda: float(_env("CACHE_MAX_MB", 0)))
    dem_cache_max_mb: float = field(default_factory=lambda: float(_env("DEM_CACHE_MAX_MB", 0)))
    keep_results: int = field(default_factory=lambda: int(_env("KEEP_RESULTS", 500)))
    keep_results_days: float = field(default_factory=lambda: float(_env("KEEP_RESULTS_DAYS", 30)))
    sim_workers: int = field(default_factory=lambda: int(_env("SIM_WORKERS", 4)))
    sim_timeout_s: float = field(default_factory=lambda: float(_env("SIM_TIMEOUT_S", 900)))
    weather_max_age_s: float = field(default_factory=lambda: float(_env("WEATHER_MAX_AGE_S", 3600)))
    cors_origins: tuple = field(
        default_factory=lambda: tuple(
            _env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        )
    )
    max_body_bytes: int = 64 * 1024
    offline: bool = field(default_factory=lambda: _env("OFFLINE", "0") == "1")
    user_agent: str = "SlopeAware/0.1 (winter road accessibility research prototype)"

    @property
    def allowed_hosts(self):
        return PROVIDER_HOSTS | _hosts(self.nominatim_url, self.photon_url, self.osrm_url)
