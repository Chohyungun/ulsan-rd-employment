"""Check published contrasts and, when available, the underlying event stack."""

import os
from pathlib import Path

import pandas as pd
import pytest

from ulsan_rd.events import _contrast_weights, _summary, analyze_events, build_event_stack

_RESULTS = Path(__file__).resolve().parents[1] / "results"


def test_stack_requires_outcome_and_adjustment_variables():
    keys = ["unit", "program", "cohort", "event_time", "industry", "treated"]
    with pytest.raises(ValueError, match="age, log_growth, log_size"):
        analyze_events(pd.DataFrame(columns=keys))


def test_stack_rejects_duplicate_column_labels():
    with pytest.raises(ValueError, match="unique column names"):
        analyze_events(pd.DataFrame(columns=["unit", "unit"]))


def test_builder_requires_year_end_employment():
    with pytest.raises(ValueError, match="employment"):
        build_event_stack(pd.DataFrame(columns=["unit", "year"]), pd.DataFrame())


@pytest.mark.parametrize(
    ("program", "pre", "post_mean", "post_previous", "post_trend"),
    [
        ("national", 0.079467, -0.046630, -0.014121, 0.034858),
        ("regional", 0.064224, -0.034000, -0.044755, -0.073019),
    ],
)
def test_published_contrasts(program, pre, post_mean, post_previous, post_trend):
    yearly = pd.read_csv(_RESULTS / "events.csv")
    awards = pd.read_csv(_RESULTS / "contrasts.csv")
    annual = yearly.loc[yearly.program == program].sort_values("event_time")["estimate"].to_numpy()
    expected = {("pre", "none"): pre}
    for row in awards.loc[awards.program == program].itertuples():
        expected["award", row.baseline] = row.estimate
    expected["post", "pre_mean"] = post_mean
    expected["post", "previous"] = post_previous
    expected["post", "trend"] = post_trend
    contrasts = {key: weights @ annual for key, weights in _contrast_weights().items()}
    # Published coefficients and contrasts are independently rounded to six decimals.
    assert contrasts == pytest.approx(expected, abs=3e-6)


def test_normal_reference_for_annual_gap():
    summary = _summary(0.06803971741733687, 0.02199652067428139**2)
    assert summary["lower"] == pytest.approx(0.024927329110554647)
    assert summary["upper"] == pytest.approx(0.1111521057241191)
    assert summary["p_value"] == pytest.approx(0.001980082237355432)


@pytest.fixture(scope="module")
def linked_results():
    path = os.getenv("ULSAN_RD_EVENTS_CSV")
    if not path:
        pytest.skip("Set ULSAN_RD_EVENTS_CSV to check the study estimates")
    stack = pd.read_csv(path, dtype={"unit": str, "industry": str})
    return analyze_events(stack)


@pytest.mark.parametrize(
    ("program", "recipients", "controls", "fixed"),
    [
        ("national", [89, 129, 156, 202, 219, 226], 6087, 81),
        ("regional", [50, 63, 92, 106, 101, 94], 5723, 50),
    ],
)
def test_sample_composition(linked_results, program, recipients, controls, fixed):
    yearly, _ = linked_results
    rows = yearly.loc[yearly["program"] == program].set_index(["sample", "event_time"])
    available = rows.loc["available"].sort_index()
    assert available.index.tolist() == [-3, -2, -1, 0, 1, 2]
    assert available["n_treated"].tolist() == recipients
    assert available.at[0, "n_controls"] == controls
    assert rows.loc["fixed"].sort_index().loc[-3:0, "n_treated"].tolist() == [fixed] * 4
    annual = pd.read_csv(_RESULTS / "events.csv").set_index(["program", "event_time"])
    columns = ["estimate", "lower", "upper"]
    pd.testing.assert_frame_equal(
        available[columns], annual.loc[program, columns].sort_index(), atol=5e-7, rtol=0
    )


@pytest.mark.parametrize(
    ("program", "sample", "mean", "difference", "lower", "upper"),
    [
        ("national", "available", 0.07946746, -0.04023968, -0.08984722, 0.00936785),
        ("regional", "available", 0.06422422, 0.00381550, -0.04957906, 0.05721005),
        ("national", "fixed", 0.07427727, -0.08587740, -0.15050366, -0.02125113),
        ("regional", "fixed", 0.03628424, 0.00492849, -0.05828564, 0.06814262),
    ],
)
def test_award_contrast(linked_results, program, sample, mean, difference, lower, upper):
    _, contrasts = linked_results
    rows = contrasts.set_index(["program", "sample", "window", "baseline"]).sort_index()
    pre = rows.loc[program, sample, "pre", "none"]
    gap = rows.loc[program, sample, "award", "pre_mean"]
    assert pre["estimate"] == pytest.approx(mean, abs=1e-8)
    assert gap[["estimate", "lower", "upper"]].tolist() == pytest.approx(
        [difference, lower, upper], abs=1e-8
    )
