"""Phase 10C.4A: independent physics and numerical verification of the simulator and its labels.

Expected values come from equations written here from first principles (rigid vehicle on a
plane: Gillespie 1992 ch. 2-3, Wong 2008 ch. 3; friction ellipse: Pacejka 2012 ch. 1), never
from slopeaware helpers. slopeaware supplies the outputs under test and, in the dataset audit,
the random draws, which are checked separately against their stated distributions.

  analytic     force balance, braking, cornering, gradeability, hill start, snow resistance
  mc_exact     full simulate() runs against exactly integrated exceedance probabilities
  dsp          DSP-1 speeds against the closed-form acceleration and braking envelope
  surface      water mass, energy, signs, leakage, gaps and missing processes
  consistency  monotonicity where it is guaranteed, and boundary values
  segments     sectioned against whole-road simulation; route coverage arithmetic
  dataset      stratified 50k rows: reproduction, independent labels, sensitivity, invariants
  mc           convergence from 100 to 20,000 trials on dataset rows, five seeds each
  plots        convergence and error figures

Results go to data/experiments/physics_10c4a and docs/figures/physics_10c4a. No frozen
artifact, model or dataset file is written; reserved test labels are never read.
"""

import argparse
import json
import math
import pickle
import shutil
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/experiments/physics_10c4a"
FIG = ROOT / "docs/figures/physics_10c4a"
DATA = ROOT / "data/datasets/v2_dynamic_50k"
CONFIG = ROOT / "configs/dataset_v2_dynamic_50k.json"
G = 9.80665  # standard gravity, m/s² (CGPM 1901), as in vehicle/forces.py
TOL = 1e-12  # the simulator's exceedance tolerance (Settings.tolerance)
# All-season registry triples (traction, braking, lateral) used as plain inputs.
SURFACES = {
    "dry": (0.80, 0.83, 0.75),
    "wet": (0.58, 0.61, 0.53),
    "packed_snow": (0.24, 0.26, 0.21),
    "ice": (0.12, 0.13, 0.10),
}
TRIALS = (100, 500, 1000, 2000, 5000, 10_000, 20_000)


# ---------------------------------------------------------------- reference physics


def ref(grade_pct, mu, eta, crr, v=0.0, kappa=0.0, a=0.0, c_snow=0.0):
    """Rigid vehicle on a plane inclined at atan(G/100), per unit mass.

    Driving: m a = F - m g sin(th) - (Crr + c) m g cos(th). Braking with all wheels gives at
    most mu_b N, helped by rolling, snow and the grade. The driven axle carries the share eta
    of N, all of Fx and the share eta of Fy, so its ellipse reads hypot(Fx/(eta mu_t N),
    Fy/(mu_l N)). Lateral force is m v² kappa on an unbanked road.
    """
    mt, mb, ml = mu
    th = math.atan(grade_pct / 100)
    n = G * math.cos(th)
    need = a + G * math.sin(th) + (crr + c_snow) * n
    drive = eta * mt * n
    decel = (mb + crr + c_snow) * n + G * math.sin(th)
    lat = v * v * abs(kappa)
    ux = need / drive if need >= 0 else -need / (mb * n)
    uy = lat / (ml * n)
    slope = eta * mt - crr - c_snow
    return dict(
        normal_force_per_kg=n,
        normalized_longitudinal_demand=need / n,
        operating_traction_margin=(drive - need) / n,
        braking_deceleration_mps2=decel,
        longitudinal_utilization=ux,
        lateral_utilization=uy,
        combined_utilization=math.hypot(ux, uy),
        braking_distance_m=(v * v / (2 * decel) if decel > 0 else math.inf) if v else 0.0,
        theoretical_lateral_speed_mps=math.sqrt(ml * n / abs(kappa)) if kappa else math.inf,
        theoretical_grade_pct=100 * slope if slope >= 0 else math.nan,
    )


def ref_grade_with_force(mu, eta, crr, force_n, mass_kg):
    """Steepest steady climb with a constant extra force F: eta mu cos = sin + Crr cos + F/mg,
    i.e. A cos(th) - sin(th) = d with A = eta mu - Crr, so th = atan(A) - asin(d/sqrt(1+A²))."""
    a, d = eta * mu - crr, force_n / (mass_kg * G)
    if a < d:
        return math.nan
    return 100 * math.tan(math.atan(a) - math.asin(d / math.hypot(1, a)))


def ref_snow(fresh_swe, packed_swe, clearance_mm, k_under=0.1, rho_f=100, rho_p=300):
    """Synthetic depth model as documented: c = 0.02 d_f/10 + 0.015 d_p/10 per 10 cm, plus
    k_u max(depth/clearance - 1, 0). Depth in cm is 100 SWE[mm] / density[kg/m³]."""
    df, dp = 100 * fresh_swe / rho_f, 100 * packed_swe / rho_p
    ratio = 10 * (df + dp) / clearance_mm
    return 0.02 * df / 10 + 0.015 * dp / 10 + k_under * max(ratio - 1, 0)


def row(case, quantity, expected, actual, tol):
    err = abs(actual - expected) if np.isfinite(expected) else (0.0 if actual == expected else 1)
    rel = err / abs(expected) if np.isfinite(expected) and expected else np.nan
    if np.isnan(expected):
        err, rel = (0.0, np.nan) if np.isnan(actual) else (1.0, np.nan)
    return dict(
        case=case,
        quantity=quantity,
        expected=expected,
        actual=actual,
        abs_error=err,
        rel_error=rel,
        tolerance=tol,
        ok=bool(err <= tol),
    )


# ---------------------------------------------------------------- analytic cases


def analytic():
    from slopeaware.friction.model import FrictionEstimate
    from slopeaware.friction.parameters import Band
    from slopeaware.simulation.weather import START
    from slopeaware.surface.state import SurfaceState
    from slopeaware.vehicle.configuration import Assumptions
    from slopeaware.vehicle.dynamics import dynamics
    from slopeaware.vehicle.parameters import synthetic_vehicle
    from slopeaware.vehicle.snow_resistance import SnowModel
    from slopeaware.vehicle.traction import maximum_grade_pct

    car = synthetic_vehicle("sedan", "fwd", "all_season")
    keys = [k for k in ref(0, (1, 1, 1), 1, 0) if k != "normal_force_per_kg"]

    def friction(mu):
        b = [Band(m, m, m) for m in mu]
        return FrictionEstimate(*b, "test input", "synthetic", "fixed", "analytic case")

    def compare(name, grade, mu, eta, crr, v=0.0, kappa=0.0, a=0.0, state=None, **extra):
        model = None if state is None else SnowModel("synthetic_depth", k_underbody=0.1)
        out = dynamics(
            car,
            friction(mu),
            Assumptions(eta, crr, rolling_basis="background"),
            grade,
            kappa,
            v,
            requested_acceleration_mps2=a,
            snow_model=model,
            state=state,
            **extra,
        )
        c = 0.0
        if state is not None:
            c = ref_snow(state.fresh_snow_swe_mm, state.packed_snow_swe_mm, car.ground_clearance_mm)
            rows.append(row(name, "snow_coefficient", c, out["normalized_snow_resistance"], 1e-12))
        expected = ref(grade, mu, eta, crr, v, kappa, a, c)
        for k in keys:
            e = expected[k]
            rows.append(row(name, k, e, out[k], 1e-9 * max(1.0, abs(e)) if np.isfinite(e) else 0))

    rows = []
    compare("flat straight 25 m/s dry", 0, SURFACES["dry"], 0.6, 0.012, v=25)
    for s, mu in SURFACES.items():
        for g in (5, 10, 15, 20, 25):
            for sign in (1, -1):
                for eta in (0.6, 0.8):
                    compare(f"{s} {sign * g:+d}% eta {eta}", sign * g, mu, eta, 0.012, v=15)
            compare(f"{s} hill start {g}%", g, mu, 0.6, 0.012, impending_forward=True)
        for r in (30, 60, 120, 250):
            for v in (8.33, 13.9, 25):
                for g in (0, 10):
                    compare(f"{s} R{r} {v} m/s {g}%", g, mu, 0.6, 0.012, v=v, kappa=1 / r)
        for a in (1.2, -2.5):
            for g in (-10, 0, 10):
                compare(f"{s} a={a:+} {g:+d}% R60", g, mu, 0.6, 0.012, v=12, kappa=1 / 60, a=a)
    # Snow: fresh and packed SWE below and above the sedan's clearance.
    for fresh, packed in ((10, 15), (20, 30), (5, 0)):
        state = SurfaceState(START, -5, fresh, packed, 0, 0)
        for g in (0, 10):
            name = f"snow {fresh}/{packed} mm SWE {g}%"
            compare(name, g, SURFACES["packed_snow"], 0.6, 0.012, v=10, state=state)
    # Gradeability with a constant force against the closed form (bisection inside).
    for mu in (0.12, 0.24, 0.58, 0.8):
        for force in (0, 100, 300, 800):
            e = ref_grade_with_force(mu, 0.8, 0.012, force, 1500)
            x = maximum_grade_pct(mu, 0.8, 0.012, snow_resistance_n=force, mass_kg=1500)
            rows.append(row(f"grade mu {mu} F {force} N", "max_grade_pct", e, x, 1e-9))
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "analytic_cases.csv", index=False)
    print(f"analytic: {len(t)} checks, {(~t.ok).sum()} failures, max rel {t.rel_error.max():.2e}")
    approximations()
    return t


def approximations():
    """Size of the simplifications that sit outside the code's exact force balance."""
    rows = []
    for g in (5, 10, 15, 20, 25):
        th = math.atan(g / 100)
        for f in (0.13, 0.26, 0.61):
            exact = 1 / (2 * G * (f * math.cos(th) - math.sin(th)))  # downhill stop, per v²
            aashto = 1 / (2 * G * (f - g / 100))  # Green Book form, small-angle
            rows.append(
                dict(
                    approximation="AASHTO small-angle downhill braking distance",
                    grade_pct=g,
                    mu=f,
                    relative_error=aashto / exact - 1,
                )
            )
        rows += [
            dict(
                approximation="lateral demand v² kappa_h vs (v cos th)² kappa_h",
                grade_pct=g,
                relative_error=1 / math.cos(th) ** 2 - 1,
            ),
            dict(
                approximation="kinematics on horizontal vs along-slope distance",
                grade_pct=g,
                relative_error=1 / math.cos(th) - 1,
            ),
            dict(
                approximation="driven-axle share with grade load transfer, h/L=0.2 (FWD)",
                grade_pct=g,
                relative_error=-0.2 * math.tan(th) / 0.6,
            ),
        ]
    pd.DataFrame(rows).to_csv(OUT / "approximation_magnitudes.csv", index=False)


# ---------------------------------------------------------------- full-simulation exact cases


def _road(length, grade, radius=None, stops=(), mu=(0.24, 0.26, 0.21), width=0.3):
    """One-surface synthetic road with uniform bands mu*(1 +- width)."""
    from slopeaware.friction.model import FrictionEstimate, FrictionInterval
    from slopeaware.friction.parameters import Band
    from slopeaware.roads.attributes import RoadInterval, SurfaceProfile
    from slopeaware.simulation.geometry import generate_geometry
    from slopeaware.simulation.roads import generate_road
    from slopeaware.simulation.vehicle import BASE
    from slopeaware.simulation.weather import START
    from slopeaware.surface.state import SurfaceState

    kind = "straight" if radius is None else "gentle_curve"
    extra = {} if radius is None else dict(turn_radius_m=radius, turn_angle_deg=120)
    geometry = generate_geometry(kind, road_length_m=length, sampling_interval_m=1, **extra)
    profile = generate_road(
        "custom",
        segments=[(length, grade)],
        road_length_m=length,
        sampling_interval_m=5,
        minimum_grade_pct=-40,
        maximum_grade_pct=40,
    )
    bands = [Band(m, m * (1 - width), m * (1 + width)) for m in mu]
    estimate = FrictionEstimate(*bands, "test input", "synthetic", "uniform", "exact case")
    state = SurfaceState.dry(START, -5)
    sections = [FrictionInterval("exact", 0, length, BASE.tire, "asphalt", state, estimate)]
    surface = SurfaceProfile(length, (RoadInterval(0, length, "asphalt"),), tuple(stops))
    return BASE, sections, surface, profile, geometry, START


def _run(road, speed, n, seed, eta=0.6, crr=0.012, driver=None):
    from slopeaware.risk.monte_carlo import Settings, simulate
    from slopeaware.vehicle.configuration import Assumptions

    return simulate(
        *road,
        speed,
        parameters=Assumptions(eta, crr, rolling_basis="background"),
        mode="synthetic",
        config=Settings(n, seed, 128, "combined"),
        driver=driver,
    )


def exact_probability(threshold, mu, eta=0.6, crr=0.012, width=0.3, grid=2001):
    """P(mu_draw * eta_draw < threshold(crr_draw)) under the simulator's stated draws:
    mu ~ U[mu(1-w), mu(1+w)], eta ~ eta + 0.1 U[-1,1], Crr ~ Crr(1 + 0.2 U[-1,1]).
    The mu integral is closed form; the other two use a midpoint grid (error < 1e-6)."""
    u = (np.arange(grid) + 0.5) / grid * 2 - 1
    e = eta + min(0.1, eta, 1 - eta) * u[:, None]
    c = crr * (1 + 0.2 * u[None, :])
    lo, hi = mu * (1 - width), mu * (1 + width)
    return float(np.clip((threshold(c) / e - lo) / (hi - lo), 0, 1).mean())


def exact_cases():
    """Each case reads one constraint category, whose probability has a closed form."""
    from slopeaware.vehicle.speed_profile import DRIVERS

    typical = DRIVERS["typical"]
    up, down, stop = math.atan(0.12), math.atan(-0.10), math.atan(0.15)
    v, r = 12.0, 60.0
    lo, hi = 0.21 * 0.7, 0.21 * 1.3
    # Braking at the driver's 2.5 m/s² needs mu_b >= d/(g cos) - tan - Crr.
    need = typical.decel_mps2 / (G * math.cos(down)) - math.tan(down)
    return [
        dict(
            name="12% climb, packed snow: traction",
            key="traction",
            road=_road(200, 12),
            speed=15,
            p=exact_probability(lambda c: math.tan(up) + c, 0.24),
        ),
        dict(
            name="flat R60 curve at 12 m/s: cornering",
            key="cornering",
            road=_road(400, 0, r),
            speed=v,
            p=float(np.clip((v * v / (G * r) - lo) / (hi - lo), 0, 1)),
        ),
        dict(
            name="-10% stop, DSP-1 braking at 2.5 m/s²",
            key="braking",
            road=_road(400, -10, stops=(300,), mu=(0.6, 0.35, 0.6)),
            speed=15,
            driver=typical,
            eta=1.0,  # leaves the braking draw alone in exact_probability
            p=exact_probability(lambda c: need - c, 0.35, eta=1.0),
        ),
        dict(
            name="15% uphill stop: hill start",
            key="hill_start",
            road=_road(300, 15, stops=(150,), mu=(0.29, 2, 2)),
            speed=10,
            driver=typical,
            p=exact_probability(lambda c: math.tan(stop) + c, 0.29),
        ),
    ]


def mc_exact(seeds=200):
    rows, conv = [], []
    for case in exact_cases():
        k, eta, driver = case["key"], case.get("eta", 0.6), case.get("driver")
        for seed in range(seeds):
            x = _run(case["road"], case["speed"], 2000, seed, eta=eta, driver=driver).route
            rows.append(
                dict(
                    case=case["name"],
                    seed=seed,
                    exact=case["p"],
                    estimate=x[f"{k}_exceedance_rate"],
                    se=x[f"{k}_mc_standard_error"],
                    wilson_low=x[f"{k}_wilson_low"],
                    wilson_high=x[f"{k}_wilson_high"],
                    evaluable=x[f"{k}_evaluable_sample_count"],
                )
            )
        t = _run(case["road"], case["speed"], 20_000, 7, eta=eta, driver=driver).trials
        hit = (t[f"{k}_exceeded"] & ~t[f"{k}_unknown"]).to_numpy(float)
        for n in TRIALS:
            blocks = hit[: (len(hit) // n) * n].reshape(-1, n).mean(axis=1)
            conv.append(
                dict(
                    case=case["name"],
                    n=n,
                    blocks=len(blocks),
                    rmse=float(np.sqrt(np.mean((blocks - case["p"]) ** 2))),
                    binomial_sd=math.sqrt(case["p"] * (1 - case["p"]) / n),
                )
            )
    t = pd.DataFrame(rows)
    t["z"] = (t.estimate - t.exact) / np.sqrt(t.exact * (1 - t.exact) / t.evaluable)
    t["covered"] = (t.wilson_low <= t.exact) & (t.exact <= t.wilson_high)
    s = t.groupby("case", sort=False).agg(
        exact=("exact", "first"),
        mean_estimate=("estimate", "mean"),
        empirical_sd=("estimate", "std"),
        mean_reported_se=("se", "mean"),
        wilson_coverage=("covered", "mean"),
        max_abs_z=("z", lambda z: z.abs().max()),
        seeds=("seed", "count"),
    )
    s["bias"] = s.mean_estimate - s.exact
    s["bias_z"] = s.bias / (s.empirical_sd / np.sqrt(s.seeds))
    t.to_csv(OUT / "mc_exact_runs.csv", index=False)
    s.to_csv(OUT / "mc_exact_summary.csv")
    pd.DataFrame(conv).to_csv(OUT / "mc_exact_convergence.csv", index=False)
    print(s.round(4).to_string())
    return s


# ---------------------------------------------------------------- DSP-1


def caps(edges, curvature, cruise, stops, lateral_g, creep):
    """Edge speed caps from the DSP-1 rule: each interval's target is the cruise speed capped
    by sqrt(a_lat / |kappa|), never below the creep speed; an edge takes the lower neighbour,
    and the edge nearest each stop is zero."""
    k = np.abs(curvature)
    with np.errstate(divide="ignore"):
        turn = np.where(k > 0, np.sqrt(lateral_g * G / np.where(k > 0, k, 1)), np.inf)
    target = np.minimum(cruise, np.maximum(turn, min(creep, cruise)))
    cap = np.r_[target[0], np.minimum(target[:-1], target[1:]), target[-1]]
    for x in stops:
        cap[np.argmin(np.abs(edges - x))] = 0.0
    return cap, target


def envelope(edges, cap, accel, decel):
    """The largest speeds with v <= cap and dv²/dx bounded by 2a ahead and 2d behind:
    v_i² = min over k of cap_k² + 2a(x_i - x_k) (k <= i) or cap_k² + 2d(x_k - x_i) (k >= i)."""
    x = edges[:, None] - edges[None, :]
    c2 = cap[None, :] ** 2
    ahead = np.where(x >= 0, c2 + 2 * accel * x, np.inf).min(axis=1)
    behind = np.where(x <= 0, c2 - 2 * decel * x, np.inf).min(axis=1)
    return np.sqrt(np.minimum(ahead, behind))


def random_road(rng, n):
    edges = np.r_[0, np.cumsum(rng.uniform(0.5, 60, n))]
    radius = rng.uniform(10, 1000, n) * rng.choice([-1, 1], n)
    curvature = np.where(rng.random(n) < 0.5, 0.0, 1 / radius)
    stops = rng.uniform(0, edges[-1], rng.integers(0, 5))
    return edges, curvature, stops


def dsp(roads=500):
    from slopeaware.vehicle.speed_profile import DRIVERS, speed_profile

    rng = np.random.default_rng(104)
    rows = []
    for i in range(roads):
        edges, curvature, stops = random_road(rng, int(rng.integers(5, 300)))
        driver = list(DRIVERS.values())[i % 3]
        cruise = rng.uniform(2, 35)
        out = speed_profile(edges, curvature, cruise, stops, driver)
        cap, target = caps(edges, curvature, cruise, stops, driver.lateral_g, driver.creep_mps)
        v = envelope(edges, cap, driver.accel_mps2, driver.decel_mps2)
        length = np.diff(edges)
        a = (v[1:] ** 2 - v[:-1] ** 2) / (2 * length)
        mean_v2 = (v[1:] ** 2 + v[:-1] ** 2) / 2
        curve = (np.abs(curvature) > 0) & (target > min(driver.creep_mps, cruise))
        lateral = out.speed_mps[curve] ** 2 * np.abs(curvature[curve])
        rows.append(
            dict(
                road=i,
                driver=driver.name,
                intervals=len(length),
                stops=len(stops),
                max_edge_speed_error=float(np.abs(out.edge_mps - v).max()),
                max_accel_error=float(np.abs(out.accel_mps2 - a).max()),
                max_speed_rms_error=float(np.abs(out.speed_mps**2 - mean_v2).max()),
                accel_within_limits=bool(
                    (out.accel_mps2 <= driver.accel_mps2 + 1e-9).all()
                    and (out.accel_mps2 >= -driver.decel_mps2 - 1e-9).all()
                ),
                below_caps=bool((out.edge_mps <= cap + 1e-12).all()),
                max_lateral_g=float(lateral.max() / G) if lateral.size else 0.0,
                lateral_within_driver=bool((lateral <= driver.lateral_g * G * (1 + 1e-9)).all()),
                stops_at_zero=bool(
                    all(out.edge_mps[np.argmin(np.abs(edges - x))] == 0 for x in stops)
                ),
            )
        )
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "dsp_random_roads.csv", index=False)
    # Stopping and restarting on a 0.5 m grid against v = sqrt(2 d s) and sqrt(2 a s).
    edges = np.arange(0, 1000.5, 0.5)
    out = speed_profile(edges, np.zeros(len(edges) - 1), 25.0, (800.0,), DRIVERS["typical"])
    s = 800 - edges[edges <= 800]
    before = np.minimum(25, np.sqrt(2 * 2.5 * s))
    after = np.minimum(25, np.sqrt(2 * 1.2 * (edges[edges >= 800] - 800)))
    kinematics = dict(
        braking_zone_m=float(800 - edges[np.argmax(out.edge_mps < 25 - 1e-9)]),
        braking_zone_expected_m=25**2 / (2 * 2.5),
        braking_max_error=float(np.abs(out.edge_mps[edges <= 800] - before).max()),
        restart_max_error=float(np.abs(out.edge_mps[edges >= 800] - after).max()),
    )
    boundaries = continuity(rng)
    summary = dict(
        roads=len(t),
        max_edge_speed_error=t.max_edge_speed_error.max(),
        max_accel_error=t.max_accel_error.max(),
        all_accel_within_limits=bool(t.accel_within_limits.all()),
        all_below_caps=bool(t.below_caps.all()),
        all_lateral_within_driver=bool(t.lateral_within_driver.all()),
        all_stops_at_zero=bool(t.stops_at_zero.all()),
        **kinematics,
    )
    (OUT / "dsp_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    print(boundaries.to_string(index=False))
    return summary


def continuity(rng, length=30_000.0, core=5_000.0):
    """Speeds from padded sections against one profile over the whole road, in section cores."""
    from slopeaware.vehicle.speed_profile import DRIVERS, speed_profile

    n = 3000
    edges = np.linspace(0, length, n + 1)
    curvature = np.where(rng.random(n) < 0.15, 1 / rng.uniform(20, 300, n), 0.0)
    base = np.sort(rng.uniform(0, length, 25))
    rows = []
    for name, driver in DRIVERS.items():
        for cruise in (13.9, 25.0, 33.3):
            for pad in (0, 100, 250, 500, 1000):
                # Worst case: a stop just outside the pad, so the section starts at cruise
                # where the whole-road driver is still accelerating away from it.
                stops = np.r_[base, [k * core - pad - 10 for k in (1, 2, 3)]]
                full = speed_profile(edges, curvature, cruise, stops, driver).edge_mps
                worst = 0.0
                for a in np.arange(0, length, core):
                    lo, hi = max(0, a - pad), min(length, a + core + pad)
                    m = (edges >= lo - 1e-9) & (edges <= hi + 1e-9)
                    e = edges[m]
                    part = speed_profile(
                        e,
                        curvature[m[:-1] & m[1:]],
                        cruise,
                        stops[(stops >= lo) & (stops <= hi)],
                        driver,
                    ).edge_mps
                    inside = (e >= a) & (e <= a + core)
                    worst = max(worst, float(np.abs(part[inside] - full[m][inside]).max()))
                rows.append(
                    dict(
                        driver=name,
                        cruise_mps=cruise,
                        pad_m=pad,
                        max_core_speed_difference_mps=worst,
                        settle_distance_m=cruise**2 / (2 * driver.accel_mps2),
                    )
                )
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "dsp_section_continuity.csv", index=False)
    return (
        t.pivot_table(
            index=["driver", "cruise_mps", "settle_distance_m"],
            columns="pad_m",
            values="max_core_speed_difference_mps",
        )
        .round(3)
        .reset_index()
    )


# ---------------------------------------------------------------- surface reconstruction

LATENT = 334_000.0  # J/kg, latent heat of fusion of ice at 0 °C


def weather(hours, air, snow=0.0, rain=0.0, fzra=0.0, solar=0.0, wind=2.0):
    """Hourly profile; each rate at index i covers the hour ending at timestamp i."""
    from slopeaware.simulation.weather import START
    from slopeaware.weather.profile import WeatherProfile

    t = pd.date_range(START, periods=hours + 1, freq="h")
    full = {
        k: np.broadcast_to(np.asarray(v, float), hours + 1).copy()
        for k, v in dict(air=air, snow=snow, rain=rain, fzra=fzra, solar=solar, wind=wind).items()
    }
    return WeatherProfile(
        t,
        full["air"],
        wind_speed_mps=full["wind"],
        wind_gust_mps=full["wind"],
        precipitation_rate_mm_h=full["snow"] + full["rain"] + full["fzra"],
        snowfall_rate_cm_h=full["snow"],
        rainfall_rate_mm_h=full["rain"],
        freezing_rain_rate_mm_h=full["fzra"],
        solar_radiation_w_m2=full["solar"],
    )


def surface_run(w, hours, state=None, events=(), **params):
    from slopeaware.surface.simulation import simulate
    from slopeaware.surface.state import SurfaceParameters, SurfaceState

    p = SurfaceParameters(**({"hourly_compaction_fraction": 0, "timestep_minutes": 10} | params))
    start = w.timestamp[0]
    state = state or SurfaceState.dry(start, float(w.air_temperature_c[0]), p)
    state = replace(state, timestamp=start, parameters=p)
    return simulate(w, start + pd.Timedelta(hours=hours), state, events=events)


def random_history(rng, hours=48):
    t = np.arange(hours + 1)
    air = rng.uniform(-12, 6) + rng.uniform(2, 8) * np.sin(2 * np.pi * (t - 9) / 24)
    air += np.cumsum(rng.normal(0, 0.4, hours + 1))

    def episodes(rate):
        on = np.convolve(rng.random(hours + 1) < 0.05, np.ones(6), "same") > 0
        return np.where(on, rng.uniform(0, rate, hours + 1), 0.0)

    snow, rain, fzra = episodes(3.0), episodes(2.0), episodes(1.0) * (rng.random() < 0.3)
    solar = np.clip(rng.uniform(150, 550) * np.sin(np.pi * ((t % 24) - 7) / 10), 0, None)
    return weather(hours, air, np.where(air < 1, snow, 0), np.where(air > -1, rain, 0), fzra, solar)


def surface_checks():
    from slopeaware.surface.classification import classify
    from slopeaware.surface.maintenance import MaintenanceEvent
    from slopeaware.surface.state import SurfaceParameters, SurfaceState

    rows = []
    p = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
    h, tau = p.air_exchange, p.heat_capacity_j_m2_k / p.air_exchange  # W/m²K, s

    def add(check, expected, actual, tol, note=""):
        rows.append(row(check, note, expected, actual, tol))

    # 1. Dry slab at +5 °C relaxing to -5 °C air: implicit Euler (1 + dt/tau)^-n against
    # exp(-t/tau). No stores, so the phase boundary at 0 °C has no effect.
    t0 = pd.Timestamp("2025-01-15", tz="UTC")
    for minutes in (5, 10):
        for hours in (1, 3, 12):
            dt = 60 * minutes
            warm = SurfaceState.dry(t0, 5.0)
            steps = surface_run(weather(hours, -5.0), hours, warm, timestep_minutes=minutes)
            x = steps[-1].state.surface_temperature_c
            n = hours * 3600 / dt
            add(
                f"relaxation {minutes} min, {hours} h: discrete scheme",
                -5 + 10 * (1 + dt / tau) ** -n,
                x,
                1e-9,
            )
            # Implicit Euler is first order: its error stays below (dt / 2 tau) |dT0|.
            add(
                f"relaxation {minutes} min, {hours} h: continuous",
                -5 + 10 * math.exp(-hours * 3600 / tau),
                x,
                dt / (2 * tau) * 10,
                "first-order time discretisation",
            )
    # 2. Sunlit slab: T -> T_air + alpha S / h, reached as (1 + dt/tau)^-n.
    steps = surface_run(weather(24, -5.0, solar=400.0), 24)
    steady = -5 + p.solar_absorptivity * 400 / h
    x = steps[-1].state.surface_temperature_c
    add("solar heating, discrete scheme", steady - (steady + 5) * (1 + 600 / tau) ** -144, x, 1e-9)
    add("solar heating, steady state", steady, x, 1e-3)
    # 3. Melt at 0 °C: dm/dt = h (T_air - 0) / L while snow remains; 4. refreeze likewise.
    start = SurfaceState(pd.Timestamp("2025-01-15", tz="UTC"), 0.0, 5.0, 0, 0, 0)
    steps = surface_run(weather(1, 4.0), 1, start)
    add(
        "melt in 1 h at +4 °C",
        3600 * h * 4 / LATENT,
        5.0 - steps[-1].state.fresh_snow_swe_mm,
        1e-12,
    )
    start = SurfaceState(pd.Timestamp("2025-01-15", tz="UTC"), 0.0, 0, 0, 2.0, 0)
    steps = surface_run(weather(1, -4.0), 1, start)
    add("refreeze in 1 h at -4 °C", 3600 * h * 4 / LATENT, steps[-1].state.ice_swe_mm, 1e-12)
    # 5. Drainage above retention: w = r + (w0 - r) exp(-k t), exact per step.
    start = SurfaceState(pd.Timestamp("2025-01-15", tz="UTC"), 5.0, 0, 0, 3.0, 0)
    steps = surface_run(weather(2, 5.0), 2, start)
    add("drainage 2 h", 0.5 + 2.5 * math.exp(-1.0), steps[-1].state.liquid_water_mm, 1e-12)
    # 6. Unit chain: 2 cm/h for 5 h at SLR 10 is 10 mm SWE and 10 cm of 100 kg/m³ snow.
    steps = surface_run(weather(5, -10.0, snow=2.0), 5)
    add("snowfall depth, 5 h at 2 cm/h", 10.0, steps[-1].state.fresh_snow_depth_cm, 1e-12)
    # 7. Water-equivalent balance and signs over random histories with plowing and salting.
    rng = np.random.default_rng(7)
    worst, negative, histories = 0.0, 0, 300
    for i in range(histories):
        w = random_history(rng)
        events = sorted(
            {
                MaintenanceEvent(w.timestamp[k], a)
                for k, a in zip(rng.integers(1, 48, 3), ("plowing", "salting", "plowing"))
            }
        )
        compaction = (0.0, 0.02)[i % 2]
        steps = surface_run(w, 48, events=events, hourly_compaction_fraction=compaction)
        first, last = steps[0].state, steps[-1].state
        inputs = float(
            np.sum(
                (
                    w.snowfall_rate_cm_h * 10 / w.snow_to_liquid_ratio
                    + w.rainfall_rate_mm_h
                    + w.freezing_rain_rate_mm_h
                )[1:49]
            )
        )
        outputs = (
            last.cumulative_runoff_mm
            + last.cumulative_infiltration_mm
            + last.cumulative_plowed_swe_mm
            + last.cumulative_evaporation_mm
        )
        stored = last.total_surface_water_equivalent_mm - first.total_surface_water_equivalent_mm
        worst = max(worst, abs(stored + outputs - inputs))
        negative += any(
            min(
                s.state.fresh_snow_swe_mm,
                s.state.packed_snow_swe_mm,
                s.state.ice_swe_mm,
                s.state.liquid_water_mm,
                s.state.surface_salt_mass_g_m2,
            )
            < 0
            for s in steps
        )
    add(f"water balance, {histories} random 48 h histories", 0.0, worst, 1e-9, "max |residual| mm")
    add("negative stores in any step", 0, negative, 0)
    # 8. A missing hour makes every later state unknown and nothing earlier.
    air = np.full(25, -3.0)
    air[10] = np.nan
    steps = surface_run(weather(24, air), 24)
    known = [s.status == "known" for s in steps]
    first_unknown = steps[known.index(False)].state.timestamp
    add(
        "first unknown step (h after start)",
        9 + 1 / 6,
        (first_unknown - steps[0].state.timestamp).total_seconds() / 3600,
        1e-9,
    )
    add("known after a gap", 0, sum(known[known.index(False) :]), 0)
    # 9. Leakage: weather after the analysis time cannot change the state at it.
    a, b = random_history(np.random.default_rng(1)), random_history(np.random.default_rng(1))
    b = replace(
        b,
        air_temperature_c=np.r_[a.air_temperature_c[:25], a.air_temperature_c[25:] + 15],
        snowfall_rate_cm_h=np.r_[a.snowfall_rate_cm_h[:25], np.full(24, 5.0)],
        precipitation_rate_mm_h=np.r_[a.precipitation_rate_mm_h[:25], np.full(24, np.nan)],
    )
    x, y = surface_run(a, 24)[-1].state, surface_run(b, 24)[-1].state
    add(
        "future weather changes the state",
        0.0,
        abs(x.total_surface_water_equivalent_mm - y.total_surface_water_equivalent_mm)
        + abs(x.surface_temperature_c - y.surface_temperature_c),
        0,
    )
    # 10. Initial conditions after a 48 h history.
    rng = np.random.default_rng(11)
    changed, temp = [], []
    for _ in range(200):
        w = random_history(rng)
        t0 = pd.Timestamp(w.timestamp[0])
        base = surface_run(w, 48)[-1].state
        warm = surface_run(w, 48, SurfaceState.dry(t0, float(w.air_temperature_c[0]) + 5))[-1].state
        icy = surface_run(w, 48, SurfaceState(t0, float(w.air_temperature_c[0]), 0, 0, 0, 0.5))[
            -1
        ].state
        temp.append(abs(warm.surface_temperature_c - base.surface_temperature_c))
        changed.append(classify(icy)["condition"] != classify(base)["condition"])
    add("end temperature change, +5 °C start", 0.0, max(temp), 1e-3, "max over 200 histories")
    add(
        "end condition changes with 0.5 mm initial ice",
        0.0,
        float(np.mean(changed)),
        1.0,
        "share of 200 histories; dry start is an assumption",
    )
    # 11. Processes that are absent: evaporation, salt chemistry, longwave cooling.
    wet = SurfaceState(t0, 5.0, 0, 0, 2.0, 0)
    sun = np.clip(450 * np.sin(np.pi * ((np.arange(73) % 24) - 7) / 10), 0, None)
    steps = surface_run(weather(72, 5.0, solar=sun), 72, wet)
    add(
        "water left after 72 h warm and sunny",
        p.retention_mm,
        steps[-1].state.liquid_water_mm,
        1e-6,
        "no evaporation: the film persists",
    )
    steps = surface_run(
        weather(78, np.r_[np.full(73, 5.0), np.full(6, -5.0)], solar=np.r_[sun, np.zeros(6)]),
        78,
        wet,
    )
    add(
        "condition after the film freezes",
        1.0,
        float(classify(steps[-1].state)["condition"] == "ice"),
        0,
        f"ice {steps[-1].state.ice_swe_mm:.2f} mm from retained water",
    )
    icy = SurfaceState(t0, -3.0, 0, 0, 0, 1.0)
    salted = surface_run(
        weather(6, -3.0), 6, icy, events=[MaintenanceEvent(t0 + pd.Timedelta(hours=1), "salting")]
    )[-1].state
    plain = surface_run(weather(6, -3.0), 6, icy)[-1].state
    add(
        "ice removed by salting",
        0.0,
        plain.ice_swe_mm - salted.ice_swe_mm,
        0,
        "salt has no freezing-point effect",
    )
    steps = surface_run(weather(24, -2.0), 24, SurfaceState.dry(t0, -2.0))
    add(
        "clear-night surface below air",
        0.0,
        -2.0 - steps[-1].state.surface_temperature_c,
        1e-9,
        "no longwave loss, so pavement never cools below air",
    )
    t = pd.DataFrame(rows).rename(columns={"case": "check", "quantity": "note"})
    t.to_csv(OUT / "surface_checks.csv", index=False)
    print(t[["check", "expected", "actual", "abs_error", "ok"]].to_string(index=False))
    return t


# ---------------------------------------------------------------- physical consistency


def consistency():
    """Signs of finite differences where the equations fix them, route rates under common
    random numbers, and boundary values."""
    from slopeaware.friction.model import FrictionEstimate
    from slopeaware.friction.parameters import Band
    from slopeaware.vehicle.configuration import Assumptions
    from slopeaware.vehicle.dynamics import dynamics
    from slopeaware.vehicle.parameters import synthetic_vehicle
    from slopeaware.vehicle.speed_profile import DRIVERS
    from slopeaware.vehicle.traction import maximum_grade_pct

    car = synthetic_vehicle("sedan", "fwd", "all_season")

    def run(grade=5.0, mu=(0.3, 0.3, 0.3), eta=0.6, crr=0.012, v=15.0, kappa=1 / 80, a=0.0):
        f = FrictionEstimate(*[Band(m, m, m) for m in mu], "test", "synthetic", "fixed", "sweep")
        return dynamics(
            car, f, Assumptions(eta, crr), grade, kappa, v, requested_acceleration_mps2=a
        )

    grid = np.linspace(-25, 25, 101)
    mus = np.linspace(0.05, 1.0, 96)
    speeds = np.linspace(1, 35, 69)
    curves = np.linspace(1e-4, 1 / 15, 80)
    sweeps = [
        (
            "traction margin falls with grade",
            [run(grade=g)["operating_traction_margin"] for g in grid],
            -1,
        ),
        (
            "braking capacity rises with grade",
            [run(grade=g)["braking_deceleration_mps2"] for g in grid],
            1,
        ),
        (
            "lateral use rises with |grade|",
            [run(grade=g)["lateral_utilization"] for g in grid[50:]],
            1,
        ),
        ("lateral use rises with speed", [run(v=v)["lateral_utilization"] for v in speeds], 1),
        (
            "lateral use rises with curvature",
            [run(kappa=k)["lateral_utilization"] for k in curves],
            1,
        ),
        ("combined use rises with speed", [run(v=v)["combined_utilization"] for v in speeds], 1),
        (
            "traction margin rises with mu",
            [run(mu=(m, 0.3, 0.3))["operating_traction_margin"] for m in mus],
            1,
        ),
        (
            "braking capacity rises with mu",
            [run(mu=(0.3, m, 0.3))["braking_deceleration_mps2"] for m in mus],
            1,
        ),
        (
            "stop distance falls with mu",
            [run(mu=(0.3, m, 0.3))["braking_distance_m"] for m in mus],
            -1,
        ),
        ("max grade rises with mu", [maximum_grade_pct(m, 0.6, 0.012) for m in mus], 1),
        (
            "max grade rises with eta",
            [maximum_grade_pct(0.3, e, 0.012) for e in np.linspace(0.1, 1, 50)],
            1,
        ),
        (
            "max grade falls with Crr",
            [maximum_grade_pct(0.3, 0.6, c) for c in np.linspace(0, 0.1, 50)],
            -1,
        ),
        (
            "margin falls with requested acceleration",
            [run(a=a)["operating_traction_margin"] for a in np.linspace(0, 3, 31)],
            -1,
        ),
    ]
    rows = []
    for name, y, sign in sweeps:
        d = np.diff(np.asarray(y, float)) * sign
        d = d[np.isfinite(d)]
        rows.append(
            dict(check=name, points=len(y), violations=int((d <= 0).sum()), ok=bool((d > 0).all()))
        )
    # Route rates with common random numbers: each trial's outcome is monotone, so the rate is.
    rates = {}
    for g in range(0, 26, 1):
        rates[g] = _run(_road(150, g), 12, 2000, 3).route["route_exceedance_rate"]
    r = np.array(list(rates.values()))
    rows.append(
        dict(
            check="route rate rises with uphill grade (CRN)",
            points=len(r),
            violations=int((np.diff(r) < 0).sum()),
            ok=bool((np.diff(r) >= 0).all()),
        )
    )
    scale = np.linspace(0.5, 2.0, 16)
    r = np.array(
        [
            _run(_road(150, 12, mu=(0.24 * k, 0.26 * k, 0.21 * k)), 12, 2000, 3).route[
                "route_exceedance_rate"
            ]
            for k in scale
        ]
    )
    rows.append(
        dict(
            check="route rate falls as friction scales up (CRN)",
            points=len(r),
            violations=int((np.diff(r) > 0).sum()),
            ok=bool((np.diff(r) <= 0).all()),
        )
    )
    # Speed on a curve: rising without a driver model, flat above the turn speed with DSP-1.
    curve = _road(400, 0, 40, mu=(0.3, 0.3, 0.3))
    for name, driver in (("steady speed", None), ("DSP-1 typical", DRIVERS["typical"])):
        for v in (6, 8, 10, 12, 14, 16, 20, 25, 30):
            x = _run(curve, v, 2000, 3, driver=driver).route
            rows.append(
                dict(
                    check=f"R40 curve, {name}",
                    points=v,
                    rate=x["route_exceedance_rate"],
                    dominant=x["dominant_constraint"],
                )
            )
    # Boundary values.
    edges = [
        (
            "zero grade, mu 0: traction margin = -Crr",
            run(grade=0, mu=(0, 0.3, 0.3), kappa=0)["operating_traction_margin"],
            -0.012,
        ),
        (
            "eta mu = tan + Crr: margin",
            run(grade=100 * (0.6 * 0.3 - 0.012), kappa=0)["operating_traction_margin"],
            0.0,
        ),
        ("standing still: braking distance", run(v=0)["braking_distance_m"], 0.0),
        (
            "45° descent, mu 0.3: braking capacity",
            run(grade=-100, kappa=0)["braking_deceleration_mps2"],
            G / math.sqrt(2) * (0.3 + 0.012 - 1),
        ),
        (
            "straight road: lateral limit speed",
            run(kappa=0)["theoretical_lateral_speed_mps"],
            math.inf,
        ),
    ]
    for name, actual, expected in edges:
        rows.append(
            dict(
                check=name,
                expected=expected,
                actual=actual,
                ok=bool(actual == expected or abs(actual - expected) < 1e-12),
            )
        )
    # A margin exactly at zero is within the constraint; just below it is exceeded.
    from slopeaware.risk.constraints import State, classify

    rows.append(
        dict(
            check="classify(0) within, classify(1e-9) exceeded",
            ok=bool(classify(0.0) == State.WITHIN_CONSTRAINT and classify(1e-9) == State.EXCEEDED),
        )
    )
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "consistency.csv", index=False)
    print(t.to_string(index=False))
    return t


# ---------------------------------------------------------------- segmentation


def subroad(inputs, a, b):
    """The road between a and b (grid points of both geometry and profile), from zero."""
    from slopeaware.roads.attributes import RoadInterval, SurfaceProfile
    from slopeaware.terrain.geometry import RoadGeometry
    from slopeaware.terrain.profile import RoadProfile

    car, sections, surface, profile, geometry, t = inputs
    g = (geometry.distance_m >= a - 1e-9) & (geometry.distance_m <= b + 1e-9)
    z = (profile.distance_m >= a - 1e-9) & (profile.distance_m <= b + 1e-9)
    stops = tuple(x - a for x in surface.stop_locations_m if a <= x < b)
    part = replace(sections[0], start_distance_m=0, end_distance_m=b - a)
    return (
        car,
        [part],
        SurfaceProfile(b - a, (RoadInterval(0, b - a, "asphalt"),), stops),
        RoadProfile(profile.distance_m[z] - a, profile.elevation_m[z]),
        RoadGeometry(geometry.distance_m[g] - a, geometry.x_m[g], geometry.y_m[g]),
        t,
    )


def segments():
    from slopeaware.roads.attributes import RoadInterval, SurfaceProfile
    from slopeaware.simulation.geometry import generate_geometry
    from slopeaware.simulation.roads import generate_road
    from slopeaware.vehicle.speed_profile import DRIVERS

    length, core = 3000.0, 1000.0
    grades = [(400, 3), (300, 11), (300, -9), (400, 6), (300, 14), (300, -12), (500, 4), (500, 9)]
    profile = generate_road("custom", segments=grades, road_length_m=length, sampling_interval_m=5)
    geometry = generate_geometry("winding_road", road_length_m=length, sampling_interval_m=2)
    car, sections, *_, t = _road(length, 0, mu=(0.6, 0.63, 0.55))
    stops = (980.0, 1990.0, 2600.0)  # two stops just before the 1000 m and 2000 m cuts
    surface = SurfaceProfile(length, (RoadInterval(0, length, "asphalt"),), stops)
    whole = (car, sections, surface, profile, geometry, t)
    typical = DRIVERS["typical"]
    full = _run(whole, 20, 2000, 5, driver=typical)
    seg = full.segments
    rows = []
    for pad in (0, 100, 300, 600):
        parts, hits, rate_gap, speed_gap = [], [], 0.0, 0.0
        for a in np.arange(0, length, core):
            lo, hi = max(0.0, a - pad), min(length, a + core + pad)
            r = _run(subroad(whole, lo, hi), 20, 2000, 5, driver=typical)
            parts.append(r.route["route_exceedance_rate"])
            hits.append((r.trials.route_exceeded & ~r.trials.route_unknown).to_numpy())
            x = r.segments.start_distance_m.to_numpy() + lo
            inside = (x >= a) & (x < a + core)
            # Same seed, so the same trial draws: core intervals should match exactly.
            for col, gap in (("interval_exceedance_rate", "rate"), ("local_speed_mps", "speed")):
                mine = r.segments[col].to_numpy()[inside]
                other = np.interp(x[inside], seg.start_distance_m, seg[col])
                if gap == "rate":
                    rate_gap = max(rate_gap, float(np.abs(mine - other).max()))
                else:
                    speed_gap = max(speed_gap, float(np.abs(mine - other).max()))
        union = np.logical_or.reduce(hits).mean()
        rows.append(
            dict(
                pad_m=pad,
                full_route_rate=full.route["route_exceedance_rate"],
                union_of_sections=union,
                frechet_lower=max(parts),
                frechet_upper=min(1.0, sum(parts)),
                section_rates=json.dumps([round(x, 4) for x in parts]),
                max_core_interval_rate_difference=rate_gap,
                max_core_speed_difference_mps=speed_gap,
            )
        )
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "segmentation_simulator.csv", index=False)
    print(t.to_string(index=False))
    coverage_arithmetic()
    return t


def coverage_arithmetic():
    """Distance sums of the 10C.3C long-route runs and the pipeline's weighting helpers."""
    from slopeaware.pipeline import segmented

    rows = []
    for line in (ROOT / "data/experiments/feature_selection/coverage_runs.jsonl").open():
        r = json.loads(line)
        classes = sum(r["classes"].values())
        rows.append(
            dict(
                check=f"{r['route']} {r['mode']} run {r.get('run', 1)}",
                distance_m=r["distance_m"],
                class_sum_error_m=classes - r["distance_m"],
                analysed_plus_basic_error_m=r["analysed_m"] + r["basic_m"] - r["distance_m"],
            )
        )
    runs = pd.DataFrame(rows)
    runs.to_csv(OUT / "segmentation_coverage_runs.csv", index=False)
    # Shares weighted by section length: 30 km at 10 % ice and 10 km at 50 % ice is 20 %.
    shares = segmented._weighted([{"c": {"ice": 0.1}}, {"c": {"ice": 0.5}}], [30_000, 10_000])
    checks = [dict(check="distance-weighted shares", expected=0.2, actual=shares["c"]["ice"])]
    # Route speed summary across sections, with a stub for the per-section speed model.
    from slopeaware.pipeline import model

    def stub(source, cruise_kmh, driver):
        n = source["n"]
        d = np.linspace(0, source["length"], n)
        v = np.full(n, float(cruise_kmh))
        v[: int(n * source["share"])] = 40.0
        slow = float(np.mean(v < 0.9 * cruise_kmh))
        return dict(
            distance_m=d,
            local_kmh=v,
            stops_m=[],
            speed_profile="dsp-1",
            driver="typical",
            min_local_speed_mps=v.min() / 3.6,
            mean_local_speed_mps=v.mean() / 3.6,
            slowed_distance_ratio=slow,
            max_accel_mps2=1.2,
            max_decel_mps2=2.5,
        )

    parts = [
        dict(
            lo=0.0, core=(0.0, 30_000.0), inputs=dict(source=dict(n=3001, length=30_000, share=0.2))
        ),
        dict(
            lo=30_000.0,
            core=(30_000.0, 40_000.0),
            inputs=dict(source=dict(n=1001, length=10_000, share=0.8)),
        ),
    ]
    original = model.route_speed
    model.route_speed = stub
    try:
        out = segmented.speed(parts, 100, None, 40_000.0)
    finally:
        model.route_speed = original
    d, v = out["distance_m"], out["local_kmh"]
    w = np.gradient(d)
    checks.append(
        dict(
            check="slowed share across sections (distance-weighted)",
            expected=float(w[v < 90].sum() / w.sum()),
            actual=out["slowed_distance_ratio"],
        )
    )
    t = pd.DataFrame(checks)
    t["ok"] = np.isclose(t.expected, t.actual, atol=1e-3)
    t.to_csv(OUT / "segmentation_helpers.csv", index=False)
    print(runs.describe().loc[["count", "max", "min"]].to_string())
    print(t.to_string(index=False))


# ---------------------------------------------------------------- 50k dataset rows

RATE_KEYS = (
    "traction",
    "braking",
    "cornering",
    "combined",
    "hill_start",
    "route",
    "clearance",
    "no_finite_stop",
)
ROAD_KEYS = ("traction", "braking", "cornering", "combined")


def rate_name(k):
    return {"clearance": "clearance_exposure_rate", "no_finite_stop": "no_finite_stop_rate"}.get(
        k, k + "_exceedance_rate"
    )


def plan_rows(cache=None):
    """The 50k plan and roads, rebuilt read-only (about 30 s). Screening decisions are read
    from copies of the cached files, so nothing in the dataset folders can be written."""
    if cache and Path(cache).exists():
        return pickle.loads(Path(cache).read_bytes())
    from slopeaware.dataset import v2

    cfg = json.loads(CONFIG.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sources = [("base", DATA)] + [
            (f"r{i}", ROOT / f) for i, f in enumerate(cfg.get("reuse", ()))
        ]
        for name, src in sources:
            (tmp / name).mkdir()
            for f in ("screening_rows.json", "screening.csv"):
                if (src / f).exists():
                    shutil.copy(src / f, tmp / name / f)
        cfg["reuse"] = [str(tmp / name) for name, _ in sources[1:]]
        windows = v2.load_windows(
            [ROOT / f for f in cfg["real_folders"]], cfg.get("subregions", False)
        )
        tiers = [
            [
                w | dict(id=f"{t['name']}-{w['id']}")
                for w in v2.load_windows([ROOT / f for f in t["real_folders"]], True)
            ]
            for t in cfg.get("tiers", ())
        ]
        plan, roads = v2.make_plan_expandable(cfg, windows, tiers)
        plan = v2._screen_rows(cfg, plan, roads, tmp / "base", 1)
    out = ({r["scenario_id"]: r for r in plan}, roads)
    if cache:
        Path(cache).write_bytes(pickle.dumps(out))
    return out


def stored():
    meta = pd.read_csv(
        DATA / "metadata.csv",
        usecols=[
            "scenario_id",
            "split",
            "env_stratum",
            "road_stratum",
            "quality",
            "source",
            "drivetrain",
            "tire_type",
            "speed_kmh",
            "surface_condition",
        ],
        index_col=0,
    )
    labels = pd.concat(
        [pd.read_csv(DATA / f"labels_{s}.csv", index_col=0) for s in ("train", "validation")]
    )
    return meta.join(labels, how="inner")


def pick_rows(per_bin=6, extra=4, seed=2027):
    """Rows spread over route-rate bins and environment strata, plus a few ineligible rows."""
    t = stored()
    edges = [-np.inf, 0, 0.02, 0.2, 0.5, 0.8, 0.98, 1 - 1e-12, 1]
    t["bin"] = pd.cut(t.route_exceedance_rate, edges).astype(str)
    eligible = t[t.quality.eq("eligible")].sample(frac=1, random_state=seed)
    chosen = []
    for _, g in eligible.groupby("bin"):
        spread = g.groupby("env_stratum").head(1)
        chosen += list(pd.concat([spread, g.drop(spread.index)]).index[:per_bin])
    other = t[~t.quality.eq("eligible")].sample(frac=1, random_state=seed)
    chosen += list(other.groupby("quality").head(extra // 2).index)
    return t.loc[chosen]


def capture(cfg, row, road):
    """run_one with its operating_balance inputs and simulate result recorded, untouched."""
    import slopeaware.dataset.generation as gen
    import slopeaware.risk.monte_carlo as mc

    calls, seen = [], {}
    balance, simulate = mc.operating_balance, gen.simulate

    def record(*args):
        calls.append([np.array(a, copy=True) if isinstance(a, np.ndarray) else a for a in args])
        return balance(*args)

    def keep(*args, **kw):
        seen.update(args=args, kw=kw, result=simulate(*args, **kw))
        return seen["result"]

    mc.operating_balance, gen.simulate = record, keep
    try:
        start = time.perf_counter()
        out = gen.run_one(cfg, row, road)
        seconds = time.perf_counter() - start
    finally:
        mc.operating_balance, gen.simulate = balance, simulate
    return out, calls, seen, seconds


def parameter_draws_ref(seed, n, eta0, crr0):
    """The stated draws: seven U[-1, 1] per trial from the first child of SeedSequence(seed)."""
    u = np.random.default_rng(np.random.SeedSequence(seed).spawn(1)[0]).uniform(-1, 1, (n, 7))
    return dict(
        depth=1 + 0.2 * u[:, 3],
        k_fresh=0.02 * (1 + 0.25 * u[:, 0]),
        k_packed=0.015 * (1 + 0.25 * u[:, 1]),
        power=1 + 0.2 * u[:, 2],
        k_under=0.1 * (1 + 0.3 * u[:, 4]),
        eta=eta0 + u[:, 5] * min(0.1, eta0, 1 - eta0),
        crr=crr0 * (1 + 0.2 * u[:, 6]),
    )


def snow_ref(states, d, clearance_mm, max_cm=40.0):
    """Per trial and interval: snow coefficient and remaining clearance under the depth draw."""
    fresh = np.array(
        [
            np.nan
            if s.fresh_snow_swe_mm is None
            else 100 * s.fresh_snow_swe_mm / s.parameters.fresh_density_kg_m3
            for s in states
        ]
    )
    packed = np.array(
        [
            np.nan
            if s.packed_snow_swe_mm is None
            else 100 * s.packed_snow_swe_mm / s.parameters.packed_density_kg_m3
            for s in states
        ]
    )
    df, dp = fresh[None] * d["depth"][:, None], packed[None] * d["depth"][:, None]
    p = d["power"][:, None]
    ratio = 10 * (df + dp) / clearance_mm
    c = (
        d["k_fresh"][:, None] * (df / 10) ** p
        + d["k_packed"][:, None] * (dp / 10) ** p
        + d["k_under"][:, None] * np.maximum(ratio - 1, 0)
    )
    return np.where(df + dp > max_cm, np.nan, c), clearance_mm - 10 * (df + dp)


def code(value, applicable, tol):
    """1 exceeded, 0 within, -1 unknown, -2 not applicable (the simulator's State)."""
    out = np.where(np.isnan(value), -1, (value > tol).astype(int))
    return np.where(applicable, out, -2)


def independent(row, calls, seen, cfg, tol=TOL):
    """Labels from the recorded inputs with this module's force balance and bookkeeping."""
    vehicle, sections, surface, profile = seen["args"][:4]
    r, n = seen["result"], cfg["samples"]
    seg = r.segments
    edges = np.r_[seg.start_distance_m, seg.end_distance_m.iloc[-1]]
    length = np.diff(edges)
    v, acc = seg.local_speed_mps.to_numpy(), seg.acceleration_mps2.to_numpy()
    kappa, grade = seg.curvature_per_m.to_numpy(), seg.grade_pct.to_numpy()
    stops = surface.stop_locations_m
    step = 2 if stops is not None else 1
    road_calls, stop_calls = calls[0::step], calls[1::step] if step == 2 else []

    def stack(cs, i):
        return np.concatenate([np.broadcast_to(c[i], (len(c[3]), *np.shape(c[4])[1:])) for c in cs])

    gr, normal, side, req = road_calls[0][0], road_calls[0][7], road_calls[0][8], road_calls[0][9]
    roll, add, eta = stack(road_calls, 1), stack(road_calls, 2), stack(road_calls, 3)
    mt, mb, ml = (stack(road_calls, i) for i in (4, 5, 6))
    params = seen["kw"]["parameters"]
    d = parameter_draws_ref(row["simulation_seed"], n, params.traction_utilization, params.crr)
    starts = np.array([x.start_distance_m for x in sections])
    ids = starts.searchsorted(edges[:-1], "right") - 1
    c_snow, gap = snow_ref([sections[i].state for i in ids], d, vehicle.ground_clearance_mm)
    # Inputs against their own definitions.
    driver = seen["kw"]["driver"]
    cap, _ = caps(edges, kappa, seen["args"][6], stops or (), driver.lateral_g, driver.creep_mps)
    ve = envelope(edges, cap, driver.accel_mps2, driver.decel_mps2)
    z = np.interp(edges, profile.distance_m, profile.elevation_m)
    checks = dict(
        grade_vs_profile=np.abs(100 * np.diff(z) / length - grade).max(),
        grade_passed=np.abs(100 * gr - grade).max(),
        normal_vs_cos=np.abs(normal - G * np.cos(np.arctan(gr))).max(),
        side_vs_v2k=np.abs(side - v**2 * np.abs(kappa)).max(),
        accel_vs_profile=np.abs(req - acc).max(),
        speed_vs_envelope=np.abs(v - np.sqrt((ve[:-1] ** 2 + ve[1:] ** 2) / 2)).max(),
        eta_vs_draws=np.abs(eta[:, 0] - d["eta"]).max(),
        crr_vs_draws=np.abs(roll[:, 0] - d["crr"]).max(),
        snow_vs_model=np.nanmax(np.abs(np.nan_to_num(add, nan=-9) - np.nan_to_num(c_snow, nan=-9))),
    )
    # Shared percentile: mu / central lies on 0.7 + 0.6 u with one u per trial.
    known = np.array(
        [
            s.estimate.traction.central is not None
            and s.estimate.traction.lower_bound == 0.7 * s.estimate.traction.central
            for s in sections
        ]
    )[ids]
    if known.any():
        c = np.array([sections[i].estimate.traction.central or np.nan for i in ids])[known]
        u = (mt[:, known] / c - 0.7) / 0.6
        checks["percentile_spread"] = float(np.nanmax(np.nanmax(u, 1) - np.nanmin(u, 1)))
        uu = np.nanmean(u, 1)
        checks["percentile_ks"] = float(
            np.abs(np.sort(uu) - (np.arange(len(uu)) + 0.5) / len(uu)).max()
        )
    # Force balance per unit mass, from first principles.
    th = np.arctan(gr)
    nk = G * np.cos(th)
    need = req + G * np.sin(th) + (roll + add) * nk
    drive = eta * mt * nk
    fx, margin = need / nk, (drive - need) / nk
    decel = (mb + roll + add) * nk + G * np.sin(th)
    with np.errstate(divide="ignore", invalid="ignore"):
        ux = np.where(fx >= 0, need / drive, -need / (mb * nk))
        uy = side / (ml * nk)
    comb = np.hypot(ux, uy)
    moving = v > 0
    slowing = np.maximum(-acc, 0) > 0
    no_stop = np.where(np.isnan(decel), np.nan, decel <= 0)
    over = np.where(np.isnan(decel), np.nan, (decel <= 0) | (np.maximum(-acc, 0) > decel))
    states = dict(
        traction=code(-margin, moving & ~(fx <= 0), tol),
        braking=code(over, moving & ((grade < 0) | (no_stop == 1) | slowing), 0.0),
        cornering=code(uy - 1, moving & (kappa != 0), tol),
        combined=code(comb - 1, moving, tol),
        clearance=code(-gap, np.ones_like(gap, bool), 0.0),
        no_finite_stop=code(no_stop, np.broadcast_to(moving, no_stop.shape), 0.0),
    )
    if stops is None:
        states["hill_start"] = np.full((n, 1), -1)
    elif not stops:
        states["hill_start"] = np.full((n, 0), -2)
    else:
        sg = stop_calls[0][0]
        sroll, sadd, seta, smt = (stack(stop_calls, i) for i in (1, 2, 3, 4))
        ahead = np.interp(
            np.minimum(np.array(stops) + 10, edges[-1]), profile.distance_m, profile.elevation_m
        )
        here = np.interp(stops, profile.distance_m, profile.elevation_m)
        span = np.minimum(np.array(stops) + 10, edges[-1]) - np.array(stops)
        with np.errstate(invalid="ignore", divide="ignore"):
            checks["stop_grade_vs_profile"] = float(
                np.nanmax(np.abs(100 * sg - 100 * (ahead - here) / span))
            )
        states["hill_start"] = code(-(seta * smt - (sg + sroll + sadd)), True, tol)
    t = {}
    for k, c in states.items():
        t[k + "_exceeded"] = (c == 1).any(1)
        t[k + "_unknown"] = (c == -1).any(1)
        t[k + "_applicable"] = (c != -2).any(1)
    physical = (*ROAD_KEYS, "hill_start")
    t["route_exceeded"] = np.logical_or.reduce([t[k + "_exceeded"] for k in physical])
    t["route_unknown"] = np.logical_or.reduce([t[k + "_unknown"] for k in physical])
    t["route_applicable"] = np.logical_or.reduce([t[k + "_applicable"] for k in physical])
    hits = np.logical_or.reduce([states[k] == 1 for k in ROAD_KEYS])
    unknown = np.logical_or.reduce([states[k] == -1 for k in ROAD_KEYS])
    distance = np.minimum(edges[-1], (hits * length).sum(1))
    t["any_exceeded_distance_m"] = distance
    t["exceeded_distance_ratio"] = distance / edges[-1]
    t["unknown_distance_m"] = (unknown * length).sum(1)
    t["max_continuous_exceeded_distance_m"] = longest_runs(hits, edges)
    t["min_traction_margin"] = np.min(margin, axis=1)
    t["max_combined_utilization"] = np.max(comb, axis=1)
    return pd.DataFrame(t), checks


def longest_runs(hits, edges):
    out = np.zeros(len(hits))
    for j, h in enumerate(hits):
        run, start = 0.0, None
        for i, x in enumerate(h):
            if x and start is None:
                start = edges[i]
            if x:
                run = max(run, edges[i + 1] - start)
            else:
                start = None
        out[j] = run
    return out


def trial_labels(t):
    """The fifteen labels from a trial table, from their definitions."""
    out = {}
    for k in RATE_KEYS:
        known = t[k + "_applicable"].to_numpy(bool) & ~t[k + "_unknown"].to_numpy(bool)
        hit = t[k + "_exceeded"].to_numpy(bool) & known
        out[rate_name(k)] = hit.sum() / known.sum() if known.sum() else np.nan
    for field, q, name in (
        ("min_traction_margin", 0.05, "p05"),
        ("max_combined_utilization", 0.95, "p95"),
    ):
        x = t[field].to_numpy(float)
        x = x[np.isfinite(x)]
        out["expected_" + field] = x.mean() if x.size else np.nan
        out[f"{name}_{field}"] = np.quantile(x, q) if x.size else np.nan
    done = t[t.unknown_distance_m.to_numpy() == 0]
    out["expected_exceeded_distance_m"] = done.any_exceeded_distance_m.mean()
    out["expected_exceeded_distance_ratio"] = done.exceeded_distance_ratio.mean()
    out["expected_max_continuous_exceeded_distance_m"] = (
        done.max_continuous_exceeded_distance_m.mean()
    )
    return out


def audit_task(task):
    cfg, row, road, label = task
    out, calls, seen, seconds = capture(cfg, row, road)
    mine, checks = independent(row, calls, seen, cfg)
    ours = trial_labels(mine)
    theirs = seen["result"].trials
    agree = {
        c: float((mine[c].to_numpy() == theirs[c].to_numpy()).mean())
        for c in mine
        if c in theirs and mine[c].dtype == bool
    }
    rows = []
    for k, stored_value in label.items():
        rows.append(
            dict(
                scenario_id=row["scenario_id"],
                label=k,
                stored=stored_value,
                reproduced=out["targets"][k],
                independent=ours[k],
            )
        )
    partial = float((mine.route_exceeded & mine.route_unknown).mean())
    meta = dict(
        scenario_id=row["scenario_id"],
        seconds=seconds,
        quality=out["metadata"]["quality"],
        intervals=len(seen["result"].segments),
        stops=len(seen["args"][2].stop_locations_m or ()),
        partial_exceedance_share=partial,
        min_trial_agreement=min(agree.values()),
        **{k: float(v) for k, v in checks.items()},
    )
    return rows, meta


def dataset(cache=None, workers=6):
    by_id, roads = plan_rows(cache)
    cfg = json.loads(CONFIG.read_text())
    chosen = pick_rows()
    labels = list(pd.read_csv(DATA / "labels_validation.csv", nrows=1).columns[1:])
    tasks = [
        (cfg, by_id[i], roads[by_id[i]["road_id"]], chosen.loc[i, labels].to_dict())
        for i in chosen.index
    ]
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(audit_task, tasks))
    rows = pd.DataFrame([r for rs, _ in results for r in rs])
    meta = pd.DataFrame([m for _, m in results]).set_index("scenario_id")
    keep = ["split", "env_stratum", "road_stratum", "quality", "route_exceedance_rate"]
    meta = meta.join(chosen[keep].rename(columns={"quality": "quality_stored"}))
    for col in ("reproduced", "independent"):
        both_nan = rows.stored.isna() & rows[col].isna()
        rows[col + "_error"] = np.where(both_nan, 0.0, (rows[col] - rows.stored).abs())
    rows.to_csv(OUT / "dataset_label_recomputation.csv", index=False)
    meta.to_csv(OUT / "dataset_row_checks.csv")
    summary = rows.groupby("label")[["reproduced_error", "independent_error"]].max()
    print(summary.to_string())
    print(meta.drop(columns=["seconds"]).describe().T[["mean", "max"]].to_string())
    invariants()
    return rows


def invariants():
    """Checks over every train and validation row, without simulation."""
    t = stored()
    diag = pd.read_csv(
        DATA / "diagnostics.csv",
        index_col=0,
        usecols=lambda c: (
            c == "scenario_id"
            or c
            in {
                "route_evaluable_sample_count",
                "route_coverage_ratio",
                "confirmed_case_rate",
                "partial_exceedance_count",
                "unresolved_count",
                "route_lower_bound",
                "route_upper_bound",
                "route_unknown_sample_count",
                "runtime_s",
            }
        ),
    )
    t = t.join(diag)
    cfg = json.loads(CONFIG.read_text())
    rate_cols = [rate_name(k) for k in RATE_KEYS]
    eligible = t[t.quality.eq("eligible")]
    expected_quality = np.select(
        [
            ~np.isfinite(t.route_exceedance_rate),
            (t.route_evaluable_sample_count < cfg["minimum_evaluable"])
            | (t.route_coverage_ratio < cfg["minimum_coverage"]),
        ],
        ["unresolved", "partial"],
        "eligible",
    )
    gap = eligible.route_exceedance_rate - eligible.confirmed_case_rate
    component = eligible[[rate_name(k) for k in (*ROAD_KEYS, "hill_start")]].max(axis=1)
    feats = pd.read_csv(DATA / "features.csv", index_col=0, nrows=5).columns
    kin = pd.read_csv(DATA / "kinematics.csv", index_col=0, nrows=5).columns
    words = ("exceed", "rate", "margin", "utiliz", "label", "target", "trial", "probab")
    split = pd.read_csv(DATA / "splits.csv", index_col=0)
    m = pd.read_csv(
        DATA / "metadata.csv",
        usecols=[
            "scenario_id",
            "physical_hash",
            "weather_hash",
            "geometry_hash",
            "simulation_seed",
            "road_id",
        ],
        index_col=0,
    ).join(split.split)
    cross = {
        k: int((m.groupby(k).split.nunique() > 1).sum())
        for k in ("road_id", "geometry_hash", "physical_hash", "simulation_seed")
    }
    out = dict(
        rows=len(t),
        eligible=len(eligible),
        rates_outside_unit_interval=int(((t[rate_cols] < 0) | (t[rate_cols] > 1)).sum().sum()),
        quality_mismatch=int((expected_quality != t.quality.to_numpy()).sum()),
        eligible_nonfinite_route=int((~np.isfinite(eligible.route_exceedance_rate)).sum()),
        rows_with_partial_exceedance=int((eligible.partial_exceedance_count > 0).sum()),
        route_minus_confirmed_mean=float(gap.mean()),
        route_minus_confirmed_max_abs=float(gap.abs().max()),
        route_below_lower_bound=int(
            (eligible.route_exceedance_rate < eligible.route_lower_bound - 1e-12).sum()
        ),
        route_below_component_max=int((eligible.route_exceedance_rate < component - 1e-12).sum()),
        route_below_component_by=float((component - eligible.route_exceedance_rate).max()),
        distance_ratio_above_route_rate=int(
            (
                eligible.expected_exceeded_distance_ratio > eligible.route_exceedance_rate + 1e-9
            ).sum()
        ),
        mean_mc_standard_error=float(
            np.sqrt(
                eligible.route_exceedance_rate
                * (1 - eligible.route_exceedance_rate)
                / eligible.route_evaluable_sample_count
            ).mean()
        ),
        label_like_feature_names=[c for c in [*feats, *kin] if any(w in c.lower() for w in words)],
        cross_split_keys=cross,
        packed_snow_rows=int(t.surface_condition.fillna("").str.contains("packed_snow").sum()),
        ice_rows=int(t.surface_condition.fillna("").str.contains("ice").sum()),
        mean_runtime_s=float(t.runtime_s.mean()),
    )
    (OUT / "dataset_invariants.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    return out


# ---------------------------------------------------------------- Monte Carlo convergence

SCENARIOS = (
    "baseline",
    "cautious",
    "assertive",
    "steady speed",
    "triangular",
    "bands +-15%",
    "bands +-45%",
    "eta -0.1",
    "eta +0.1",
    "snow x2",
    "stop grade 20 m",
)
KEEP = [f"{k}_{x}" for k in (*RATE_KEYS,) for x in ("exceeded", "unknown", "applicable")] + [
    "min_traction_margin",
    "max_combined_utilization",
    "any_exceeded_distance_m",
    "exceeded_distance_ratio",
    "max_continuous_exceeded_distance_m",
    "unknown_distance_m",
]


class Patched:
    """One alternative assumption for a run, restored afterwards; production code unchanged."""

    def __init__(self, scenario, cfg):
        self.scenario, self.cfg = scenario, dict(cfg)

    def __enter__(self):
        from functools import partial

        import slopeaware.dataset.generation as gen
        import slopeaware.friction.mixed_surface as ms
        import slopeaware.risk.monte_carlo as mc

        self.saved = (
            mc.sample_bands,
            ms.sample_bands,
            gen.SYNTHETIC_UTILIZATION,
            gen.SnowModel,
            mc.route_dynamics,
        )
        base, s = mc.sample_bands, self.scenario
        if s in ("cautious", "assertive"):
            self.cfg["speed_profile"] = s
        elif s == "steady speed":
            self.cfg["speed_profile"] = None
        elif s == "triangular":
            mc.sample_bands = ms.sample_bands = partial(base, distribution="triangular")
        elif s.startswith("bands"):
            k = int(s[-3:-1]) / 30

            def scaled(bands, n, rng, distribution="uniform"):
                x = base(bands, n, rng, distribution)
                c = np.array([np.nan if b.central is None else b.central for b in bands])
                return c + (x - c) * k

            mc.sample_bands = ms.sample_bands = scaled
        elif s.startswith("eta"):
            gen.SYNTHETIC_UTILIZATION = {
                k: v + float(s[4:]) for k, v in gen.SYNTHETIC_UTILIZATION.items()
            }
        elif s == "snow x2":
            model = gen.SnowModel
            gen.SnowModel = lambda mode, **kw: model(mode, k_fresh=0.04, k_packed=0.03, **kw)
        elif s == "stop grade 20 m":
            mc.route_dynamics = partial(mc.route_dynamics, forward_window_m=20)
        return self.cfg

    def __exit__(self, *exc):
        import slopeaware.dataset.generation as gen
        import slopeaware.friction.mixed_surface as ms
        import slopeaware.risk.monte_carlo as mc

        (
            mc.sample_bands,
            ms.sample_bands,
            gen.SYNTHETIC_UTILIZATION,
            gen.SnowModel,
            mc.route_dynamics,
        ) = self.saved


def trials_of(cfg, row, road):
    """run_one's targets, its trial table and the Monte Carlo time alone."""
    import slopeaware.dataset.generation as gen

    seen, simulate = {}, gen.simulate

    def keep(*args, **kw):
        start = time.perf_counter()
        seen["result"] = simulate(*args, **kw)
        seen["seconds"] = time.perf_counter() - start
        return seen["result"]

    gen.simulate = keep
    try:
        out = gen.run_one(cfg, row, road)
    finally:
        gen.simulate = simulate
    return out["targets"], seen["result"].trials[KEEP], seen["seconds"]


def convergence_task(task):
    cfg, row, road, stored_labels, seeds = task
    blocks, runs = [], []
    pooled = []
    for k in range(seeds):
        r = row | {"simulation_seed": row["simulation_seed"] + k}
        _, trials, seconds = trials_of(cfg | {"samples": TRIALS[-1]}, r, road)
        pooled.append(trials)
        runs.append(dict(seed=k, seconds_20k=seconds))
        for n in TRIALS:
            for b in range(TRIALS[-1] // n):
                part = trials.iloc[b * n : (b + 1) * n]
                known = part.route_applicable & ~part.route_unknown
                blocks.append(
                    dict(
                        seed=k,
                        n=n,
                        block=b,
                        route_evaluable=int(known.sum()),
                        route_unknown_share=float(part.route_unknown.mean()),
                        **trial_labels(part),
                    )
                )
    reference = trial_labels(pd.concat(pooled))
    prefix = trial_labels(pooled[0].iloc[:2000])
    sens = []
    for scenario in SCENARIOS:
        with Patched(scenario, cfg) as c:
            targets, _, seconds = trials_of(c, row, road)
        sens.append(dict(scenario=scenario, seconds=seconds, **targets))
    return dict(
        scenario_id=row["scenario_id"],
        blocks=blocks,
        runs=runs,
        reference=reference,
        prefix=prefix,
        stored=stored_labels,
        sensitivity=sens,
    )


def wilson(hit, n, z=1.959963984540054):
    """Wilson 95 % interval, closed at 0 and 1 for all-or-nothing outcomes as in targets.py."""
    hit = np.round(hit)
    p = hit / n
    centre = (hit + z * z / 2) / (n + z * z)
    radius = z * np.sqrt(n * p * (1 - p) + z * z / 4) / (n + z * z)
    return np.where(hit == 0, 0.0, centre - radius), np.where(hit == n, 1.0, centre + radius)


def mc(cache=None, workers=6, per_bin=3, seeds=5):
    by_id, roads = plan_rows(cache)
    cfg = json.loads(CONFIG.read_text())
    chosen = pick_rows()
    chosen = chosen[chosen.quality.eq("eligible")].groupby("bin").head(per_bin)
    labels = list(pd.read_csv(DATA / "labels_validation.csv", nrows=1).columns[1:])
    tasks = [
        (cfg, by_id[i], roads[by_id[i]["road_id"]], chosen.loc[i, labels].to_dict(), seeds)
        for i in chosen.index
    ]
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(convergence_task, tasks))
    blocks, refs, sens, runs = [], [], [], []
    for r in results:
        sid = r["scenario_id"]
        blocks += [b | {"scenario_id": sid} for b in r["blocks"]]
        refs.append(
            dict(
                scenario_id=sid,
                **{f"ref_{k}": v for k, v in r["reference"].items()},
                **{f"stored_{k}": v for k, v in r["stored"].items()},
                **{f"prefix_{k}": v for k, v in r["prefix"].items()},
            )
        )
        sens += [x | {"scenario_id": sid} for x in r["sensitivity"]]
        runs += [x | {"scenario_id": sid} for x in r["runs"]]
    pd.DataFrame(blocks).to_csv(OUT / "mc_blocks.csv.gz", index=False)
    pd.DataFrame(refs).to_csv(OUT / "mc_reference.csv", index=False)
    pd.DataFrame(runs).to_csv(OUT / "mc_runtime.csv", index=False)
    sens = pd.DataFrame(sens)
    base = sens[sens.scenario.eq("baseline")].set_index("scenario_id")
    sens["route_change"] = (
        sens.route_exceedance_rate.to_numpy()
        - base.loc[sens.scenario_id, "route_exceedance_rate"].to_numpy()
    )
    sens.to_csv(OUT / "mc_sensitivity.csv", index=False)
    print(
        sens.groupby("scenario", sort=False)
        .route_change.agg(["mean", lambda x: x.abs().mean(), "min", "max"])
        .to_string()
    )
    return mc_summary()


def mc_summary(cache=None):
    """Bias, spread and interval coverage per label and trial count, from the saved blocks."""
    blocks = pd.read_csv(OUT / "mc_blocks.csv.gz")
    refs = pd.read_csv(OUT / "mc_reference.csv", index_col="scenario_id")
    labels = [c[4:] for c in refs.columns if c.startswith("ref_")]
    rows = []
    for (sid, n), g in blocks.groupby(["scenario_id", "n"]):
        for label in labels:
            x, ref_value = g[label].to_numpy(float), refs.loc[sid, f"ref_{label}"]
            x = x[np.isfinite(x)]
            if not x.size or not np.isfinite(ref_value):
                continue
            row = dict(
                scenario_id=sid,
                n=n,
                label=label,
                reference=ref_value,
                blocks=len(x),
                bias=x.mean() - ref_value,
                sd=x.std(ddof=1) if len(x) > 1 else np.nan,
                rmse=float(np.sqrt(np.mean((x - ref_value) ** 2))),
            )
            if label == "route_exceedance_rate":
                m = g.route_evaluable.to_numpy(float)
                lo, hi = wilson(g[label].to_numpy() * m, m)
                row |= dict(
                    binomial_se=float(np.mean(np.sqrt(ref_value * (1 - ref_value) / m))),
                    wilson_coverage=float(np.mean((lo <= ref_value) & (ref_value <= hi))),
                    evaluable_share=float(np.mean(m / n)),
                    unresolved_share=float(g.route_unknown_share.mean()),
                )
            rows.append(row)
    conv = pd.DataFrame(rows)
    conv.to_csv(OUT / "mc_convergence.csv", index=False)
    summary = (
        conv.groupby(["label", "n"])
        .agg(
            rows=("rmse", "size"),
            mean_rmse=("rmse", "mean"),
            max_rmse=("rmse", "max"),
            mean_abs_bias=("bias", lambda b: b.abs().mean()),
            mean_binomial_se=("binomial_se", "mean"),
            coverage=("wilson_coverage", "mean"),
            evaluable_share=("evaluable_share", "mean"),
            unresolved_share=("unresolved_share", "mean"),
        )
        .reset_index()
    )
    summary.to_csv(OUT / "mc_convergence_summary.csv", index=False)
    print(summary[summary.n.isin([100, 2000, 20000])].round(5).to_string(index=False))
    prefix_gap = max(np.nanmax(abs(refs[f"prefix_{k}"] - refs[f"stored_{k}"])) for k in labels)
    print("first 2,000 trials of seed 0 against the stored labels, max |difference|:", prefix_gap)
    return conv


def window_task(task):
    cfg, row, road = task
    out = {}
    for scenario in ("baseline", "stop grade 20 m"):
        with Patched(scenario, cfg) as c:
            targets, _, _ = trials_of(c, row, road)
        out[scenario] = targets
    return row["scenario_id"], out


def stop_window(cache=None, rows=120, workers=6):
    """Effect of the configured 20 m stop grade window, which generation does not pass on."""
    by_id, roads = plan_rows(cache)
    cfg = json.loads(CONFIG.read_text())
    t = stored()
    pick = t[
        t.quality.eq("eligible")
        & t.road_stratum.isin(["uphill_stop", "junction", "urban_junction"])
    ]
    pick = pick[pick.hill_start_exceedance_rate.notna()].sample(rows, random_state=5)
    tasks = [(cfg, by_id[i], roads[by_id[i]["road_id"]]) for i in pick.index]
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(window_task, tasks))
    out = pd.DataFrame(
        [
            dict(
                scenario_id=sid,
                road_stratum=pick.loc[sid, "road_stratum"],
                **{
                    f"{k}_{w}": r[s][k]
                    for k in ("hill_start_exceedance_rate", "route_exceedance_rate")
                    for w, s in (("10m", "baseline"), ("20m", "stop grade 20 m"))
                },
            )
            for sid, r in results
        ]
    )
    out["hill_start_change"] = (
        out.hill_start_exceedance_rate_20m - out.hill_start_exceedance_rate_10m
    )
    out["route_change"] = out.route_exceedance_rate_20m - out.route_exceedance_rate_10m
    out.to_csv(OUT / "stop_grade_window.csv", index=False)
    print(out[["hill_start_change", "route_change"]].describe().round(4).to_string())
    print(
        "rows with any hill-start change:", int((out.hill_start_change != 0).sum()), "of", len(out)
    )
    return out


# ---------------------------------------------------------------- figures

SLOTS = ("#257de0", "#f47230", "#00b894")  # the repository's validated series colours
INK, GRID, MUTED = "#1f2328", "#d8dde3", "#9aa4ae"


def _style(ax, axis="both"):
    ax.grid(axis=axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=INK, labelsize=9)


def plots():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    conv = pd.read_csv(OUT / "mc_convergence.csv")
    route = conv[conv.label.eq("route_exceedance_rate")]
    exact = pd.read_csv(OUT / "mc_exact_convergence.csv")
    n = np.array(TRIALS)
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for _, g in route.groupby("scenario_id"):
        a.plot(g.n, g.rmse, color=MUTED, linewidth=0.7, alpha=0.6)
    mean = route.groupby("n").rmse.mean()
    a.plot(
        mean.index,
        mean,
        color=SLOTS[0],
        linewidth=2,
        marker="o",
        markersize=5,
        label="mean of 24 rows",
    )
    a.plot(
        n,
        mean.iloc[0] * np.sqrt(100 / n),
        color=INK,
        linestyle="--",
        linewidth=1,
        label="1/sqrt(n)",
    )
    a.set_title(
        "50k rows: route rate against 100,000-trial reference", loc="left", color=INK, fontsize=10
    )
    e = exact.groupby("n")[["rmse", "binomial_sd"]].mean()
    b.plot(e.index, e.binomial_sd, color=SLOTS[1], linewidth=2, label="binomial SD, exact p")
    b.plot(
        e.index,
        e.rmse,
        color=SLOTS[0],
        linestyle="none",
        marker="o",
        markersize=6,
        label="observed RMSE",
    )
    b.set_title(
        "Four cases with exactly integrated probability", loc="left", color=INK, fontsize=10
    )
    for ax in (a, b):
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.axvline(2000, color=INK, linewidth=0.8, linestyle=":")
        ax.set_xlabel("Monte Carlo trials per configuration", color=INK)
        ax.legend(frameon=False, fontsize=9)
        _style(ax)
    a.set_ylabel("RMSE of the exceedance rate", color=INK)
    a.text(2100, a.get_ylim()[1] * 0.6, "2,000 (dataset)", fontsize=8, color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "mc_convergence.png", dpi=130)
    plt.close(fig)

    runtime = pd.read_csv(OUT / "mc_runtime.csv").seconds_20k.median() / TRIALS[-1]
    fig, ax = plt.subplots(figsize=(6.5, 4))
    x = n * runtime
    ax.plot(x, mean.reindex(n), color=SLOTS[0], marker="o", linewidth=2)
    for xi, yi, ni in zip(x, mean.reindex(n), n, strict=True):
        ax.annotate(
            f"{ni:,}", (xi, yi), textcoords="offset points", xytext=(6, 4), fontsize=8, color=INK
        )
    for value, name in ((0.048, "model RMSE (10C.3B)"), (0.0227, "model MAE (10C.3B)")):
        ax.axhline(value, color=SLOTS[1], linewidth=1, linestyle="--")
        ax.text(x[-1], value * 1.07, name, fontsize=8, color=INK, ha="right")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Monte Carlo seconds per configuration (median row, one core)", color=INK)
    ax.set_ylabel("mean RMSE of the route rate", color=INK)
    ax.set_title("Sampling error against cost", loc="left", color=INK, fontsize=10)
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "mc_runtime_precision.png", dpi=130)
    plt.close(fig)

    sens = pd.read_csv(OUT / "mc_sensitivity.csv")
    order = [x for x in SCENARIOS if x != "baseline"]
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    rng = np.random.default_rng(0)
    se = route[route.n.eq(2000)].rmse.mean()
    ax.axvspan(-2 * se, 2 * se, color=GRID, alpha=0.6, label="±2 × Monte Carlo RMSE at 2,000")
    for i, name in enumerate(order):
        d = sens[sens.scenario.eq(name)].route_change
        ax.scatter(d, i + rng.uniform(-0.18, 0.18, len(d)), s=14, color=SLOTS[0], alpha=0.7)
        ax.plot([d.abs().mean()] * 2, [i - 0.3, i + 0.3], color=SLOTS[1], linewidth=2)
    ax.plot([], [], color=SLOTS[1], linewidth=2, label="mean |change|")
    ax.set_yticks(range(len(order)), order)
    ax.invert_yaxis()
    ax.axvline(0, color=INK, linewidth=0.8)
    ax.set_xlabel("change in route exceedance rate against the stored label (24 rows)", color=INK)
    ax.set_title("Assumption changes against sampling error", loc="left", color=INK, fontsize=10)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    _style(ax, "x")
    fig.tight_layout()
    fig.savefig(FIG / "assumption_sensitivity.png", dpi=130)
    plt.close(fig)

    pads = pd.read_csv(OUT / "dsp_section_continuity.csv")
    pads = pads[pads.cruise_mps.eq(33.3)]
    fig, ax = plt.subplots(figsize=(6.5, 4))
    for k, (name, g) in enumerate(pads.groupby("driver")):
        settle = g.settle_distance_m.iloc[0]
        ax.plot(
            g.pad_m,
            g.max_core_speed_difference_mps,
            color=SLOTS[k],
            marker="o",
            linewidth=2,
            label=f"{name}: back to cruise in {settle:.0f} m",
        )
    ax.legend(frameon=False, fontsize=9)
    ax.axvline(1000, color=INK, linewidth=0.8, linestyle=":")
    ax.text(990, ax.get_ylim()[1] * 0.9, "PAD_M", fontsize=8, color=INK, ha="right")
    ax.set_xlabel("context added before and after each section (m)", color=INK)
    ax.set_ylabel("largest core speed error (m/s)", color=INK)
    ax.set_title(
        "Sectioned DSP-1 speeds at 120 km/h, worst-case stops", loc="left", color=INK, fontsize=10
    )
    _style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "section_padding.png", dpi=130)
    plt.close(fig)
    print("figures in", FIG)


COMMANDS = {
    "analytic": analytic,
    "mc_exact": mc_exact,
    "dsp": dsp,
    "surface": surface_checks,
    "consistency": consistency,
    "segments": segments,
    "dataset": dataset,
    "mc": mc,
    "mc_summary": mc_summary,
    "stop_window": stop_window,
    "plots": plots,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("commands", nargs="+", choices=[*COMMANDS, "all"])
    parser.add_argument("--cache", help="pickle path for the rebuilt 50k plan (outside the repo)")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    for name in COMMANDS if "all" in args.commands else args.commands:
        start = time.perf_counter()
        fn = COMMANDS[name]
        fn(args.cache) if name in ("dataset", "mc", "mc_summary", "stop_window") else fn()
        print(f"{name} done in {time.perf_counter() - start:.0f} s", flush=True)


if __name__ == "__main__":
    main()
