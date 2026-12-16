"""Figures for the Ulsan study, drawn directly from the aggregate tables."""

from pathlib import Path

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib import font_manager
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


_KO_GROUPS = {
    "expansion": "R&D 지출 증가 이듬해",
    "nonexpansion": "지출 유지·감소 이듬해",
    "regional": "지역사업 첫 지원 연도",
    "reported": "신규고용 실적 보고 연도",
}
_KO_PROGRAMS = {"national": "중앙 R&D 과제", "regional": "지역 디지털 지원사업"}


def flow_figure(flows: pd.DataFrame, *, korean: bool = False) -> Figure:
    """Segment widths are percentages, labels are counts. Samples need not be disjoint."""
    fig = Figure(figsize=(10.4, 3.85), layout="constrained")
    ax = fig.subplots()
    y = np.array([0.0, 1.0, 2.0, 3.45])
    left = np.zeros(len(flows))
    colors = ["C0", "0.82", "C1"]
    for field, color, label in zip(OUTCOMES, colors, ["증가", "동일", "감소"], strict=True):
        values = flows[field].to_numpy()
        width = 100 * values / flows.n_obs.to_numpy()
        bars = ax.barh(
            y,
            width,
            left=left,
            height=0.63,
            label=label if korean else field.capitalize(),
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
        y,
        [
            f"{_KO_GROUPS[g]}  ({n}건)" if korean else f"{LABELS[g]}  (n={n})"
            for g, n in zip(flows.index, flows.n_obs, strict=True)
        ],
    )
    ax.set_xlim(0, 100)
    ax.set_ylim(y[-1] + 0.55, -0.55)
    ax.axhline(2.73, linewidth=0.75, color="0.6", linestyle=":")
    ax.xaxis.set_major_formatter(PercentFormatter(decimals=0))
    ax.tick_params(axis="y", length=0, pad=8)
    ax.spines[["right", "top"]].set_visible(False)
    ax.legend(ncol=3, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.01), borderaxespad=0)
    ax.text(
        1.04,
        1.075,
        "동일·감소 비율" if korean else "No growth",
        transform=ax.transAxes,
        ha="left",
        va="center",
        fontsize=10.5,
    )
    for j, row in enumerate(flows.itertuples()):
        ax.text(
            1.04,
            y[j],
            f"{row.no_growth_share:.1%}",
            transform=ax.get_yaxis_transform(),
            ha="left",
            va="center",
            fontsize=11,
        )
    ax.set_xlabel(
        "전년 말 대비 국민연금 가입자 수 변화  (막대 안 숫자는 관측 건수)"
        if korean
        else "Share of observations by change in year-end pension enrollment"
    )
    return fig


def event_figure(events: pd.DataFrame, *, korean: bool = False) -> Figure:
    fig = Figure(figsize=(10.4, 4.45), layout="constrained")
    axes = fig.subplots(1, 2, sharey=True)
    for ax, key in zip(axes, PROGRAMS, strict=True):
        panel = events.loc[key]
        x = panel.index.to_numpy()
        b, low, high = panel[["estimate", "lower", "upper"]].to_numpy().T * 100
        mean = b[x < 0].mean()
        ax.axhline(0, linewidth=0.95, color="0.32")
        ax.axvline(-0.5, linestyle=":", color="0.5", linewidth=1)
        ax.plot(
            [-3.45, -0.5],
            [mean, mean],
            lw=1.7,
            color="C1",
            label=f"지원 전 평균  {mean:+.1f}" if korean else f"Pre-award mean  {mean:+.1f}",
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
        ax.set_title(_KO_PROGRAMS[key] if korean else PROGRAM_LABELS[key], pad=11, fontsize=13)
        ax.set_xlim(-3.48, 2.48)
        ax.set_ylim(-10, 22)
        ax.set_yticks(np.arange(-10, 21, 5))
        zero = "첫 지원" if korean else "Award"
        ax.set_xticks(
            x,
            [
                f"{zero if time == 0 else f'{time:+d}'}\n{n}"
                for time, n in zip(x, panel.n_treated, strict=True)
            ],
        )
        ax.spines[["right", "top"]].set_visible(False)
        ax.legend(loc="upper right", frameon=False, fontsize=9)
    axes[0].set_ylabel(
        "고용증가율 격차 (로그포인트)" if korean else "Employment growth gap (log points)"
    )
    fig.supxlabel(
        "첫 지원 연도를 기준으로 한 경과 연수와 시점별 수혜 기업 수 (개사)"
        if korean
        else "Years from first award and number of recipients in each estimate",
        fontsize=10.5,
    )
    return fig


def render(tables: dict[str, pd.DataFrame], output: Path) -> None:
    output.mkdir(exist_ok=True, parents=True)
    installed = {font.name for font in font_manager.fontManager.ttflist}
    family = next(
        (
            f
            for f in [
                "Noto Sans KR",
                "Noto Sans CJK KR",
                "Malgun Gothic",
                "AppleGothic",
                "NanumGothic",
            ]
            if f in installed
        ),
        None,
    )
    with mpl.rc_context(
        {
            "font.family": family or "DejaVu Sans",
            "font.size": 11,
            "pdf.fonttype": 42,
            "axes.unicode_minus": family != "NanumGothic",
        }
    ):
        for key, draw in [("flows", flow_figure), ("events", event_figure)]:
            fig = draw(tables[key], korean=bool(family))
            fig.savefig(output / f"{key}.png", dpi=180, facecolor="white")
            fig.savefig(output / f"{key}.pdf", metadata={"CreationDate": None}, facecolor="white")
