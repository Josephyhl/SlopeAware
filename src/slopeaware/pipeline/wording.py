"""Plain-language versions of the frozen model's applicability messages."""

import re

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
}
SPAN = re.compile(
    r"^(?P<name>\w+) = (?P<v>[-\d.e+]+)(?P<at> at km [\d.]+)?, "
    r"(?:training range (?P<lo>[-\d.e+]+)–(?P<hi>[-\d.e+]+)|beyond 98% of training roads)"
)
# Larger than anything in training but physically easier, so the estimate is less certain only.
EASIER_ABOVE = {"min_turn_radius_m"}


def name(feature):
    return NAMES.get(feature, (feature.replace("_", " "), ""))[0]


def describe(reason):
    """One sentence a driver can read; the technical message stays available beside it."""
    msg = reason["message"]
    m = SPAN.match(msg)
    if not m:
        text = msg
        for k in NAMES:
            text = text.replace(k, name(k))
        return text[0].upper() + text[1:]
    label, unit = NAMES.get(m["name"], (m["name"].replace("_", " "), ""))
    v = float(m["v"])
    where = m["at"] or ""
    if m["lo"] is None:
        return f"Unusual {label} ({v:.3g} {unit}){where}: beyond 98% of the training roads."
    lo, hi = float(m["lo"]), float(m["hi"])
    side = "above" if v > hi else "below"
    if m["name"] in EASIER_ABOVE and v > hi:
        return (
            f"Straighter road than any trained on{where} (curves gentler than {hi:.0f} m radius); "
            "outside the model's training range, which says nothing about how safe it is."
        )
    span = f"{lo:.3g}–{hi:.3g} {unit}".strip()
    return f"{label.capitalize()} {v:.3g} {unit}{where} is {side} the trained range ({span})."
