"""Shares of rows with ice, partial snow and the other conditions the V2 pilots target."""


def conditions(f, local):
    icy = f.estimated_icy_ratio
    return {
        "any ice": icy > 0,
        "partial ice (0-50%)": (icy > 0) & (icy <= 0.5),
        "ice within 1 C of freezing": (icy > 0) & (f.estimated_surface_temperature_c >= -1),
        "icy climb 4-12%": local.max_uphill_grade_on_ice_pct.between(4, 12),
        "partial snow": (f.estimated_snow_covered_ratio > 0) & (f.estimated_snow_covered_ratio < 1),
        "no stops": f.stop_sign_count.eq(0),
        "radius under 15 m": f.min_turn_radius_m < 15,
    }


def shares(f, local):
    """Shares among eligible rows; f and local are indexed by scenario_id."""
    return {k: float(v.mean()) for k, v in conditions(f, local.loc[f.index]).items()}
