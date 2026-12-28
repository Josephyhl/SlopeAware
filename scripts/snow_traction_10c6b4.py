"""Phase 10C.6B.4: snow traction validation (experimental sensitivity "trac-sens-*").

    evidence     measured snow traction by surface, tyre and metric against the registry rows,
                 levels and tyre/device ratios
    scenarios    closed-form rolling and hill-start grades by vehicle, drivetrain, tyre, device,
                 fresh-snow depth and density, packed snow; v2 and dyn-exp1 + snow-exp1 physics;
                 registry band and traction sensitivity bounds
    independent  model-implied traction against independent vehicle experiments (CRREL 90-9 net
                 traction, Richmond 1993 slopes, Bernhardsson 1993, Rogers & Liston 1986 chains)
                 and reused calibration evidence (CRREL 95-7 deep snow, JAF 2017 hill starts)
    density      grade change from snow density against grade change from traction uncertainty
    grid         paired Monte Carlo labels with stops: v2 and experimental physics, traction bounds
    pilot        paired run of snowy 50k train/validation routes under seven version combinations
    report       pilot summary
    plots        figures

Every simulator value is model output from synthetic scenarios, not an observation. Labels are
synthetic constraint-exceedance rates, not accident probabilities. Production, datasets and
frozen artifacts are unchanged.
"""

import argparse
import importlib.util
import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from itertools import product
from math import hypot
from pathlib import Path
from unittest import mock

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import label_sensitivity_10c6a as ls  # noqa: E402

from slopeaware.dataset.generation import RATES, TARGETS, quality, run_one  # noqa: E402
from slopeaware.experimental import snow_resistance as sr  # noqa: E402
from slopeaware.experimental import snow_traction as st  # noqa: E402
from slopeaware.experimental import vehicle_dynamics as vd  # noqa: E402
from slopeaware.vehicle.forces import G  # noqa: E402
from slopeaware.vehicle.parameters import SYNTHETIC_PRESETS, SYNTHETIC_UTILIZATION  # noqa: E402


def _module(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vv = _module("vv", "vehicle_validation_10c6b.py")
ds = _module("ds", "deep_snow_10c6b3.py")

OUT = ROOT / "data/experiments/snow_traction_10c6b4"
FIG = ROOT / "docs/figures/snow_traction_10c6b4"
CONFIG = ROOT / "configs/experimental/snow_traction_sens.json"
TABLE = vv.TABLE
CRR = vv.CRR
EXP = sr.model("snow-exp1")
DYN = vd.model("dyn-exp1")
START = DYN.start_accel_mps2
VARIANTS = ("v2", "trac-sens-low", "trac-sens-high", "trac-sens-socks")
TABLES = {k: st.registry_for(TABLE, k) for k in VARIANTS}


def mu(cond, tire, variant="v2", which="central", material="asphalt"):
    t, device = vv.TIRES[tire]
    for p in TABLES[variant]:
        key = (p.condition, p.direction, p.tire_type, p.material.value, p.device)
        if key == (cond, "traction", t, material, device):
            return {"central": p.band.central, "lower": p.band.lower_bound}.get(
                which, p.band.upper_bound
            )
    raise KeyError((cond, tire))


def mu_needed(dt, geo, tan, resist, accel_n=0.0, rear_max=0.5, front_share=None):
    """Driven-tyre traction coefficient at which the dyn-exp1 margin is zero."""
    phi = geo.front_share if front_share is None else front_share
    front, rear = vd.axle_loads(phi, geo.h_over_l, tan, accel_n)
    share = float(vd.driven_share(dt, np.asarray(front), np.asarray(rear), rear_max))
    return (tan + resist + accel_n) / share if share > 0 else np.inf


def start_n(tan):
    return START / (G / hypot(1, tan))


# ---------------------------------------------------------------- evidence

# (id, source, quality, reuse, surface, tyre, metric, low, high, note). Values are traction / normal
# force of the driven tyres. Metrics: gross_peak = upper readings plus measured resistance;
# net_peak = drawbar or hub force; slip_avg = mean over a slip window; high_slip = SAE mean at
# 3.2-24 km/h slip velocity; implied = bound from a go/no-go or drawbar outcome (calc).
# Reuse: "new" = not used before; "10C.6B" = compiled in an earlier phase; "snow-exp1" = used to
# calibrate the 10C.6B.3 drag model.
EVIDENCE = [
    ("E1", "CRREL 90-9 (Blaisdell 1990) CIV", "full", "new", "loose_on_firm", "all_season",
     "gross_peak", 0.32, 0.45, "2-31 cm, 60-250 kg/m3, -2 to -16 C, Goodyear Tiempo"),
    ("E2", "CRREL 90-13 (Richmond 1990) CIV", "full", "new", "loose_on_firm", "all_season",
     "gross_peak", 0.32, 0.34, "10-20 cm, 150 kg/m3, Michelin XCH4 M+S"),
    ("E3", "CRREL 90-13 CIV", "full", "new", "loose_on_firm", "all_season", "net_peak",
     0.22, 0.23, "same runs; resistance 0.11"),
    ("E4", "CRREL 90-13 CIV", "full", "new", "groomed_pack", "all_season", "gross_peak",
     0.30, 0.33, "6 cm groomed, 560 kg/m3"),
    ("E5", "CRREL 93-9 (Shoop 1993) CIV", "full", "new", "thin_loose_on_pack", "all_season",
     "gross_peak", 0.29, 0.29, "2.5 cm of 250 kg/m3 over pack, -1 C, average peak"),
    ("E6", "CRREL 93-9 CIV", "full", "new", "thin_loose_on_pack", "all_season", "high_slip",
     0.18, 0.18, "same surface, SAE net"),
    ("E7", "ASTM F1805-20 SRTT window", "full", "new", "soft_pack", "all_season", "slip_avg",
     0.17, 0.22, "CTI 50-70, -15 to -4 C"),
    ("E8", "ASTM F1805-20 SRTT window", "full", "new", "medium_pack", "all_season", "slip_avg",
     0.23, 0.41, "CTI 70-80, R117 surface"),
    ("E9", "ASTM F1805-20 SRTT window", "full", "new", "hard_pack", "all_season", "slip_avg",
     0.15, 0.23, "CTI 84-93"),
    ("E10", "ASTM 2025 winter SRTT", "snippet", "new", "medium_pack", "winter", "slip_avg",
     0.29, 0.44, "CTI 70-80"),
    ("E11", "Giessler 2011 (KIT) vehicle", "full", "new", "hard_pack", "winter", "slip_avg",
     0.34, 0.42, "groomed CTI 82-88, 10-40 % slip"),
    ("E12", "Giessler 2011 summer tread", "full", "new", "hard_pack", "summer", "slip_avg",
     0.21, 0.33, "winter compound: upper bound for a summer tyre"),
    ("E13", "CRREL 90-13 military", "full", "new", "loose_on_ice", "other", "gross_peak",
     0.14, 0.22, "HMMWV, HEMTT"),
    ("E14", "Richmond 1993 HMMWV go/no-go", "full", "new", "loose_on_firm", "other",
     "implied", 0.32, 0.37, "10-15 cm, 80 kg/m3, 25 % go / 30 % no-go"),
    ("E15", "Richmond 1993 LAV25 go/no-go", "full", "new", "loose_on_firm", "other",
     "implied", 0.24, 0.30, "10-15 cm, 80 kg/m3, 19 % go / 25 % no-go"),
    ("E16", "Bernhardsson 1993 VW T3", "full", "new", "loose_on_firm", "other", "implied",
     0.41, 0.41, "30 cm soft, -15 C; joint fit with resistance 0.20 W"),
    ("E17", "JAF 2017 hill start (FWD)", "full", "10C.6B", "packed_road", "winter",
     "implied", 0.23, 0.38, "12 % restart go, 20 % restart no-go"),
    ("E18", "JAF 2017 hill start (FWD)", "full", "10C.6B", "packed_road", "all_season",
     "implied", 0.0, 0.23, "12 % restart no-go"),
    ("E19", "Vaa & Brandli 2014 trucks", "full", "new", "packed_road", "other", "implied",
     0.24, 0.30, "7.2 %, compact + loose; truck winter tyres"),
]  # fmt: skip
EVIDENCE_COLUMNS = ("id", "source", "quality", "reuse", "surface", "tyre", "metric", "low", "high")
# Surfaces that measure the registry condition directly. Others are reported, not compared.
MATCH = {
    "fresh_snow": ("loose_on_firm", "thin_loose_on_pack"),
    "packed_snow": ("groomed_pack", "hard_pack", "packed_road"),
}
# Measured ratios between tyre categories and devices (traction, vehicle or tyre level).
RATIOS = [
    ("winter / all_season", ("winter", "all_season"), 1.21, 1.48,
     "ASTM winter SRTT 1.21 (snippet); Consumer Reports 1.28-1.48 (snippet)"),
    ("all_weather / winter", ("all_weather", "winter"), 0.82, 0.98,
     "Consumer Reports 0.82 (snippet); Auto Express 0.976"),
    ("summer / winter", ("summer", "winter"), 0.32, 0.62,
     "Auto Express index 0.32; Hjort loose layer 0.60; Giessler tread <= 0.62-0.87"),
    ("studded / winter", ("studded", "winter"), 0.95, 1.05, "Tekniikan Maailma 2015 about 1.0"),
    ("chains / all_season", ("all_season+chains", "all_season"), 1.0, 1.7,
     "cable chains 1.0-1.2 (CRREL SR 86-7, net); gross 1.6-1.7 (Bernhardsson, calc)"),
    ("socks / all_season", ("all_season+socks", "all_season"), 1.0, 1.26,
     "Consumer Reports 1.26 (snippet); socks about equal to a winter tyre"),
]  # fmt: skip
REGISTRY_TIRES = ("summer", "all_season", "all_weather", "winter", "studded")
REGISTRY_DEVICES = ("all_season+chains", "all_season+socks")


def evidence(_):
    OUT.mkdir(parents=True, exist_ok=True)
    e = pd.DataFrame([r[:9] + (r[9],) for r in EVIDENCE], columns=[*EVIDENCE_COLUMNS, "note"])
    e.to_csv(OUT / "evidence.csv", index=False)
    rows = []
    for cond, tire in product(MATCH, REGISTRY_TIRES + REGISTRY_DEVICES):
        lo, c, hi = (mu(cond, tire, which=w) for w in ("lower", "central", "upper"))
        tyre = "winter" if tire == "studded" else vv.TIRES[tire][0]
        direct = e[e.surface.isin(MATCH[cond]) & (e.tyre == tyre) & ~tire.count("+")]
        peak = direct[direct.metric.isin(["gross_peak", "implied"])]

        def where(r):
            return "inside" if r.low <= c <= r.high else ("above" if c > r.high else "below")

        verdicts = [f"{r.id} {where(r)}" for r in peak.itertuples()]
        rows.append(
            dict(
                condition=cond,
                tire=tire,
                registry_lower=lo,
                registry_central=c,
                registry_upper=hi,
                central_vs_peak_evidence="; ".join(verdicts) or "no direct measurement",
                band_overlaps_all=bool(
                    not peak.empty and ((peak.low <= hi) & (peak.high >= lo)).all()
                ),
                other_metric_ids=",".join(direct[~direct.id.isin(peak.id)].id),
            )
        )
    reg = pd.DataFrame(rows)
    reg.to_csv(OUT / "registry_vs_evidence.csv", index=False)
    rat = []
    for name, (a, b), lo, hi, src in RATIOS:
        for cond in MATCH:
            r = mu(cond, a) / mu(cond, b)
            rat.append(
                dict(
                    ratio=name,
                    condition=cond,
                    registry=r,
                    evidence_low=lo,
                    evidence_high=hi,
                    inside=lo <= r <= hi,
                    sources=src,
                )
            )
    rat = pd.DataFrame(rat)
    rat.to_csv(OUT / "ratios.csv", index=False)
    print(reg.round(3).to_string())
    print(rat.round(3).to_string())


# ---------------------------------------------------------------- closed-form scenarios

VEHICLES = (("sedan", "fwd"), ("crossover", "awd"), ("pickup", "rwd"), ("suv", "four_wd"))
DEPTHS = (2, 5, 10, 15, 20, 25, 30)
DENSITY = {"light": 100.0, "settled": 200.0}
TRACTION = (
    ("v2 central", "v2", "central"),
    ("v2 band lower", "v2", "lower"),
    ("v2 band upper", "v2", "upper"),
    ("trac-sens-low", "trac-sens-low", "central"),
    ("trac-sens-high", "trac-sens-high", "central"),
    ("trac-sens-socks", "trac-sens-socks", "central"),
)
PACKED_CM = 3.0


def _surfaces():
    for depth, (snow, rho) in product(DEPTHS, DENSITY.items()):
        yield "fresh_snow", snow, depth, rho
    yield "packed_snow", "packed", 0, 300.0


def scenarios(_):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for (kind, dt), tire, (cond, snow, depth, rho) in product(VEHICLES, vv.TIRES, _surfaces()):
        gap, radius = SYNTHETIC_PRESETS[kind][1], sr.RADIUS_M[kind]
        geo = vd.geometry(kind, dt)
        packed = PACKED_CM if cond == "packed_snow" else 0.0
        d_exp = ds.exp_drag(depth, rho, gap, radius, packed)
        d_v2 = ds.v2_drag(depth, rho, gap, packed)
        eta = SYNTHETIC_UTILIZATION[dt]
        for label, variant, which in TRACTION:
            if variant == "trac-sens-socks" and "socks" not in tire:
                continue
            m = mu(cond, tire, variant, which)
            r_exp = CRR + d_exp.value
            rows.append(
                dict(
                    vehicle=kind,
                    drivetrain=dt,
                    tire=tire,
                    condition=cond,
                    snow=snow,
                    depth_cm=depth,
                    density=rho,
                    traction=label,
                    mu=m,
                    drag_v2=d_v2,
                    drag_exp=d_exp.value,
                    drag_supported=d_exp.supported,
                    v2_grade_pct=100 * (m * eta - CRR - d_v2),
                    exp_rolling_pct=vd.max_grade_pct(m, dt, geo, r_exp),
                    exp_restart_pct=vd.restart_grade_pct(m, dt, geo, r_exp, START)
                    if np.isfinite(r_exp)
                    else np.nan,
                )
            )
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "scenarios.csv", index=False)
    show = d[(d.snow.isin(["light", "packed"])) & d.depth_cm.isin([0, 5, 20])]
    show = show[show.tire.isin(["all_season", "winter", "all_season+chains"])]
    print(
        show.pivot_table(
            index=["vehicle", "tire", "condition", "depth_cm"],
            columns="traction",
            values="exp_restart_pct",
        )
        .round(1)
        .to_string()
    )


# ---------------------------------------------------------------- independent evidence

# CRREL 90-9 Table 1, CIV (1977 Jeep Cherokee, Goodyear Tiempo P225/75R15, 170-179 kPa):
# (date, depth cm, density kg/m3, gross Tg/W, external resistance Rs/W). Rs is whole-vehicle
# towed resistance; Tg is the driven front wheels. Not used to calibrate snow-exp1 (CRREL 95-7).
CRREL_90_9 = [
    ("21 Jan", 3.5, 60, 0.36, 0.014),
    ("22 Jan", 7.0, 160, 0.38, 0.005),
    ("23 Jan a", 12.0, 75, 0.33, 0.019),
    ("23 Jan b", 10.0, 75, 0.32, 0.010),
    ("10 Feb", 31.0, 220, 0.37, 0.164),
    ("12 Feb", 22.0, 230, 0.36, 0.115),
]
CIV_GAP_MM, CIV_RADIUS_M = 140.0, 0.359  # 1977 Cherokee in CRREL 95-7; P225/75R15 free radius
FOUR = vd.Geometry(0.5, 0.25, 0.0)  # all wheels driven: geometry does not enter


def independent(_):
    OUT.mkdir(parents=True, exist_ok=True)
    cases = []

    def add(case, source, reuse, cond, tire, lo, hi, note, extra=None):
        band = [mu(cond, tire, which=w) for w in ("lower", "central", "upper")]
        sens = [mu(cond, tire, v) for v in ("trac-sens-low", "trac-sens-high")]
        cases.append(
            dict(
                case=case,
                source=source,
                reuse=reuse,
                registry_row=f"{cond} {tire}",
                implied_low=lo,
                implied_high=hi,
                registry_lower=band[0],
                registry_central=band[1],
                registry_upper=band[2],
                sens_low=sens[0],
                sens_high=sens[1],
                central_inside=(lo <= band[1]) and (band[1] < hi),
                band_overlaps=(band[0] < hi) and (band[2] >= lo),
                note=note,
            )
            | (extra or {})
        )

    # 1. Richmond 1993: standing starts on slopes, 10-15 cm of 80 kg/m3 over a packed base.
    for name, gap, radius, go, no in (
        ("HMMWV 4x4", 406.0, 0.47, 25, 30),
        ("LAV25 8x8", 500.0, 0.46, 19, 25),
    ):
        d = ds.exp_drag(12.5, 80.0, gap, radius)
        need = [
            mu_needed("four_wd", FOUR, g / 100, CRR + d.value, start_n(g / 100)) for g in (go, no)
        ]
        steady = [mu_needed("four_wd", FOUR, g / 100, CRR + d.value) for g in (go, no)]
        add(
            f"Richmond 1993 {name}",
            "CRREL SR 93-17",
            "independent (CRREL 90-9/90-13 fitted the CR 95-1 equation Richmond used, not ours)",
            "fresh_snow",
            "all_season",
            *need,
            f"go {go} %, no-go {no} %, 12.5 cm of 80 kg/m3; military LT/off-road tyres; "
            f"snow-exp1 drag {d.value:.3f}",
            dict(steady_low=steady[0], steady_high=steady[1], drag=d.value),
        )
    # HEMTT on 5 cm of 560 kg/m3 packed snow: 19 % go, 25 % no-go.
    packed = sum(EXP.packed) / 2
    need = [mu_needed("four_wd", FOUR, g, CRR + packed, start_n(g)) for g in (0.19, 0.25)]
    add(
        "Richmond 1993 HEMTT 8x8",
        "CRREL SR 93-17",
        "independent",
        "packed_snow",
        "all_season",
        *need,
        "packed 560 kg/m3, 19 % go / 25 % no-go; heavy truck tyres",
        dict(drag=packed),
    )
    # 2. Bernhardsson 1993: VW T3 drawbar reserve on the level in 30 cm soft snow, -15 C.
    # 500 kg per wheel: static front share 0.5. Density not reported: 100 and 200 kg/m3.
    for rho in (100.0, 200.0):
        d = ds.exp_drag(30.0, rho, 200.0, 0.31).value
        r = CRR + d
        rwd = (r / 0.5, (0.05 + r) / 0.5)  # zero surplus: reserve below about 1 kN of 19.6 kN
        awd = 0.20 + r
        add(
            f"Bernhardsson 1993 VW T3, {rho:.0f} kg/m3",
            "CRREL SR 93-17 (Swedish FMV)",
            "independent",
            "fresh_snow",
            "all_season",
            awd,
            awd + 1e-9,
            f"4x4 reserve 0.20 W -> mu {awd:.2f}; "
            f"4x2 zero reserve -> mu {rwd[0]:.2f}-{rwd[1]:.2f}; "
            f"consistent only if total resistance is about 0.20 W (snow-exp1 {d:.3f}); "
            "tyre type not stated",
            dict(
                drag=d,
                rwd_low=rwd[0],
                rwd_high=rwd[1],
                rwd_consistent=rwd[0] <= awd < rwd[1],
                joint_mu=0.41,
                joint_resistance=0.20,
                chains_rwd=(0.15 + r) / 0.5,
                chains_awd_min=0.46 + r,
            ),
        )
    # 3. CRREL 95-7 set 5 (REUSED: calibrated snow-exp1 underbody drag). FWD CIV, 34.2 cm of
    # 160 kg/m3. Bare tyres immobilised on the level; front chains moved at steady speed 1.9 deg
    # downhill with hub net traction 0.080-0.093 of the front-axle load (a lower bound).
    civ = vd.Geometry(6800 / 12310, 0.25, 0.0)
    d = ds.exp_drag(34.2, 160.0, CIV_GAP_MM, 0.375)
    level = mu_needed("fwd", civ, 0.0, CRR + d.value)
    down = mu_needed("fwd", civ, -np.tan(np.radians(1.9)), CRR + d.value)
    add(
        "CRREL 95-7 set 5, bare (immobilised, level)",
        "CRREL 95-7",
        "REUSED: snow-exp1 calibration",
        "fresh_snow",
        "all_season",
        0.0,
        level,
        f"immobilised -> mu < {level:.2f} under snow-exp1 drag {d.value:.3f}; CRREL 90-9 measured "
        "0.36-0.41 for this tyre class at 22-31 cm",
        dict(drag=d.value),
    )
    add(
        "CRREL 95-7 set 5, chains (moved, 1.9 deg down)",
        "CRREL 95-7",
        "REUSED: snow-exp1 calibration",
        "fresh_snow",
        "all_season+chains",
        max(down, 0.0),
        np.inf,
        "steady speed: a lower bound on chained traction; hub net 0.08-0.09 + own drag -> "
        "gross >= 0.20-0.27 (calc)",
        dict(drag=d.value),
    )
    # 4. JAF 2017 (REUSED in 10C.6B): FWD Nissan Note restarts mid-slope on packed snow.
    note = vd.geometry("hatchback", "fwd")
    r = CRR + packed
    need = {g: mu_needed("fwd", note, g / 100, r, start_n(g / 100)) for g in (12, 20)}
    for tire, lo, hi, text in (
        ("winter", need[12], need[20], "studless: 12 % restart go, 20 % no-go"),
        ("all_season", 0.0, need[12], "all-season: 12 % restart no-go"),
        ("summer", 0.0, need[12], "summer: 12 % restart no-go"),
    ):
        add(f"JAF 2017 {tire}", "JAF 2017", "REUSED: 10C.6B", "packed_snow", tire, lo, hi, text)
    c = pd.DataFrame(cases)
    c.to_csv(OUT / "independent.csv", index=False)
    print(c.drop(columns=["note"]).round(3).to_string())

    # 5. CRREL 90-9: measured gross and net traction of the CIV against the registry and
    # snow-exp1 drag (independent of the snow-exp1 calibration set).
    rows = []
    for date, h, rho, tg, rs in CRREL_90_9:
        x = ds.exp_drag(h, rho, CIV_GAP_MM, CIV_RADIUS_M)
        c0 = mu("fresh_snow", "all_season")
        rows.append(
            dict(
                site=date,
                depth_cm=h,
                density=rho,
                measured_gross=tg,
                measured_resistance=rs,
                measured_net=tg - rs,
                registry_gross=c0,
                exp1_drag=x.value,
                exp1_supported=x.supported,
                model_net=c0 - x.value,
                v2_drag=ds.v2_drag(h, rho, CIV_GAP_MM),
            )
        )
    n = pd.DataFrame(rows)
    n.to_csv(OUT / "crrel_90_9.csv", index=False)
    print(n.round(3).to_string())
    print(
        "corr(gross, depth) =",
        round(np.corrcoef(n.depth_cm, n.measured_gross)[0, 1], 2),
        "corr(net, depth) =",
        round(np.corrcoef(n.depth_cm, n.measured_net)[0, 1], 2),
    )

    # 6. Rogers & Liston 1986: net low-slip traction ratios in 19-23 cm of 165 kg/m3 virgin
    # snow on frozen ground (link chain 3.06, cable chains 0.99-1.17 of bare).
    d = ds.exp_drag(21.0, 165.0, CIV_GAP_MM, 0.33).value
    bare, chain = mu("fresh_snow", "all_season"), mu("fresh_snow", "all_season+chains")
    sock = mu("fresh_snow", "all_season+socks")
    chains = dict(
        drag=d,
        registry_gross_ratio=chain / bare,
        registry_net_ratio=(chain - d) / (bare - d),
        registry_sock_net_ratio=(sock - d) / (bare - d),
        measured_link_net_ratio=3.06,
        measured_cable_net_ratio=[0.99, 1.17],
        measured_crusted_link_net_ratio=4.75,
    )
    (OUT / "chains.json").write_text(json.dumps(chains, indent=2))
    print(json.dumps(chains, indent=2))


# ---------------------------------------------------------------- density


def density(_):
    """Grade change from snow density (100 -> 250 kg/m3) against the traction range."""
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for (kind, dt), tire, h in product(
        (("sedan", "fwd"), ("crossover", "awd")), ("all_season", "winter"), (5, 10, 15, 20, 25)
    ):
        gap, radius, geo = SYNTHETIC_PRESETS[kind][1], sr.RADIUS_M[kind], vd.geometry(kind, dt)

        def grade(m, rho):
            d = ds.exp_drag(h, rho, gap, radius)
            if not d.supported:
                return np.nan
            return vd.restart_grade_pct(m, dt, geo, CRR + d.value, START)

        c = mu("fresh_snow", tire)
        lo, hi = mu("fresh_snow", tire, "trac-sens-low"), mu("fresh_snow", tire, "trac-sens-high")
        blo, bhi = mu("fresh_snow", tire, which="lower"), mu("fresh_snow", tire, which="upper")
        rows.append(
            dict(
                vehicle=kind,
                drivetrain=dt,
                tire=tire,
                depth_cm=h,
                grade_100=grade(c, 100.0),
                grade_250=grade(c, 250.0),
                density_effect=grade(c, 100.0) - grade(c, 250.0),
                sens_effect=grade(hi, 100.0) - grade(lo, 100.0),
                band_effect=grade(bhi, 100.0) - grade(blo, 100.0),
            )
        )
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "density.csv", index=False)
    print(d.round(1).to_string())


# ---------------------------------------------------------------- Monte Carlo grid

GRID_VEHICLES = (("sedan", "fwd"), ("crossover", "awd"), ("pickup", "rwd"))
GRID_TIRES = ("summer", "all_season", "winter", "all_season+chains", "all_season+socks")
GRID_DEPTHS = (5, 15)
GRID_GRADES = (0, 8, 15)
GRID_PHYSICS = ("v2", "exp")
KEEP = (
    "route_exceedance_rate",
    "traction_exceedance_rate",
    "hill_start_exceedance_rate",
    "route_coverage_ratio",
    "route_evaluable_sample_count",
)


def label(kind, dt, tire, depth, grade, physics, variant):
    v = vv.vehicle(kind, dt, tire)
    s = ds.loose_state(depth, 100.0)
    try:
        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(vv, "TABLE", TABLES[variant]))
            if physics == "exp":
                stack.enter_context(vd.applied("dyn-exp1", v))
                stack.enter_context(sr.applied("snow-exp1", v))
            rules = "v3-exp1" if physics == "exp" else "v2"
            r, err = vv.label(v, s, grade, stops=(150.0,), rules=rules), ""
    except ValueError as exc:
        r, err = {}, str(exc)
    out = {k: r.get(k, np.nan) for k in KEEP} | dict(error=err)
    out["quality"] = quality(
        out["route_exceedance_rate"],
        out["route_evaluable_sample_count"],
        out["route_coverage_ratio"],
        ds.SMALL,
    )
    return out


def _grid_task(cells):
    out = []
    for (kind, dt), tire, depth, grade, physics in cells:
        for variant in ("v2", "trac-sens-low", "trac-sens-high", "trac-sens-socks"):
            if variant == "trac-sens-socks" and "socks" not in tire:
                continue
            rec = dict(vehicle=kind, drivetrain=dt, tire=tire, depth_cm=depth, grade=grade)
            rec |= dict(physics=physics, variant=variant)
            out.append(rec | label(kind, dt, tire, depth, grade, physics, variant))
    return out


def grid(args):
    OUT.mkdir(parents=True, exist_ok=True)
    cells = list(product(GRID_VEHICLES, GRID_TIRES, GRID_DEPTHS, GRID_GRADES, GRID_PHYSICS))
    d = ds._run(_grid_task, cells, args.workers, size=4)
    d.to_csv(OUT / "grid.csv", index=False)
    print(
        d.pivot_table(
            index=["physics", "vehicle", "tire", "depth_cm"],
            columns=["grade", "variant"],
            values="route_exceedance_rate",
        )
        .round(2)
        .to_string()
    )


# ---------------------------------------------------------------- paired pilot

PILOT_SEED = 20365
PER_CELL = 15
PILOT_COMBOS = {
    "v2": ("v2", "v2", "v2", "v2", "v2"),
    "low": ("v2", "v2", "v2", "v2", "trac-sens-low"),
    "high": ("v2", "v2", "v2", "v2", "trac-sens-high"),
    "socks": ("v2", "v2", "v2", "v2", "trac-sens-socks"),
    "exp": ("v3-exp1", "dyn-exp1", "ice-exp1", "snow-exp1", "v2"),
    "exp+low": ("v3-exp1", "dyn-exp1", "ice-exp1", "snow-exp1", "trac-sens-low"),
    "exp+high": ("v3-exp1", "dyn-exp1", "ice-exp1", "snow-exp1", "trac-sens-high"),
}
PAIRS = {"low": "v2", "high": "v2", "socks": "v2", "exp+low": "exp", "exp+high": "exp"}
TAGS = st.NAMES
EXTRA = ("route_coverage_ratio", "route_evaluable_sample_count", "route_unknown_sample_count")
_STATE = {}


def snowy_strata():
    m = pd.read_csv(
        ls.DATA / "metadata.csv",
        usecols=["scenario_id", "split", "maintenance", "vehicle_type", "drivetrain"]
        + ["tire_type", "traction_device", "stop_positions", "surface_condition"],
        index_col=0,
    )
    m = m[m.split.isin(["train", "validation"])]
    f = pd.read_csv(
        ls.DATA / "features.csv",
        usecols=["scenario_id", "estimated_snow_depth_cm", "snow_covered_stop_count"],
        index_col=0,
    )
    m = m.join(f, how="inner")
    tokens = m.surface_condition.fillna("").str.split("|").map(set)
    mixed = tokens.map(lambda t: bool(t & {"mixed", "slush"}))
    fresh = tokens.map(lambda t: "fresh_snow" in t) & ~mixed
    m["surface"] = np.select([fresh, mixed], ["fresh", "mixed"], "other")
    m = m[(m.surface != "other") & (m.estimated_snow_depth_cm >= 1)].copy()
    m["device"] = m.traction_device.fillna("none")
    m["cell"] = np.where(
        m.device == "none", m.surface + "|" + m.tire_type, m.surface + "|" + m.device
    )
    return m


def _load():
    _STATE["plan"] = pickle.loads(ls.PLAN.read_bytes())
    base = json.loads(ls.CONFIG.read_text())
    exp = st.load_config(CONFIG)
    _STATE["cfg"] = {"production": base} | {
        k: exp | dict(zip(TAGS, v, strict=True)) for k, v in PILOT_COMBOS.items()
    }


def canonical(out):
    meta = {k: v for k, v in out["metadata"].items() if k not in TAGS}
    diag = {k: v for k, v in out["diagnostics"].items() if k != "runtime_s"}
    return json.dumps(out | {"metadata": meta, "diagnostics": diag}, sort_keys=True, default=repr)


def _pilot_task(ids):
    (by_id, roads), cfgs = _STATE["plan"], _STATE["cfg"]
    rows = []
    for i in ids:
        row = by_id[i]
        road = roads[row["road_id"]]
        prod = run_one(cfgs["production"], row, road)
        rec = dict(scenario_id=i)
        feats = json.dumps(prod["features"], sort_keys=True, default=repr)
        for k in PILOT_COMBOS:
            out = st.run_one(cfgs[k], row, road)
            if k == "v2":
                rec["v2_identical_to_production"] = canonical(prod) == canonical(out)
                v2 = canonical(out)
            if k == "socks":
                rec["socks_identical_to_v2"] = canonical(out) == v2
            rec[f"{k}_features_identical"] = (
                json.dumps(out["features"], sort_keys=True, default=repr) == feats
            )
            rec[f"{k}_quality"] = out["metadata"]["quality"]
            rec |= {f"{k}_{t}": out["targets"][t] for t in TARGETS}
            rec |= {f"{k}_{t}": out["diagnostics"][t] for t in EXTRA}
        rows.append(rec)
    return rows


def pilot(args):
    OUT.mkdir(parents=True, exist_ok=True)
    by_id, _ = pickle.loads(ls.PLAN.read_bytes())
    d = snowy_strata()
    d = d[d.index.isin(by_id)]
    rng = np.random.default_rng(PILOT_SEED)
    picked = []
    for key, g in d.groupby("cell"):
        take = rng.choice(np.array(sorted(g.index)), min(PER_CELL, len(g)), replace=False)
        picked.append(d.loc[sorted(take)].assign(weight=len(g) / len(take)))
        print(key, len(g))
    s = pd.concat(picked)
    s.drop(columns=["split", "stop_positions"]).to_csv(OUT / "pilot_sample.csv")
    ids = list(s.index)
    chunks = [ids[k : k + 4] for k in range(0, len(ids), 4)]
    rows = []
    with ProcessPoolExecutor(args.workers, initializer=_load) as pool:
        for part in pool.map(_pilot_task, chunks):
            rows += part
            print(len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "pilot_runs.csv", index=False)


def report(_):
    s = pd.read_csv(OUT / "pilot_sample.csv", index_col=0)
    r = pd.read_csv(OUT / "pilot_runs.csv", index_col=0).join(s).copy()
    stored = pd.concat(
        pd.read_csv(ls.DATA / f"labels_{k}.csv", index_col=0) for k in ("train", "validation")
    ).loc[r.index]
    diffs = {}
    for k in TARGETS:
        a, b = r[f"v2_{k}"].to_numpy(float), stored[k].to_numpy(float)
        if (np.isnan(a) ^ np.isnan(b)).any():
            diffs[k] = float("inf")
        else:
            diffs[k] = float(np.nanmax(np.abs(np.where(np.isnan(a), 0, a - b)), initial=0))
    socks = r.device == "snow_socks"
    out = dict(
        routes=len(r),
        cells=r.cell.value_counts().sort_index().to_dict(),
        v2_identical_to_production=int(r.v2_identical_to_production.sum()),
        socks_identical_to_v2_on_non_sock_routes=int(r.socks_identical_to_v2[~socks].sum()),
        non_sock_routes=int((~socks).sum()),
        max_abs_diff_v2_vs_stored_labels=diffs,
        features_identical={k: int(r[f"{k}_features_identical"].sum()) for k in PILOT_COMBOS},
        quality={k: r[f"{k}_quality"].value_counts().to_dict() for k in PILOT_COMBOS},
        pairs={},
    )
    groups = []
    for exp, base in PAIRS.items():
        both = r[
            r[f"{exp}_route_exceedance_rate"].notna() & r[f"{base}_route_exceedance_rate"].notna()
        ]
        if exp == "socks":
            both = both[both.device == "snow_socks"]
        w = both.weight / both.weight.sum()
        dl = both[f"{exp}_{ls.PRIMARY}"] - both[f"{base}_{ls.PRIMARY}"]
        out["pairs"][f"{exp} vs {base}"] = dict(
            routes=len(both),
            quality_transitions=ds._transitions(both, base, exp),
            weighted_base_route=float((w * both[f"{base}_{ls.PRIMARY}"]).sum()),
            weighted_mean_route_change=float((w * dl).sum()),
            weighted_mean_abs_route_change=float((w * dl.abs()).sum()),
            share_up=float(w[dl > 1e-12].sum()),
            share_down=float(w[dl < -1e-12].sum()),
            mean_change_by_rate={
                k: float((w * (both[f"{exp}_{k}"] - both[f"{base}_{k}"])).fillna(0).sum())
                for k in RATES.values()
            },
        )
        both = both.assign(delta=dl, hill=both[f"{exp}_hill_start_exceedance_rate"]
                           - both[f"{base}_hill_start_exceedance_rate"])  # fmt: skip
        for keys in (["surface"], ["cell"], ["drivetrain"]):
            g = both.groupby(keys).agg(
                routes=("delta", "size"),
                base_route=(f"{base}_{ls.PRIMARY}", "mean"),
                mean_route=("delta", "mean"),
                mean_abs=("delta", lambda x: x.abs().mean()),
                share_up=("delta", lambda x: (x > 1e-12).mean()),
                mean_hill_start=("hill", "mean"),
            )
            groups.append(g.reset_index().assign(pair=f"{exp} vs {base}", by="+".join(keys)))
    (OUT / "pilot_summary.json").write_text(json.dumps(out, indent=2))
    pd.concat(groups).to_csv(OUT / "pilot_by_group.csv", index=False)
    print(json.dumps(out, indent=2))
    print(pd.concat(groups).round(3).to_string())


# ---------------------------------------------------------------- plots

INK, MUTED, SLOTS = ls.INK, ls.MUTED, ls.SLOTS
METRIC_COLOR = {"gross_peak": 0, "net_peak": 1, "slip_avg": 2, "high_slip": 3, "implied": 4}


def plots(_):
    e = pd.read_csv(OUT / "evidence.csv")
    reg = pd.read_csv(OUT / "registry_vs_evidence.csv").set_index(["condition", "tire"])
    fig, ax = plt.subplots(figsize=(9, 6.2))
    labels = []
    for i, row in e.iterrows():
        c = SLOTS[METRIC_COLOR[row.metric]]
        ax.plot([row.low, max(row.high, row.low + 0.004)], [i, i], color=c, lw=5,
                solid_capstyle="round")  # fmt: skip
        labels.append(f"{row.id} {row.surface.replace('_', ' ')}, {row.tyre.replace('_', '-')}")
    for j, (cond, tire) in enumerate(product(MATCH, ("all_season", "winter"))):
        b, y = reg.loc[(cond, tire)], len(e) + j + 0.5
        ax.plot([b.registry_lower, b.registry_upper], [y, y], color=MUTED, lw=2)
        ax.plot(b.registry_central, y, "|", color=INK, ms=10)
        labels.append(f"registry {cond.replace('_', ' ')}, {tire.replace('_', '-')}")
    ax.set_yticks([*range(len(e)), *(len(e) + j + 0.5 for j in range(4))], labels, fontsize=7)
    ax.set_xlim(0, 0.6)
    ax.set_xlabel("driving traction / normal force", fontsize=8)
    ax.set_title("Measured snow traction by surface and metric, and the registry bands", fontsize=9)
    for m, k in METRIC_COLOR.items():
        ax.plot([], [], color=SLOTS[k], lw=5, label=m.replace("_", " "))
    ax.plot([], [], color=MUTED, lw=2, label="registry band, central tick")
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    ls._style(ax, "x")
    _save(fig, "evidence.png")

    rat = pd.read_csv(OUT / "ratios.csv")
    fig, ax = plt.subplots(figsize=(7, 3.4))
    names = list(dict.fromkeys(rat.ratio))
    for i, n in enumerate(names):
        y = rat[rat.ratio == n]
        ax.plot([y.evidence_low.iloc[0], y.evidence_high.iloc[0]], [i, i], color=MUTED, lw=6,
                alpha=0.5, solid_capstyle="round")  # fmt: skip
        for k, cond in enumerate(MATCH):
            v = y[y.condition == cond].registry.iloc[0]
            ax.plot(v, i + 0.15 * (k - 0.5), "o", color=SLOTS[k], ms=6)
    for k, cond in enumerate(MATCH):
        ax.plot([], [], "o", color=SLOTS[k], label=f"registry {cond}")
    ax.plot([], [], color=MUTED, lw=6, alpha=0.5, label="measured range")
    ax.set_yticks(range(len(names)), names, fontsize=7)
    ax.set_xlabel("traction ratio", fontsize=8)
    ax.set_title("Tyre and device traction ratios: registry against measurements", fontsize=9)
    ax.legend(frameon=False, fontsize=7, loc="upper left")
    ls._style(ax, "x")
    _save(fig, "ratios.png")

    sc = pd.read_csv(OUT / "scenarios.csv")
    fig, axes = plt.subplots(1, 3, figsize=(12, 4), sharey=True)
    for ax, (kind, dt) in zip(axes, (("sedan", "fwd"), ("crossover", "awd"), ("pickup", "rwd")),
                              strict=True):  # fmt: skip
        for k, tire in enumerate(("all_season", "winter", "all_season+chains")):
            y = sc[(sc.vehicle == kind) & (sc.tire == tire) & (sc.snow == "light")]
            y = y[y.drag_supported]
            ctr = y[y.traction == "v2 central"].set_index("depth_cm").exp_restart_pct
            lo = y[y.traction == "trac-sens-low"].set_index("depth_cm").exp_restart_pct
            hi = y[y.traction == "trac-sens-high"].set_index("depth_cm").exp_restart_pct
            ax.fill_between(ctr.index, lo.reindex(ctr.index).fillna(0), hi.reindex(ctr.index),
                            color=SLOTS[k], alpha=0.15, lw=0)  # fmt: skip
            ax.plot(ctr.index, ctr.fillna(0), color=SLOTS[k], lw=2, label=tire)
            v2 = y[y.traction == "v2 central"].set_index("depth_cm").v2_grade_pct
            ax.plot(v2.index, v2.clip(lower=0), color=SLOTS[k], lw=1, ls="--")
        ax.set_title(f"{kind} {dt.upper()}: hill-start grade, light fresh snow", fontsize=9)
        ax.set_xlabel("fresh snow depth (cm)", fontsize=8)
        ls._style(ax, "y")
    axes[0].set_ylabel("steepest restart grade (%)", fontsize=8)
    axes[0].plot([], [], color=MUTED, lw=2, label="dyn-exp1 + snow-exp1, central")
    axes[0].plot([], [], color=MUTED, ls="--", label="v2 physics, central")
    axes[0].fill_between([], [], [], color=MUTED, alpha=0.2, label="trac-sens-low to -high")
    axes[0].legend(frameon=False, fontsize=7)
    _save(fig, "restart_grades.png")

    ind = pd.read_csv(OUT / "independent.csv")
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    for i, row in ind.iterrows():
        hi = min(row.implied_high, 0.8)
        reused = row.reuse.startswith("REUSED")
        c = SLOTS[1] if reused else SLOTS[0]
        if hi - row.implied_low < 0.006:
            ax.plot(row.implied_low, i, "D", color=c, ms=6)
        else:
            ax.plot([row.implied_low, hi], [i, i], color=c, lw=5, solid_capstyle="round")
        ax.plot([row.registry_lower, row.registry_upper], [i - 0.25] * 2, color=MUTED, lw=1.5)
        ax.plot(row.registry_central, i - 0.25, "|", color=INK, ms=8)
    ax.set_yticks(range(len(ind)), ind.case, fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(0, 0.8)
    ax.set_xlabel("driving traction / normal force", fontsize=8)
    ax.set_title("Model-implied traction from vehicle outcomes against the registry band",
                 fontsize=9)  # fmt: skip
    ax.plot([], [], color=SLOTS[0], lw=5, label="independent outcome (implied interval)")
    ax.plot([], [], color=SLOTS[1], lw=5, label="reused calibration evidence")
    ax.plot([], [], color=MUTED, lw=1.5, label="registry band, central tick")
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    ls._style(ax, "x")
    _save(fig, "independent.png")

    d = pd.read_csv(OUT / "density.csv")
    fig, ax = plt.subplots(figsize=(6.5, 4))
    for k, ((kind, tire), y) in enumerate(d.groupby(["vehicle", "tire"])):
        ax.plot(
            y.depth_cm, y.density_effect, color=SLOTS[k], lw=2, label=f"{kind}, {tire}: density"
        )
        ax.plot(y.depth_cm, y.sens_effect, color=SLOTS[k], lw=1.2, ls="--")
    ax.plot([], [], color=MUTED, ls="--", label="traction sens-low to -high")
    ax.set_xlabel("fresh snow depth (cm)", fontsize=8)
    ax.set_ylabel("restart grade change (percentage points)", fontsize=8)
    ax.set_title("Density 100 -> 250 kg/m3 against traction uncertainty (dyn-exp1)", fontsize=9)
    ax.legend(frameon=False, fontsize=6.5)
    ls._style(ax, "y")
    _save(fig, "density.png")

    g = pd.read_csv(OUT / "pilot_by_group.csv")
    g = g[g.by == "surface"]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    pairs = list(dict.fromkeys(g.pair))
    for k, surf in enumerate(("fresh", "mixed")):
        y = g[g.surface == surf].set_index("pair").reindex(pairs)
        ax.barh(np.arange(len(pairs)) + 0.2 * (2 * k - 1), y.mean_route, height=0.38,
                color=SLOTS[k], label=f"{surf} routes")  # fmt: skip
    ax.axvline(0, color=MUTED, lw=1)
    ax.set_yticks(range(len(pairs)), pairs, fontsize=7)
    ax.invert_yaxis()
    ax.set_xlabel("mean change in route exceedance rate (unweighted, sampled routes)", fontsize=8)
    ax.set_title("Paired pilot on snowy 50k train/validation routes", fontsize=9)
    ax.legend(frameon=False, fontsize=7)
    ls._style(ax, "x")
    _save(fig, "pilot.png")


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / name, dpi=160)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    steps = ["evidence", "scenarios", "independent", "density", "grid", "pilot", "report", "plots"]
    p.add_argument("step", choices=steps)
    p.add_argument("--workers", type=int, default=7)
    a = p.parse_args()
    globals()[a.step](a)


if __name__ == "__main__":
    main()
