"""Input validation and optional replication against the linked study extract."""

import os
from pathlib import Path

import pandas as pd
import pytest

from ulsan_rd.flows import (
    analyze_flows,
    annualize_flows,
    flow_totals,
    investment_counts,
    reported_rank_check,
)


def test_missing_endpoints_are_rejected():
    with pytest.raises(ValueError, match="closing"):
        analyze_flows(pd.DataFrame(columns=["unit", "year", "group"]))


def test_missing_month_is_rejected():
    with pytest.raises(ValueError, match="month"):
        annualize_flows(pd.DataFrame(columns=["unit", "year"]))


@pytest.fixture(scope="module")
def linked_panel():
    path = os.getenv("ULSAN_RD_FLOWS_CSV")
    if not path:
        pytest.skip("Set ULSAN_RD_FLOWS_CSV to run the linked-sample checks")
    return pd.read_csv(path, dtype={"unit": str})


def test_all_intervals_before_conditioning(linked_panel):
    reference = pd.read_csv(Path(__file__).resolve().parents[1] / "results" / "investment.csv")
    pd.testing.assert_frame_equal(investment_counts(linked_panel), reference, check_dtype=False)


def test_figure_2(linked_panel):
    chart = analyze_flows(linked_panel).set_index("group")
    counts = ["n_obs", "n_units", "increased", "unchanged", "decreased"]
    assert chart.loc["expansion", counts].tolist() == [82, 49, 37, 15, 30]
    assert chart.loc["nonexpansion", counts].tolist() == [125, 71, 51, 31, 43]
    assert chart.loc["regional", counts].tolist() == [94, 94, 46, 15, 33]
    assert chart.loc["reported", counts].tolist() == [74, 57, 42, 10, 22]
    assert chart.at["reported", "reported_in_decrease"] == 77
    expected = (chart["unchanged"] + chart["decreased"]) / chart["n_obs"]
    assert chart["no_growth_share"].tolist() == pytest.approx(expected.tolist())


def test_table_3(linked_panel):
    totals = flow_totals(linked_panel).set_index("group")
    columns = ["n_obs", "acquisitions", "losses", "change"]
    assert totals.loc["expansion", columns].tolist() == [45, 209, 282, -73]
    assert totals.loc["regional", columns].tolist() == [102, 1031, 990, 43]
    assert totals.at["regional", "n_discrepant"] == 2
    assert totals.at["reported", "reported_hires"] == 353
    assert totals.at["reported", "change"] == 253


def test_reported_ranks(linked_panel):
    row = reported_rank_check(linked_panel).iloc[0]
    assert row["n_obs"] == 74
    assert row["spearman"] == pytest.approx(0.115, abs=0.0005)
    assert row["p_value"] == pytest.approx(0.33, abs=0.005)
    assert row["top_n"] == row["top_reported"] == row["top_change"] == 18
    assert row["top_overlap"] == 8
