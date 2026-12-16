"""Check internal links and the public aggregate schemas."""

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def test_relative_links():
    for doc in [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]:
        for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            if "://" in link or link.startswith("#"):
                continue
            path = (doc.parent / link.split("#")[0]).resolve()
            assert path.is_relative_to(ROOT) and path.exists(), (doc.name, link)


def test_release_columns():
    schemas = {
        "events": "program event_time n_treated estimate lower upper",
        "investment": "group n_firms n_obs with_entry grew entry_and_growth",
        "contrasts": "program baseline estimate lower upper",
        "panel": "model n_firms n_obs estimate lower upper",
        "flows": "group n_obs increased unchanged decreased",
        "totals": "group n_obs count_basis count change",
        "reports": "n_firms n_obs reported_hires reported_in_decrease",
    }
    files = {p.stem: p for p in (ROOT / "results").glob("*.csv")}
    assert set(files) == set(schemas)
    for key, columns in schemas.items():
        assert pd.read_csv(files[key], nrows=0).columns.tolist() == columns.split()
