"""Phase 13.9: roads plowed and salted as usual, each by its own kind."""

import numpy as np
import pandas as pd
import pytest

from slopeaware.experimental import route_simulation as rs
from slopeaware.pipeline import model
from slopeaware.surface import reconstruction as rc
from slopeaware.surface import treated
from tests.test_assumptions import analysed, driveway, unpaved  # noqa: F401
from tests.test_model_integration import VEHICLE
from tests.test_pipeline import FakeClient, dem  # noqa: F401

KINDS = ("none", "plowed_1h", "plowed", "salted")
HOURS = pd.date_range("2026-01-10", periods=97, freq="h", tz="UTC")


def weather(snow_mm=1.0, temperature_c=-1.0, hours=slice(40, 60)):
    """Weak sun and one snowfall, as Open-Meteo gives it."""
    df = pd.DataFrame(
        dict(source="open_meteo", temperature_c=temperature_c, dew_point_c=temperature_c - 1,
             wind_speed_mps=3.0, cloud_cover_pct=100.0, shortwave_radiation_w_m2=60.0,
             snowfall_cm=0.0, rain_mm=0.0, precipitation_mm=0.0),
        index=HOURS,
    )  # fmt: skip
    df.iloc[hours, df.columns.get_loc("snowfall_cm")] = 0.7 * snow_mm
    return df


def road(pavement="paved", responsibility="unknown", policy=None, highway="secondary",
         material="unknown", **tags):  # fmt: skip
    winter = {"responsibility": responsibility, "winter_maintenance_policy": policy}
    return {"pavement": pavement, "material": material, "highway": highway, "winter": winter,
            "osm_tags": tags}  # fmt: skip


@pytest.mark.parametrize(
    "row, expected",
    [
        (road(responsibility="state", policy=True), "salted"),
        (road(responsibility="municipal"), "salted"),
        (road("unknown"), "salted"),
        (road("unpaved", "municipal"), "plowed"),
        (road("unknown", material="gravel"), "plowed"),  # as when the user assumes gravel
        (road(policy=False), "none"),
        (road(responsibility="private"), "none"),
        (road("unknown", highway="service", service="driveway"), "none"),
        (road("unpaved", highway="track"), "none"),
    ],
)
def test_every_kind_of_road_has_its_treatment(row, expected):
    assert treated.treatment(row) == expected


def test_a_treated_road_clears_after_snow():
    df = weather()
    alone = rc.run(rc.forcing(df), HOURS[0], HOURS[-1])
    [runs] = treated.runs([df], [300.0], 72)
    snow = {k: fr.fresh_snow_swe_mm for k, fr in (runs | {"none": alone}).items()}
    after = HOURS[63]  # the last pass follows the end of the snowfall
    assert snow["none"][after] > 15 and 0.4 < snow["plowed"][after] <= 0.5 > snow["salted"][after]
    assert runs["salted"].condition.iloc[0] == runs["salted"].condition.iloc[-1] == "dry"
    assert runs["salted"].attrs["states"][after].surface_salt_mass_g_m2 > 0


def test_a_tenth_of_a_millimetre_of_snow_starts_a_treatment():
    forcing = treated._forcing(weather(0.1), 15.4)
    assert forcing["plow"].sum() > 5 and forcing["salt_g_m2"].sum() == 15.4 * forcing["plow"].sum()


def test_units_do_not_depend_on_each_other_and_gaps_stay_unknown():
    missing = weather()
    missing.iloc[50, missing.columns.get_loc("dew_point_c")] = np.nan
    both = treated.runs([weather(), missing], [300.0, 300.0], 72)
    [alone] = treated.runs([weather()], [300.0], 72)
    pd.testing.assert_frame_equal(both[0]["salted"], alone["salted"])
    assert (both[1]["salted"].status[:50] == "known").all()
    assert (both[1]["salted"].status[50:] == "missing_weather").all()


def physical(parts, scenario):
    """The simulator's roads under a scenario, and each weather unit's states by treatment."""
    src = parts[0]["inputs"]["source"]
    items = model.physical(
        src["points"], src["frame"], src["z"], parts[0]["inputs"]["windows"], src["units"],
        parts[0]["inputs"]["departure"], src["events"], scenario,
    )  # fmt: skip
    units = [u["open_meteo"] for u in src["units"].values()]
    known = {k: {(u["states"] | u["treated"])[k] for u in units} for k in KINDS}
    return known, {k[3]: ph for k, ph in items if k[0] == "open_meteo" and k[2] == 10}


def test_the_simulator_reads_each_road_as_it_is_treated(dem, tmp_path):  # noqa: F811
    out = analysed(FakeClient(dem), tmp_path)
    parts = out["model_inputs"]
    known, got = physical(parts, model.TYPICAL)
    assert {s for ph in got.values() for s in ph.states.values()} <= known["salted"]
    first = parts[0]["inputs"]["windows"][0]
    first.rows = [r | {"assumed_maintenance": "plowed_1h"} for r in first.rows]
    _, got = physical(parts, model.TYPICAL)
    assert set(got[0].states.values()) <= known["plowed_1h"]
    assert {i["treatment"] for i in out["surface"]["intervals"]} == {"salted"}
    # The frozen model never sees these states.
    assert set(parts[0]["inputs"]["rows"].index.unique("scenario")) == set(model.SCENARIOS)
    approach = out["approach"][0]["surface"]["open_meteo"]
    assert set(approach) == {*model.SCENARIOS, model.TYPICAL}
    assert approach["typical"]["unknown_m"] == 0


def test_private_and_unpaved_roads_are_not_salted(driveway, unpaved):  # noqa: F811
    for out, name in ((driveway, "none"), (unpaved, "plowed")):
        known, got = physical(out["model_inputs"], model.TYPICAL)
        assert set(got[0].states.values()) <= known[name]
    request = {
        "vehicles": [VEHICLE],
        "surface": {"mode": "reconstructed", "scenario": "typical", "density": "typical"},
    }
    items = rs.tasks(driveway["model_inputs"], driveway["sections"]["distance_m"], request)
    assert items and all(p is not None for _, p in items)
