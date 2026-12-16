"""The two panel samples use different inclusion and inference rules."""

import os
from pathlib import Path

import pandas as pd
import pytest

from ulsan_rd.panel import analyze_panel

RESULTS = Path(__file__).resolve().parents[1] / "results"


@pytest.mark.parametrize(
    ("variable", "inference", "model"),
    [
        ("ULSAN_RD_SURVEY_CSV", "panel", "survey_continuous"),
        ("ULSAN_RD_PENSION_CSV", "cluster_t", "pension_continuous"),
        ("ULSAN_RD_PENSION_CSV", "cluster_t", "pension_binary"),
    ],
)
def test_full_estimates(variable, inference, model):
    path = os.getenv(variable)
    if not path:
        pytest.skip(f"Set {variable} to check the original sample")
    panel = pd.read_csv(path, dtype={"unit": str, "industry": str})
    estimates = analyze_panel(panel, inference=inference).set_index("model")
    reference = pd.read_csv(RESULTS / "panel.csv").set_index("model")
    for key in ("n_obs", "n_firms", "estimate", "lower", "upper"):
        assert estimates.at[model, key] == pytest.approx(reference.at[model, key], abs=5.1e-7)
