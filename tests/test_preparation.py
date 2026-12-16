"""Survey, calendar and linkage checks. Optional inputs remain outside the package."""

import os
from pathlib import Path

import pandas as pd
import pytest

from ulsan_rd.flows import growth_gap, investment_counts
from ulsan_rd.intervals import assemble, audited_totals, next_year
from ulsan_rd.linkage import link_register, workplaces
from ulsan_rd.network import projection, summaries
from ulsan_rd.panel import analyze_panel
from ulsan_rd.survey import prepare_survey, read_survey

RESULTS = Path(__file__).resolve().parents[1] / "results"


@pytest.mark.parametrize("operation", [workplaces, audited_totals])
def test_missing_linkage_fields(operation):
    with pytest.raises(ValueError, match="Missing columns"):
        operation(pd.DataFrame())


def test_incomplete_survey_and_business_register():
    empty = pd.DataFrame()
    with pytest.raises(ValueError, match="Missing columns"):
        prepare_survey(empty, empty, empty, empty)
    with pytest.raises(ValueError, match="Missing columns"):
        link_register(empty, empty)


def test_network_contract():
    with pytest.raises(ValueError, match="Missing columns"):
        projection(pd.DataFrame(), 2024)
    with pytest.raises(ValueError, match="ascending"):
        summaries(pd.DataFrame(), 2024, 2018)
    with pytest.raises(ValueError, match="two members"):
        projection(pd.DataFrame(), 2024, max_size=1)


def test_aggregate_growth_rates():
    counts = pd.read_csv(RESULTS / "investment.csv").set_index("group")
    rates = counts.grew / counts.n_obs
    assert rates.expansion - rates.nonexpansion == pytest.approx(0.066647597254)
    assert counts.n_obs.sum() == 244
    assert counts.with_entry.sum() == 207


def _private(key):
    if path := os.getenv(key):
        return Path(path)
    pytest.skip(f"Set {key} for local replication")


def test_network_history():
    data = pd.read_csv(_private("ULSAN_RD_MEMBERSHIPS"), dtype=str)
    table = summaries(data, 2018, 2024)
    assert table.nodes.tolist() == [445, 643, 810, 953, 1111, 1222, 1297]
    assert table.edges.tolist() == [6509, 8871, 12128, 14746, 17239, 19900, 20463]


def test_prepare_survey():
    panel = read_survey(_private("ULSAN_RD_FORMS"))
    assert (panel.unit.nunique(), len(panel)) == (170, 671)
    assert panel.numeric_pair.sum() == 492
    assert panel.timely.sum() == 407
    estimate = analyze_panel(panel).set_index("model").at["survey_continuous", "estimate"]
    assert estimate == pytest.approx(0.008241, abs=5e-7)


def test_monthly_comparison():
    folder = _private("ULSAN_RD_LINKED_INPUTS")
    data = [
        pd.read_csv(folder / name, dtype={"unit": str})
        for name in ["survey.csv", "staff.csv", "monthly.csv"]
    ]
    panel = assemble(*data)
    assert (panel.unit.nunique(), len(panel)) == (82, 244)
    observed = next_year(panel)
    expected = pd.read_csv(RESULTS / "investment.csv")
    pd.testing.assert_frame_equal(investment_counts(observed), expected, check_dtype=False)
    interval = growth_gap(observed).iloc[0]
    assert interval.gap == pytest.approx(0.066647597254)
    assert interval.lower < 0 < interval.upper
    assert interval.valid_draws == 9999
