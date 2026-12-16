"""Panel input checks and inference conventions for the linked sample."""

import pandas as pd
import pytest
from scipy.stats import t

from ulsan_rd.panel import _correction, analyze_panel, compare_reports

_REPORT = ["unit", "year", "rd_prior", "rd_current", "rd_prior_alternate"]
_SURVEY = [*_REPORT[:-1], "industry", "sales_prior", "employees", "employees_next"]


def test_linked_sample_intervals():
    # The two tables use the same underlying slope and firm scores.
    n, firms, cells = 244, 82, 12
    df = n - firms - cells - 1
    panel, panel_df = _correction(n, firms, df, "panel")
    cluster, cluster_df = _correction(n, firms, df, "cluster_t")
    assert (panel_df, cluster_df) == (149, 81)
    assert panel == pytest.approx(244 / 149)
    assert cluster == pytest.approx(82 / 81 * 243 / 149)

    estimate = 0.04111381692023188
    panel_half_width = 0.13377628389286468 - estimate
    raw_se = panel_half_width / t.ppf(0.975, panel_df) / panel**0.5
    margin = raw_se * cluster**0.5 * t.ppf(0.975, cluster_df)
    assert estimate - margin == pytest.approx(-0.052571445367984936)
    assert estimate + margin == pytest.approx(0.1347990792084487)


def test_unknown_inference_is_rejected():
    with pytest.raises(ValueError, match="inference"):
        _correction(244, 82, 149, "other")


@pytest.mark.parametrize("column", ["pension", "pension_next"])
def test_pension_requires_both_stocks(column):
    with pytest.raises(ValueError, match="Missing columns"):
        analyze_panel(pd.DataFrame(columns=[*_SURVEY, column]))


def test_no_estimable_observations():
    with pytest.raises(ValueError, match="Insufficient observations"):
        analyze_panel(pd.DataFrame(columns=_SURVEY))


def test_empty_report_preserves_all_cells():
    table = compare_reports(pd.DataFrame(columns=_REPORT))
    assert table[["primary_increase", "alternate_increase"]].drop_duplicates().shape == (4, 2)
    assert table[["n_obs", "n_firms"]].eq(0).all().all()


def test_missing_alternate_column_is_rejected():
    with pytest.raises(ValueError, match="rd_prior_alternate"):
        compare_reports(pd.DataFrame(columns=_SURVEY))


def test_duplicate_column_labels_are_rejected():
    with pytest.raises(ValueError, match="unique column names"):
        compare_reports(pd.DataFrame(columns=[*_REPORT, "year"]))
