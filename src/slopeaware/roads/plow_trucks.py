"""Where VTrans plow trucks drove along a route, from the public Plow Finder map (Phase 13.11).

The map keeps the last 90 minutes of the state's trucks, about one position a minute. A pass
shows that a truck drove here, not that it plowed or salted. No pass shows nothing: some trucks
have no transmitter, and town and private plows are not on the map.
"""

import math

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ..surface.treated import SCHEDULE
from .matching import _projector, intervals
from .route_attributes import split

SITE = "https://plowtrucks.vtrans.vermont.gov/"
URL = SITE + "assets/vehicleJSON.json"
MAX_AGE_S = 120  # the site writes the file anew every minute or two
NEAR_M = 30.0  # moving trucks were 2 m from the centerline (median) and 98 % within 10 m
GAP_S = 180.0  # between two positions of one drive; nine in ten follow within 141 s
SPEED_MPS = (1.0, 35.0)  # along the route: not parked, and no jump to another part of it
STANDS_IN = pd.Timedelta(hours=SCHEDULE["period_h"])  # for the pass that `treated` assumes


def passes(trucks, points, eta):
    """(start_m, end_m, UTC time) of the stretches that a truck drove in the route's direction
    shortly before `eta`, each with its last pass, rounded down to ten minutes."""
    df = pd.DataFrame(
        [(t["id"], float(lat), float(lon), at) for t in trucks for lat, lon, at in t["coords"]],
        columns=["truck", "lat", "lon", "time"],
    )
    lat, lon, d = points.lat, points.lon, points.distance_m
    df = df[df.lat.between(lat.min() - 0.001, lat.max() + 0.001)]
    df = df[df.lon.between(lon.min() - 0.001, lon.max() + 0.001)]
    local = pd.to_datetime(df.time, format="%m/%d/%Y %I:%M:%S %p")
    local = local.dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT")
    df["time"] = local.dt.tz_convert("UTC")
    df = df.dropna().sort_values(["truck", "time"])

    to_xy = _projector(lat.mean(), lon.mean())
    route = cKDTree(np.column_stack(to_xy.transform(lon, lat)))
    here = np.column_stack(to_xy.transform(df.lon.to_numpy(), df.lat.to_numpy()))
    _, nearest = route.query(here, distance_upper_bound=NEAR_M)
    df["at_m"] = np.append(d, np.nan)[nearest]
    df["to_m"] = df.groupby("truck").at_m.shift(-1)
    gap_s = -df.groupby("truck").time.diff(-1).dt.total_seconds()
    drove = gap_s.le(GAP_S) & ((df.to_m - df.at_m) / gap_s).between(*SPEED_MPS)
    df = df[drove & (df.time <= eta)].sort_values("time")

    last = np.full(len(d), None)
    for a, b, at in zip(df.at_m, df.to_m, df.time.dt.floor("10min")):
        if at >= eta - STANDS_IN:
            last[(d >= a) & (d <= b)] = at
    return [x for x in intervals(d, last) if x[2] is not None]


def mark(rows, found, eta):
    """The road rows with the `passes` before `eta` put in."""
    for a, b, at in found:
        hours = max(1, math.ceil((eta - at) / pd.Timedelta(hours=1)))
        seen = {"plow_truck_at": at.isoformat(), "plow_truck_h": hours}
        rows = [p for r in rows for p in split(r, a, b, {"winter": r["winter"] | seen})]
    return rows
