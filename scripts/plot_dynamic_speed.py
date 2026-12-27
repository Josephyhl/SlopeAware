"""Phase 10C.2.3 figures from the controlled experiments and the readiness pilot.

python scripts/plot_dynamic_speed.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from slopeaware.terrain.curvature import aligned_intervals  # noqa: E402
from slopeaware.vehicle.forces import G  # noqa: E402
from slopeaware.vehicle.speed_profile import DRIVERS, road_profile  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from dynamic_speed_experiments import SYNTHETIC  # noqa: E402

FIG = ROOT / "docs/figures/dynamic_speed"
INK, MUTED, ACCENT = "#123B68", "#94A3B8", "#0F766E"


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#E2E8F0", lw=0.8)


def profiles():
    fig, axes = plt.subplots(2, 2, figsize=(9, 5.4), sharex="col")
    for col, name in enumerate(("urban_junction", "private_driveway")):
        g, p, surface = SYNTHETIC[name]()
        stops = surface.stop_locations_m or ()
        ax, low = axes[0, col], axes[1, col]
        ax.axhline(30, color=MUTED, ls="--", lw=1.2, label="Requested cruise (constant mode)")
        for driver, color in (("cautious", "#64748B"), ("typical", ACCENT), ("assertive", INK)):
            prof = road_profile(g, p, stops, 30 / 3.6, DRIVERS[driver])
            mid = (prof.edges_m[:-1] + prof.edges_m[1:]) / 2
            k = np.abs(aligned_intervals(g, p, prof.edges_m)[1])
            ax.plot(prof.edges_m, prof.edge_mps * 3.6, color=color, lw=1.6, label=driver.title())
            low.plot(mid, prof.speed_mps**2 * k / G, color=color, lw=1.4)
        low.plot(
            mid, (30 / 3.6) ** 2 * k / G, color=MUTED, ls="--", lw=1.2, label="Constant 30 km/h"
        )
        ax.set_title(name.replace("_", " ").capitalize(), fontsize=11, color=INK, loc="left")
        ax.set_ylabel("Speed (km/h)")
        low.set_ylabel("Lateral demand (g)")
        low.set_xlabel("Distance (m)")
        for a in (ax, low):
            style(a)
    axes[0, 0].legend(frameon=False, fontsize=8)
    axes[1, 0].legend(frameon=False, fontsize=8)
    fig.suptitle("Assumed speed profiles: geometry and stops only, no friction", fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "speed_profiles.png", dpi=150)


def experiments():
    runs = pd.read_csv(ROOT / "data/experiments/dynamic_speed/runs.csv")
    order = ["constant", "cautious", "typical", "assertive"]
    roads = sorted(runs.road.unique())
    rates = runs.groupby(["road", "mode"]).rate.mean().unstack()[order].loc[roads]
    fig, ax = plt.subplots(figsize=(9, 4))
    x = np.arange(len(roads))
    colors = [MUTED, "#64748B", ACCENT, INK]
    for i, (m, c) in enumerate(zip(order, colors)):
        ax.bar(x + (i - 1.5) * 0.2, rates[m], 0.2, color=c, label=m.title())
    for i, r in enumerate(roads):
        if rates.loc[r].isna().all():
            ax.text(i, 0.02, "no eligible\nrun", ha="center", fontsize=7, color="#64748B")
    ax.set_xticks(x, [r.replace("_", " ") for r in roads], rotation=30, ha="right", fontsize=8)
    ax.set_ylabel("Mean route exceedance rate (eligible runs)")
    ax.legend(frameon=False, fontsize=8, ncol=4)
    style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "experiment_rates.png", dpi=150)


def compatibility():
    pairs = pd.read_csv(ROOT / "data/experiments/dynamic_pilot/paired.csv").dropna(
        subset=["dynamic", "constant"]
    )
    fig, ax = plt.subplots(figsize=(4.6, 4.4))
    ax.plot([0, 1], [0, 1], color=MUTED, lw=1)
    ax.scatter(pairs.constant, pairs.dynamic, s=10, color=ACCENT, alpha=0.6)
    ax.set_xlabel("Constant-speed label")
    ax.set_ylabel("Dynamic-speed label (typical driver)")
    ax.set_title(f"Same configurations, n = {len(pairs)}", fontsize=10, color=INK, loc="left")
    style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "label_compatibility.png", dpi=150)


if __name__ == "__main__":
    FIG.mkdir(parents=True, exist_ok=True)
    profiles()
    experiments()
    compatibility()
