"""Real road windows of Dataset V2 as simulator roads."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..pipeline.model import geometry as window_geometry
from ..pipeline.model import smoothed
from ..roads.route_attributes import ROAD_TYPES
from ..terrain.profile import RoadProfile
from .configuration import digest
from .real_roads import BOUNDS, CELL, projected
from .sampling import seed


def real_road(window):
    d = window["distance_m"]
    x, y = projected(window)
    g = window_geometry(d, *smoothed(np.asarray(x), np.asarray(y), 5.0, 10.0))
    profile = RoadProfile(d, window["z"])
    pieces = [
        (
            p["start_m"],
            p["end_m"],
            p["material"],
            p["highway"] if p["highway"] in ROAD_TYPES else "unknown",
            p["width_m"],
            p["lanes"] if p["lanes"] and p["lanes"] > 0 else None,
            p["private"],
        )
        for p in window["pieces"]
    ]
    lengths = {}
    for a, b, m, *_ in pieces:
        lengths[m] = lengths.get(m, 0) + b - a
    stops = tuple(s for s in window["stops"] if 0 < s < d[-1])
    inferred = sum(
        p["end_m"] - p["start_m"]
        for p in window["pieces"]
        if p.get("material_source") == "class_default"
    )
    fields = dict(
        length_m=float(d[-1]),
        geometry_hash=digest([a.round(6).tolist() for a in (g.distance_m, g.x_m, g.y_m)]),
        geometry_id=window["id"],
        stop_positions=json.dumps(list(stops)),
        source="real",
        road_stratum=window["stratum"],
        region=window["cell"],
        corridors=json.dumps(window["corridors"]),
        junction_turn=window["junction_turn"],
        traffic_signals=window["traffic_signals"],
        material=max(lengths, key=lengths.get),
        pieces=json.dumps(pieces),
        width_m=None,
        transition_m=0.0,
        elevation_family="real",
        geometry_family="real",
    )
    if any("material_source" in p for p in window["pieces"]):
        fields["inferred_material_share"] = round(inferred / float(d[-1]), 4)
    return fields, (g, profile, stops)


def subregion(window):
    """The 2 x 2 sub-region of a whole-cell window, by its centroid."""
    i, j = (int(v) for v in window["cell"][1:].split("_"))
    west, south = BOUNDS[0] + i * CELL[0], BOUNDS[1] + j * CELL[1]
    a = int(np.mean(window["lon"]) >= west + CELL[0] / 2)
    b = int(np.mean(window["lat"]) >= south + CELL[1] / 2)
    return f"{window['cell']}_{a}{b}"


def load_windows(folders, subregions=False):
    """Every usable real window, in inventory order."""
    rows = []
    folders = [folders] if isinstance(folders, (str, Path)) else folders
    for f in [p for folder in folders for p in sorted(Path(folder).glob("cells/*.pkl"))]:
        for k, w in enumerate(pd.read_pickle(f)["windows"]):
            z = w.get("z")
            if z is not None and np.isfinite(z).all() and w["distance_m"][-1] >= 200:
                w = w | dict(id=f"{w['cell']}-w{k:02d}")
                if subregions and w["cell"].count("_") == 1:
                    w["cell"] = subregion(w)
                rows.append(w)
    return rows


def load_real(folders, count, base, subregions=False):
    rows = load_windows(folders, subregions)
    rng = np.random.default_rng(seed(base, 0, 70))
    return [rows[i] for i in sorted(rng.choice(len(rows), min(count, len(rows)), replace=False))]
