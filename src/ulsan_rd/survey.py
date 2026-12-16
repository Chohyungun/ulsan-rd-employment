"""Align survey waves, fiscal years and year-end employment for the study panel."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

_WAVE = ["survey", "row"]
_YEAR = ["fid", "fy"]
_FORMS = [
    *_WAVE,
    "biz",
    "direct",
    "sector_raw",
    "basis_emp",
    "emp_end_year",
    "emp_end",
    "job_cur_rd",
    "job_end_rd",
]
_MONEY = [*_WAVE, "fy", "rev", "rd", "rd_blank", "rd_sel"]
_SELECTED = ("core_sw", "core_hw", "adjacent")


def _industry(series: pd.Series) -> pd.Series:
    text = series.astype("string").str.strip().str.upper()
    labels = pd.Series(index=series.index, dtype="string")
    for number, term, label in [(1, "제조", "IT제조"), (2, "서비스", "IT서비스"), (3, "SW", "SW")]:
        match = text.str.contains(rf"{term}|^{number}(?:$|[.)])", na=False)
        labels.loc[labels.isna() & match] = label
    return labels


def _spending(rows: pd.DataFrame) -> pd.Series:
    """Preserve the survey's wave-specific treatment of unfilled R&D cells."""
    value = rows.rd.copy()
    blank = rows.survey.isin([2016, 2021]) & rows.rd_blank.eq(1)
    value.loc[blank & rows.rev.notna()] = 0
    staffing = rows.job_end_rd.where(rows.survey.ne(2016), rows.job_cur_rd)
    value.loc[blank & rows.fy.eq(rows.survey - 1) & staffing.ge(1)] = np.nan
    exempt = rows.survey.eq(2018) & rows.rd_sel.str.contains("해당없음", na=False)
    value.loc[exempt & rows.rd.isna() & rows.rev.notna()] = 0
    return value


def prepare_survey(
    forms: pd.DataFrame, finance: pd.DataFrame, keys: pd.DataFrame, sectors: pd.DataFrame
) -> pd.DataFrame:
    """Use the first eligible report per fiscal year and require adjacent employment years."""
    for frame, fields, unique in [
        (forms, _FORMS, _WAVE),
        (finance, _MONEY, [*_WAVE, "fy"]),
        (keys, ["biz", "fid"], ["biz"]),
        (sectors, ["fid", "digital_class"], ["fid"]),
    ]:
        if missing := set(fields) - set(frame):
            raise ValueError(f"Missing columns: {sorted(missing)}")
        if frame[unique].isna().any().any() or frame.duplicated(unique).any():
            raise ValueError(f"Missing or duplicate key: {unique}")
    direct = forms.loc[forms.direct.eq(1) & forms.biz.notna(), _FORMS]
    direct = direct.drop_duplicates(["survey", "biz"], keep=False)
    direct = direct.merge(keys[["biz", "fid"]], on="biz", validate="m:1")
    eligible = sectors.loc[sectors.digital_class.isin(_SELECTED), "fid"]
    mixed = direct.loc[direct.basis_emp.isin(["분리", "전체"]), "fid"]
    direct = direct[direct.fid.isin(eligible) & ~direct.fid.isin(mixed)].copy()
    if direct.empty or direct.fid.isna().any():
        raise ValueError("No valid linked direct responses")
    direct["sector"] = _industry(direct.sector_raw)
    mode = direct.dropna(subset=["sector"]).groupby("fid").sector.agg(lambda x: x.mode().iloc[0])
    money = finance[_MONEY].merge(
        direct[[*_WAVE, "fid", "job_cur_rd", "job_end_rd"]], on=_WAVE, validate="m:1"
    )
    money["amount"] = _spending(money)
    money["rev"] = money.rev.where(money.rev.gt(0))
    observed = money.dropna(subset=["rev", "amount"], how="all")
    first = observed.sort_values("survey").drop_duplicates(_YEAR)
    # Offset the year keys, not the row positions. Missing years break an interval.
    now = first[[*_YEAR, "amount", "rd", "survey"]].rename(columns={"amount": "rd_current"})
    prior = first[[*_YEAR, "amount", "rev", "rd", "survey"]].rename(
        columns={"amount": "rd_prior", "rev": "sales_prior", "rd": "rd_lag", "survey": "prior_wave"}
    )
    prior["fy"] += 1
    counts = direct.loc[direct.emp_end.gt(0), ["fid", "emp_end_year", "emp_end"]].rename(
        columns={"emp_end_year": "fy", "emp_end": "employees"}
    )
    following = counts.rename(columns={"employees": "employees_next"})
    following["fy"] -= 1
    panel = now[now.fy.between(2018, 2023)]
    for table in [prior, counts, following]:
        panel = panel.merge(table, on=_YEAR, validate="1:1")
    panel = panel.dropna(subset=["rd_current", "rd_prior", "sales_prior"]).copy()
    panel["industry"] = panel.fid.map(mode).fillna("unknown")
    panel["numeric_pair"] = panel.rd.notna() & panel.rd_lag.notna()
    panel["timely"] = (
        panel.numeric_pair & panel.survey.eq(panel.fy + 1) & panel.prior_wave.eq(panel.fy)
    )
    panel = panel.rename(columns={"fid": "unit", "fy": "year"})
    columns = [
        "unit",
        "year",
        "industry",
        "rd_prior",
        "rd_current",
        "sales_prior",
        "employees",
        "employees_next",
        "numeric_pair",
        "timely",
    ]
    return panel[columns].sort_values(["unit", "year"], ignore_index=True)


def read_survey(folder: Path) -> pd.DataFrame:
    sources = {
        "survey_firm": _FORMS,
        "fy_long": _MONEY,
        "id_key": ["biz", "fid"],
        "firm_digital_class": ["fid", "digital_class"],
    }
    frames = (
        pd.read_csv(
            folder / f"{name}.csv",
            usecols=cols,
            dtype={"biz": str, "fid": str, "rd_sel": "string"},
            low_memory=False,
        )
        for name, cols in sources.items()
    )
    return prepare_survey(*frames)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = read_survey(args.folder)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(args.out, index=False, mode="x")
    print(f"{result.unit.nunique()} firms, {len(result)} firm-years")


if __name__ == "__main__":
    main()
