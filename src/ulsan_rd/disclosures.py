"""Offline checks of repeated R&D survey responses and annual disclosure coverage."""

import argparse
import sys

import numpy as np
import pandas as pd

from .events import _select

_KEY = ["unit", "year"]
_ITEM = [*_KEY, "scope", "measure"]
_COLUMNS = ["current_year", "comparative_disclosed", "comparative_marked_unaudited"]
_MEASURES = {
    "current_rd_expense",
    "current_development_expense",
    "rd_expense",
    "research_workforce_expense",
    "research_expense",
}


def _contrast(y: np.ndarray, labels: np.ndarray, disputed: np.ndarray) -> tuple[float, int | None]:
    """Return the mean gap and the fewest disputed switches that strictly reverse it."""
    n = int(labels.sum())
    if not 0 < n < len(y):
        raise ValueError("Both spending groups must be observed in each survey wave")
    gap = y[labels].mean() - y[~labels].mean()
    if gap == 0:
        return gap, None
    # Orient the initial contrast upwards and find the smallest attainable sum
    # after each possible number of additions and removals.
    oriented = y * np.sign(gap)
    add = np.sort(oriented[disputed & ~labels])
    drop = np.sort(oriented[disputed & labels])[::-1]
    plus = np.r_[0, add.cumsum()]
    minus = np.r_[0, drop.cumsum()]
    best = None
    total = oriented[labels].sum()
    mean = oriented.mean()
    for a, amount in enumerate(plus):
        sizes = n + a - np.arange(len(minus))
        reverse = (sizes > 0) & (sizes < len(y)) & (total + amount - minus < sizes * mean)
        if reverse.any():
            switches = a + int(np.argmax(reverse))
            best = switches if best is None else min(best, switches)
    return gap, best


def _bounds(frame: pd.DataFrame, outcome: str) -> dict:
    y = frame[outcome].to_numpy(dtype=float)
    if not np.isfinite(y).all():
        raise ValueError("Employment growth must be finite")
    early = frame.early_up.to_numpy(dtype=bool)
    late = frame.late_up.to_numpy(dtype=bool)
    disputed = early != late
    first, first_switch = _contrast(y, early, disputed)
    last, last_switch = _contrast(y, late, disputed)
    fixed = y[early & late]
    free = np.sort(y[disputed])
    cumulative = np.r_[0, free.cumsum()]
    k = np.arange(len(cumulative))
    k = k[(len(fixed) + k > 0) & (len(fixed) + k < len(y))]
    n = len(fixed) + k

    def gap(selected: np.ndarray) -> np.ndarray:
        total = fixed.sum() + selected
        return total / n - (y.sum() - total) / (len(y) - n)

    # At fixed group sizes the contrast increases with the sum assigned to "up".
    lower = gap(cumulative[k])
    upper = gap(cumulative[-1] - cumulative[len(free) - k])
    return {
        "n_firms": frame.unit.nunique(),
        "n_obs": len(y),
        "unresolved": len(free),
        "early": first,
        "late": last,
        "lower": lower.min(),
        "upper": upper.max(),
        "up_at_lower": k[lower.argmin()],
        "up_at_upper": k[upper.argmax()],
        "early_switches": first_switch,
        "late_switches": last_switch,
    }


def classification_bounds(repeated: pd.DataFrame) -> pd.DataFrame:
    """Bound descriptive growth gaps, holding the agreeing labels fixed."""
    optional = ("pension_growth",) if "pension_growth" in repeated else ()
    columns = [*_KEY, "early_up", "late_up", "growth", *optional]
    frame = _select(repeated, columns, _KEY, optional)
    if not frame[["early_up", "late_up"]].isin([0, 1]).all().all():
        raise ValueError("Use binary R&D increase flags")
    rows = [{"sample": "survey", **_bounds(frame, "growth")}]
    if optional:
        common = frame.dropna(subset=["pension_growth"])
        if not common.empty:
            rows.append({"sample": "survey_common", **_bounds(common, "growth")})
            rows.append({"sample": "pension_common", **_bounds(common, "pension_growth")})
    return pd.DataFrame(rows)


def _canonical(items: pd.DataFrame) -> pd.DataFrame:
    columns = [*_ITEM, "report_year", "column_status", "period_start", "period_end", "amount_won"]
    if not items.columns.is_unique or not set(columns).issubset(items):
        raise ValueError("Expected unique disclosure columns including fiscal dates and amount_won")
    frame = items[columns].copy()
    if frame.drop(columns=["period_start", "period_end"]).isna().any().any():
        raise ValueError("Missing disclosure key, status or amount")
    if not frame.column_status.isin(_COLUMNS).all() or not frame.measure.isin(_MEASURES).all():
        raise ValueError("Unknown disclosure column or expense measure")
    if any(frame[key].astype(str).str.strip().eq("").any() for key in ("unit", "scope")):
        raise ValueError("Blank unit or scope")
    for key in ("year", "report_year", "amount_won"):
        values = pd.to_numeric(frame[key], errors="raise")
        if not (values.ge(0) & values.mod(1).eq(0)).all():
            raise ValueError(f"Expected nonnegative integers for {key}")
        frame[key] = values.astype("int64")
    rank = frame.column_status.map(_COLUMNS.index)
    if (
        not frame.year.between(1000, 9999).all()
        or not (frame.report_year == frame.year + rank.gt(0)).all()
    ):
        raise ValueError("Report year conflicts with the fiscal year and column")
    year = frame.year.astype(str)
    valid = frame.period_start.eq(year + "-01-01") & frame.period_end.eq(year + "-12-31")
    consistent = frame.groupby(_ITEM, observed=True).amount_won.transform("nunique").eq(1)
    frame = frame.loc[valid & consistent].assign(rank=rank)
    return frame.sort_values("rank").drop_duplicates(_ITEM)


def disclosure_coverage(target: pd.DataFrame, items: pd.DataFrame) -> pd.DataFrame:
    """Count unambiguous same-scope, same-account consecutive fiscal years."""
    intervals = _select(target, _KEY, _KEY)
    needed = pd.concat([intervals, intervals.assign(year=intervals.year - 1)]).drop_duplicates()
    verified = _canonical(items)
    rows = []
    for rule, allow_unaudited, allow_workforce in (
        ("core", False, False),
        ("comparatives", True, False),
        ("workforce", False, True),
        ("both", True, True),
    ):
        eligible = verified.loc[
            (allow_unaudited | verified["rank"].lt(2))
            & (allow_workforce | verified.measure.ne("research_workforce_expense")),
            _ITEM,
        ]
        covered = needed.merge(eligible[_KEY].drop_duplicates(), on=_KEY)
        consecutive = eligible.merge(eligible.assign(year=eligible.year + 1), on=_ITEM)
        matched = intervals.merge(consecutive[_KEY].drop_duplicates(), on=_KEY)
        rows.append(
            {
                "rule": rule,
                "n_firms": intervals.unit.nunique(),
                "intervals": len(intervals),
                "required_years": len(needed),
                "covered_years": len(covered),
                "matched_intervals": len(matched),
                "matched_firms": matched.unit.nunique(),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="analysis", required=True)
    commands.add_parser("bounds").add_argument("repeated")
    coverage = commands.add_parser("coverage")
    coverage.add_argument("target")
    coverage.add_argument("items")
    args = parser.parse_args()
    if args.analysis == "bounds":
        result = classification_bounds(pd.read_csv(args.repeated, dtype={"unit": str}))
    else:
        result = disclosure_coverage(
            pd.read_csv(args.target, dtype={"unit": str}),
            pd.read_csv(args.items, dtype={"unit": str}),
        )
    result.to_csv(sys.stdout, index=False, lineterminator="\n")


if __name__ == "__main__":
    main()
