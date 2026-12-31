"""Frozen v1.0 model inputs for a real route, built with the training feature extractor.

Training roads are 200–2000 m long, so a route is cut into equal windows of at most 1.95 km and
each window is described the way a training road was. Window values are never shown on their
own; they only bound the route value (see ml/frozen.py).
"""

from dataclasses import dataclass, field
from itertools import groupby

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d

from ..dataset.features import SPATIAL, extract, pilot_inputs
from ..dataset.kinematics import geometry_features, kinematic_features
from ..memo import Memo
from ..roads.access import ownership
from ..roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile
from ..roads.maintenance import MaintenanceObservation, MaintenancePolicy
from ..roads.route_attributes import ROAD_TYPES, carriageway, split
from ..roads.surface import SurfaceMaterial
from ..surface import reconstruction as rc
from ..surface.maintenance import MaintenanceEvent
from ..surface.treated import treatment
from ..terrain.curvature import point_curvature
from ..terrain.features import interval_grades, run_bounds
from ..terrain.geometry import RoadGeometry
from ..terrain.profile import RoadProfile
from ..vehicle.speed_profile import road_profile

# Training roads were 200.6–1999.96 m long (99% under 1975 m); windows stay below that.
WINDOW_M = 1950.0
HISTORY_H = 48  # large_v1 history_hours, dry start
SCENARIOS = ("none", *(f"plowed_{k}h" for k in rc.PLOW_HOURS))
UNREPORTED = MaintenanceObservation()
TYPICAL = "typical"  # every road as `treatment` says; for the simulator only
# OSM polylines are straight between vertices, so a 3-point radius at 5 m spacing measures
# vertex angles. Positions are smoothed first; 10 m matches the 20 m heading window of the
# terrain radius, and 5 m and 15 m are kept to show how much the choice matters.
SMOOTHING_M = (10.0, 5.0, 15.0)
TRAINED_MATERIALS = {"asphalt", "gravel", "dirt"}
CUT_M = 100.0  # shortest stretch cut out of a window: a bend with the road leading into it
KEYS = ["provider", "scenario", "smoothing_m", "window"]
PLACEHOLDER = dict(
    vehicle_type="sedan",
    drivetrain="fwd",
    tire_type="winter",
    traction_device="none",
    transmission="automatic",
    speed_kmh=30.0,
)


def model_states(f: rc.Forcing, departure, events):
    """Surface states at the departure hour after 48 h from a dry start, per scenario."""
    start = departure - pd.Timedelta(hours=HISTORY_H)
    base = rc.run(f, start, departure)
    known = base.attrs["states"]
    out = {"none": known.get(departure)}
    for k in rc.PLOW_HOURS:
        t0 = departure - pd.Timedelta(hours=k)
        plowed = None
        if t0 in known:
            run = rc.run(
                f, t0, departure, initial=known[t0], events=[MaintenanceEvent(t0, "plowing")]
            )
            plowed = run.attrs["states"].get(departure)
        out[f"plowed_{k}h"] = plowed
    if events is not None and len(events):
        out["custom"] = rc.custom(f, start, departure, events).attrs["states"].get(departure)
    return {"weather": f.window(start, departure), "states": out}


def observation(scenario, end, events):
    """What a training row would have known about maintenance under this scenario."""
    if scenario == "none":
        return MaintenanceObservation(
            False, False, False, observation_time=end, observation_source="synthetic"
        )
    if scenario.startswith("plowed_"):
        age = float(scenario.removeprefix("plowed_").removesuffix("h"))
        return MaintenanceObservation(
            True, False, False, age, observation_time=end, observation_source="synthetic"
        )
    past = events[events.time_utc <= end] if events is not None else events
    ages = {}
    for action in ("plowing", "salting", "sanding"):
        times = past.time_utc[past.action == action] if past is not None else []
        ages[action] = (end - max(times)).total_seconds() / 3600 if len(times) else None
    flag = {a: (h is not None and h <= 24) for a, h in ages.items()}
    return MaintenanceObservation(
        flag["plowing"], flag["salting"], flag["sanding"],
        ages["plowing"], ages["salting"], ages["sanding"],
        end, "user_reported",
    )  # fmt: skip


def window_edges(d, window_m=WINDOW_M, z=None):
    """First sample of every equal window, and the last one. With `z`, a stretch without
    elevation becomes a window of its own."""
    known = np.ones(len(d), bool) if z is None else np.isfinite(z)
    idx = [np.array([0, len(d) - 1])]
    for a, b in zip(*run_bounds(known)):
        n = max(1, int(np.ceil((d[b - 1] - d[a]) / window_m - 1e-9)))
        idx.append(np.minimum(np.searchsorted(d, np.linspace(d[a], d[b - 1], n + 1)), b - 1))
    return np.unique(np.concatenate(idx))


def window_index(d, i, j, spacing):
    """Points i..j, merging a final step under half the spacing: its heading is noise."""
    idx = np.arange(i, j + 1)
    return np.delete(idx, -2) if len(idx) > 2 and d[j] - d[j - 1] < spacing / 2 else idx


def smoothed(x, y, spacing, sigma_m):
    s = sigma_m / spacing
    return gaussian_filter1d(x, s, mode="nearest"), gaussian_filter1d(y, s, mode="nearest")


def geometry(d, x, y):
    """Window geometry; scaled by at most a few ppm so no chord exceeds its road distance."""
    x, y = x - x[0], y - y[0]
    chord = np.hypot(np.diff(x), np.diff(y))
    k = min(1.0, float((np.diff(d) / chord).min())) * (1 - 1e-9)
    return RoadGeometry(d, x * k, y * k)


def _interval(row, a, b, scenario_obs):
    w = row["winter"]
    policy = w["winter_maintenance_policy"]
    private = ownership(row)
    if policy is None and private is not True:
        policy = True  # training convention: public roads always had a winter policy
    return RoadInterval(
        a,
        b,
        SurfaceMaterial(row["material"]),
        RoadAttributes(
            row["highway"] if row["highway"] in ROAD_TYPES else "unknown",
            carriageway(row),
            row["lanes"],
            private,
            {"yes": True, "-1": True, "no": False}.get(row["oneway"]),
            w["seasonal_closure"],
        ),
        MaintenancePolicy(policy, w["responsibility"]),
        scenario_obs,
    )


@dataclass
class Window:
    index: int
    start_m: float
    end_m: float
    rows: list
    cuts: list
    units: list
    stops: tuple
    info: dict = field(default_factory=dict)


def windows(d, rows, controls, unit_at, window_m=WINDOW_M, edges=None):
    """Windows with their road sections, split wherever the weather unit changes."""
    unit_change = d[np.flatnonzero(np.diff(unit_at)) + 1]
    edges = window_edges(d, window_m) if edges is None else edges
    out = []
    for n, (i, j) in enumerate(zip(edges[:-1], edges[1:])):
        a, b = float(d[i]), float(d[j])
        inner = [r for r in rows if r["end_m"] > a and r["start_m"] < b]
        cuts = sorted(
            {a, b}
            | {r["start_m"] for r in inner if a < r["start_m"] < b}
            | {float(c) for c in unit_change if a < c < b}
        )
        mids = [(p + q) / 2 for p, q in zip(cuts[:-1], cuts[1:])]
        sec_rows = [next(r for r in inner if r["start_m"] <= m <= r["end_m"]) for m in mids]
        sec_units = [int(unit_at[min(np.searchsorted(d, m), len(d) - 1)]) for m in mids]
        here = [c for c in controls if a <= c["at_m"] < b or (c["at_m"] == b == d[-1])]
        stops = tuple(
            sorted(
                {
                    round(c["at_m"] - a, 3)
                    for c in here
                    if c["kind"] == "stop" and c["applies_to_travel_direction"] is not False
                }
            )
        )
        length = b - a

        def share(test):
            return sum(q - p for p, q, r in zip(cuts, cuts[1:], sec_rows) if test(r)) / length

        info = {
            "unknown_material_share": share(lambda r: r["material"] == "unknown"),
            "untrained_material_share": share(
                lambda r: r["material"] not in TRAINED_MATERIALS | {"unknown"}
            ),
            "untrained_materials": sorted(
                {r["material"] for r in sec_rows} - TRAINED_MATERIALS - {"unknown"}
            ),
            "traffic_signals": sum(c["kind"] == "traffic_signals" for c in here),
            "signal_positions_m": tuple(
                sorted({round(c["at_m"] - a, 3) for c in here if c["kind"] == "traffic_signals"})
            ),
            "assumed_share": share(
                lambda r: r.get("assumed_material") or r.get("assumed_maintenance")
            ),
            "right_of_way_width_share": share(lambda r: r.get("width_basis") == "right_of_way"),
        }
        out.append(Window(n, a, b, sec_rows, cuts, sec_units, stops, info))
    return out


def windows_at(src, edges_m, rows=None):
    """Windows of a section (its `source`) between the samples at `edges_m`."""
    d = src["points"].distance_m
    edges = np.searchsorted(d, sorted(edges_m))
    rows = src["rows"] if rows is None else rows
    return windows(d, rows, src["controls"], src["unit_at"], edges=edges)


@dataclass
class Physical:
    """One window as the simulator and the feature extractor see it."""

    geometry: RoadGeometry
    profile: RoadProfile
    surface: SurfaceProfile
    states: dict
    weather: object
    end: pd.Timestamp
    unknown_state_share: float


def physical(points, frame, z, wins, unit_inputs, end, events, only=None):
    """Yield ((provider, scenario, smoothing_m, window), Physical) for every combination, or for
    the scenario `only`.

    Windows without a complete elevation profile are left out."""
    d = points.distance_m
    spacing = float(np.median(np.diff(d)))
    shapes = {
        s: smoothed(frame.x_m.to_numpy(), frame.y_m.to_numpy(), spacing, s) for s in SMOOTHING_M
    }
    # An interval with assumed maintenance keeps it under every scenario.
    scenarios = {s for u in unit_inputs.values() for p in u.values() for s in p["states"]}
    observed = {s: observation(s, end, events) for s in scenarios}
    for w in wins:
        i, j = np.searchsorted(d, [w.start_m, w.end_m])
        idx = window_index(d, i, j, spacing)
        if not np.isfinite(z[idx]).all():
            continue
        dw = d[idx] - d[i]
        profile = RoadProfile(dw, z[idx])
        shapes_here = {s: geometry(dw, x[idx], y[idx]) for s, (x, y) in shapes.items()}
        # The parts of a split row count once: a pass or an assumption leaves the weather alone.
        whole = [r.get("row_start_m", r["start_m"]) for r in w.rows]
        units = [u for (u, _), _ in groupby(zip(w.units, whole))]
        main_unit = max(set(units), key=units.count)
        for provider in ("open_meteo", "nws"):
            weather = unit_inputs[main_unit][provider]["weather"]
            for scenario in [only] if only else unit_inputs[main_unit][provider]["states"]:
                treated = [
                    r.get("assumed_maintenance")
                    or (treatment(r) if scenario == TYPICAL else scenario)
                    for r in w.rows
                ]
                parts = [
                    _interval(r, p - w.start_m, q - w.start_m, observed.get(t, UNREPORTED))
                    for p, q, r, t in zip(w.cuts, w.cuts[1:], w.rows, treated)
                ]
                surface = SurfaceProfile(float(dw[-1]), tuple(parts), w.stops)
                states = {}
                for part, u, t in zip(surface.intervals, w.units, treated):
                    known = unit_inputs[u][provider]
                    states[part.start_distance_m] = known[
                        "states" if t in known["states"] else "treated"
                    ][t]
                unknown = sum(
                    p.end_distance_m - p.start_distance_m
                    for p in surface.intervals
                    if states[p.start_distance_m] is None
                ) / float(dw[-1])
                states = {k: v for k, v in states.items() if v is not None}
                for sigma, geo in shapes_here.items():
                    yield (
                        (provider, scenario, sigma, w.index),
                        Physical(geo, profile, surface, states, weather, end, unknown),
                    )


def inputs(items, end):
    """Model inputs for (key, Physical) pairs, indexed by key."""
    return _frame(*_records(items, end))


def _records(items, end):
    records, index, once = [], [], Memo()
    for key, ph in items:
        road = (ph.geometry, ph.profile, None)
        f = extract(PLACEHOLDER, road, ph.surface, ph.weather, end, ph.states, once)
        f["_unknown_state_share"] = ph.unknown_state_share
        records.append(f)
        index.append(key)
    return records, index


def _frame(records, index):
    raw = pd.DataFrame(records)
    extra = [*SPATIAL, "_unknown_state_share"]
    x = pilot_inputs(raw.drop(columns=extra)).join(raw[extra])
    x.index = pd.MultiIndex.from_tuples(index) if isinstance(index[0], tuple) else index
    return x


def _shapes(points, frame, z, wins, sigma=SMOOTHING_M[0]):
    """(window, distances, curvature per point, grade per interval) as the model sees them, for
    every window with a complete elevation profile."""
    d = points.distance_m
    spacing = float(np.median(np.diff(d)))
    x, y = smoothed(frame.x_m.to_numpy(), frame.y_m.to_numpy(), spacing, sigma)
    for w in wins:
        i, j = np.searchsorted(d, [w.start_m, w.end_m])
        idx = window_index(d, i, j, spacing)
        if np.isfinite(z[idx]).all():
            dw = d[idx] - d[i]
            k = point_curvature(geometry(dw, x[idx], y[idx]))
            yield w, d[idx], k, interval_grades(RoadProfile(dw, z[idx]))


def locate(points, frame, z, wins):
    """Route position of each window's grade and curvature extremes, named in the reasons."""
    for w, at, k, g in _shapes(points, frame, z, wins):
        w.info["at_m"] = {
            "max_uphill_grade_pct": float(at[np.argmax(g)]),
            "max_downhill_grade_pct": float(at[np.argmin(g)]),
            "max_abs_curvature_per_m": float(at[np.argmax(abs(k))]),
            "min_turn_radius_m": float(at[np.argmax(abs(k))]),
        }


def window_kinematics(ph, cruise_kmh, driver):
    """Phase 10C.2.3 inputs of one window, by the functions dataset generation uses."""
    return geometry_features(ph.geometry, ph.profile) | kinematic_features(
        ph.surface, ph.profile, ph.geometry, ph.states, cruise_kmh / 3.6, driver
    )


def route_speed(source, cruise_kmh, driver, step_m=10.0):
    """The modelled driver's speed along the whole route, on the window geometry (10 m smoothing).

    Assumed behaviour from geometry and mapped stops only; not a recommended speed.
    """
    points = source["points"]
    d = points.distance_m
    spacing = float(np.median(np.diff(d)))
    frame = source["frame"]
    g = geometry(d, *smoothed(frame.x_m.to_numpy(), frame.y_m.to_numpy(), spacing, SMOOTHING_M[0]))
    stops = sorted(
        {
            float(c["at_m"])
            for c in source["controls"]
            if c["kind"] == "stop" and c["applies_to_travel_direction"] is not False
        }
    )
    p = road_profile(g, None, stops, cruise_kmh / 3.6, driver)
    grid = np.r_[np.arange(0, d[-1], step_m), d[-1]]
    local = np.interp(grid, p.edges_m, p.edge_mps) * 3.6
    return {"distance_m": grid, "local_kmh": local, "stops_m": stops, **p.summary()}


def _window_records(points, frame, z, wins, unit_inputs, end, events):
    return _records(physical(points, frame, z, wins, unit_inputs, end, events), end)


def build(
    points, frame, z, rows, controls, unit_at, unit_inputs, departure, events, pool=None, parts=1
):
    """Vehicle-independent model inputs for every provider, scenario, smoothing and window.

    unit_inputs[unit][provider] is the output of model_states. Returns (inputs, windows): a
    frame indexed by (provider, scenario, smoothing_m, window) and the Window objects. With a
    process pool the windows are shared out in `parts` runs of neighbours.
    """
    d = points.distance_m
    wins = windows(d, rows, controls, unit_at, edges=window_edges(d, z=z))
    locate(points, frame, z, wins)
    end = pd.Timestamp(departure)
    parts = min(parts, len(wins))
    if pool is None or parts < 2:
        records, index = _window_records(points, frame, z, wins, unit_inputs, end, events)
    else:
        cuts = [len(wins) * k // parts for k in range(parts + 1)]
        jobs = []
        for a, b in zip(cuts, cuts[1:]):
            needed = {u for w in wins[a:b] for u in w.units}
            units = {u: unit_inputs[u] for u in sorted(needed)}
            jobs.append(
                pool.submit(_window_records, points, frame, z, wins[a:b], units, end, events)
            )
        records, index = [], []
        for job in jobs:
            got = job.result()
            records += got[0]
            index += got[1]
    if not records:
        raise ValueError("No part of the route has a complete elevation profile")
    x = _frame(records, index)
    x.index.names = KEYS
    return x, wins


def _good_runs(at, bad, least_m):
    """[start, end) interval runs outside `bad`, once every bad run is at least CUT_M long and
    good runs shorter than `least_m` are given up."""
    for a, b in zip(*run_bounds(bad.copy())):
        pad = max(0.0, CUT_M - (at[b] - at[a])) / 2
        bad |= (at[1:] > at[a] - pad) & (at[:-1] < at[b] + pad)
    return [(a, b) for a, b in zip(*run_bounds(~bad)) if at[b] - at[a] >= least_m]


def divide(inputs, limits):
    """The inputs with every window that its road alone keeps from the model cut in pieces.

    A junction turn or a short steep driveway would otherwise hide up to WINDOW_M of road that
    the model can judge. `limits` are the model's own (ml.frozen.road_limits), the pieces are
    checked like any window, and windows without such a stretch keep their values.
    """
    if limits is None:
        return inputs
    src, wins = inputs["source"], inputs["windows"]
    cuts = set()
    while wins:
        found = set()
        for w, at, k, g in _shapes(src["points"], src["frame"], src["z"], wins):
            mid = (at[1:] + at[:-1]) / 2
            bad = (g > limits["climb_pct"]) | (-g > limits["descent_pct"])
            bad |= abs(k[1:] + k[:-1]) / 2 > limits["curvature_per_m"]
            unknown = w.info["unknown_material_share"] > limits["unknown_material"]
            untrained = w.info["untrained_material_share"] > limits["untrained_material"]
            for a, b, r in zip(w.cuts, w.cuts[1:], w.rows):
                if unknown if r["material"] == "unknown" else untrained:
                    bad |= (mid > a) & (mid < b) & (r["material"] not in TRAINED_MATERIALS)
            if bad.any():
                for a, b in _good_runs(at, bad, limits["length_m"]):
                    found |= {float(at[a]), float(at[b])} - {w.start_m, w.end_m}
        if not found - cuts:
            break
        cuts |= found
        wins = windows_at(src, {float(e) for w in wins for e in (w.start_m, w.end_m)} | cuts)
    return rebuilt(inputs, wins) if cuts else inputs


def rebuilt(inputs, wins):
    """The inputs on other windows; a window that is the same as before keeps its values."""
    src = inputs["source"]

    def same(w):
        return w.start_m, w.end_m

    before = {same(w): w for w in inputs["windows"]}
    kept, new = {}, []
    for w in wins:
        old = before.get(same(w))
        if old and old.rows == w.rows and old.cuts == w.cuts:
            kept[old.index] = w.index
            w.info = old.info
        else:
            new.append(w)
    rows = inputs["rows"]
    rows = rows[rows.index.get_level_values("window").isin(kept)].rename(kept, level="window")
    locate(src["points"], src["frame"], src["z"], new)
    records, index = _window_records(
        src["points"], src["frame"], src["z"], new, src["units"], inputs["departure"], src["events"]
    )
    if records:
        fresh = _frame(records, index)
        fresh.index.names = KEYS
        rows = pd.concat([rows, fresh]) if len(rows) else fresh
    return inputs | {"rows": rows, "windows": wins}


PAVED = {"asphalt", "concrete"}


def allows(row, material):
    """Whether the sources leave room for assuming `material` here."""
    if row["surface_type"] == "rock":
        return False
    if row["surface_status"] == "confirmed" and row["material"] != "unknown":
        return False
    paved = {"paved": True, "unpaved": False}.get(row["pavement"])
    return paved is None or paved == (material in PAVED)


def assumed_rows(rows, assumptions):
    """Road rows with the assumptions put in, and the stretches where they took effect.

    A material replaces only what no source confirms. The rows given are not changed.
    """
    applied = []
    for a in assumptions:
        out = []
        for r in rows:
            lo, hi = max(r["start_m"], a["start_m"]), min(r["end_m"], a["end_m"])
            change = {}
            if a.get("material") and allows(r, a["material"]):
                change["material"] = change["assumed_material"] = a["material"]
            if a.get("maintenance"):
                change["assumed_maintenance"] = a["maintenance"]
            if hi <= lo or not change:
                out.append(r)
                continue
            out += split(r, lo, hi, change)
            applied.append(
                {
                    "start_m": lo,
                    "end_m": hi,
                    "material": change.get("material"),
                    "maintenance": change.get("assumed_maintenance"),
                    "source": {k: r[k] for k in ("surface_type", "surface_status")},
                }
            )
        rows = out
    return rows, applied


def assume(inputs, assumptions, limits):
    """The inputs under assumed materials and maintenance, and where these took effect. Only the
    windows they touch are built again."""
    src = inputs["source"]
    rows, applied = assumed_rows(src["rows"], assumptions)
    if not applied:
        return inputs, []
    d = src["points"].distance_m
    edges = {float(e) for w in inputs["windows"] for e in (w.start_m, w.end_m)}
    planned = d[window_edges(d, z=src["z"])]
    for a, b in zip(planned, planned[1:]):  # undo cuts that the assumption may make needless
        if any(x["start_m"] < b and x["end_m"] > a for x in applied):
            edges -= {e for e in edges if a < e < b}
    src = src | {"rows": rows}
    out = rebuilt(inputs | {"source": src}, windows_at(src, edges))
    return divide(out, limits), applied
