"""Phase 13.11: plow trucks seen on the road take the place of the pass assumed there."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import requests

from slopeaware.maps.client import GeoClient
from slopeaware.maps.route import RoutePoints
from slopeaware.pipeline import Context, analyze, roads
from slopeaware.roads import plow_trucks
from slopeaware.surface import treated
from tests.test_model_integration import FakeClient, dem  # noqa: F401
from tests.test_pipeline import NOW, ROUTE_LAT, ROUTE_LON
from tests.test_treated_roads import road, weather

SOUTH, LON, DEGREE_M = 44.0, -72.8, 111_100.0  # a road straight north, 9 km long
ROUTE = RoutePoints.from_latlon([SOUTH, SOUTH + 0.081], [LON, LON]).resample(5.0)
ETA = pd.Timestamp("2026-12-31T02:30Z")


def truck(name, *reports, day="12/30/2026"):
    """Reports as (metres north, metres east, local time)."""
    coords = [
        [str(SOUTH + n / DEGREE_M), str(LON + e / 80_000), f"{day} {at}"] for n, e, at in reports
    ]
    return {"id": name, "name": name, "heading": "0", "coords": coords[::-1]}


def test_a_pass_is_a_drive_along_the_route_in_its_direction():
    trucks = [
        truck("along", (1000, 3, "9:00:09 PM"), (1800, 3, "9:01:09 PM"), (2500, 3, "9:02:09 PM")),
        truck("against", (5000, 3, "9:00:00 PM"), (4200, 3, "9:01:00 PM")),
        truck("across", (6000, -700, "9:00:00 PM"), (6000, 0, "9:01:00 PM")),
        truck("parked", (7000, 0, "9:00:00 PM"), (7008, 0, "9:01:00 PM")),
        truck("silent", (3000, 0, "9:00:00 PM"), (4000, 0, "9:10:00 PM")),
        {"id": "lost", "coords": [["0", "0", "12/30/2026 9:00:00 PM"]]},
    ]
    [(a, b, at)] = plow_trucks.passes(trucks, ROUTE, ETA)
    assert (a, b) == pytest.approx((1000, 2500), abs=8) and str(at) == "2026-12-31 02:00:00+00:00"
    assert plow_trucks.passes([], ROUTE, ETA) == []


def test_the_last_pass_before_the_trip_counts():
    trucks = [
        truck("old", (0, 0, "7:20:00 PM"), (1500, 0, "7:21:00 PM")),
        truck("first", (1000, 0, "8:20:00 PM"), (2500, 0, "8:21:00 PM")),
        truck("second", (2000, 0, "9:19:00 PM"), (3500, 0, "9:20:00 PM")),
        truck("after", (0, 0, "9:31:00 PM"), (1500, 0, "9:32:00 PM")),
    ]
    rows = [road(responsibility="state") | {"start_m": 0.0, "end_m": 4000.0}]
    marked = plow_trucks.mark(rows, plow_trucks.passes(trucks, ROUTE, ETA), ETA)
    assert [(round(r["end_m"], -1), treated.treatment(r)) for r in marked] == [
        (1000, "salted"),
        (2000, "salted_seen_2h"),
        (3500, "salted_seen_1h"),
        (4000, "salted"),
    ]
    assert marked[2]["winter"]["plow_truck_at"] == "2026-12-31T02:10:00+00:00"
    assert "plow_truck_at" not in rows[0]["winter"]


@pytest.mark.parametrize("end", [55, 56])  # the last assumed pass was one or two hours before
def test_the_pass_seen_replaces_the_one_assumed(end):
    df = weather()
    usual = treated._forcing(df, 15.4)
    for hours in (1, 2):
        seen = treated._forcing(df, 15.4, end, hours)
        for key in ("plow", "salt_g_m2"):
            assert seen[key].sum() == usual[key].sum()
            changed = np.flatnonzero(seen[key] != usual[key])
            assert set(changed) <= {end - 1, end} and seen[key][end + 1 - hours] > 0
    [states] = treated.runs([df], [300.0], end, (1, 2))
    snow = {k: fr.fresh_snow_swe_mm.iloc[end] for k, fr in states.items()}
    assert snow["plowed_seen_2h"] - snow["plowed_seen_1h"] == pytest.approx(1, abs=0.1)
    assert snow["plowed"] in (snow["plowed_seen_1h"], snow["plowed_seen_2h"])


def test_a_truck_on_a_dry_road_brings_no_salt():
    forcing = treated._forcing(weather(0.0), 15.4, 50, 1)
    assert forcing["plow"].sum() == 1 and forcing["salt_g_m2"].sum() == 0


class Trucks(FakeClient):
    """Vermont's services for the synthetic route: its road, and what the plow map answers."""

    trucks = None

    def get_json(self, url, params=None, max_age_s=...):
        if url == plow_trucks.URL:
            return self.trucks
        if "vtrans.vermont.gov" in url:
            path = [[x, y] for x, y in zip(ROUTE_LON, ROUTE_LAT)]
            state = {"OBJECTID": 1, "AOTCLASS": 30, "SURFACETYPE": 1, "RTNAME": "VT-1"}
            return {"features": [{"attributes": state, "geometry": {"paths": [path]}}]}
        return super().get_json(url, params, max_age_s)


def test_an_analysis_shows_where_a_truck_drove(dem, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(roads, "VERMONT_BBOX", (-106, 39, -105, 40))
    # NOW is 3 PM in Vermont. The drive is in the second weather cell of its window.
    coords = [
        [str(ROUTE_LAT[i]), str(ROUTE_LON[i]), f"12/25/2026 2:4{m}:00 PM"]
        for i, m in ((21, 0), (27, 1))
    ]
    client = Trucks(dem)
    ctx = Context(client=client, dem_cache=tmp_path / "dem_cache")
    length, treatments, inputs = [], [], []
    for answer in ({"message": "moved"}, [{"id": "a", "coords": coords}]):
        client.trucks = answer
        out = analyze(ctx, ROUTE_LAT, ROUTE_LON, NOW, now=NOW)
        assert not out["errors"]
        assert (out["road"]["provenance"]["plow_trucks"] is None) == isinstance(answer, dict)
        seen = [i for i in out["road"]["intervals"] if i["winter"].get("plow_truck_at")]
        length.append(sum(i["end_m"] - i["start_m"] for i in seen))
        treatments.append({i["treatment"] for i in out["surface"]["intervals"]})
        inputs.append(out["model_inputs"]["rows"])
    assert length == [0, pytest.approx(342, abs=10)]
    assert treatments == [{"salted"}, {"salted", "salted_seen_1h"}]
    pd.testing.assert_frame_equal(*inputs)  # the frozen model does not see it


def test_only_trips_about_now_ask_for_trucks():
    asked = []
    ctx = type(
        "Ctx", (), {"client": type("C", (), {"get_json": lambda *a, **k: asked.append(a) or []})()}
    )
    later = ETA + pd.Timedelta(hours=3)
    assert roads.fetch_trucks(ctx, ROUTE, later, ETA) is None and not asked
    assert roads.fetch_trucks(ctx, ROUTE, ETA, ETA) == [] and len(asked) == 1


def test_the_client_reads_json_with_a_byte_order_mark():
    response = requests.Response()
    response.status_code, response._content = 200, b'\xef\xbb\xbf[{"id": "a"}]'
    response.headers["Content-Type"] = "application/json"
    session = SimpleNamespace(get=lambda *a, **_: response)
    assert GeoClient(session=session).get_json(plow_trucks.URL) == [{"id": "a"}]
