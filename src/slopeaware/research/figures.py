"""Plot style shared by the research figures."""

import matplotlib.pyplot as plt

INK, GRID, MUTED = "#1f2328", "#d0d7de", "#8c959f"
SLOTS = ["#2a7fde", "#ef6c2e", "#1aa37a", "#8a63d2", "#d1408f", "#8c6d1f", "#4c566a"]


def style(ax, grid="both"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


def save(fig, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
