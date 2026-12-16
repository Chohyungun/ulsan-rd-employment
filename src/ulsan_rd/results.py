"""Read the published cells, verify accounting identities and derive the contrasts."""

from pathlib import Path

import numpy as np
import pandas as pd

PROGRAMS = ("national", "regional")
GROUPS = ("expansion", "nonexpansion", "regional", "reported")
OUTCOMES = ("increased", "unchanged", "decreased")
MODELS = ("survey_continuous", "pension_continuous", "pension_binary")
BASELINES = ("pre_mean", "previous", "trend")


def _indexed(folder: Path, name: str, keys: str | list[str], expected) -> pd.DataFrame:
    frame = pd.read_csv(folder / f"{name}.csv").set_index(keys)
    if not frame.index.is_unique or set(frame.index) != set(expected):
        raise ValueError(f"{name}: unexpected or missing rows")
    return frame.reindex(expected)


def _counts(frame: pd.DataFrame, columns, minimum: int = 0) -> None:
    numbers = frame[list(columns)].to_numpy(dtype=float)
    if not np.isfinite(numbers).all() or (numbers < minimum).any() or (numbers % 1).any():
        raise ValueError(f"Invalid counts in {list(columns)}")


def _check_intervals(frame: pd.DataFrame) -> None:
    limits = frame[["lower", "estimate", "upper"]].to_numpy(dtype=float)
    if not np.isfinite(limits).all() or (np.diff(limits, axis=1) < 0).any():
        raise ValueError("Each estimate must lie within its confidence interval")


def award_contrasts(years: pd.Series) -> pd.Series:
    """Project the three pre-award gaps to event time zero under each baseline."""
    early, middle, late, award = years.loc[[-3, -2, -1, 0]]
    mean = (early + middle + late) / 3
    # The fitted slope is (late - early) / 2. The mean is centered at t = -2.
    return pd.Series(
        {"pre_mean": award - mean, "previous": award - late, "trend": award - mean - (late - early)}
    )


def load_results(folder: Path) -> dict[str, pd.DataFrame]:
    """Return data ready to plot. Inputs use raw log units, including the interval ends."""
    panel = _indexed(folder, "panel", "model", MODELS)
    events = _indexed(
        folder,
        "events",
        ["program", "event_time"],
        pd.MultiIndex.from_product([PROGRAMS, range(-3, 3)], names=["program", "event_time"]),
    )
    contrasts = _indexed(
        folder,
        "contrasts",
        ["program", "baseline"],
        pd.MultiIndex.from_product([PROGRAMS, BASELINES], names=["program", "baseline"]),
    )
    flows = _indexed(folder, "flows", "group", GROUPS)
    investment = _indexed(folder, "investment", "group", GROUPS[:2])
    _counts(investment, ["n_firms", "n_obs", "with_entry", "grew", "entry_and_growth"])
    for group, row in investment.iterrows():
        if not (
            0 < row.n_firms <= row.n_obs
            and row.with_entry == flows.at[group, "n_obs"] <= row.n_obs
            and row.entry_and_growth == flows.at[group, "increased"] <= row.grew
            and row.grew - row.entry_and_growth <= row.n_obs - row.with_entry
        ):
            raise ValueError("Inconsistent counts across investment and flow tables")
    if (
        not panel.loc[["pension_binary", "pension_continuous"], "n_obs"]
        .eq(investment.n_obs.sum())
        .all()
    ):
        raise ValueError("Investment groups do not cover the linked panel")
    totals = _indexed(folder, "totals", "group", ("expansion", "regional", "reported"))
    reports = pd.read_csv(folder / "reports.csv")
    if len(reports) != 1:
        raise ValueError("Expected a single summary of program reports")
    for frame in (panel, events, contrasts):
        _check_intervals(frame)
    _counts(panel, ["n_firms", "n_obs"], 1)
    _counts(events, ["n_treated"], 1)
    _counts(flows, OUTCOMES)
    _counts(flows, ["n_obs"], 1)
    _counts(totals, ["n_obs", "count"], 1)
    _counts(reports, ["n_firms", "n_obs", "reported_hires", "reported_in_decrease"])
    if (panel.n_firms > panel.n_obs).any():
        raise ValueError("More firms than observations")
    if not flows[list(OUTCOMES)].sum(axis=1).eq(flows.n_obs).all():
        raise ValueError("Employment counts do not sum to their denominators")
    flows["no_growth"] = flows.unchanged + flows.decreased
    flows["no_growth_share"] = flows.no_growth / flows.n_obs
    r = reports.iloc[0]
    if not (
        totals.count_basis.tolist() == ["acquisitions", "acquisitions", "reported_hires"]
        and totals.loc["expansion", "n_obs"] == flows.loc["expansion", "no_growth"]
        and totals.loc["regional", "n_obs"] >= flows.loc["regional", "n_obs"]
        and totals.loc["reported", "n_obs"] == flows.loc["reported", "n_obs"] == r.n_obs
        and r.n_firms <= r.n_obs <= r.reported_hires
        and r.reported_in_decrease <= r.reported_hires == totals.loc["reported", "count"]
    ):
        raise ValueError("Inconsistent samples across the flow, total and report tables")
    for program in PROGRAMS:
        calculated = award_contrasts(events.loc[program, "estimate"])
        # Published log estimates are rounded independently to six decimal places.
        if not np.allclose(calculated, contrasts.loc[program, "estimate"], atol=2e-6, rtol=0):
            raise ValueError(f"{program}: annual estimates do not reconcile with award contrasts")
    return dict(
        panel=panel,
        events=events,
        contrasts=contrasts,
        flows=flows,
        totals=totals,
        reports=reports,
        investment=investment,
    )


def findings(tables: dict[str, pd.DataFrame]) -> str:
    panel = tables["panel"].loc["survey_continuous"]
    lines = [
        f"Survey: {int(panel.n_firms)} firms, {int(panel.n_obs)} firm-years",
        f"R&D coefficient {panel.estimate:+.4f}, 95% CI [{panel.lower:+.4f}, {panel.upper:+.4f}]",
    ]
    for group, row in tables["investment"].iterrows():
        lines.append(
            f"{group}: enrollment increased in {row.grew}/{row.n_obs} ({row.grew / row.n_obs:.1%})"
        )
    for program in PROGRAMS:
        a = tables["events"].loc[program, "estimate"] * 100
        gap = tables["contrasts"].loc[(program, "pre_mean")] * 100
        lines.append(
            f"{program}: pre {a.loc[-3:-1].mean():+.1f}, award {a.loc[0]:+.1f}, "
            f"change {gap.estimate:+.1f} [{gap.lower:+.1f}, {gap.upper:+.1f}] log points"
        )
    for group, row in tables["flows"].iterrows():
        lines.append(
            f"{group}: no growth in {int(row.no_growth)}/{int(row.n_obs)} ({row.no_growth_share:.1%})"
        )
    report = tables["reports"].iloc[0]
    lines.append(
        f"Reported hires in declining firms: {report.reported_in_decrease}/{report.reported_hires} "
        f"({report.reported_in_decrease / report.reported_hires:.1%})"
    )
    return "\n".join(lines)
