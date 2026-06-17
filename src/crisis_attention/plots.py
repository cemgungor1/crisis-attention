"""Figures for the paper (CLAUDE.md §6 ``plots.py``).

Single responsibility: render the four paper figures from the master table and
cached coverage series, saving each as 300-dpi PNG and PDF to ``outputs/figures``.
A clean, consistent, chartjunk-free style; axes labelled in days.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from crisis_attention.decay import LN2, _continuous_daily, _exp_model, analyze_decay
from crisis_attention.halflife_config import FIGURES_DIR
from crisis_attention.mediacloud_fetch import load_cached

plt.rcParams.update({
    "figure.dpi": 110,
    "savefig.dpi": 300,
    "font.size": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.25,
})

DISASTER_COLOR = "#1f77b4"
CONFLICT_COLOR = "#d62728"


def _save(fig, name: str) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES_DIR / f"{name}.png", bbox_inches="tight")
    fig.savefig(FIGURES_DIR / f"{name}.pdf", bbox_inches="tight")
    plt.close(fig)


def fig1_example_decays(master: pd.DataFrame, name: str = "fig1_example_decays") -> None:
    """2 disasters + 2 conflicts: raw points + fitted exponential + half-life."""
    disasters = master[master["type"] == "disaster"].sort_values(
        "peak_value", ascending=False
    )["id"].head(2).tolist()
    conflicts = master[master["type"] == "conflict"].sort_values(
        "peak_value", ascending=False
    )["id"].head(2).tolist()
    chosen = disasters + conflicts

    fig, axes = plt.subplots(2, 2, figsize=(10, 7), sharex=False)
    for ax, crisis_id in zip(axes.ravel(), chosen):
        frame = load_cached(crisis_id, "overall")
        meta = master[master["id"] == crisis_id].iloc[0]
        if frame is None or frame.empty:
            ax.set_title(f"{meta['name']} (no data)")
            continue
        daily = _continuous_daily(frame, "count")
        values = daily["count"].to_numpy(dtype=float)
        res = analyze_decay(frame, value_col="count")
        peak_idx = res.peak_day_index or 0
        t = np.arange(peak_idx, len(values)) - peak_idx

        color = DISASTER_COLOR if meta["type"] == "disaster" else CONFLICT_COLOR
        ax.scatter(t, values[peak_idx:], s=12, color=color, alpha=0.6, label="stories/day")
        if res.fit_ok and np.isfinite(res.decay_lambda):
            v0 = values[peak_idx]
            ax.plot(t, _exp_model(t, v0, res.decay_lambda), color="black", lw=1.8,
                    label=f"fit (HL={res.half_life_fit:.1f}d, R²={res.r2:.2f})")
            ax.axvline(res.half_life_fit, color="gray", ls="--", lw=1)
        elif np.isfinite(res.half_life_emp):
            ax.axvline(res.half_life_emp, color="gray", ls="--", lw=1,
                       label=f"empirical HL={res.half_life_emp:.0f}d")
        ax.set_title(meta["name"], fontsize=10)
        ax.set_xlabel("days after coverage peak")
        ax.set_ylabel("stories / day")
        ax.legend(fontsize=8)
    fig.suptitle("Post-peak attention decay: disasters (blue) vs conflicts (red)")
    fig.tight_layout()
    _save(fig, name)


def fig2_halflife_by_type(master: pd.DataFrame, name: str = "fig2_halflife_by_type") -> None:
    """Box + strip of half-life by crisis type."""
    valid = master.dropna(subset=["half_life_best"])
    groups = [
        valid.loc[valid["type"] == "disaster", "half_life_best"].to_numpy(),
        valid.loc[valid["type"] == "conflict", "half_life_best"].to_numpy(),
    ]
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.boxplot(groups, tick_labels=["disaster", "conflict"], widths=0.5,
               showfliers=False)
    for i, (data, color) in enumerate(zip(groups, [DISASTER_COLOR, CONFLICT_COLOR]), start=1):
        jitter = np.random.default_rng(0).normal(0, 0.05, size=len(data))
        ax.scatter(np.full(len(data), i) + jitter, data, color=color, alpha=0.7, s=30, zorder=3)
    ax.set_yscale("log")
    ax.set_ylabel("attention half-life (days, log scale)")
    ax.set_title("Attention half-life by crisis type")
    fig.tight_layout()
    _save(fig, name)


def fig3_western_vs_nonwestern(master: pd.DataFrame, name: str = "fig3_western_vs_nonwestern") -> None:
    """Paired slope chart: one line per crisis, Western -> non-Western half-life."""
    paired = master.dropna(subset=["half_life_best_w", "half_life_best_nw"]).copy()
    fig, ax = plt.subplots(figsize=(8, 6))
    for _, row in paired.iterrows():
        color = DISASTER_COLOR if row["type"] == "disaster" else CONFLICT_COLOR
        ax.plot([0, 1], [row["half_life_best_w"], row["half_life_best_nw"]],
                "-o", color=color, alpha=0.75, ms=5)
    # Label crises at the side where they are highest to reduce overlap; the log
    # scale spreads the dense low-half-life disaster cluster apart.
    ax.set_yscale("log")
    for _, row in paired.iterrows():
        color = DISASTER_COLOR if row["type"] == "disaster" else CONFLICT_COLOR
        if row["half_life_best_w"] >= row["half_life_best_nw"]:
            ax.annotate(row["name"], (0, row["half_life_best_w"]),
                        fontsize=7, ha="right", va="center", color=color,
                        xytext=(-6, 0), textcoords="offset points")
        else:
            ax.annotate(row["name"], (1, row["half_life_best_nw"]),
                        fontsize=7, ha="left", va="center", color=color,
                        xytext=(6, 0), textcoords="offset points")
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["Western outlets", "non-Western outlets"])
    ax.set_ylabel("attention half-life (days, log scale)")
    ax.set_title("Half-life by outlet origin (blue=disaster, red=conflict)")
    ax.set_xlim(-0.7, 1.7)
    fig.tight_layout()
    _save(fig, name)


def fig4_severity_proximity(master: pd.DataFrame, name: str = "fig4_severity_proximity") -> None:
    """Half-life vs log severity and vs log proximity, coloured by type."""
    fig, axes = plt.subplots(1, 2, figsize=(11, 5))
    colors = master["type"].map({"disaster": DISASTER_COLOR, "conflict": CONFLICT_COLOR})

    sev = master.dropna(subset=["log_severity", "half_life_best"])
    axes[0].scatter(sev["log_severity"], sev["half_life_best"],
                    c=sev["type"].map({"disaster": DISASTER_COLOR, "conflict": CONFLICT_COLOR}),
                    s=40, alpha=0.8)
    axes[0].set_xlabel("log10(deaths)")
    axes[0].set_ylabel("attention half-life (days)")
    axes[0].set_title("Half-life vs severity")

    prox = master.dropna(subset=["log_proximity", "half_life_best"])
    axes[1].scatter(prox["log_proximity"], prox["half_life_best"],
                    c=prox["type"].map({"disaster": DISASTER_COLOR, "conflict": CONFLICT_COLOR}),
                    s=40, alpha=0.8)
    axes[1].set_xlabel("log10(km to Western Europe)")
    axes[1].set_ylabel("attention half-life (days)")
    axes[1].set_title("Half-life vs proximity")

    handles = [
        plt.Line2D([], [], marker="o", ls="", color=DISASTER_COLOR, label="disaster"),
        plt.Line2D([], [], marker="o", ls="", color=CONFLICT_COLOR, label="conflict"),
    ]
    axes[1].legend(handles=handles, fontsize=8)
    fig.tight_layout()
    _save(fig, name)


def make_all_figures(master: pd.DataFrame) -> list[str]:
    """Render every paper figure; return the figure base names written."""
    fig1_example_decays(master)
    fig2_halflife_by_type(master)
    fig3_western_vs_nonwestern(master)
    fig4_severity_proximity(master)
    return [
        "fig1_example_decays",
        "fig2_halflife_by_type",
        "fig3_western_vs_nonwestern",
        "fig4_severity_proximity",
    ]
