"""Figures for the Ulsan study, drawn directly from the aggregate tables."""

from pathlib import Path

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from .results import OUTCOMES, PROGRAMS

LABELS = {
    "expansion": "R&D increase",
    "nonexpansion": "R&D flat or lower",
    "regional": "Regional award",
    "reported": "Reported hires",
}
PROGRAM_LABELS = {"national": "National R&D grants", "regional": "Regional digital programs"}


def flow_figure(flows: pd.DataFrame) -> Figure:
    """Segment widths are percentages, labels are counts. Samples need not be disjoint."""
    fig = Figure(figsize=(10.4, 3.25), layout="constrained")
    ax = fig.subplots()
    y = np.arange(len(flows))
    left = np.zeros(len(flows))
    colors = ["C0", "0.82", "C1"]
    for field, color in zip(OUTCOMES, colors, strict=True):
        values = flows[field].to_numpy()
        width = 100 * values / flows.n_obs.to_numpy()
        bars = ax.barh(
            y,
            width,
            left=left,
            height=0.63,
            label=field.capitalize(),
            color=color,
            edgecolor="white",
            linewidth=1.1,
        )
        ax.bar_label(
            bars,
            labels=values.astype(str),
            label_type="center",
            fontsize=11,
            color="white" if field == "increased" else "black",
        )
        left += width
    ax.set_yticks(
        y, [f"{LABELS[g]}  (n={n})" for g, n in zip(flows.index, flows.n_obs, strict=True)]
    )
    ax.set_xlim(0, 100)
    ax.set_ylim(len(y) - 0.45, -0.55)
    ax.xaxis.set_major_formatter(PercentFormatter(decimals=0))
    ax.tick_params(axis="y", length=0, pad=8)
    ax.spines[["right", "top"]].set_visible(False)
    ax.legend(ncol=3, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.01), borderaxespad=0)
    ax.text(1.04, 1.075, "No growth", transform=ax.transAxes, ha="left", va="center", fontsize=10.5)
    for j, row in enumerate(flows.itertuples()):
        ax.text(
            1.04,
            j,
            f"{row.no_growth_share:.1%}",
            transform=ax.get_yaxis_transform(),
            ha="left",
            va="center",
            fontsize=11,
        )
    ax.set_xlabel("Share of observations by change in year-end pension enrollment")
    return fig


def event_figure(events: pd.DataFrame) -> Figure:
    fig = Figure(figsize=(10.4, 4.05), layout="constrained")
    axes = fig.subplots(1, 2, sharey=True)
    for ax, key in zip(axes, PROGRAMS, strict=True):
        panel = events.loc[key]
        x = panel.index.to_numpy()
        b, low, high = panel[["estimate", "lower", "upper"]].to_numpy().T * 100
        mean = b[x < 0].mean()
        ax.axhline(0, linewidth=0.95, color="0.32")
        ax.axvline(-0.5, linestyle=":", color="0.5", linewidth=1)
        ax.plot(
            [-3.45, -0.5], [mean, mean], lw=1.7, color="C1", label=f"Pre-award mean  {mean:+.1f}"
        )
        ax.plot([-0.5, 2.45], [mean, mean], lw=1.7, color="C1", ls="--")
        ax.errorbar(
            x,
            b,
            yerr=np.stack([b - low, high - b]),
            fmt="o",
            color="C0",
            capsize=4,
            mew=1.35,
            ms=5.3,
            lw=1.55,
        )
        for time, estimate, top in zip(x, b, high, strict=True):
            ax.text(
                time,
                max(top, mean) + 0.75,
                f"{estimate:+.1f}",
                ha="center",
                va="bottom",
                fontsize=9.5,
            )
        ax.set_title(PROGRAM_LABELS[key], pad=11, fontsize=13)
        ax.set_xlim(-3.48, 2.48)
        ax.set_ylim(-10, 22)
        ax.set_yticks(np.arange(-10, 21, 5))
        ax.set_xticks(
            x,
            [
                f"{'Award' if time == 0 else f'{time:+d}'}\n{n}"
                for time, n in zip(x, panel.n_treated, strict=True)
            ],
        )
        ax.spines[["right", "top"]].set_visible(False)
        ax.legend(loc="upper right", frameon=False, fontsize=9)
    axes[0].set_ylabel("Employment growth gap (log points)")
    fig.supxlabel("Years from first award and number of recipients in each estimate", fontsize=10.5)
    return fig


def render(tables: dict[str, pd.DataFrame], output: Path) -> None:
    output.mkdir(exist_ok=True, parents=True)
    with mpl.rc_context({"font.family": "DejaVu Sans", "font.size": 10.5, "pdf.fonttype": 42}):
        for key, draw in [("flows", flow_figure), ("events", event_figure)]:
            fig = draw(tables[key])
            fig.savefig(output / f"{key}.png", dpi=180, facecolor="white")
            fig.savefig(output / f"{key}.pdf", metadata={"CreationDate": None}, facecolor="white")
