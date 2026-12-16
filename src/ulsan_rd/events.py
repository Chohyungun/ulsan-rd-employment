"""Employment growth around the first year of program support."""

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import norm

_TIMES = (-3, -2, -1, 0, 1, 2)
_CELL = ["industry", "cohort", "event_time"]
_MODEL = ["treated", "log_growth", "log_size", "age"]
_COLUMNS = ["unit", "program", *_CELL, *_MODEL]
_Z95 = norm.ppf(0.975)


def _select(
    data: pd.DataFrame,
    columns: list[str],
    key: list[str],
    nullable: tuple[str, ...] = (),
) -> pd.DataFrame:
    if not data.columns.is_unique:
        raise ValueError("Expected unique column names")
    missing = sorted(set(columns) - set(data.columns))
    if missing:
        raise ValueError(f"Missing columns: {', '.join(missing)}")
    if data.empty:
        raise ValueError("Expected nonempty data")
    frame = data[columns].reset_index(drop=True).copy()
    if frame.drop(columns=list(nullable)).isna().any().any():
        raise ValueError("Missing values in required fields")
    for label in sorted({"unit", "program", "industry"}.intersection(columns)):
        if frame[label].astype(str).str.strip().eq("").any():
            raise ValueError(f"Blank {label}")
    for column in sorted({"year", "start_year", "cohort"}.intersection(columns)):
        years = pd.to_numeric(frame[column], errors="raise")
        if years.isna().any() and column not in nullable:
            raise ValueError(f"Missing year in {column}")
        observed = years.dropna()
        if not (observed.between(1000, 9999) & observed.mod(1).eq(0)).all():
            raise ValueError(f"Expected four-digit years for {column}")
        frame[column] = years.astype("Int64")
    if frame.duplicated(key).any():
        raise ValueError(f"Duplicate rows for key: {', '.join(key)}")
    return frame


def build_event_stack(panel: pd.DataFrame, membership: pd.DataFrame) -> pd.DataFrame:
    """Build eligible unit-cohort observations from annual employment and program rosters.

    Supply a unique (unit, year) panel with employment and a unique (unit, program)
    roster with industry, start_year and cohort. A missing cohort marks an eligible
    control. Omit ineligible units from the roster for that program.
    """
    history = _select(panel, ["unit", "year", "employment"], ["unit", "year"], ("employment",))
    roster = _select(
        membership,
        ["unit", "program", "industry", "start_year", "cohort"],
        ["unit", "program"],
        ("cohort",),
    )
    counts = pd.to_numeric(history.pop("employment"), errors="raise")
    if not np.isfinite(counts.dropna()).all() or (counts < 0).any():
        raise ValueError("Employment must be finite and nonnegative when observed")
    positive = history.loc[counts > 0].copy()
    positive["log_size"] = np.log(counts[counts > 0].astype(float))
    positive = positive.sort_values("year")

    # Define comparison cells from three prior year-end counts before observing the outcome.
    span = positive.groupby("unit", sort=False, observed=True)["year"].diff(2)
    lags = positive.loc[span == 2].copy()
    lags["year"] += 1
    eligible = lags.merge(roster, on="unit")
    relative = eligible["year"] - eligible["cohort"]
    treated = eligible.loc[relative.isin(_TIMES)].copy()
    treated["treated"] = 1

    keys = ["program", "industry", "year"]
    cells = treated[[*keys, "cohort"]].drop_duplicates()
    controls = eligible.loc[eligible["cohort"].isna()].drop(columns="cohort")
    controls = controls.merge(cells, on=keys)
    controls["treated"] = 0

    stack = pd.concat([treated, controls], ignore_index=True)
    current = positive.rename(columns={"log_size": "log_current"})
    stack = stack.merge(current, on=["unit", "year"], validate="many_to_one")
    if stack.empty:
        raise ValueError("No eligible observations with four consecutive positive counts")
    stack["event_time"] = stack["year"] - stack["cohort"]
    stack["age"] = stack["year"] - 1 - stack["start_year"]
    stack["log_growth"] = stack["log_current"] - stack["log_size"]
    return stack[_COLUMNS]


def _validate_stack(data: pd.DataFrame) -> pd.DataFrame:
    key = ["program", "unit", "cohort", "event_time"]
    frame = _select(data, _COLUMNS, key)
    if not frame["event_time"].isin(_TIMES).all():
        raise ValueError("event_time must be an integer between -3 and 2")
    if not frame["treated"].isin((0, 1)).all():
        raise ValueError("treated must be binary")
    frame[_MODEL] = frame[_MODEL].astype(float)
    if not np.isfinite(frame[_MODEL].to_numpy()).all():
        raise ValueError("Model variables must be finite")
    unit_keys = ["program", "unit"]
    units = frame.groupby(unit_keys, observed=True, sort=False)
    if units["treated"].nunique().gt(1).any():
        raise ValueError("A unit cannot be both treated and control in a program")
    recipients = frame.loc[frame["treated"] == 1].groupby(unit_keys, observed=True, sort=False)
    if recipients["cohort"].nunique().gt(1).any():
        raise ValueError("Recipients must have one first award cohort per program")
    return frame


def _fixed_sample(frame: pd.DataFrame) -> pd.DataFrame:
    recipients = frame.loc[(frame["treated"] == 1) & (frame["event_time"] <= 0)]
    counts = recipients["unit"].value_counts()
    keep = frame["unit"].isin(counts.index[counts == 4]) | (frame["treated"] == 0)
    subset = frame.loc[keep]
    cells = subset.groupby(_CELL, sort=False, observed=True)["treated"]
    return subset.loc[cells.transform("max") == 1]


class _Unidentified(ValueError):
    """The sample has insufficient variation or degrees of freedom for inference."""


@dataclass(frozen=True)
class _Period:
    estimate: float
    influence: pd.Series
    n_obs: int
    n_treated: int
    n_controls: int
    parameters: int


def _fit_period(frame: pd.DataFrame) -> _Period:
    """Partial out cell intercepts, then size and age, retaining unit score sums."""
    cells = frame.groupby(["industry", "cohort"], observed=True, sort=False)
    within = frame[_MODEL] - cells[_MODEL].transform("mean")
    values = within.to_numpy(dtype=float)
    targets, controls = values[:, :2], values[:, 2:]
    slopes, _, rank, _ = np.linalg.lstsq(controls, targets, rcond=None)
    treatment, growth = (targets - controls @ slopes).T
    variation = treatment @ treatment
    if variation <= np.finfo(float).eps * len(frame):
        raise _Unidentified("No independent within-cell treatment variation")
    parameters = cells.ngroups + rank + 1
    if len(frame) <= parameters:
        raise _Unidentified("No residual degrees of freedom")
    estimate = (treatment @ growth) / variation
    contributions = treatment * (growth - estimate * treatment) / variation
    scores = pd.Series(contributions, index=frame["unit"])
    influence = scores.groupby(level=0, observed=True, sort=False).sum()
    n_treated = int(frame["treated"].sum())
    return _Period(
        estimate=float(estimate),
        influence=influence,
        n_obs=len(frame),
        n_treated=n_treated,
        n_controls=len(influence) - n_treated,
        parameters=int(parameters),
    )


def _covariance(periods: list[_Period]) -> np.ndarray:
    # A control can appear in multiple cohorts and at multiple relative times.
    scores = pd.concat([period.influence for period in periods], axis=1).fillna(0).to_numpy()
    clusters = len(scores)
    n = sum(period.n_obs for period in periods)
    k = sum(period.parameters for period in periods)
    correction = (clusters / (clusters - 1)) * ((n - 1) / (n - k))
    return (scores.T @ scores) * correction


def _summary(estimate: float, variance: float) -> dict[str, float]:
    se = np.sqrt(max(0.0, variance))
    return {
        "estimate": estimate,
        "std_error": se,
        "lower": estimate - _Z95 * se,
        "upper": estimate + _Z95 * se,
        "p_value": 2 * norm.sf(abs(estimate) / se) if se else np.nan,
    }


def _contrast_weights() -> dict[tuple[str, str], np.ndarray]:
    """Map each comparison to the six annual coefficients, ordered from -3 to +2."""
    basis = np.eye(len(_TIMES))
    pre = basis[:3].mean(axis=0)
    slope = (basis[2] - basis[0]) / 2
    weights = {("pre", "none"): pre}
    windows = {"award": basis[3], "post": basis[3:].mean(axis=0)}
    for window, target in windows.items():
        horizon = 2 if window == "award" else 3
        weights[window, "pre_mean"] = target - pre
        weights[window, "previous"] = target - basis[2]
        weights[window, "trend"] = target - pre - horizon * slope
    return weights


def _contrasts(periods: list[_Period]) -> list[dict[str, str | float]]:
    estimates = np.array([period.estimate for period in periods])
    covariance = _covariance(periods)
    return [
        {
            "window": window,
            "baseline": baseline,
            **_summary(w @ estimates, w @ covariance @ w),
        }
        for (window, baseline), w in _contrast_weights().items()
    ]


def analyze_events(data: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Estimate annual growth gaps and joint contrasts for each program in log units.

    The available sample must identify all six annual gaps. The fixed sample keeps
    recipients observed from -3 through 0 and is omitted with a warning if infeasible.
    See docs/events.md for the input contract and contrast definitions.
    """
    stack = _validate_stack(data)
    yearly, contrasts = [], []
    for program, frame in stack.groupby("program", sort=False, observed=True):
        for sample, subset in (("available", frame), ("fixed", _fixed_sample(frame))):
            periods = []
            try:
                for time in _TIMES:
                    rows = subset.loc[subset["event_time"] == time]
                    if rows.empty:
                        raise _Unidentified(f"Missing event_time {time}")
                    periods.append(_fit_period(rows))
            except _Unidentified as error:
                if sample == "available":
                    raise
                warnings.warn(f"Fixed sample omitted for {program}: {error}", stacklevel=2)
                continue

            labels = {"program": program, "sample": sample}
            for time, period in zip(_TIMES, periods, strict=True):
                yearly.append(
                    {
                        **labels,
                        "event_time": time,
                        **_summary(period.estimate, _covariance([period])[0, 0]),
                        "n_treated": period.n_treated,
                        "n_controls": period.n_controls,
                        "n_obs": period.n_obs,
                    }
                )
            contrasts.extend({**labels, **row} for row in _contrasts(periods))
    return pd.DataFrame(yearly), pd.DataFrame(contrasts)
