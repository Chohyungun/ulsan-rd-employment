"""Check source boundaries, scope decisions and numeric tokenization."""

import hashlib
from contextlib import closing

import pytest

from ulsan_rd.policy import Role, Section, evidence_graph, extract_clauses

_EMPTY_DIGEST = hashlib.sha256(b"").hexdigest()


@pytest.mark.parametrize("bounds", [(0, 1), (2, 1), (1.5, 2)])
def test_invalid_line_bounds(bounds):
    with pytest.raises(ValueError, match="(?i)line|bounds"):
        Section(*bounds, Role.NOTICE)


def test_version_precedes_extraction():
    with pytest.raises(ValueError, match="checksum"):
        extract_clauses(" ", [], expected_sha256=_EMPTY_DIGEST)


def test_no_section_overlap():
    section = Section(1, 1, Role.OTHER)
    with pytest.raises(ValueError, match="Overlapping"):
        extract_clauses("", [section, section], expected_sha256=_EMPTY_DIGEST)


def test_shared_and_undated_sections_have_no_program_scope():
    assert Section(1, 1, Role.NOTICE, "p", 2000, shared=True).scope is None
    assert Section(1, 1, Role.PLAN, "p").scope is None
    assert Section(1, 1, Role.REPORT, year=2000).scope is None


def test_reject_year_range():
    with pytest.raises(ValueError, match="single"):
        Section(1, 1, Role.NOTICE, "p", "2000-2001")


def test_rate_preserves_decimal_and_document_role():
    token = "신규채용 1억 원당 0.25명"
    checksum = hashlib.sha256(token.encode()).hexdigest()
    plan = extract_clauses(token, [Section(1, 1, Role.PLAN)], expected_sha256=checksum)
    assert str(plan[0].value) == "0.25"
    assert not extract_clauses(token, [Section(1, 1, Role.REPORT)], expected_sha256=checksum)


def test_rate_does_not_consume_larger_denominator():
    token = "신규채용 11억원당 2명"
    checksum = hashlib.sha256(token.encode()).hexdigest()
    assert not extract_clauses(token, [Section(1, 1, Role.PLAN)], expected_sha256=checksum)


def test_shared_clause_has_only_source_edge():
    token = "공고일 2개월 전 채용"
    section = Section(1, 1, Role.NOTICE, "p", 2000, shared=True)
    checksum = hashlib.sha256(token.encode()).hexdigest()
    clauses = extract_clauses(token, [section], expected_sha256=checksum)
    with closing(evidence_graph(clauses)) as db:
        assert db.execute("SELECT relation FROM edge").fetchall() == [("states",)]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
