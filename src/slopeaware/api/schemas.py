"""Request and response models for the HTTP API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Rough boxes around US states and territories; the API serves US routes only.
US_BOXES = (
    (24.3, 49.5, -125.0, -66.8),  # contiguous states
    (51.0, 71.6, -180.0, -129.9),  # Alaska
    (18.8, 22.4, -160.4, -154.6),  # Hawaii
    (17.8, 18.6, -67.4, -65.1),  # Puerto Rico
)


def in_us(lat, lon):
    return any(s <= lat <= n and w <= lon <= e for s, n, w, e in US_BOXES)


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    label: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def us_only(self):
        if not in_us(self.lat, self.lon):
            raise ValueError("Only locations in the United States are supported")
        return self


class Candidate(Point):
    detail: str = ""
    source: str
    kind: str = ""


class GeocodeResponse(BaseModel):
    query_length: int
    provider: str
    candidates: list[Candidate]
    note: str


class RouteRequest(BaseModel):
    origin: Point
    destination: Point
    alternatives: bool = True


class RouteOut(BaseModel):
    id: str
    coordinates: list[tuple[float, float]]
    distance_m: float
    duration_s: float
    geodesic_m: float
    origin: Point
    destination: Point
    snapped_origin: tuple[float, float]
    snapped_destination: tuple[float, float]
    snap_m: tuple[float, float]
    analyzable: bool
    sectioned: bool = False
    limit_reason: str | None
    time_zone: str | None
    source: dict[str, Any]


class RoutesResponse(BaseModel):
    routes: list[RouteOut]
    max_route_km: float


class CustomEvent(BaseModel):
    time_utc: datetime
    action: Literal["plowing", "salting", "sanding"]
    note: str = Field(default="", max_length=200)


Maintenance = Literal[
    "unknown", "none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h", "plowed_salted_1h",
    "custom",
]  # fmt: skip


class Vehicle(BaseModel):
    vehicleType: Literal["sedan", "hatchback", "crossover", "suv", "pickup", "van"]
    drivetrain: Literal["fwd", "rwd", "awd", "four_wd"]
    tireType: Literal["summer", "all_season", "all_weather", "winter", "studded_winter"]
    tractionDevice: Literal["none", "snow_socks", "snow_chains"]


class ModelVehicle(Vehicle):
    transmission: Literal["automatic", "manual"] = "automatic"
    speedKmh: float = Field(ge=1, le=130)


class Assumption(BaseModel):
    """What the user takes for true on one stretch; a material only counts where no source
    confirms one."""

    start_m: float = Field(ge=0)
    end_m: float
    material: (
        Literal["asphalt", "concrete", "gravel", "compacted", "fine_gravel", "dirt", "ground"]
        | None
    ) = None
    maintenance: Literal["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"] | None = None

    @model_validator(mode="after")
    def says_something(self):
        if self.end_m <= self.start_m:
            raise ValueError("end_m must be larger than start_m")
        if not (self.material or self.maintenance):
            raise ValueError("Give a material or a maintenance state")
        return self


class EstimateRequest(BaseModel):
    vehicles: list[ModelVehicle] = Field(min_length=1, max_length=24)
    provider: Literal["open_meteo", "nws"] = "open_meteo"
    assumptions: list[Assumption] = Field(default=[], max_length=20)


class SimVehicle(Vehicle):
    transmission: Literal["automatic", "manual"] = "automatic"
    speedKmh: float = Field(ge=5, le=60)  # the simulator omits drag above 60 km/h


class ReconstructedSurface(BaseModel):
    mode: Literal["reconstructed"]
    scenario: Literal["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h", "custom"] = (
        "none"
    )
    provider: Literal["open_meteo", "nws"] = "open_meteo"
    density: Literal["light", "typical", "dense"] = "typical"


class ManualSurface(BaseModel):
    mode: Literal["manual"]
    condition: Literal["dry", "wet", "fresh_snow", "packed_snow", "ice", "wet_ice", "slush"]
    depth_cm: float = Field(default=10, ge=1, le=40)
    density_kg_m3: float = Field(default=120, ge=60, le=300)


class SimulationRequest(BaseModel):
    """Experimental phys-exp2 simulation of a finished analysis (Phase 10C.6E)."""

    vehicles: list[SimVehicle] = Field(min_length=1, max_length=4)
    surface: ReconstructedSurface | ManualSurface = Field(discriminator="mode")
    trials: Literal[500, 2000] = 500
    assumptions: list[Assumption] = Field(default=[], max_length=20)
    # "without_estimate" runs only what the frozen model cannot judge for the one vehicle, and
    # without `complete` no more than a fixed number of windows
    scope: Literal["route", "without_estimate"] = "route"
    complete: bool = False

    @model_validator(mode="after")
    def scope_fits(self):
        if self.scope == "without_estimate":
            if len(self.vehicles) != 1 or self.surface.mode != "reconstructed":
                raise ValueError("This scope needs one vehicle and the reconstructed surface")
        return self


class SimulationStatus(BaseModel):
    id: str
    analysis_id: str
    status: Literal["queued", "running", "completed", "failed", "cancelled", "timeout"]
    stage: str | None
    progress: float
    message: str | None
    created_utc: str
    updated_utc: str
    windows: int
    cached_windows: int
    runtime_s: float | None
    request: dict[str, Any]
    result: dict[str, Any] | None = None


class AnalysisRequest(BaseModel):
    route_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    departure_utc: datetime
    vehicle: Vehicle | None = None
    maintenance: dict[Literal["state", "municipal", "private", "unknown"], Maintenance] = {}
    custom_events: list[CustomEvent] = Field(default=[], max_length=50)
    mode: Literal["full", "mountain", "last_mile"] = "full"
    last_mile_km: Literal[1, 3, 5, 10] = 5

    @field_validator("departure_utc")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError("departure_utc needs a time zone, e.g. 2026-12-26T12:00:00Z")
        return v


class JobStatus(BaseModel):
    id: str
    status: Literal["queued", "running", "completed", "partial", "failed", "cancelled", "timeout"]
    stage: str | None
    progress: float
    message: str | None
    created_utc: str
    updated_utc: str


class AnalysisResult(JobStatus):
    request: dict[str, Any]
    route: dict[str, Any] | None
    result: dict[str, Any] | None
