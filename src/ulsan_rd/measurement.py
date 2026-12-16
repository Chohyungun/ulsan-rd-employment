"""Sensitivity of joint R&D and employment classifications to source and timing."""

from itertools import combinations

import numpy as np
import pandas as pd

from .panel import _observations

_SPENDING = ["rd_prior", "rd_current"]
_STOCKS = ["employees", "employees_next", "pension", "pension_next"]
_JOINT = ["primary_survey", "primary_pension", "alternate_survey", "alternate_pension"]


def _classify(data: pd.DataFrame, threshold: float, jobs: int) -> pd.DataFrame:
    if not np.isfinite(threshold) or threshold < 0:
        raise ValueError("rd_threshold must be finite and nonnegative")
    if not np.isfinite(jobs) or jobs < 1 or jobs % 1:
        raise ValueError("min_jobs must be a positive integer")
    measures = [*_SPENDING, "rd_prior_alternate", *_STOCKS]
    frame = _observations(data, measures, industry=False).dropna()
    frame = frame.loc[frame[_STOCKS].gt(0).all(axis=1)]
    primary = frame.rd_current > (1 + threshold) * frame.rd_prior
    alternate = frame.rd_current > (1 + threshold) * frame.rd_prior_alternate
    survey = frame.employees_next - frame.employees >= jobs
    pension = frame.pension_next - frame.pension >= jobs
    return pd.DataFrame(
        {
            "unit": frame.unit,
            "primary": primary,
            "alternate": alternate,
            "survey": survey,
            "pension": pension,
            "primary_survey": primary & survey,
            "primary_pension": primary & pension,
            "alternate_survey": alternate & survey,
            "alternate_pension": alternate & pension,
        }
    )


def compare_sources(
    data: pd.DataFrame, *, rd_threshold: float = 0.0, min_jobs: int = 1
) -> pd.DataFrame:
    """Count joint increases across four definitions and partition discordance."""
    flags = _classify(data, rd_threshold, min_jobs)
    rd = flags.primary ^ flags.alternate
    jobs = flags.survey ^ flags.pension
    always = flags[_JOINT].all(axis=1)
    ever = flags[_JOINT].any(axis=1)
    changed = ever & ~always
    counts = {
        "n_obs": len(flags),
        "n_firms": flags.unit.nunique(),
        **flags.drop(columns="unit").sum().to_dict(),
        "rd_changes": rd.sum(),
        "employment_changes": jobs.sum(),
        "always": always.sum(),
        "ever": ever.sum(),
        "changed": changed.sum(),
        "changed_firms": flags.loc[changed, "unit"].nunique(),
        "rd_only": (changed & rd & ~jobs).sum(),
        "employment_only": (changed & jobs & ~rd).sum(),
        "both_sources": (changed & jobs & rd).sum(),
    }
    return pd.DataFrame([counts])


def _transition(unit: pd.Series, left: pd.Series, right: pd.Series) -> dict[str, int]:
    return {
        "n_obs": len(unit),
        "n_firms": unit.nunique(),
        "both": (left & right).sum(),
        "left_only": (left & ~right).sum(),
        "right_only": (~left & right).sum(),
        "neither": (~left & ~right).sum(),
        "changed": (left ^ right).sum(),
        "changed_firms": unit[left ^ right].nunique(),
    }


def source_transitions(
    data: pd.DataFrame, *, rd_threshold: float = 0.0, min_jobs: int = 1
) -> pd.DataFrame:
    """Tabulate paired switches for each input separately and each joint rule pair."""
    flags = _classify(data, rd_threshold, min_jobs)
    pairs = [("primary", "alternate"), ("survey", "pension"), *combinations(_JOINT, 2)]
    rows = []
    for left, right in pairs:
        counts = _transition(flags.unit, flags[left], flags[right])
        rows.append({"left": left, "right": right, **counts})
    return pd.DataFrame(rows)


def _monthly_stocks(monthly: pd.DataFrame) -> pd.DataFrame:
    keys = ["unit", "year", "month"]
    required = [*keys, "members"]
    if not monthly.columns.is_unique or not set(required).issubset(monthly):
        raise ValueError("Expected unique columns including unit, year, month and members")
    frame = monthly[required].copy()
    if frame[keys].isna().any().any() or frame.unit.astype(str).str.strip().eq("").any():
        raise ValueError("Missing monthly key")
    for name in ["year", "month", "members"]:
        values = pd.to_numeric(frame[name], errors="raise").astype(float)
        if not values.dropna().mod(1).eq(0).all() or values.lt(0).any():
            raise ValueError(f"Expected nonnegative integers for {name}")
        frame[name] = values
    if not frame.year.between(1000, 9999).all() or not frame.month.between(1, 12).all():
        raise ValueError("Invalid year or month")
    if frame.duplicated(keys).any():
        raise ValueError("Expected one enrollment count per unit and month")
    stocks = frame.pivot(index=["unit", "year"], columns="month", values="members")
    return stocks.reindex(columns=range(1, 13)).dropna()


def compare_windows(data: pd.DataFrame, monthly: pd.DataFrame) -> pd.DataFrame:
    """Compare December growth with alternatives on a common 24-month sample."""
    frame = _observations(data, _SPENDING, industry=False).dropna()
    stocks = _monthly_stocks(monthly)
    windows = []
    for offset in (0, 1):
        key = pd.MultiIndex.from_arrays([frame.unit, frame.year + offset])
        aligned = stocks.reindex(key)
        aligned.index = frame.index
        windows.append(aligned)
    before, after = windows
    eligible = before[12].gt(0) & after[12].gt(0)
    frame = frame.loc[eligible]
    before, after = before.loc[eligible], after.loc[eligible]
    december = after[12] > before[12]
    annual_change = after.sum(axis=1) - before.sum(axis=1)
    matched = after > before
    fixed = after.gt(before[12], axis=0)
    tests = {
        "annual_mean": annual_change > 0,
        "annual_mean_one": annual_change >= 12,
        "mean_vs_december": after.sum(axis=1) > 12 * before[12],
        "majority": matched.sum(axis=1) >= 7,
        "any_month": matched.any(axis=1),
        "all_months": matched.all(axis=1),
        "majority_vs_december": fixed.sum(axis=1) >= 7,
    }
    for month in range(1, 13):
        tests[f"month_{month:02d}"] = matched[month]
        tests[f"month_{month:02d}_vs_december"] = fixed[month]
    for start, end in [(3, 10), (3, 11), (4, 10), (4, 11)]:
        tests[f"within_{start:02d}_{end:02d}"] = after[end] > after[start]

    increased = frame.rd_current > frame.rd_prior
    groups = {
        "all": frame.index,
        "increase": frame.index[increased],
        "other": frame.index[~increased],
    }
    rows = []
    for group, index in groups.items():
        for window, flag in tests.items():
            counts = _transition(frame.unit.loc[index], december.loc[index], flag.loc[index])
            rows.append({"group": group, "window": window, **counts})
    return pd.DataFrame(rows)
