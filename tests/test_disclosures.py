"""Offline disclosure checks with optional access to de-identified study tables."""

import os

import pandas as pd
import pytest

from ulsan_rd.disclosures import classification_bounds, disclosure_coverage


def test_requires_two_classifications():
    with pytest.raises(ValueError, match="late_up"):
        classification_bounds(pd.DataFrame(columns=["unit", "year", "early_up", "growth"]))


def test_requires_interval_year():
    with pytest.raises(ValueError, match="year"):
        disclosure_coverage(pd.DataFrame(columns=["unit"]), pd.DataFrame())


def _read(variable):
    path = os.getenv(variable)
    if not path:
        pytest.skip(f"Set {variable} to check disclosure results")
    return pd.read_csv(path, dtype={"unit": str})


def test_study_bounds():
    repeated = _read("ULSAN_RD_REPEATED")
    results = classification_bounds(repeated).set_index("sample")
    survey = results.loc["survey"]
    assert (survey.n_firms, survey.n_obs, survey.unresolved) == (163, 335, 64)
    assert (survey.early_switches, survey.late_switches) == (1, 3)
    assert (survey.early, survey.late) == pytest.approx((-0.01729536, 0.05121464))
    assert (survey.lower, survey.upper) == pytest.approx((-0.09937133, 0.14894261))
    if "pension_growth" in repeated:
        common = results.loc["pension_common"]
        assert (common.n_obs, common.unresolved) == (226, 52)
        assert (common.lower, common.upper) == pytest.approx((-0.05023715, 0.15619106))
    for column in ("early", "late"):
        assert results[column].between(results.lower, results.upper).all()


def test_study_coverage():
    items = _read("ULSAN_RD_ITEMS")
    target = _read("ULSAN_RD_TARGET")
    coverage = disclosure_coverage(target, items).set_index("rule")
    assert coverage.required_years.eq(850).all()
    assert coverage.at["core", "covered_years"] == 7
    assert coverage.matched_intervals.to_dict() == {
        "core": 3,
        "comparatives": 4,
        "workforce": 3,
        "both": 4,
    }
    assert not {"unit", "year", "amount_won"}.intersection(coverage)


def test_disputes_have_no_adjacent_verified_values():
    items = _read("ULSAN_RD_ITEMS")
    repeated = _read("ULSAN_RD_REPEATED")
    disputed = repeated.loc[repeated.early_up != repeated.late_up]
    coverage = disclosure_coverage(disputed, items)
    assert coverage.required_years.eq(119).all()
    assert coverage.matched_intervals.eq(0).all()
