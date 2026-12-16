"""Annual survey parser checks, with an optional run on the original workbooks."""

import os
from pathlib import Path

import openpyxl
import pytest

from ulsan_rd.workbooks import _number, _pick, extract_wave, extract_workbooks


def test_special_codes_and_zero():
    assert _number("99,999") is None
    assert _number(" ") is None
    assert _number(0) == 0
    assert _number("1,250.5") == 1250.5


def test_block_priority():
    assert _pick([[0], [1], [2]]) == 1
    assert _pick([[None], [0], [0]]) == 1
    assert _pick([[None], [None], [None]]) is None


def test_unknown_layout(tmp_path):
    path = tmp_path / "2018.xlsx"
    book = openpyxl.Workbook()
    book.active.append(["사업연도"])
    book.save(path)
    book.close()
    with pytest.raises(ValueError, match="layout"):
        extract_wave(2018, path)


def test_ambiguous_input(tmp_path):
    with pytest.raises(ValueError, match="one workbook"):
        extract_workbooks(tmp_path)
    (tmp_path / "2018_2019.xlsx").touch()
    with pytest.raises(ValueError, match="Ambiguous"):
        extract_workbooks(tmp_path)


def test_original_workbooks():
    folder = os.getenv("ULSAN_RD_WORKBOOKS")
    if not folder:
        pytest.skip("Set ULSAN_RD_WORKBOOKS to check the original survey forms")
    forms, finance = extract_workbooks(Path(folder))
    assert len(forms) == 4578
    assert len(finance) == 12382
    assert not forms.duplicated(["survey", "row"]).any()
    assert not finance.duplicated(["survey", "row", "fy"]).any()
    assert finance.survey.sub(finance.fy).between(1, 3).all()
