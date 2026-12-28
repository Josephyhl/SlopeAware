"""The client for external map, elevation and weather services, set up from the settings."""

from ..maps.client import GeoClient, GeoServiceError
from .config import Settings


class Offline:
    def get(self, url, **_):
        raise GeoServiceError("Offline mode: this request is not cached")


def make_client(settings: Settings):
    return GeoClient(
        nominatim_url=settings.nominatim_url,
        osrm_url=settings.osrm_url,
        user_agent=settings.user_agent,
        timeout_s=settings.request_timeout_s,
        retries=2,
        cache_dir=settings.cache_dir,
        allowed_hosts=settings.allowed_hosts,
        host_min_interval_s={
            "api.weather.gov": 0.3,
            "api.open-meteo.com": 0.2,
            "elevation.nationalmap.gov": 0.2,
            "maps.vtrans.vermont.gov": 0.2,
            "geocoding.geo.census.gov": 0.2,
            "photon.komoot.io": 0.2,
        },
        # The weather and road services answer independent requests about small areas. The public
        # OpenStreetMap services and the 3DEP catalog stay at one request at a time.
        host_overlap={"api.weather.gov": 4, "maps.vtrans.vermont.gov": 3},
        **({"session": Offline()} if settings.offline else {}),
    )
