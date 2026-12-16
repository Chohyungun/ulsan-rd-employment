"""Assemble complete pension histories around an R&D observation."""

import argparse
from pathlib import Path

import pandas as pd

from .flows import annualize_flows, growth_gap, investment_counts

_KEYS = ["unit", "year"]


def audited_totals(staff: pd.DataFrame) -> pd.DataFrame:
    """Check survey subtotals against the reference year-end count."""
    values = ["emp_end", "male", "female", "regular", "nonregular", "detail", "key"]
    if missing := set([*_KEYS, *values]) - set(staff):
        raise ValueError(f"Missing columns: {sorted(missing)}")
    if staff.duplicated(_KEYS).any() or staff[_KEYS].isna().any().any():
        raise ValueError("Each firm-year needs a unique key")
    counts = staff[values].apply(pd.to_numeric, errors="raise")
    valid = (
        counts.emp_end.gt(0)
        & counts.male.add(counts.female).eq(counts.emp_end)
        & counts.regular.add(counts.nonregular).eq(counts.emp_end)
        & counts.detail.eq(counts.emp_end)
        & (staff.year.lt(2021) | counts.key.eq(counts.emp_end))
    )
    return staff.loc[valid, _KEYS].assign(employees=counts.emp_end.loc[valid])


def assemble(survey: pd.DataFrame, staff: pd.DataFrame, monthly: pd.DataFrame) -> pd.DataFrame:
    """Require December of t-1 and all 24 months in years t and t+1."""
    checked = audited_totals(staff)
    if not survey.timely.isin([True, False]).all():
        raise ValueError("timely must be a binary survey eligibility flag")
    d = survey[survey.timely.eq(True)].copy()
    for shift, column in [(0, "employees"), (1, "employees_next")]:
        reference = checked.rename(columns={"employees": column})
        reference["year"] -= shift
        d = d.merge(reference, on=[*_KEYS, column], validate="1:1")
    m = monthly[monthly.year.between(2015, 2024)]
    history = m.groupby("unit").agg(sites=("workplace", "nunique"), maximum=("source_rows", "max"))
    single = history.index[history.sites.eq(1) & history.maximum.eq(1)]
    flows = annualize_flows(m[m.unit.isin(single)])
    current = flows[_KEYS]
    future = flows[[*_KEYS, "opening", "closing", "acquisitions", "losses"]].copy()
    future["year"] -= 1
    d = d.merge(current, on=_KEYS, validate="1:1").merge(future, on=_KEYS, validate="1:1")
    return d[d.opening.gt(0) & d.closing.gt(0)].rename(
        columns={"opening": "pension", "closing": "pension_next"}
    )


def next_year(panel: pd.DataFrame) -> pd.DataFrame:
    """Assign the outcome to its calendar year for the employment flow analysis."""
    flow = panel[[*_KEYS, "pension", "pension_next", "acquisitions", "losses"]].rename(
        columns={"pension": "opening", "pension_next": "closing"}
    )
    flow["year"] += 1
    flow["group"] = panel.rd_current.gt(panel.rd_prior).map(
        {True: "expansion", False: "nonexpansion"}
    )
    return flow


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ["survey", "staff", "monthly"]:
        parser.add_argument(arg, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    data = [
        pd.read_csv(path, dtype={"unit": str}) for path in (args.survey, args.staff, args.monthly)
    ]
    panel = assemble(*data)
    if panel.empty:
        parser.error(
            "No eligible intervals. Check local keys, year definitions and monthly coverage."
        )
    args.out.mkdir(exist_ok=False, parents=True)
    panel.to_csv(args.out / "pension.csv", index=False)
    outcomes = next_year(panel)
    outcomes.to_csv(args.out / "rd_flows.csv", index=False)
    investment_counts(outcomes).to_csv(args.out / "investment.csv", index=False)
    if outcomes.group.nunique() == 2:
        growth_gap(outcomes).to_csv(args.out / "gap.csv", index=False)
    print(f"{panel.unit.nunique()} firms, {len(panel)} intervals")


if __name__ == "__main__":
    main()
