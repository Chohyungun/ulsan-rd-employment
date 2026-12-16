"""Input checks and optional replication with the screened regional roster."""

import os

import pandas as pd
import pytest

from ulsan_rd.matching import analyze_matching, analyze_selection


@pytest.mark.parametrize("analyze", [analyze_matching, analyze_selection])
def test_requires_annual_enrollment(analyze):
    with pytest.raises(ValueError, match="employment"):
        analyze(pd.DataFrame(columns=["unit", "year"]), pd.DataFrame())


@pytest.fixture(scope="module")
def study():
    panel = os.getenv("ULSAN_RD_MATCH_PANEL")
    roster = os.getenv("ULSAN_RD_MATCH_ROSTER")
    if not panel or not roster:
        pytest.skip("Set ULSAN_RD_MATCH_PANEL and ULSAN_RD_MATCH_ROSTER for replication")
    return pd.read_csv(panel, dtype={"unit": str}), pd.read_csv(
        roster, dtype={"unit": str, "industry": str}
    )


def test_match_composition_and_gaps(study):
    output = analyze_matching(*study)
    assert not {"unit", "recipient", "control", "industry", "cohort"}.intersection(output)
    results = output.set_index(["mode", "measure"])
    full = results.loc["full"]
    assert full.n_matched.eq(113).all()
    assert full.n_pairs.eq(1118).all()
    assert full.n_controls.eq(836).all()
    assert full.at["pre", "n_treated"] == 101
    assert full.at["pre", "gap"] == pytest.approx(0.0508968483)
    assert full.at["log_change_0", "std_error"] == pytest.approx(0.0238336323)
    assert full.at["adjusted_0", "n_treated"] == 100
    assert full.at["adjusted_0", "gap"] == pytest.approx(0.0013316367)
    assert full.at["observed_0", "gap"] == pytest.approx(0.0644753477)
    award = results.xs("log_change_0", level="measure")
    assert award.n_treated.eq(111).all()
    for mode, gap in {
        "full": 0.083679473,
        "growth": 0.088255599,
        "growth_k5": 0.092043417,
        "size": 0.095677447,
    }.items():
        assert award.at[mode, "gap"] == pytest.approx(gap)
    # Equal distances at the cutoff can change which controls are selected.
    assert award.at["neighbors", "n_shared_full"] / 1118 > 0.98
    assert award.at["neighbors", "gap"] == pytest.approx(award.at["full", "gap"], abs=0.003)


def test_selection_risk_set(study):
    scores = analyze_selection(*study).set_index("model")
    assert scores.n_obs.eq(54000).all()
    assert scores.n_units.eq(16177).all()
    assert scores.events.eq(142).all()
    # GroupKFold can split tied group sizes differently across versions.
    assert scores.at["size", "auc"] == pytest.approx(0.8255, abs=0.01)
    assert scores.at["growth", "auc"] == pytest.approx(0.8296, abs=0.01)
    if {"first_any", "first_other"}.issubset(study[1]):
        assert scores.at["both", "auc"] == pytest.approx(0.8861, abs=0.01)
