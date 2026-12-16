"""Check the Boolean identities behind the paired classifications."""

from itertools import product

import pandas as pd
import pytest

from ulsan_rd.measurement import _transition, compare_sources, compare_windows


def test_transition_truth_table():
    for left, right in product((False, True), repeat=2):
        result = _transition(pd.Series([0]), pd.Series([left]), pd.Series([right]))
        cells = ["both", "left_only", "right_only", "neither"]
        assert sum(result[name] for name in cells) == 1
        assert result["both"] + result["left_only"] == int(left)
        assert result["both"] + result["right_only"] == int(right)
        assert result["changed"] == int(left != right)
        assert result["right_only"] - result["left_only"] == int(right) - int(left)


@pytest.mark.parametrize("threshold", [-1, float("inf"), float("nan")])
def test_invalid_spending_threshold(threshold):
    with pytest.raises(ValueError, match="rd_threshold"):
        compare_sources(pd.DataFrame(), rd_threshold=threshold)


@pytest.mark.parametrize("minimum", [0, 0.5, float("inf")])
def test_invalid_job_threshold(minimum):
    with pytest.raises(ValueError, match="min_jobs"):
        compare_sources(pd.DataFrame(), min_jobs=minimum)


def test_month_column_is_required():
    panel = pd.DataFrame(columns=["unit", "year", "rd_prior", "rd_current"])
    with pytest.raises(ValueError, match="month"):
        compare_windows(panel, pd.DataFrame(columns=["unit", "year", "members"]))
