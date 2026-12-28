"""Phase 10C.5D surface model final audit. Audit only: nothing here changes the app or labels.

    classify   all store combinations to condition, friction lookup and mixture contacts
    reach      explicit weather sequences through the surface simulator (50k and default params)
    vehicle    snow depth, ice thickness, water and maintenance against friction, resistance,
               clearance and the label Monte Carlo on one explicit road
    dataset    surface conditions in the v2_dynamic_50k metadata (no labels read)
    plots      figures

States are explicit synthetic scenarios, not observations. Friction and snow coefficients are
the uncalibrated registry and fixture values used for the 50k labels.
"""

import argparse
import collections
import itertools
import json
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from slopeaware.friction.evidence import registry  # noqa: E402
from slopeaware.friction.mixed_surface import candidates  # noqa: E402
from slopeaware.friction.model import estimate_friction, friction_profile  # noqa: E402
from slopeaware.friction.tires import TireConfiguration  # noqa: E402
from slopeaware.risk.monte_carlo import Settings, simulate  # noqa: E402
from slopeaware.roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile  # noqa: E402
from slopeaware.roads.maintenance import MaintenanceObservation, MaintenancePolicy  # noqa: E402
from slopeaware.simulation.geometry import generate_geometry  # noqa: E402
from slopeaware.simulation.roads import generate_road  # noqa: E402
from slopeaware.surface.classification import classify as classify_state  # noqa: E402
from slopeaware.surface.maintenance import MaintenanceEvent  # noqa: E402
from slopeaware.surface.simulation import simulate as simulate_surface  # noqa: E402
from slopeaware.surface.state import SurfaceParameters, SurfaceState  # noqa: E402
from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration  # noqa: E402
from slopeaware.vehicle.dynamics import dynamics  # noqa: E402
from slopeaware.vehicle.snow_resistance import SnowModel  # noqa: E402
from slopeaware.vehicle.speed_profile import DRIVERS  # noqa: E402
from slopeaware.weather.profile import WeatherProfile  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/experiments/surface_audit_10c5d"
FIG = ROOT / "docs/figures/surface_audit_10c5d"
T0 = pd.Timestamp("2025-01-15 00:00", tz="UTC")
# The v2_dynamic_50k label configuration (configs/dataset_v2_dynamic_50k.json, generation.py).
PARAMS_50K = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
PARAMS_DEFAULT = SurfaceParameters(timestep_minutes=10)
REGISTRY = registry("unpaved-v2-evidence")
SNOW = SnowModel("synthetic_depth", k_underbody=0.1)
ETA = 0.6  # fwd / rwd
BACKGROUND = Assumptions(ETA, 0.012, rolling_basis="background")
SEDAN = (1500, 140)
TIRES = ("summer", "all_season", "winter", "studded_winter")
CONDITIONS = ("dry", "wet", "fresh_snow", "packed_snow", "ice", "slush", "mixed")


def state(fresh_cm=0.0, packed_cm=0.0, water_mm=0.0, ice_mm=0.0, temp=-5.0, params=PARAMS_50K):
    """Explicit state from depths (fresh 100, packed 300, ice 917 kg/m3)."""
    return SurfaceState(
        T0,
        temp,
        fresh_cm * params.fresh_density_kg_m3 / 100,
        packed_cm * params.packed_density_kg_m3 / 100,
        water_mm,
        ice_mm * params.ice_density_kg_m3 / 1000,
        parameters=params,
    )


EXAMPLES = {
    "dry": state(),
    "wet": state(water_mm=1, temp=1),
    "fresh_snow": state(fresh_cm=5),
    "packed_snow": state(packed_cm=5),
    "ice": state(ice_mm=1),
    "slush": state(fresh_cm=2, water_mm=1, temp=0),
    "mixed": state(fresh_cm=2, ice_mm=1),
}


def vehicle(tire="all_season", drivetrain="fwd"):
    return VehicleConfiguration("sedan", drivetrain, TireConfiguration(tire), "automatic", *SEDAN)


# ---------------------------------------------------------------- 1. classification


def classify(_):
    rows = []
    names = ("liquid_water", "fresh_snow", "packed_snow", "ice")
    for flags in itertools.product((False, True), repeat=4):
        water, fresh, packed, ice = (1.0 if f else 0.0 for f in flags)
        s = SurfaceState(T0, -2, fresh, packed, water, ice, parameters=PARAMS_50K)
        c = classify_state(s)
        tire = TireConfiguration("all_season")
        strict = estimate_friction(tire, "asphalt", s, mode="synthetic", registry=REGISTRY)
        section = friction_profile("x", road(), {0.0: s}, tire, T0, mode="synthetic")[0]
        cont = candidates(section, 8.3, registry=REGISTRY)
        rows.append(
            dict(
                stores="+".join(n for n, f in zip(names, flags) if f) or "none",
                condition=c["condition"],
                strict_mu_traction=strict.mu_traction,
                mixture_contacts="+".join(x.condition for x in cont),
                mixture_mean_mu_traction=np.mean([x.estimate.mu_traction for x in cont])
                if cont
                else np.nan,
            )
        )
    t = pd.DataFrame(rows)
    # Threshold: the smallest store that switches the condition (0.01 mm water equivalent).
    thr = PARAMS_50K.threshold_mm
    limits = pd.DataFrame(
        [
            dict(store="fresh snow", swe_mm=thr, depth_mm=thr * 1000 / 100),
            dict(store="packed snow", swe_mm=thr, depth_mm=thr * 1000 / 300),
            dict(store="ice", swe_mm=thr, depth_mm=thr * 1000 / 917),
            dict(store="liquid water", swe_mm=thr, depth_mm=thr),
        ]
    )
    save(t, "classification")
    save(limits, "thresholds")


def road(length=300.0, stops=(), observed=True):
    obs = (
        MaintenanceObservation(False, False, False, None, None, None, T0, "synthetic")
        if observed
        else MaintenanceObservation()
    )
    return SurfaceProfile(
        length,
        (
            RoadInterval(
                0,
                length,
                "asphalt",
                RoadAttributes("residential", 6, 2),
                MaintenancePolicy(True, "municipal", "regular"),
                obs,
            ),
        ),
        stops,
    )


# ---------------------------------------------------------------- 2. reachability


def weather(air, snow_cm_h=None, rain_mm_h=None):
    n = len(air)
    z = np.zeros(n)
    snow = z if snow_cm_h is None else np.asarray(snow_cm_h, float)
    rain = z if rain_mm_h is None else np.asarray(rain_mm_h, float)
    return WeatherProfile(
        pd.date_range(T0, periods=n, freq="h"),
        np.asarray(air, float),
        precipitation_rate_mm_h=snow + rain,
        snowfall_rate_cm_h=snow,
        rainfall_rate_mm_h=rain,
        freezing_rain_rate_mm_h=z,
        solar_radiation_w_m2=z,
    )


def pulse(n, a, b, value):
    x = np.zeros(n)
    x[a:b] = value
    return x


def sequences(n=49):
    cold = np.full(n, -5.0)
    thaw = np.interp(np.arange(n), [0, 12, 20, 30, 40, 48], [-5, -5, 3, 3, -6, -6])
    flash = np.interp(np.arange(n), [0, 8, 14, 48], [3, 3, -6, -6])
    week = 169
    plow = (MaintenanceEvent(T0 + pd.Timedelta(hours=8), "plowing"),)
    salt = plow + (MaintenanceEvent(T0 + pd.Timedelta(hours=8), "salting"),)
    sand = plow + (MaintenanceEvent(T0 + pd.Timedelta(hours=8), "sanding"),)
    return {
        "cold snowfall": (weather(cold, pulse(n, 1, 7, 1.0)), ()),
        "snow then thaw and refreeze": (weather(thaw, pulse(n, 1, 7, 1.0)), ()),
        "rain on a cold road (freezing rain)": (
            weather(np.full(n, -3.0), rain_mm_h=pulse(n, 1, 5, 1.0)),
            (),
        ),
        "rain then flash freeze": (weather(flash, rain_mm_h=pulse(n, 1, 7, 2.0)), ()),
        "wet snow at -1 °C": (
            weather(np.full(n, -1.0), pulse(n, 1, 7, 0.5), pulse(n, 1, 7, 0.5)),
            (),
        ),
        "snowfall, plowed at 8 h": (weather(cold, pulse(n, 1, 7, 1.0)), plow),
        "snowfall, plowed and salted at 8 h": (weather(cold, pulse(n, 1, 7, 1.0)), salt),
        "snowfall, plowed and sanded at 8 h": (weather(cold, pulse(n, 1, 7, 1.0)), sand),
        "snowfall then 7 cold days": (
            weather(np.full(week, -5.0), pulse(week, 1, 7, 1.0)),
            (),
        ),
    }


def reach(_):
    rows, hours = [], []
    for name, (w, events) in sequences().items():
        for label, params in (("50k (no compaction)", PARAMS_50K), ("default", PARAMS_DEFAULT)):
            init = SurfaceState.dry(T0, float(w.air_temperature_c[0]), params)
            steps = simulate_surface(w, w.timestamp[-1], init, events=events)
            hourly = [s for s in steps if s.state.timestamp.minute == 0]
            cond = [classify_state(s.state)["condition"] for s in hourly]
            counts = collections.Counter(cond)
            end = hourly[-1].state
            rows.append(
                dict(
                    sequence=name,
                    parameters=label,
                    hours=len(cond),
                    sequence_of_conditions=" > ".join(k for k, _ in itertools.groupby(cond)),
                    packed_snow_hours=counts["packed_snow"],
                    final_condition=cond[-1],
                    final_fresh_cm=end.fresh_snow_depth_cm,
                    final_packed_cm=end.packed_snow_depth_cm,
                    final_ice_mm=end.ice_thickness_mm,
                    final_water_mm=end.liquid_water_mm,
                    salt_g_m2=end.surface_salt_mass_g_m2,
                )
            )
            for s, c in zip(hourly, cond):
                hours.append(
                    dict(
                        sequence=name,
                        parameters=label,
                        hour=(s.state.timestamp - T0).total_seconds() / 3600,
                        condition=c,
                        fresh_cm=s.state.fresh_snow_depth_cm,
                        packed_cm=s.state.packed_snow_depth_cm,
                        ice_mm=s.state.ice_thickness_mm,
                        water_mm=s.state.liquid_water_mm,
                        surface_c=s.state.surface_temperature_c,
                    )
                )
    # Pure packed snow needs the fresh store below the threshold: hours of compaction.
    k = PARAMS_DEFAULT.hourly_compaction_fraction
    need = [
        dict(fresh_swe_mm=x, hours=np.log(PARAMS_DEFAULT.threshold_mm / x) / np.log(1 - k))
        for x in (0.5, 2, 6, 20)
    ]
    save(pd.DataFrame(rows), "reachability")
    save(pd.DataFrame(hours), "reachability_hourly")
    save(pd.DataFrame(need), "compaction_hours")


# ---------------------------------------------------------------- 3. vehicle connections


def local(s, tire="all_season", grade=8.0, material="asphalt", speed=8.33):
    v = vehicle(tire)
    f = estimate_friction(v.tire, material, s, mode="synthetic", registry=REGISTRY, speed_mps=speed)
    d = dynamics(v, f, BACKGROUND, grade, 0.0, speed, snow_model=SNOW, state=s)
    start = dynamics(
        v, f, BACKGROUND, grade, 0.0, 0.0, impending_forward=True, snow_model=SNOW, state=s
    )
    return dict(
        condition=classify_state(s)["condition"],
        mu_traction=f.mu_traction,
        mu_braking=f.mu_braking,
        mu_lateral=f.mu_lateral,
        snow_coefficient=d["normalized_snow_resistance"],
        traction_margin=d["normalized_traction_margin"],
        max_grade_pct=d["theoretical_grade_pct"],
        braking_decel_mps2=d["braking_deceleration_mps2"],
        hill_start_margin=start["normalized_traction_margin"],
        remaining_clearance_mm=d["remaining_clearance_mm"],
    )


def sweeps():
    rows = []
    for cm in np.arange(0, 41, 1.0):
        rows.append(dict(sweep="fresh snow depth (cm)", x=cm) | local(state(fresh_cm=cm)))
        rows.append(dict(sweep="packed snow depth (cm)", x=cm) | local(state(packed_cm=cm)))
    for mm in (0.005, 0.011, 0.05, 0.1, 0.5, 1, 2, 5, 10):
        rows.append(dict(sweep="ice thickness (mm)", x=mm) | local(state(ice_mm=mm)))
    for mm in (0.005, 0.01, 0.1, 0.5, 1, 3):
        rows.append(dict(sweep="water film (mm)", x=mm) | local(state(water_mm=mm, temp=2)))
    return pd.DataFrame(rows)


def lookup_table():
    rows = []
    for material in ("asphalt", "gravel"):
        for tire in TIRES:
            for name, s in EXAMPLES.items():
                v = vehicle(tire)
                f = estimate_friction(v.tire, material, s, mode="synthetic", registry=REGISTRY)
                sec = friction_profile(
                    "x",
                    replace(
                        road(),
                        intervals=(replace(road().intervals[0], surface_material=material),),
                    ),
                    {0.0: s},
                    v.tire,
                    T0,
                    mode="synthetic",
                    registry=REGISTRY,
                )[0]
                cont = candidates(sec, 8.33, registry=REGISTRY)
                rows.append(
                    dict(
                        material=material,
                        tire=tire,
                        condition=name,
                        strict_mu_traction=f.mu_traction,
                        mixture=" / ".join(f"{c.condition} {c.estimate.mu_traction}" for c in cont),
                        reason=f.uncertainty_reason if f.mu_traction is None else "",
                    )
                )
    return pd.DataFrame(rows)


def maintenance_effects():
    """Final states of the plow and salt sequences against the same snowfall unplowed."""
    rows = []
    seq = sequences()
    for name in (
        "cold snowfall",
        "snowfall, plowed at 8 h",
        "snowfall, plowed and salted at 8 h",
        "snowfall, plowed and sanded at 8 h",
    ):
        w, events = seq[name]
        init = SurfaceState.dry(T0, -5.0, PARAMS_50K)
        end = simulate_surface(w, w.timestamp[-1], init, events=events)[-1].state
        end = replace(end, timestamp=T0)
        for tire in ("all_season", "winter"):
            rows.append(
                dict(sequence=name, tire=tire, fresh_cm=end.fresh_snow_depth_cm) | local(end, tire)
            )
    return pd.DataFrame(rows)


def route_runs(samples=2000, seed=2034):
    """Label Monte Carlo (50k settings) on one 300 m, 8% straight climb with a stop at 150 m.
    Each explicit state covers the whole road."""
    profile = generate_road("custom", road_length_m=300, sampling_interval_m=5, segments=[(300, 8)])
    geometry = generate_geometry("straight", road_length_m=300, sampling_interval_m=5)
    surface = road(300.0, (150.0,))
    cases = {
        "dry": state(),
        "wet": state(water_mm=1, temp=1),
        "fresh snow 2 cm": state(fresh_cm=2),
        "fresh snow 8 cm": state(fresh_cm=8),
        "packed snow 2 cm": state(packed_cm=2),
        "packed snow 8 cm": state(packed_cm=8),
        "ice 0.1 mm": state(ice_mm=0.1),
        "ice 3 mm": state(ice_mm=3),
        "slush (2 cm snow + 1 mm water)": state(fresh_cm=2, water_mm=1, temp=0),
        "wet ice (1 mm ice + 0.5 mm water)": state(ice_mm=1, water_mm=0.5, temp=0),
        "snow over ice (2 cm + 1 mm)": state(fresh_cm=2, ice_mm=1),
    }
    rows = []
    for tire in ("all_season", "winter"):
        v = vehicle(tire)
        for name, s in cases.items():
            secs = friction_profile(
                "audit", surface, {0.0: s}, v.tire, T0, mode="synthetic", registry=REGISTRY
            )
            for policy in ("synthetic_mixture", "strict"):
                c = classify_state(s)["condition"]
                if policy == "strict" and c not in ("slush", "mixed"):
                    continue
                r = simulate(
                    v,
                    secs,
                    surface,
                    profile,
                    geometry,
                    T0,
                    30 / 3.6,
                    parameters=BACKGROUND,
                    snow_model=SNOW,
                    mode="synthetic",
                    registry=REGISTRY,
                    driver=DRIVERS["typical"],
                    mixed_surface_policy=policy,
                    weighting="equal",
                    config=Settings(samples, seed, 128, "combined"),
                ).route
                rows.append(
                    dict(
                        tire=tire,
                        case=name,
                        condition=c,
                        policy=policy,
                        route=r["route_exceedance_rate"],
                        traction=r.get("traction_exceedance_rate"),
                        hill_start=r.get("hill_start_exceedance_rate"),
                        braking=r.get("braking_exceedance_rate"),
                        clearance=r.get("clearance_exposure_rate"),
                        mean_min_traction_margin=r.get("expected_min_traction_margin"),
                    )
                )
    return pd.DataFrame(rows)


def vehicle_cmd(_):
    save(sweeps(), "vehicle_sweeps")
    save(lookup_table(), "friction_lookup")
    save(maintenance_effects(), "maintenance_effects")
    save(route_runs(), "route_runs")


# ---------------------------------------------------------------- 4. dataset


def dataset(_):
    """Section conditions in the 50k metadata. Labels and diagnostics are not read."""
    path = ROOT / "data/datasets/v2_dynamic_50k/metadata.csv"
    m = pd.read_csv(path, usecols=["split", "surface_condition", "material"], low_memory=False)
    rows = []
    for split, g in m.groupby("split"):
        c = collections.Counter()
        for s in g.surface_condition.dropna():
            c.update(s.split("|"))
        total = sum(c.values())
        for k in CONDITIONS:
            rows.append(dict(split=split, condition=k, sections=c[k], share=c[k] / total))
    cfg = json.loads((ROOT / "configs/dataset_v2_dynamic_50k.json").read_text())
    save(pd.DataFrame(rows), "dataset_conditions")
    print("resistance", cfg["resistance"], "contact", cfg["contact"])


# ---------------------------------------------------------------- figures

INK, GRID, MUTED = "#1f2328", "#d0d7de", "#8c959f"
BLUE, ORANGE, GREEN, PURPLE = "#2a7fde", "#ef6c2e", "#1aa37a", "#8a63d2"


def _style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    ax.grid(color=GRID, lw=0.6)
    ax.set_axisbelow(True)


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    s = pd.read_csv(OUT / "vehicle_sweeps.csv")
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.6))
    for sweep, col in (("fresh snow depth (cm)", BLUE), ("packed snow depth (cm)", ORANGE)):
        g = s[s.sweep == sweep]
        lab = sweep.split(" depth")[0]
        axes[0].plot(g.x, g.mu_traction * ETA, color=col, lw=2, label=f"{lab}: μ·η available")
        axes[0].plot(
            g.x, g.snow_coefficient + 0.012, color=col, lw=2, ls="--", label=f"{lab}: resistance"
        )
        axes[1].plot(g.x, g.max_grade_pct, color=col, lw=2, label=lab)
        axes[2].plot(g.x, g.remaining_clearance_mm, color=col, lw=2, label=lab)
    axes[0].set_title("Traction available vs resistance (sedan, FWD)", fontsize=9, color=INK)
    axes[1].set_title("Steepest steady climb (%)", fontsize=9, color=INK)
    axes[2].set_title("Remaining ground clearance (mm, sedan 140 mm)", fontsize=9, color=INK)
    axes[2].axhline(0, color=INK, lw=0.8)
    for ax in axes:
        ax.set_xlabel("Snow depth (cm)", fontsize=8)
        _style(ax)
    axes[0].legend(frameon=False, fontsize=7)
    axes[1].legend(frameon=False, fontsize=7)
    fig.suptitle(
        "All-season tyres on asphalt, explicit snow states (synthetic coefficients)",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(FIG / "snow_depth_vehicle.png", dpi=160)
    plt.close(fig)

    r = pd.read_csv(OUT / "route_runs.csv")
    r = r[r.policy == "synthetic_mixture"]
    cases = list(dict.fromkeys(r.case))
    y = np.arange(len(cases))[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    for off, (tire, col) in zip((0.14, -0.14), (("all_season", BLUE), ("winter", GREEN))):
        g = r[r.tire == tire].set_index("case").loc[cases]
        ax.barh(y + off, g.route, height=0.26, color=col, label=tire.replace("_", "-"))
    ax.set_yticks(y, cases, fontsize=8)
    ax.set_xlim(0, 1)
    ax.set_xlabel("Route exceedance rate (synthetic label definition)", fontsize=8)
    ax.set_title(
        "8% climb, 300 m, stop at 150 m, sedan FWD, 30 km/h, 2,000 trials", fontsize=9, color=INK
    )
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
    _style(ax)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(FIG / "route_by_condition.png", dpi=160)
    plt.close(fig)


def save(df, name):
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / f"{name}.csv", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    pd.set_option("display.max_colwidth", 80)
    print(name)
    print(df.round(4).to_string(index=False))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    for name, fn in (
        ("classify", classify),
        ("reach", reach),
        ("vehicle", vehicle_cmd),
        ("dataset", dataset),
        ("plots", plots),
    ):
        sub.add_parser(name).set_defaults(fn=fn)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
