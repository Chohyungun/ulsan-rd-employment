"""Firm fixed effects for next-year employment and R&D reporting checks."""

from typing import Literal

import numpy as np
import pandas as pd
from scipy.stats import t

_KEY = ["unit", "year"]
_RD = ["rd_prior", "rd_current"]
_PENSION = ["pension", "pension_next"]
Inference = Literal["panel", "cluster_t"]


def _observations(data: pd.DataFrame, measures: list[str], *, industry: bool) -> pd.DataFrame:
    keys = [*_KEY, "industry"] if industry else _KEY
    if not data.columns.is_unique:
        raise ValueError("Expected unique column names")
    missing = sorted(set(keys + measures) - set(data.columns))
    if missing:
        raise ValueError(f"Missing columns: {', '.join(missing)}")
    frame = data[keys + measures].reset_index(drop=True).copy()
    if frame[keys].isna().any().any() or any(
        frame[key].astype(str).str.strip().eq("").any() for key in keys
    ):
        raise ValueError("Missing panel key or industry")
    years = pd.to_numeric(frame["year"], errors="raise")
    if not (years.between(1000, 9999) & years.mod(1).eq(0)).all():
        raise ValueError("Expected four-digit years")
    frame["year"] = years.astype(int)
    if frame.duplicated(_KEY).any():
        raise ValueError("Expected one observation per unit and year")
    for name in measures:
        values = pd.to_numeric(frame[name], errors="raise").astype(float)
        if np.isinf(values).any() or values.lt(0).any():
            raise ValueError(f"{name} must be finite and nonnegative when observed")
        frame[name] = values
    return frame


def compare_reports(data: pd.DataFrame) -> pd.DataFrame:
    """Cross-tabulate two lag reports, holding current spending fixed."""
    frame = _observations(data, [*_RD, "rd_prior_alternate"], industry=False).dropna()
    flags = ["primary_increase", "alternate_increase"]
    frame[flags[0]] = frame["rd_current"] > frame["rd_prior"]
    frame[flags[1]] = frame["rd_current"] > frame["rd_prior_alternate"]
    cells = pd.MultiIndex.from_product([[True, False], [True, False]], names=flags)
    counts = frame.groupby(flags)["unit"].agg(n_obs="size", n_firms="nunique")
    return counts.reindex(cells, fill_value=0).reset_index()


def _correction(n: int, firms: int, df: int, inference: Inference) -> tuple[float, int]:
    """Return the variance multiplier and the reference t degrees of freedom."""
    if inference == "panel":
        return n / df, df
    if inference == "cluster_t":
        return (firms / (firms - 1)) * ((n - 1) / df), firms - 1
    raise ValueError("inference must be 'panel' or 'cluster_t'")


def _fit_sample(
    frame: pd.DataFrame, source: str, start: str, end: str, inference: Inference
) -> list[dict[str, float | int | str]]:
    """Partial out the same controls from both exposures and both outcomes."""
    firms, labels = pd.factorize(frame["unit"])
    cells = frame.groupby(["industry", "year"], observed=True).ngroup().to_numpy()
    n_firms, n_cells = len(labels), len(np.unique(cells))
    n = len(frame)
    # Count firm effects, all but one industry-year effect, sales and the exposure.
    df = n - n_firms - n_cells - 1
    if df <= 0 or n_firms < 2:
        raise ValueError(f"Insufficient observations for {source} fixed effects")

    controls = np.column_stack(
        [
            np.log(frame["sales_prior"]),
            pd.get_dummies(firms, dtype=float),
            pd.get_dummies(cells, dtype=float),
        ]
    )
    targets = np.column_stack(
        [
            np.log1p(frame["rd_current"]) - np.log1p(frame["rd_prior"]),
            frame["rd_current"] > frame["rd_prior"],
            np.log(frame[end]) - np.log(frame[start]),
            frame[end] > frame[start],
        ]
    )
    # Full indicator sets can be collinear. Only the projection is required.
    weights = np.linalg.lstsq(controls, targets, rcond=1e-11)[0]
    change, increase, growth, gain = (targets - controls @ weights).T
    correction, reference_df = _correction(n, n_firms, df, inference)
    critical = t.ppf(0.975, reference_df)
    rows = []
    for name, x, y in (
        ("continuous", change, growth),
        ("binary", increase, growth),
        ("probability", increase, gain),
    ):
        model = f"{source}_{name}"
        xx = x @ x
        if xx < 1e-12:
            raise ValueError(f"No independent R&D variation for {model}")
        estimate = (x @ y) / xx
        scores = np.bincount(firms, weights=x * (y - estimate * x))
        se = np.linalg.norm(scores) / xx * np.sqrt(correction)
        rows.append(
            {
                "model": model,
                "estimate": estimate,
                "lower": estimate - critical * se,
                "upper": estimate + critical * se,
                "n_firms": n_firms,
                "n_obs": n,
                "std_error": se,
            }
        )
    return rows


def analyze_panel(data: pd.DataFrame, *, inference: Inference = "panel") -> pd.DataFrame:
    """Estimate survey models and, when available, linked pension models.

    Each row represents a firm-year with pre-aligned spending, sales and headcounts.
    Pension estimates use the subset of survey observations with two positive stocks.
    Use "cluster_t" for the finite-cluster correction and firm-count t reference.
    """
    measures = [*_RD, "sales_prior", "employees", "employees_next"]
    has_pension = any(name in data for name in _PENSION)
    if has_pension:
        measures.extend(_PENSION)
    frame = _observations(data, measures, industry=True)
    positive = frame[["sales_prior", "employees", "employees_next"]].gt(0).all(axis=1)
    survey = frame.loc[positive].dropna(subset=_RD)
    rows = _fit_sample(survey, "survey", "employees", "employees_next", inference)
    if has_pension:
        linked = survey.loc[survey[_PENSION].gt(0).all(axis=1)]
        if not linked.empty:
            rows.extend(_fit_sample(linked, "pension", *_PENSION, inference))
    return pd.DataFrame(rows)
