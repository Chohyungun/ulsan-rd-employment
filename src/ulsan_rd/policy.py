"""Review Korean employment clauses and trace them to bounded source passages."""

import hashlib
import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class Role(StrEnum):
    PLAN = "plan"
    NOTICE = "notice"
    STAFF_FORM = "staff_form"
    RECOGNITION = "recognition"
    INDICATOR = "indicator"
    REPORT = "report"
    OTHER = "other"


@dataclass(frozen=True)
class Section:
    """Inclusive, one-based line numbers supplied by a reviewer."""

    first: int
    last: int
    role: Role
    program: str | None = None
    year: int | None = None
    shared: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.role, Role):
            raise ValueError("Use a Role for each section")
        if type(self.first) is not int or type(self.last) is not int:
            raise ValueError("Line numbers must be integers")
        if not 1 <= self.first <= self.last:
            raise ValueError("Invalid section bounds")
        if self.year is not None and (type(self.year) is not int or not 1000 <= self.year <= 9999):
            raise ValueError("Supply a single reviewed year or omit it")
        if self.program is not None and not re.fullmatch(r"[A-Za-z0-9_-]+", self.program):
            raise ValueError("Use an opaque program key")
        if not isinstance(self.shared, bool):
            raise ValueError("The shared flag must be boolean")

    @property
    def scope(self) -> tuple[str, int] | None:
        if self.shared or not self.program or self.year is None:
            return None
        return self.program, self.year


@dataclass(frozen=True)
class Clause:
    source_sha256: str
    first: int
    last: int
    section: Section
    predicate: str
    value: Decimal | None


# Rules are indexed by the purpose of a passage. A number in an application
# template cannot enter the report-count series simply because it mentions hires.
Patterns = Mapping[Role, Mapping[str, re.Pattern[str]]]
_HIRING = r"신규(?:고용|채용|인력)"
_AMOUNT = r"(?<![0-9.])1억(?:원)?당(?P<value>[0-9]+(?:\.[0-9]+)?)명"
_RATE = re.compile(rf"(?:{_HIRING}.{{0,40}}?|(?=.{{0,40}}{_HIRING})){_AMOUNT}")
_WINDOW = re.compile(r"^(?=.*채용).*?공고일.{0,10}?(?P<value>[0-9]+)개월(?:이)?전")
_DEFAULTS: Patterns = {
    Role.PLAN: {"target_per_100m_krw": _RATE},
    Role.NOTICE: {"months_before_notice": _WINDOW},
    Role.STAFF_FORM: {"staff_history_months": _WINDOW},
    Role.RECOGNITION: {
        "criterion_per_100m_krw": _RATE,
        "months_before_agreement": re.compile(
            r"협약일.{0,8}?(?P<value>[0-9]+)개월(?:이)?전.{0,8}채용.{0,40}인정"
        ),
    },
    Role.INDICATOR: {"indicator_per_100m_krw": _RATE},
    Role.REPORT: {
        "reported_hires": re.compile(r"신규(?:고용|채용)(?:인원)?실적[:：]?(?P<value>[0-9]+)명"),
    },
}
_ITEM = re.compile(r"^(?:[⚬✰※○ㅇ▸▣□◦·*☞-]|[oO]\s|(?:\d+|[가-힣])[.)]\s)")


def _blocks(lines: list[str], section: Section) -> Iterable[tuple[int, int, str]]:
    parts = []
    start = section.first
    for number in range(section.first, section.last + 1):
        line = lines[number - 1].strip()
        if parts and (not line or _ITEM.match(line)):
            yield start, number - 1, "".join(parts)
            parts.clear()
        if line:
            if not parts:
                start = number
            parts.append(re.sub(r"\s+", "", line))
    if parts:
        yield start, section.last, "".join(parts)


def _paragraphs(lines: list[str], section: Section) -> Iterable[tuple[int, int, str]]:
    """Handle a table label separated from its rate by blank lines."""
    pending = None
    for first, last, body in _blocks(lines, section):
        if pending:
            start, end, label = pending
            if first - end <= 3 and re.match(_AMOUNT, body):
                first, body = start, label + body
            else:
                yield pending
            pending = None
        if section.role == Role.INDICATOR and body.endswith("신규고용창출"):
            pending = first, last, body
        else:
            yield first, last, body
    if pending:
        yield pending


def extract_clauses(
    text: str,
    sections: Iterable[Section],
    *,
    expected_sha256: str,
    patterns: Patterns | None = None,
) -> list[Clause]:
    """Check the document version and collect distinct findings within each paragraph."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if digest != expected_sha256:
        raise ValueError("Source checksum mismatch")
    lines = text.split("\n")
    rules = _DEFAULTS if patterns is None else patterns
    findings: dict[Clause, None] = {}
    end = 0
    for section in sorted(sections, key=lambda item: item.first):
        if section.first <= end or section.last > len(lines):
            raise ValueError("Overlapping or out-of-range sections")
        end = section.last
        for first, last, paragraph in _paragraphs(lines, section):
            for name, pattern in rules.get(section.role, {}).items():
                for match in pattern.finditer(paragraph):
                    raw = match.groupdict().get("value")
                    if raw is not None and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
                        raise ValueError("Expected a numeric value capture")
                    value = None if raw is None else Decimal(raw)
                    findings[Clause(digest, first, last, section, name, value)] = None
    return list(findings)


_SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE source (digest TEXT PRIMARY KEY);
CREATE TABLE program (code TEXT PRIMARY KEY);
CREATE TABLE program_year (
    code TEXT NOT NULL REFERENCES program,
    year INTEGER NOT NULL,
    PRIMARY KEY (code, year)
);
CREATE TABLE clause (
    id INTEGER PRIMARY KEY,
    digest TEXT NOT NULL REFERENCES source,
    first_line INTEGER NOT NULL CHECK (first_line > 0),
    last_line INTEGER NOT NULL CHECK (last_line >= first_line),
    role TEXT NOT NULL,
    predicate TEXT NOT NULL,
    value TEXT,
    shared INTEGER NOT NULL,
    code TEXT,
    year INTEGER,
    CHECK ((code IS NULL) = (year IS NULL)),
    CHECK (shared = 0 OR code IS NULL),
    FOREIGN KEY (code, year) REFERENCES program_year
);
CREATE INDEX by_program ON clause(code, year, role);
CREATE VIEW edge AS
    SELECT 'source:' || digest AS src, 'states' AS relation, 'clause:' || id AS dst,
           digest, first_line, last_line FROM clause
    UNION ALL
    SELECT 'clause:' || id, 'concerns', 'period:' || code || '/' || year,
           digest, first_line, last_line FROM clause WHERE code IS NOT NULL
    UNION ALL
    SELECT DISTINCT 'period:' || code || '/' || year, 'period_of', 'program:' || code,
           digest, first_line, last_line FROM clause WHERE code IS NOT NULL;
"""


def evidence_graph(clauses: Iterable[Clause]) -> sqlite3.Connection:
    """Create a private in-memory graph. The caller owns the returned connection."""
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(_SCHEMA)
        with db:
            for item in dict.fromkeys(clauses):
                section = item.section
                if not section.first <= item.first <= item.last <= section.last:
                    raise ValueError("Evidence outside the reviewed section")
                if not re.fullmatch(r"[0-9a-f]{64}", item.source_sha256):
                    raise ValueError("Invalid source checksum")
                db.execute("INSERT OR IGNORE INTO source VALUES (?)", (item.source_sha256,))
                if section.scope:
                    db.execute("INSERT OR IGNORE INTO program VALUES (?)", (section.program,))
                    db.execute("INSERT OR IGNORE INTO program_year VALUES (?, ?)", section.scope)
                db.execute(
                    "INSERT INTO clause VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        item.source_sha256,
                        item.first,
                        item.last,
                        section.role.value,
                        item.predicate,
                        None if item.value is None else str(item.value),
                        section.shared,
                        *(section.scope or (None, None)),
                    ),
                )
    except Exception:
        db.close()
        raise
    return db
