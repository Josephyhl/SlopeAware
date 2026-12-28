"""Phase 10C.6B: vehicle dynamics and accessibility validation.

    math       mathematical correctness: simulator functions against independent equations
    grid       controlled experiments through the unchanged label path (`simulate`), v2 and
               v3-exp1 label rules: climbing, hill starts, descents, tight turns, snow depth
    reference  independent axle-load reference model (weight transfer on slopes) per drivetrain
    evidence   simulator outputs against published measurements
    plots      figures

Every simulator value here is model output from synthetic scenarios, not an observation.
Nothing in production, datasets or frozen artifacts is changed.
"""

import argparse
import sys
from contextlib import nullcontext
from math import atan, cos, hypot, sin, sqrt
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from slopeaware.experimental.label_candidates import applied  # noqa: E402
from slopeaware.experimental.label_rules import rule  # noqa: E402
from slopeaware.friction.evidence import registry  # noqa: E402
from slopeaware.friction.model import FrictionEstimate, friction_profile  # noqa: E402
from slopeaware.friction.parameters import Band  # noqa: E402
from slopeaware.friction.tires import TireConfiguration  # noqa: E402
from slopeaware.risk.monte_carlo import Settings, simulate  # noqa: E402
from slopeaware.roads.attributes import RoadAttributes, RoadInterval, SurfaceProfile  # noqa: E402
from slopeaware.roads.maintenance import MaintenanceObservation, MaintenancePolicy  # noqa: E402
from slopeaware.simulation.geometry import generate_geometry  # noqa: E402
from slopeaware.simulation.roads import generate_road  # noqa: E402
from slopeaware.surface.state import SurfaceParameters, SurfaceState  # noqa: E402
from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration  # noqa: E402
from slopeaware.vehicle.dynamics import dynamics  # noqa: E402
from slopeaware.vehicle.forces import G  # noqa: E402
from slopeaware.vehicle.parameters import SYNTHETIC_PRESETS, SYNTHETIC_UTILIZATION  # noqa: E402
from slopeaware.vehicle.snow_resistance import SnowModel, estimate_snow  # noqa: E402
from slopeaware.vehicle.traction import maximum_grade_pct  # noqa: E402

OUT = ROOT / "data/experiments/vehicle_validation_10c6b"
FIG = ROOT / "docs/figures/vehicle_validation_10c6b"
T0 = pd.Timestamp("2025-01-15", tz="UTC")
SURFACE = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
TABLE = registry("unpaved-v2-evidence")  # the 50k registry
SNOW = SnowModel("synthetic_depth", k_underbody=0.1)  # the 50k resistance model
CRR = 0.012  # the 50k background rolling coefficient
SAMPLES, SEED = 400, 7
LENGTH = 300.0

# Explicit surface states: (fresh SWE, packed SWE, water, ice, surface temperature C).
# Fresh snow 100 kg/m3 (1 mm SWE = 1 cm), packed 300 kg/m3.
CONDITIONS = {
    "dry": (0, 0, 0, 0, -5),
    "wet": (0, 0, 0.5, 0, 2),
    "fresh_snow": (2.0, 0, 0, 0, -5),
    "packed_snow": (0, 3.0, 0, 0, -5),
    "slush": (2.0, 0, 1.0, 0, 0),
    "ice": (0, 0, 0, 1.0, -5),
    "wet_ice": (0, 0, 0.5, 1.0, 0),
}
RULED = ("slush", "wet_ice")  # conditions whose labels differ between v2 and v3-exp1
TIRES = {
    "summer": ("summer", "none"),
    "all_season": ("all_season", "none"),
    "all_weather": ("all_weather", "none"),
    "winter": ("winter", "none"),
    "studded": ("studded_winter", "none"),
    "all_season+chains": ("all_season", "snow_chains"),
    "all_season+socks": ("all_season", "snow_socks"),
}
DRIVETRAINS = ("fwd", "rwd", "awd", "four_wd")
GRADES = np.arange(0, 31, 1.0)


def state(cond, depth_cm=None):
    fresh, packed, water, ice, temp = CONDITIONS[cond]
    if depth_cm is not None:
        fresh = float(depth_cm)  # fresh snow depth in cm equals SWE in mm at 100 kg/m3
    return SurfaceState(T0, temp, fresh, packed, water, ice, parameters=SURFACE)


def vehicle(kind="sedan", drivetrain="fwd", tire="all_season"):
    mass, gap = SYNTHETIC_PRESETS[kind]
    t, device = TIRES[tire]
    return VehicleConfiguration(
        kind, drivetrain, TireConfiguration(t, device), "automatic", mass, gap
    )


def surface(stops=()):
    obs = MaintenanceObservation(False, False, False, None, None, None, T0, "synthetic")
    section = RoadInterval(
        0,
        LENGTH,
        "asphalt",
        RoadAttributes("residential", 6, 2),
        MaintenancePolicy(True, "municipal", "regular"),
        obs,
    )
    return SurfaceProfile(LENGTH, (section,), stops)


def label(
    v,
    s,
    grade,
    speed_mps=8.0,
    *,
    geometry="straight",
    radius=None,
    stops=(),
    rules="v2",
    samples=SAMPLES,
    uncertainty="combined",
):
    """Route-level labels for one scenario through the unchanged `simulate` (50k settings)."""
    profile = generate_road(
        "custom",
        road_length_m=LENGTH,
        sampling_interval_m=5,
        segments=[(LENGTH, grade)],
        minimum_grade_pct=-35,
        maximum_grade_pct=35,
    )
    kw = dict(turn_radius_m=radius, turn_angle_deg=180) if radius else {}
    geo = generate_geometry(geometry, road_length_m=LENGTH, sampling_interval_m=2, **kw)
    sf = surface(stops)
    secs = friction_profile(
        "r", sf, {0.0: s}, v.tire, T0, mode="synthetic", registry=TABLE, speed_mps=speed_mps
    )
    with applied(rule(rules)) if rules != "v2" else nullcontext():
        r = simulate(
            v,
            secs,
            sf,
            profile,
            geo,
            T0,
            speed_mps,
            parameters=Assumptions(
                SYNTHETIC_UTILIZATION[v.drivetrain], CRR, rolling_basis="background"
            ),
            snow_model=SNOW,
            mode="synthetic",
            registry=TABLE,
            mixed_surface_policy="synthetic_mixture",
            config=Settings(samples, SEED, 128, uncertainty),
        )
    return r.route


RATES = [
    "route_exceedance_rate",
    "traction_exceedance_rate",
    "braking_exceedance_rate",
    "cornering_exceedance_rate",
    "combined_exceedance_rate",
    "hill_start_exceedance_rate",
    "clearance_exposure_rate",
    "no_finite_stop_rate",
]


def central(cond, tire, rules="v2"):
    """Central (traction, braking, lateral) of the contact the label path uses, its weight."""
    from slopeaware.friction import mixed_surface

    v = vehicle(tire=tire)
    sf = surface()
    sec = friction_profile(
        "r", sf, {0.0: state(cond)}, v.tire, T0, mode="synthetic", registry=TABLE, speed_mps=8.0
    )[0]
    with applied(rule(rules)) if rules != "v2" else nullcontext():
        contacts = mixed_surface.candidates(sec, 8.0, "equal", None, TABLE)
    if not contacts:
        e = sec.estimate
        return [(cond, e.mu_traction, e.mu_braking, e.mu_lateral, 1.0)]
    return [
        (
            c.condition,
            c.estimate.mu_traction,
            c.estimate.mu_braking,
            c.estimate.mu_lateral,
            c.weight,
        )
        for c in contacts
    ]


# ---------------------------------------------------------------- mathematical correctness


def math(_):
    rows = []
    rng = np.random.default_rng(1)
    v = vehicle()
    # M1 force balance and maximum grade on a grid, against closed forms written here.
    for grade in np.arange(0, 31, 2.0):
        for mu in (0.06, 0.12, 0.24, 0.4, 0.6, 0.8):
            for eta in (0.6, 0.8, 1.0):
                f = FrictionEstimate(Band(mu, mu, mu), Band(mu, mu, mu), Band(mu, mu, mu))
                p = Assumptions(eta, CRR, rolling_basis="background")
                d = dynamics(v, f, p, grade, 0.0, 8.0)
                th = atan(grade / 100)
                m = v.vehicle_mass_kg
                rows += [
                    ("M1 normal force", d["normal_force_n"], m * G * cos(th)),
                    ("M1 grade force", d["grade_resistance_n"], m * G * sin(th)),
                    (
                        "M1 traction margin (per N)",
                        d["normalized_traction_margin"],
                        mu * eta - CRR - grade / 100,
                    ),
                    (
                        "M1 maximum grade (%)",
                        d["theoretical_grade_pct"],
                        100 * max(mu * eta - CRR, 0),
                    ),
                ]
                dn = dynamics(v, f, p, -grade, 0.0, 50 / 3.6)
                a = G * (mu * cos(th) - sin(th) + CRR * cos(th))  # all wheels at mu, downhill
                rows.append(
                    ("M3 downhill braking deceleration", dn["braking_deceleration_mps2"], a)
                )
                if a > 0:
                    rows.append(
                        (
                            "M3 downhill stopping distance (m)",
                            dn["braking_distance_m"],
                            (50 / 3.6) ** 2 / (2 * a),
                        )
                    )
    # M2 snow drag in the maximum grade: tan(theta) + D/(mgcos) = mu eta - crr, solved directly.
    for drag in (0.0, 0.02, 0.05, 0.1):
        for mu in (0.2, 0.4, 0.8):
            m = 1500
            sim = maximum_grade_pct(mu, 0.6, CRR, snow_resistance_n=drag * m * G, mass_kg=m)
            lo, hi = 0.0, 2.0
            for _ in range(80):
                t = (lo + hi) / 2
                ok = sin(atan(t)) + CRR * cos(atan(t)) + drag <= mu * 0.6 * cos(atan(t))
                lo, hi = (t, hi) if ok else (lo, t)
            rows.append(
                (
                    "M2 maximum grade with snow drag (%)",
                    sim,
                    100 * lo if mu * 0.6 - CRR > drag else np.nan,
                )
            )
    # M4 cornering: limit speed on a flat curve, sqrt(mu g cos R).
    for r_m in (15, 25, 50, 150):
        for mu in (0.1, 0.3, 0.8):
            for grade in (0, 10, 20):
                f = FrictionEstimate(Band(mu, mu, mu), Band(mu, mu, mu), Band(mu, mu, mu))
                d = dynamics(v, f, Assumptions(0.6, CRR), grade, 1 / r_m, 5.0)
                rows.append(
                    (
                        "M4 cornering limit speed (m/s)",
                        d["theoretical_lateral_speed_mps"],
                        sqrt(mu * G * cos(atan(grade / 100)) * r_m),
                    )
                )
    # M5 combined utilisation is the friction ellipse sqrt((Fx/Fx,max)^2 + (Fy/Fy,max)^2).
    for _ in range(200):
        mu_x, mu_y = rng.uniform(0.05, 0.9, 2)
        grade, speed, r_m = rng.uniform(-25, 25), rng.uniform(1, 25), rng.uniform(10, 300)
        f = FrictionEstimate(Band(mu_x, mu_x, mu_x), Band(mu_x, mu_x, mu_x), Band(mu_y, mu_y, mu_y))
        d = dynamics(v, f, Assumptions(0.6, CRR, rolling_basis="background"), grade, 1 / r_m, speed)
        th = atan(grade / 100)
        fx = (sin(th) + CRR * cos(th)) / cos(th)
        ux = fx / (mu_x * 0.6) if fx >= 0 else -fx / mu_x
        uy = speed**2 / r_m / (G * cos(th)) / mu_y
        rows.append(("M5 combined utilisation", d["combined_utilization"], hypot(ux, uy)))
    t = pd.DataFrame(rows, columns=["check", "simulator", "independent"])
    t["abs_error"] = (t.simulator - t.independent).abs()
    s = (
        t.groupby("check", sort=False)
        .agg(cases=("abs_error", "size"), max_abs_error=("abs_error", "max"))
        .reset_index()
    )
    # M6 AASHTO stopping distance uses f +/- G with G = tan; the simulator uses cos and sin.
    for grade in (0, 10, 20, 30):
        th = atan(grade / 100)
        mu, v0 = 0.5, 50 / 3.6
        sim = v0**2 / (2 * G * (mu * cos(th) - sin(th)))
        aashto = v0**2 / (2 * G * (mu - grade / 100))
        s.loc[len(s)] = (
            f"M6 AASHTO small-angle vs exact (relative), -{grade} %, mu 0.5",
            1,
            abs(aashto - sim) / sim,
        )
    OUT.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT / "math_cases.csv", index=False)
    s.to_csv(OUT / "math.csv", index=False)
    print(s.to_string(index=False))


# ---------------------------------------------------------------- controlled experiments


def grid(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []

    def rec(exp, rules, route, **keys):
        rows.append(
            dict(experiment=exp, rules=rules, **keys, error=route.get("error"))
            | {k: route.get(k) for k in RATES}
        )

    def label(*a, **kw):  # errors are recorded, never hidden
        try:
            return globals()["label"](*a, **kw)
        except ValueError as exc:
            return {"error": str(exc)}

    # E1 constant-speed climbing (8 m/s), sedan, all drivetrains, tyres and conditions.
    for cond in CONDITIONS:
        for tire in TIRES:
            for dt in DRIVETRAINS:
                for rules in ("v2", "v3-exp1") if cond in RULED else ("v2",):
                    for g in GRADES:
                        r = label(vehicle("sedan", dt, tire), state(cond), g, rules=rules)
                        rec("climb", rules, r, condition=cond, tire=tire, drivetrain=dt, grade=g)
    print("climb done", len(rows), flush=True)
    # E2 hill start from rest at a stop (same roads, stop at mid-route).
    for cond in CONDITIONS:
        for tire in ("summer", "all_season", "winter", "studded", "all_season+chains"):
            for dt in ("fwd", "awd"):
                for rules in ("v2", "v3-exp1") if cond in RULED else ("v2",):
                    for g in GRADES:
                        r = label(
                            vehicle("sedan", dt, tire),
                            state(cond),
                            g,
                            3.0,
                            stops=(150.0,),
                            rules=rules,
                        )
                        rec(
                            "hill_start",
                            rules,
                            r,
                            condition=cond,
                            tire=tire,
                            drivetrain=dt,
                            grade=g,
                        )
    print("hill start done", len(rows), flush=True)
    # E3 descents at 50 km/h without a driver: can the vehicle stop at all?
    for cond in CONDITIONS:
        for tire in ("summer", "all_season", "winter", "studded", "all_season+chains"):
            for rules in ("v2", "v3-exp1") if cond in RULED else ("v2",):
                for g in GRADES:
                    r = label(vehicle("sedan", "fwd", tire), state(cond), -g, 50 / 3.6, rules=rules)
                    rec("descent", rules, r, condition=cond, tire=tire, drivetrain="fwd", grade=-g)
    print("descent done", len(rows), flush=True)
    # E4 tight turns: 180 degree hairpin, radius 15 / 25 / 50 m, speeds 10-50 km/h, grades.
    for cond in CONDITIONS:
        for tire in ("all_season", "winter", "studded"):
            for radius in (15, 25, 50):
                for kmh in (10, 20, 30, 40, 50):
                    for g in (-10, 0, 10):
                        for rules in ("v2", "v3-exp1") if cond in RULED else ("v2",):
                            r = label(
                                vehicle("sedan", "fwd", tire),
                                state(cond),
                                g,
                                kmh / 3.6,
                                geometry="hairpin_turn",
                                radius=radius,
                                rules=rules,
                            )
                            rec(
                                "turn",
                                rules,
                                r,
                                condition=cond,
                                tire=tire,
                                drivetrain="fwd",
                                grade=g,
                                radius_m=radius,
                                speed_kmh=kmh,
                            )
    print("turn done", len(rows), flush=True)
    # E5 fresh snow depth 0-40 cm, vehicle types with their clearance, winter tyres.
    for kind, dt in (("sedan", "fwd"), ("crossover", "awd"), ("suv", "four_wd"), ("pickup", "rwd")):
        for depth in (0, 2, 5, 10, 15, 20, 25, 30, 35, 40, 45):
            for g in (0, 5, 10, 15):
                for tire in ("winter", "all_season+chains"):
                    s = state("fresh_snow", depth) if depth else state("dry")
                    r = label(vehicle(kind, dt, tire), s, g)
                    est = estimate_snow(s, None, SYNTHETIC_PRESETS[kind][1], SNOW)
                    rec(
                        "snow_depth",
                        "v2",
                        r,
                        condition="fresh_snow",
                        tire=tire,
                        drivetrain=dt,
                        vehicle=kind,
                        depth_cm=depth,
                        grade=g,
                        snow_coefficient=est.normalized_snow_resistance,
                        snow_reason=est.uncertainty_reason,
                    )
    print("snow depth done", len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "grid.csv", index=False)


def crossing(g, y, level):
    """First grade at which y reaches level (linear interpolation), NaN if never."""
    y = np.asarray(y, float)
    idx = np.flatnonzero(np.nan_to_num(y, nan=-1) >= level)
    if not len(idx):
        return np.nan
    i = idx[0]
    if i == 0:
        return float(g[0])
    return float(g[i - 1] + (level - y[i - 1]) * (g[i] - g[i - 1]) / (y[i] - y[i - 1]))


def max_grades():
    d = pd.read_csv(OUT / "grid.csv")
    c = d[d.experiment == "climb"]
    rows = []
    for key, g in c.groupby(["condition", "tire", "drivetrain", "rules"], sort=False):
        g = g.sort_values("grade")
        y = g.traction_exceedance_rate.to_numpy(float)
        rows.append(
            dict(zip(("condition", "tire", "drivetrain", "rules"), key))
            | dict(
                grade_rate_05=crossing(g.grade.to_numpy(), y, 0.05),
                grade_rate_50=crossing(g.grade.to_numpy(), y, 0.5),
                grade_rate_95=crossing(g.grade.to_numpy(), y, 0.95),
                unresolved=bool(np.isnan(y).all()),
            )
        )
    m = pd.DataFrame(rows)
    # Central closed form of the label path: mu_traction (contact-weighted) * eta - crr - snow.
    closed = []
    for r in m.itertuples():
        cs = central(r.condition, r.tire, r.rules)
        eta = SYNTHETIC_UTILIZATION[r.drivetrain]
        snow = estimate_snow(state(r.condition), None, 140, SNOW).normalized_snow_resistance
        vals = [
            100 * max(mu * eta - CRR - snow, 0) if mu is not None else np.nan
            for _, mu, _, _, _ in cs
        ]
        closed.append(min(vals) if len(vals) > 1 else vals[0])
    m["closed_form_central_grade"] = closed
    m.to_csv(OUT / "max_grade.csv", index=False)
    return m


# ---------------------------------------------------------------- independent reference


# Representative passenger-vehicle geometry: static front-axle load share and CG height over
# wheelbase. Typical ranges, see the report; not measurements of a specific vehicle.
GEOMETRY = {
    "FWD car": ("fwd", 0.61, 0.21),
    "RWD car": ("rwd", 0.52, 0.21),
    "RWD pickup (empty)": ("rwd", 0.57, 0.22),
    "AWD crossover": ("awd", 0.58, 0.24),
}


def reference_grade(drive, front, chi, mu, crr=CRR, accel_g=0.0):
    """Largest grade (tan) with weight transfer: sum of forces and moments, rigid vehicle.

    accel_g adds a start acceleration a/g and its load transfer (hill start)."""
    if drive == "fwd":
        t = (mu * front - crr - accel_g * (1 + mu * chi)) / (1 + mu * chi)
    elif drive == "rwd":
        t = (mu * (1 - front) - crr - accel_g * (1 - mu * chi)) / (1 - mu * chi)
    else:  # ideal AWD: both axles at mu
        t = mu - crr - accel_g
    return 100 * max(t, 0.0)


def reference(_):
    rows = []
    for name, (drive, front, chi) in GEOMETRY.items():
        for mu in (0.06, 0.09, 0.12, 0.18, 0.24, 0.3, 0.4, 0.5, 0.6, 0.8):
            sim = 100 * max(mu * SYNTHETIC_UTILIZATION[drive] - CRR, 0)
            for accel in (0.0, 0.03, 0.05):
                rows.append(
                    dict(
                        vehicle=name,
                        drivetrain=drive,
                        front_share=front,
                        h_over_l=chi,
                        mu=mu,
                        start_accel_g=accel,
                        reference_grade=reference_grade(drive, front, chi, mu, accel_g=accel),
                        simulator_grade=sim,
                    )
                )
    t = pd.DataFrame(rows)
    t["difference"] = t.simulator_grade - t.reference_grade
    OUT.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT / "reference.csv", index=False)
    print(
        t[t.start_accel_g == 0]
        .pivot_table(index="mu", columns="vehicle", values="difference")
        .round(1)
        .to_string()
    )


# ---------------------------------------------------------------- empirical comparison


def stop_distance(cond, tire, kmh, grade=0.0):
    """Central braking distance of the label physics (no reaction time), via `dynamics`."""
    (_, mt, mb, ml, _), *more = central(cond, tire)
    if more:
        return np.nan
    f = FrictionEstimate(Band(mt, mt, mt), Band(mb, mb, mb), Band(ml, ml, ml))
    d = dynamics(vehicle(tire=tire), f, Assumptions(0.6, CRR), grade, 0.0, kmh / 3.6)
    return d["braking_distance_m"]


def evidence(_):
    m = max_grades().set_index(["condition", "tire", "drivetrain", "rules"])
    d = pd.read_csv(OUT / "grid.csv")

    def g(cond, tire, dt, col="grade_rate_50"):
        return m.loc[(cond, tire, dt, "v2"), col]

    def deep(kind, depth, col="route_exceedance_rate"):
        x = d[(d.experiment == "snow_depth") & (d.vehicle == kind) & (d.depth_cm == depth)]
        return float(x[(x.grade == 0) & (x.tire == "winter")][col].iloc[0])

    snow13 = estimate_snow(state("fresh_snow", 13), None, 220, SNOW).normalized_snow_resistance

    def longer(cond):
        return 100 * (stop_distance(cond, "all_season", 40) / stop_distance(cond, "winter", 40) - 1)

    rows = [
        # key, topic, scenario, evidence, simulator, verdict, source, verification
        (
            "G1",
            "climb",
            "packed snow, winter (studless), FWD: passes 9 %, fails 20 %",
            "pass 9 %, fail 20 %",
            f"5/50/95 % exceedance at {g('packed_snow', 'winter', 'fwd', 'grade_rate_05'):.0f}/"
            f"{g('packed_snow', 'winter', 'fwd'):.0f}/"
            f"{g('packed_snow', 'winter', 'fwd', 'grade_rate_95'):.0f} %",
            "consistent (threshold near 20 %)",
            "JAF 2018 Shibetsu",
            "secondary report",
        ),
        (
            "G1",
            "climb",
            "packed snow, winter (studless), 4WD/AWD: passes 20 %",
            "pass 20 %",
            f"50 % exceedance at {g('packed_snow', 'winter', 'awd'):.0f} %",
            "consistent",
            "JAF 2018 Shibetsu",
            "secondary report",
        ),
        (
            "G2/G3",
            "climb",
            "packed snow, summer, FWD: fails about 10.5-12 %",
            "fail at 10.5-12 %",
            f"50 % exceedance at {g('packed_snow', 'summer', 'fwd'):.0f} %",
            "consistent",
            "JAF via Kuruma News, Best Car",
            "secondary report",
        ),
        (
            "G2/G3",
            "climb",
            "ice, winter (studless), FWD: fails 8.7-9 %",
            "fail at 8.7-9 %",
            f"5/50 % exceedance at {g('ice', 'winter', 'fwd', 'grade_rate_05'):.0f}/"
            f"{g('ice', 'winter', 'fwd'):.0f} %",
            "optimistic: most trials pass 9 %",
            "JAF via Kuruma News, Best Car",
            "secondary report",
        ),
        (
            "G3",
            "climb",
            "ice, studless + chains, FWD: passes 9 %",
            "pass 9 %",
            f"all-season + chains: 50 % exceedance at {g('ice', 'all_season+chains', 'fwd'):.0f} %",
            "consistent (chains only defined on all-season tyres)",
            "JAF via Best Car",
            "secondary report",
        ),
        (
            "G2/G3",
            "hill start",
            "packed snow, all-season, FWD, start on the slope: fails 10.5 %, passes with a run-up",
            "start fails 10.5 %; climb passes",
            f"hill start = climb: 50 % exceedance at {g('packed_snow', 'all_season', 'fwd'):.0f} %",
            "inconsistent: no start penalty",
            "JAF via Kuruma News",
            "secondary report",
        ),
        (
            "G2/G3",
            "hill start",
            "packed snow, studless, FWD, start on 19.4-20 %: fails; run-up passes",
            "start fails 19-20 %; climb passes",
            f"hill start = climb: 50 % exceedance at {g('packed_snow', 'winter', 'fwd'):.0f} %",
            "inconsistent: no start penalty",
            "JAF via Kuruma News, Best Car",
            "secondary report",
        ),
        (
            "G13",
            "drivetrain",
            "driven-axle static load share",
            "FWD 0.59-0.64; RWD car 0.45-0.46; RWD pickup empty 0.40-0.44; 4WD both axles",
            "FWD 0.6, RWD 0.6, AWD/4WD 0.8",
            "FWD consistent; RWD too high by 0.14-0.20; AWD below the ideal 1.0",
            "NHTSA inertial database (SAE 1999-01-1336)",
            "read; shares computed",
        ),
        (
            "G13/G14",
            "drivetrain",
            "load transfer to the rear axle on an uphill grade",
            "h/L 0.19-0.28: FWD loses, RWD gains with grade",
            "none",
            "missing physics",
            "NHTSA database; vehicle dynamics texts",
            "read / derived",
        ),
        (
            "B3",
            "braking",
            "AWD/4WD braking vs FWD (packed snow, 40 km/h)",
            "level equal (20-22 m); 9 % downhill 4WD longer (35-40 vs 29-33 m)",
            "drivetrain does not enter braking",
            "consistent (no AWD braking benefit); mass effect absent",
            "JAF 2018 Shibetsu",
            "secondary report",
        ),
        (
            "B2",
            "braking",
            "packed snow, 40 km/h, level, studless",
            "17.3 m",
            f"{stop_distance('packed_snow', 'winter', 40):.1f} m",
            "consistent",
            "JAF 2017",
            "secondary report",
        ),
        (
            "B2",
            "braking",
            "packed snow, 40 km/h, level, all-season",
            "22.7 m",
            f"{stop_distance('packed_snow', 'all_season', 40):.1f} m",
            "consistent",
            "JAF 2017",
            "secondary report",
        ),
        (
            "B2",
            "braking",
            "packed snow, 40 km/h, level, summer",
            "29.9 m",
            f"{stop_distance('packed_snow', 'summer', 40):.1f} m",
            "conservative (longer)",
            "JAF 2017",
            "secondary report",
        ),
        (
            "B2",
            "braking",
            "ice, 40 km/h, level, studless",
            "78.5 m",
            f"{stop_distance('ice', 'winter', 40):.1f} m (ice at -5 C)",
            "optimistic by about 2.5x",
            "JAF 2017",
            "secondary report",
        ),
        (
            "B2",
            "braking",
            "ice, 40 km/h, level, all-season",
            "101.1 m",
            f"{stop_distance('ice', 'all_season', 40):.1f} m (ice at -5 C)",
            "optimistic by about 2.3x",
            "JAF 2017",
            "secondary report",
        ),
        (
            "B2",
            "braking",
            "ice, 40 km/h, level, summer",
            "105.4 m",
            f"{stop_distance('ice', 'summer', 40):.1f} m (ice at -5 C)",
            "optimistic by about 1.7x",
            "JAF 2017",
            "secondary report",
        ),
        (
            "B3",
            "braking",
            "packed snow, 40 km/h, 9 % downhill, studless FWD",
            "29-33 m",
            f"{stop_distance('packed_snow', 'winter', 40, -9):.1f} m",
            "optimistic by 25-40 %",
            "JAF 2018 Shibetsu",
            "secondary report",
        ),
        (
            "B3",
            "braking",
            "packed snow, 40 km/h, level, studless (Shibetsu)",
            "20-22 m",
            f"{stop_distance('packed_snow', 'winter', 40):.1f} m",
            "optimistic by 15-25 %",
            "JAF 2018 Shibetsu",
            "secondary report",
        ),
        (
            "B6/B7",
            "tyres",
            "all-season vs Nordic winter braking distance",
            "snow +10-40 %; ice +25-50 %",
            f"packed snow +{longer('packed_snow'):.0f} %; ice +{longer('ice'):.0f} %",
            "consistent",
            "VTI 2023 press release; Hjort 2022 slides",
            "read (press release, slides)",
        ),
        (
            "C4",
            "devices",
            "chains vs bare winter tyre",
            "about +50 % grip",
            "chains defined only on all-season tyres: packed traction 0.44 vs winter 0.36 (+22 %)",
            "not comparable (no chains on winter tyres)",
            "Stiftung Warentest 2003",
            "read",
        ),
        (
            "C5",
            "devices",
            "socks on all-season tyres vs winter tyres, snow traction",
            "about equal",
            "fresh 0.41 vs 0.40; packed 0.35 vs 0.36",
            "consistent",
            "Consumer Reports via Yahoo 2016",
            "secondary report",
        ),
        (
            "B5",
            "devices",
            "chains locked-wheel braking vs highway tyres",
            "ice 0.19 vs 0.08; snow 0.27 vs 0.15",
            "all-season + chains braking: ice 0.22 vs 0.13; packed 0.37 vs 0.26",
            "consistent in direction",
            "NCHRP 1982 via Caltrans CA16-2732",
            "read (secondary table)",
        ),
        (
            "C1",
            "combined",
            "lateral/longitudinal peak ratio, studded on ice",
            "0.71",
            "0.79 (0.19/0.24)",
            "close",
            "Svendenius 2007",
            "read",
        ),
        (
            "C1",
            "combined",
            "lateral/longitudinal peak ratio, summer on snow",
            "1.1-1.2",
            "0.76 (0.13/0.17, packed)",
            "too low",
            "Svendenius 2007",
            "read",
        ),
        (
            "S5/S6",
            "snow",
            "fresh snow 13 cm, 0.11 Mg/m3: resistance / load, leading axle",
            "0.025 (axle 2: 0.015)",
            f"{snow13:.3f} (whole vehicle, density fixed at 0.10)",
            "consistent",
            "Richmond 1995 (CRREL 95-7)",
            "read",
        ),
        (
            "S6",
            "snow",
            "fresh snow 11-19 cm, 0.23 Mg/m3",
            "0.07-0.13 (leading axle)",
            "0.02-0.04 (density not an input)",
            "too low for dense snow",
            "Richmond 1995 (CRREL 95-7)",
            "read",
        ),
        (
            "S8",
            "snow",
            "light 4x4, clearance 14-19 cm, FWD-driven, 32-36 cm, 0.16 Mg/m3: immobilised",
            "stuck at about 36 cm",
            f"crossover (18 cm, AWD) at 35 cm: route rate {deep('crossover', 35):.2f}, "
            f"clearance exposure {deep('crossover', 35, 'clearance_exposure_rate'):.0f}",
            "route label misses immobilisation; only the separate clearance target flags it",
            "Richmond 1995 (CRREL 95-7)",
            "read",
        ),
        (
            "RR1/RR2",
            "rolling",
            "hard-surface rolling resistance",
            "0.0065-0.0106 (label classes); 0.015 (NRMM)",
            "0.012 (+/-20 %)",
            "consistent",
            "EU 2020/740; CRREL 95-1",
            "read",
        ),
        (
            "G7/G8",
            "cross slope",
            "stopped vehicles slide on icy superelevation above about 8 %",
            "design cap e_max 8 %",
            "cross slope not modelled",
            "missing physics",
            "Iowa DOT (AASHTO)",
            "read / snippet",
        ),
        (
            "B1",
            "braking",
            "AASHTO SSD assumes 3.4 m/s2",
            "not reachable on snow or ice",
            "label braking uses the surface friction, reaction time not included",
            "different purpose",
            "Iowa DOT 6D-1",
            "read",
        ),
    ]
    cols = [
        "key",
        "topic",
        "scenario",
        "evidence",
        "simulator",
        "verdict",
        "source",
        "verification",
    ]
    t = pd.DataFrame(rows, columns=cols)
    t.to_csv(OUT / "evidence.csv", index=False)
    print(t[["key", "topic", "simulator", "verdict"]].to_string(index=False))


INK, GRID, MUTED = "#1f2328", "#d0d7de", "#8c959f"
SLOTS = ["#2a7fde", "#ef6c2e", "#1aa37a", "#8a63d2", "#d1408f", "#8c6d1f", "#4c566a"]
COND_ORDER = list(CONDITIONS)


def _style(ax, grid="both"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    ax.grid(axis=grid, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


def plots(_):
    FIG.mkdir(parents=True, exist_ok=True)
    m = max_grades()
    d = pd.read_csv(OUT / "grid.csv")

    # 1 maximum-grade chart: median (50 % exceedance) grade, FWD and AWD panels.
    tires = list(TIRES)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True)
    for ax, dt in zip(axes, ("fwd", "awd")):
        g = m[(m.drivetrain == dt) & (m.rules == "v2")]
        t = g.pivot(index="condition", columns="tire", values="grade_rate_50").reindex(
            index=COND_ORDER, columns=tires
        )
        v3 = m[(m.drivetrain == dt) & (m.rules == "v3-exp1")].pivot(
            index="condition", columns="tire", values="grade_rate_50"
        )
        shown = t.fillna(-1).to_numpy()
        ax.imshow(
            np.where(shown < 0, np.nan, shown), cmap="Blues_r", vmin=0, vmax=40, aspect="auto"
        )
        for i, cond in enumerate(COND_ORDER):
            for j, tire in enumerate(tires):
                val = t.loc[cond, tire]
                gone = g[(g.condition == cond) & (g.tire == tire)].unresolved.all()
                txt = "no row" if gone else (">30" if np.isnan(val) else f"{val:.0f}")
                if cond in RULED:
                    txt += "*"
                if cond in v3.index:
                    w = v3.loc[cond, tire]
                    txt += "\n(" + (">30" if np.isnan(w) else f"{w:.0f}") + ")"
                ax.text(
                    j,
                    i,
                    txt,
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white" if not np.isnan(val) and val < 14 else INK,
                )
        ax.set_xticks(
            range(len(tires)), [x.replace("_", " ").replace("+", "\n+") for x in tires], fontsize=7
        )
        ax.set_yticks(range(len(COND_ORDER)), [c.replace("_", " ") for c in COND_ORDER], fontsize=8)
        ax.set_title(f"{dt.upper()} (RWD = FWD, 4WD = AWD in the simulator)", fontsize=9, color=INK)
    fig.suptitle(
        "Steepest climbable grade, % (grade at 50 % traction exceedance, sedan, 8 m/s). "
        "In brackets: v3-exp1 rules.\n* v2 slush and wet ice are half wet-pavement mixtures: "
        "their rate plateaus near 0.46 from the grade where the other half fails (see the curves).",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(FIG / "max_grade.png", dpi=160)
    plt.close(fig)

    # 2 exceedance against grade, all-season FWD, v2 solid and v3-exp1 dashed.
    c = d[(d.experiment == "climb") & (d.tire == "all_season") & (d.drivetrain == "fwd")]
    fig, ax = plt.subplots(figsize=(7.5, 4))
    for k, cond in enumerate(COND_ORDER):
        for rules, ls in (("v2", "-"), ("v3-exp1", "--")):
            g = c[(c.condition == cond) & (c.rules == rules)].sort_values("grade")
            if len(g):
                ax.plot(
                    g.grade,
                    g.traction_exceedance_rate,
                    ls,
                    color=SLOTS[k],
                    lw=2,
                    label=cond.replace("_", " ") + (" (v3-exp1)" if rules != "v2" else ""),
                )
    ax.set_xlabel("Uphill grade (%)", fontsize=8)
    ax.set_ylabel("Traction exceedance rate", fontsize=8)
    ax.set_title(
        "All-season FWD sedan climbing at 8 m/s: label against grade", fontsize=9, color=INK
    )
    ax.legend(frameon=False, fontsize=7, ncol=2, loc="center right")
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "rate_vs_grade.png", dpi=160)
    plt.close(fig)

    # 3 drivetrain: simulator constant share against the weight-transfer reference.
    r = pd.read_csv(OUT / "reference.csv")
    r = r[r.start_accel_g == 0]
    fig, ax = plt.subplots(figsize=(7, 4))
    for k, (name, (drive, *_)) in enumerate(GEOMETRY.items()):
        g = r[r.vehicle == name]
        ax.plot(g.mu, g.reference_grade, color=SLOTS[k], lw=2, label=f"{name}: reference")
        ax.plot(
            g.mu,
            g.simulator_grade,
            "--",
            color=SLOTS[k],
            lw=1.5,
            label=f"{name}: simulator ({drive}, share {SYNTHETIC_UTILIZATION[drive]})",
        )
    ax.set_xlabel("Tyre-road traction coefficient", fontsize=8)
    ax.set_ylabel("Steepest grade (%)", fontsize=8)
    ax.set_title(
        "Drivetrain: fixed driven-axle share vs axle loads with weight transfer",
        fontsize=9,
        color=INK,
    )
    ax.legend(frameon=False, fontsize=7)
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "drivetrain_reference.png", dpi=160)
    plt.close(fig)

    # 4 snow depth.
    s = d[(d.experiment == "snow_depth") & (d.tire == "winter")]
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
    for k, kind in enumerate(("sedan", "crossover", "suv", "pickup")):
        g = s[(s.vehicle == kind) & (s.grade == 0)].sort_values("depth_cm")
        axes[0].plot(
            g.depth_cm,
            g.snow_coefficient,
            color=SLOTS[k],
            lw=2,
            label=f"{kind} ({SYNTHETIC_PRESETS[kind][1]} mm)",
        )
        for j, grade in enumerate((0, 10)):
            g = s[(s.vehicle == kind) & (s.grade == grade)].sort_values("depth_cm")
            axes[1 + j].plot(
                g.depth_cm,
                g.route_exceedance_rate,
                color=SLOTS[k],
                lw=2,
                marker="o",
                ms=3,
                label=kind,
            )
    axes[0].set_title("Snow resistance / normal force (central)", fontsize=9, color=INK)
    axes[1].set_title("Route exceedance, flat, winter tyres", fontsize=9, color=INK)
    axes[2].set_title("Route exceedance, 10 % uphill, winter tyres", fontsize=9, color=INK)
    for ax in axes:
        ax.set_xlabel("Fresh snow depth (cm)", fontsize=8)
        _style(ax)
    axes[0].legend(frameon=False, fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "snow_depth.png", dpi=160)
    plt.close(fig)

    # 5 descents: central braking deceleration and 50 km/h stopping distance.
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.8))
    grades = np.arange(0, 31, 1.0)
    for k, cond in enumerate(COND_ORDER):
        for rules, ls in (("v2", "-"), ("v3-exp1", "--")):
            if rules != "v2" and cond not in RULED:
                continue
            cs = central(cond, "all_season", rules)
            # Mixture: braking contact drawn per trial; plot the lowest-friction contact.
            mu = min(b for _, _, b, _, _ in cs)
            a = G * (
                mu * np.cos(np.arctan(grades / 100))
                - np.sin(np.arctan(grades / 100))
                + CRR * np.cos(np.arctan(grades / 100))
            )
            dist = np.where(a > 0, (50 / 3.6) ** 2 / (2 * np.maximum(a, 1e-9)), np.nan)
            name = cond.replace("_", " ") + (" (v3-exp1)" if rules != "v2" else "")
            axes[0].plot(grades, a, ls, color=SLOTS[k], lw=2, label=name)
            axes[1].plot(grades, dist, ls, color=SLOTS[k], lw=2)
    axes[0].axhline(0, color=INK, lw=0.8)
    axes[0].set_title("Braking deceleration downhill, all-season (m/s²)", fontsize=9, color=INK)
    axes[1].set_title("Braking distance from 50 km/h (m), no reaction time", fontsize=9, color=INK)
    axes[1].set_yscale("log")
    for ax in axes:
        ax.set_xlabel("Downhill grade (%)", fontsize=8)
        _style(ax)
    axes[0].legend(frameon=False, fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(FIG / "descent.png", dpi=160)
    plt.close(fig)

    # 6 tight turns: cornering exceedance by speed, hairpin radius 25 m, flat.
    t = d[(d.experiment == "turn") & (d.radius_m == 25) & (d.grade == 0) & (d.tire == "all_season")]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    for k, cond in enumerate(COND_ORDER):
        for rules, ls in (("v2", "-"), ("v3-exp1", "--")):
            g = t[(t.condition == cond) & (t.rules == rules)].sort_values("speed_kmh")
            if len(g):
                ax.plot(
                    g.speed_kmh,
                    g.combined_exceedance_rate,
                    ls,
                    color=SLOTS[k],
                    lw=2,
                    marker="o",
                    ms=3,
                    label=cond.replace("_", " ") + (" (v3-exp1)" if rules != "v2" else ""),
                )
    ax.set_xlabel("Speed through the turn (km/h)", fontsize=8)
    ax.set_ylabel("Combined-grip exceedance rate", fontsize=8)
    ax.set_title("25 m hairpin, flat, all-season FWD", fontsize=9, color=INK)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "turns.png", dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True)
    for name, fn in (
        ("math", math),
        ("grid", grid),
        ("reference", reference),
        ("evidence", evidence),
        ("plots", plots),
    ):
        sub.add_parser(name).set_defaults(fn=fn)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
