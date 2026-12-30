"""One route per kind of road and gap in the data, from the providers' answers to coverage."""

import numpy as np
import pytest
import rasterio

from slopeaware.api.providers import GeoServiceError
from slopeaware.experimental import fallback
from slopeaware.pipeline import Context
from slopeaware.pipeline import segmented as sg
from tests.test_fallback import Simulate, request
from tests.test_model_integration import STRAIGHT, VEHICLE, needs_release
from tests.test_pipeline import NOW, FakeClient, dem, osm_body  # noqa: F401
from tests.test_route_coverage import DEPARTURE, assert_accounts_for_all

ASPHALT = {"highway": "secondary", "surface": "asphalt"}
PRECIPITATION = ("precipitation", "snowfall", "weather_code")


class Roads(FakeClient):
    """The straight test road, cut at shares of its length into ways with the given tags, in
    weather that leaves no ice near freezing unless it is made `warmer`."""

    def __init__(self, dem, ways, down=(), snow=True, warmer=0.0):  # noqa: F811
        super().__init__(dem)
        self.ways, self.down, self.snow, self.warmer = ways, down, snow, warmer

    def get_json(self, url, params=None, max_age_s=...):
        if any(name in url for name in self.down):
            raise GeoServiceError("HTTP 504")
        body = super().get_json(url, params, max_age_s)
        for hourly in (cell["hourly"] for cell in body) if "open-meteo" in url else ():
            hourly["temperature_2m"] = [t - 2 + self.warmer for t in hourly["temperature_2m"]]
            if not self.snow:
                hourly |= {k: [0.0] * len(hourly[k]) for k in PRECIPITATION}
        if "overpass" not in url:
            return body
        lat, lon = STRAIGHT["lat"], STRAIGHT["lon"]
        cuts = [round(s * (len(lat) - 1)) for s in np.cumsum([0, *(w[0] for w in self.ways)])]
        body["elements"] = [
            {"type": "way", "id": 100 + n, "nodes": list(range(a + 1, b + 2)), "tags": tags,
             "geometry": [{"lat": y, "lon": x} for y, x in zip(lat[a : b + 1], lon[a : b + 1])]}
            for n, ((_, tags), a, b) in enumerate(zip(self.ways, cuts, cuts[1:]))
        ]  # fmt: skip
        return body


def road(kind="unclassified", **tags):
    return {"highway": kind} | tags


GRAVEL, DIRT, UNSPECIFIED = (road(surface=s) for s in ("gravel", "dirt", "unpaved"))
MIXED = [(0.5, ASPHALT), (0.3, GRAVEL), (0.2, UNSPECIFIED)]


@pytest.fixture
def analysed(dem, tmp_path):  # noqa: F811
    def run(ways, down=(), points=slice(None), **weather):
        client = Roads(dem, ways, down, **weather)
        ctx = Context(client=client, dem_cache=tmp_path / "cache", workers=2)
        lat, lon = STRAIGHT["lat"][points], STRAIGHT["lon"][points]
        return sg.analyze_route(ctx, lat, lon, DEPARTURE, 600.0, now=NOW)

    return run


def judged(out, **vehicle):
    """The simulator's results where the model has none."""
    asked = request(vehicles=[VEHICLE | vehicle])
    gaps = [*out["sections"]["basic"], *out["sections"].get("incomplete", [])]
    total = out["sections"]["distance_m"]
    return fallback.run(out["model_inputs"], total, gaps, asked, Simulate())


def covered(out, **vehicle):
    """Kilometres per class, model first and then the simulator; every metre is in one class."""
    total = out["sections"]["distance_m"]
    result = judged(out, **vehicle)
    assert_accounts_for_all(result["coverage"], total)
    shares = {k: c["m"] / total for k, c in result["coverage"]["classes"].items()}
    return {k: round(v, 1) for k, v in shares.items() if v > 0}


@needs_release
@pytest.mark.parametrize(
    "ways, expected",
    [
        ([(1, ASPHALT)], {"limited": 1}),
        ([(1, GRAVEL)], {"limited": 1}),
        ([(1, DIRT)], {"limited": 1}),
        ([(1, UNSPECIFIED)], {"conditional": 1}),
        (MIXED, {"limited": 0.8, "conditional": 0.2}),
    ],
    ids=["paved", "gravel", "dirt", "unspecified", "mixed"],
)
def test_coverage_by_kind_of_road(analysed, ways, expected):
    out = analysed(ways)
    assert not out["errors"]
    assert covered(out) == expected


@needs_release
@pytest.mark.parametrize(
    "tags, expected", [(ASPHALT, "limited"), (GRAVEL, "physics"), (DIRT, "physics")]
)
def test_without_snow_only_the_paved_road_keeps_the_model(analysed, tags, expected):
    assert covered(analysed([(1, tags)], snow=False)) == {expected: 1}


@needs_release
@pytest.mark.parametrize(
    "tags, warmer, expected", [(GRAVEL, 3.0, "physics"), (UNSPECIFIED, 2.0, "conditional")]
)
def test_ice_near_freezing_is_left_to_the_simulator(analysed, tags, warmer, expected):
    assert covered(analysed([(1, tags)], warmer=warmer)) == {expected: 1}


@needs_release
def test_an_assumed_material_without_snow_is_named_as_untrained(analysed):
    stretches = judged(analysed([(1, UNSPECIFIED)], snow=False))["conditional"]
    assert stretches
    for stretch in stretches:
        for case in stretch["scenarios"][:2]:
            causes = [r["cause"] for r in case["model"]["reasons"]]
            assert case["model"]["value"] is None and causes == ["Gravel or dirt without snow"]
            assert case["physics"]["status"] == "simulated"


@needs_release
def test_a_route_under_one_kilometre_is_one_window(analysed):
    out = analysed([(1, GRAVEL)], points=slice(14))
    assert 500 < out["sections"]["distance_m"] < 1000 and out["approach"][0]["whole_route"]
    assert len(out["model_inputs"][0]["inputs"]["windows"]) == 1
    assert covered(out) == {"limited": 1}


@needs_release
def test_the_opposite_direction_judges_the_same_road(analysed):
    there, back = analysed(MIXED), analysed(MIXED, points=slice(None, None, -1))
    assert covered(there) == covered(back)
    up, down = (np.array(o["terrain"]["gradePct"], float) for o in (there, back))
    assert np.nanmean(up) == pytest.approx(-np.nanmean(down), abs=0.05)
    assert there["approach"][0]["road"]["unpaved_m"] == 1000
    assert back["approach"][0]["road"]["unpaved_m"] == 0


@needs_release
def test_a_steep_climb_leaves_the_rest_with_the_model(analysed, dem):  # noqa: F811
    with rasterio.open(dem, "r+") as f:
        z = f.read(1)
        z[:470] += np.minimum(np.arange(470)[::-1], 30)[:, None] * 0.24 * 11.1  # 330 m northwards
        f.write(z, 1)
    out = analysed([(1, ASPHALT)])
    assert max(g for g in out["terrain"]["gradePct"] if g is not None) > 24
    shares = covered(out)
    assert 0.1 <= shares["physics"] <= 0.3 and shares["limited"] >= 0.7


@needs_release
def test_a_speed_outside_training_is_left_to_the_simulator(analysed):
    assert covered(analysed([(1, ASPHALT)]), speed_kmh=60.0) == {"physics": 1}


@needs_release
def test_a_closed_private_road_is_named_and_still_analysed(analysed):
    closed = {"access": "private", "motor_vehicle:conditional": "no @ (Nov 1-May 1)"}
    out = analysed([(0.7, ASPHALT), (0.3, GRAVEL | closed)])
    kinds = {r["kind"] for r in out["approach"][0]["road"]["restrictions"]}
    assert {"private", "seasonal_closure"} <= kinds
    assert covered(out) == {"limited": 1}


def test_missing_weather_or_roads_keeps_what_is_known(analysed):
    out = analysed([(1, ASPHALT)], down=["open-meteo"])
    assert out["terrain"] and out["road"] and not out["model_inputs"]
    [gap] = out["sections"]["incomplete"]
    assert (gap["start_m"], gap["end_m"]) == (0, out["sections"]["distance_m"])
    assert "weather" in gap["reason"]
    out = analysed([(1, ASPHALT)], down=["overpass"])
    assert out["terrain"] and "road_network" in out["errors"]
    assert out["approach"][0]["missing"][0] == {"what": "road", "distance_m": 1000}
