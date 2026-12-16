"""Recheck the observed annual sample sizes and model cross-tabulations."""

from collections import Counter

import numpy as np
import pandas as pd
import pytest

from ulsan_rd.inference import (
    KIND_ANCH,
    THRESHOLD,
    TYPE_ANCH,
    TYPE_CODES,
    infer_labels,
    parse_answer,
)
from ulsan_rd.text import (
    LABELS,
    SEGMENTS,
    TYPES,
    agreement,
    classify,
    extract_segments,
    similarity,
    within_year_pairs,
)


def test_complete_programs_are_paired_once_within_year():
    years = [2021] * 2 + [2022] * 4 + [2023] * 4 + [2024] * 5
    for order in (years, years[::2] + years[1::2]):
        pairs = within_year_pairs(order)
        assert len(set(pairs)) == len(pairs) == 23
        assert all(i < j and order[i] == order[j] for i, j in pairs)
        assert Counter(order[i] for i, _ in pairs) == {2021: 1, 2022: 6, 2023: 6, 2024: 10}


@pytest.mark.parametrize(
    "counts, total, matches, kappa",
    [
        # Matrix order: infrastructure, R&D, other, sales, training, jobs.
        (
            [
                [4, 8, 3, 1, 0, 0],
                [3, 12, 3, 5, 0, 0],
                [0, 0, 2, 1, 2, 0],
                [2, 2, 3, 13, 0, 0],
                [2, 0, 0, 0, 0, 0],
                [0] * 6,
            ],
            66,
            31,
            0.281,
        ),
        (
            [
                [14, 1, 0, 0, 0, 0],
                [3, 11, 0, 12, 0, 0],
                [8, 0, 8, 9, 0, 1],
                [9, 1, 0, 32, 0, 0],
                [2, 0, 0, 0, 1, 0],
                [0] * 6,
            ],
            112,
            66,
            0.442,
        ),
        ([[47, 0], [49, 16]], 112, 63, 0.215),
        ([[40, 0], [56, 16]], 112, 56, 0.169),
        ([[39, 1], [8, 64]], 112, 103, 0.832),
    ],
)
def test_observed_agreement(counts, total, matches, kappa):
    for matrix in (counts, np.transpose(counts)):
        result = agreement(matrix)
        assert result["n"] == total
        assert result["agree"] == matches
        assert round(result["kappa"], 3) == kappa


@pytest.mark.parametrize("counts", [[], [[0]], [[1, 2]], [[1.5]], [[-1]]])
def test_invalid_counts(counts):
    with pytest.raises(ValueError, match="square table"):
        agreement(counts)


def test_kappa_undefined_if_both_models_use_only_one_label():
    # Restrict the observed hire table to its jointly negative cell.
    assert agreement([[47]]) == {"n": 47, "agree": 47, "kappa": None}


def test_input_contract():
    assert not list(extract_segments("", form_or_evaluation=False))
    with pytest.raises(ValueError, match="Missing columns"):
        classify(pd.DataFrame(columns=SEGMENTS))
    with pytest.raises(ValueError, match="both objective"):
        classify(pd.DataFrame(columns=SEGMENTS + LABELS))
    with pytest.raises(ValueError, match="two complete"):
        similarity(pd.DataFrame(columns=SEGMENTS))


def test_reference_classes_and_threshold():
    assert tuple(TYPE_ANCH) == tuple(TYPE_CODES.values()) == TYPES
    assert len(KIND_ANCH) == 6
    assert "신규채용·고용" in KIND_ANCH
    assert THRESHOLD == 0.36


def test_output_schema():
    # Protocol checks use only class codes and field names.
    for code, label in TYPE_CODES.items():
        assert parse_answer('{"유형":"' + code + '"}', "obj") == (label, None)
    assert parse_answer('{"유형":"D","종류":["기업수","기타"],"채용목표":null}', "ind") == (
        TYPES[3],
        0,
    )
    assert parse_answer('{"유형":"E","종류":["고용"]', "ind") == (TYPES[4], 1)
    assert parse_answer('{"유형":"A","채용목표":0}', "ind") == (TYPES[0], 1)
    with pytest.raises(ValueError, match="class"):
        parse_answer("{}", "ind")


def test_missing_models_fail_before_loading_dependencies(tmp_path):
    with pytest.raises(ValueError, match="local model directory"):
        infer_labels(pd.DataFrame(), tmp_path, tmp_path)
