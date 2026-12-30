"""Plain-language versions of the frozen model's applicability messages."""

import re
from functools import lru_cache

NAMES = {
    "min_turn_radius_m": ("tightest curve", "m"),
    "max_abs_curvature_per_m": ("sharpest bend", "1/m"),
    "avg_abs_curvature_per_m": ("average curviness", "1/m"),
    "max_uphill_grade_pct": ("steepest climb", "%"),
    "max_downhill_grade_pct": ("steepest descent", "%"),
    "avg_grade_pct": ("overall grade", "%"),
    "elevation_gain_m": ("total climb", "m"),
    "elevation_loss_m": ("total descent", "m"),
    "estimated_surface_temperature_c": ("estimated road surface temperature", "°C"),
    "estimated_snow_depth_cm": ("estimated snow depth", "cm"),
    "estimated_ice_thickness_mm": ("estimated ice thickness", "mm"),
    "estimated_water_mm": ("estimated water film", "mm"),
    "max_curvature_on_ice_per_m": ("sharpest bend on ice", "1/m"),
    "max_curvature_on_snow_per_m": ("sharpest bend on snow", "1/m"),
    "max_grade_on_ice_pct": ("steepest grade on ice", "%"),
    "max_grade_on_snow_pct": ("steepest grade on snow", "%"),
    "steep_distance_m": ("length of steep road", "m"),
    "total_distance_m": ("section length", "m"),
    "avg_road_width_m": ("road width", "m"),
    "speed_kmh": ("requested speed", "km/h"),
    "uphill_stop_count": ("uphill stops", ""),
    "stop_sign_count": ("stop signs", ""),
    "left_turn_count": ("left turns", ""),
    "right_turn_count": ("right turns", ""),
    "sharp_turn_count": ("sharp turns", ""),
    "curvature_std_per_m": ("variation in curviness", "1/m"),
    "net_heading_change_deg": ("overall change of direction", "°"),
    "private_ratio": ("share of private road", ""),
    "winter_maintained_ratio": ("share of road with winter maintenance", ""),
    "steep_curve_ice_distance_m": ("length of steep curves on ice", "m"),
    "steep_curve_unplowed_distance_m": ("length of steep unplowed curves", "m"),
}
SPAN = re.compile(
    r"^(?P<name>\w+) = (?P<v>[-\d.e+]+)(?P<at> at km [\d.]+)?, "
    r"(?:training range (?P<lo>[-\d.e+]+)–(?P<hi>[-\d.e+]+)|beyond 98% of training roads)"
)
# Larger than anything in training but physically easier, so the estimate is less certain only.
EASIER_ABOVE = {"min_turn_radius_m"}


# Titles for groups of reasons where the input's own name would not do.
CAUSES = {
    "model": "Model not installed",
    "surface_state": "Unknown surface state",
    "unknown_material": "Unknown road material",
    "untrained_material": "Road material without training data",
    "snow_free_unpaved": "Gravel or dirt without snow",
    "ice": "Ice",
    "assumption": "Assumed material or maintenance",
    "traction_device": "Tires and traction device",
    "traffic_signals": "Traffic signals",
    "deep_snow": "Deep snow",
    "mixed_surface": "Paved and unpaved surface",
    "partial_ice": "Ice on part of the road",
    "near_freezing": "Surface near freezing",
}
AT_KM = re.compile(r" at km [\d.]+")


def cause(reason):
    """What a reason is about, to group the reasons of many windows."""
    feature, m = reason["feature"], SPAN.match(reason["message"])
    if m and m["hi"] and feature in ("min_turn_radius_m", "max_abs_curvature_per_m"):
        gentle = (feature == "min_turn_radius_m") == (float(m["v"]) > float(m["hi"]))
        return "Straighter than the training roads" if gentle else "Sharp bend"
    title = CAUSES.get(feature) or name(feature)
    return title[0].upper() + title[1:]


def summary(reasons):
    """One sentence per cause for a section of many windows; plain strings stay as they are."""
    groups = {}
    for r in reasons:
        key = r if isinstance(r, str) else (cause(r), r["status"])
        groups.setdefault(key, []).append(r)
    out = []
    for key, group in groups.items():
        if isinstance(key, str):
            out.append(key)
            continue
        worst = AT_KM.sub("", describe(max(group, key=_excess)))
        differ = len({tuple(re.findall(r"[\d.]+", describe(r))) for r in group}) > 1
        windows = f" Most extreme of {len(group)} windows." if differ else ""
        out.append(worst + windows)
    return out


def _excess(reason):
    """How far a value lies beyond the training range, or the first number in the message."""
    m = SPAN.match(reason["message"])
    if m and m["hi"]:
        v, lo, hi = float(m["v"]), float(m["lo"]), float(m["hi"])
        return max(v - hi, lo - v) / ((hi - lo) or 1.0)
    number = re.search(r"-?\d+(\.\d+)?", m["v"] if m else reason["message"])
    return abs(float(number[0])) if number else 0.0


def name(feature):
    return NAMES.get(feature, (feature.replace("_", " "), ""))[0]


def describe(reason):
    """One sentence a driver can read; the technical message stays available beside it."""
    return _sentence(reason["message"])


@lru_cache(maxsize=4096)
def _sentence(msg):
    m = SPAN.match(msg)
    if not m:
        text = msg
        for k in NAMES:
            text = text.replace(k, name(k))
        return text[0].upper() + text[1:].rstrip(".") + "."
    label, unit = NAMES.get(m["name"], (m["name"].replace("_", " "), ""))
    v = float(m["v"])
    where = m["at"] or ""
    if m["lo"] is None:
        return f"Unusual {label} ({_number(v, unit)}){where}: beyond 98% of the training roads."
    lo, hi = float(m["lo"]), float(m["hi"])
    side = "above" if v > hi else "below"
    if m["name"] in EASIER_ABOVE and v > hi:
        return (
            f"Straighter road than any trained on{where} (curves gentler than {hi:.0f} m radius); "
            "outside the model's training range, which says nothing about how safe it is."
        )
    span = f"{_number(lo)}–{_number(hi, unit)}"
    return f"{label.capitalize()} {_number(v, unit)}{where} is {side} the trained range ({span})."


def _number(x, unit=""):
    return f"{x:.0f} {unit}".strip() if abs(x) >= 1000 else f"{x:.3g} {unit}".strip()
