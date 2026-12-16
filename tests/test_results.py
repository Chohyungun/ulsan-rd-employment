"""Cross-check the released study tables, including the two distinct enrollment samples."""

from pathlib import Path
from shutil import copytree

import pandas as pd
import pytest

from ulsan_rd.cli import main
from ulsan_rd.results import load_results

RESULTS = Path(__file__).resolve().parents[1] / "results"


def test_survey_estimate():
    estimate = load_results(RESULTS)["panel"].loc["survey_continuous"]
    assert (estimate.n_firms, estimate.n_obs) == (170, 671)
    assert estimate.estimate == pytest.approx(0.0082408412, abs=5e-7)
    assert estimate.lower < 0 < estimate.upper


def test_reported_hires_and_pension_entries():
    tables = load_results(RESULTS)
    flows = tables["flows"]
    totals = tables["totals"]
    assert flows["no_growth"].to_dict() == {
        "expansion": 45,
        "nonexpansion": 74,
        "regional": 48,
        "reported": 32,
    }
    assert flows.loc["regional", "n_obs"] == 94
    assert totals.loc["regional", "n_obs"] == 102
    assert totals.loc["expansion", "count"] == 209
    assert totals["change"].to_dict() == {"expansion": -73, "regional": 43, "reported": 253}
    assert tables["reports"].iloc[0].reported_in_decrease == 77


def test_aggregate_verification(capsys):
    main(["verify", "--results", str(RESULTS)])
    summary = capsys.readouterr().out
    assert "change +0.4 [-5.0, +5.7]" in summary
    assert "45/82 (54.9%)" in summary
    assert "77/353 (21.8%)" in summary


@pytest.mark.parametrize(
    ("name", "column", "message"),
    [
        ("contrasts", "estimate", "reconcile"),
        ("investment", "with_entry", "Inconsistent"),
        ("flows", "unchanged", "sum"),
        ("reports", "reported_hires", "Inconsistent"),
        ("events", "lower", "confidence"),
    ],
)
def test_corrupted_release_is_rejected(tmp_path, name, column, message):
    directory = copytree(RESULTS, tmp_path / "results")
    path = directory / f"{name}.csv"
    frame = pd.read_csv(path)
    frame.loc[0, column] += 0.01 if column == "estimate" else 1
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError, match=message):
        load_results(directory)


def test_render(tmp_path):
    main(["render", "--results", str(RESULTS), "--out", str(tmp_path)])
    for stem in ("events", "flows"):
        assert (tmp_path / f"{stem}.png").read_bytes().startswith(b"\x89PNG")
        assert (tmp_path / f"{stem}.pdf").read_bytes().startswith(b"%PDF-")
