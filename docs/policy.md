# Tracing hiring clauses to policy documents

The unit of evidence is a finding within a reviewed passage. A plan can state a
hiring target, a recognition standard can define what counts, and a report can
record a head count. Only the last can supply a reported outcome. No passage by
itself establishes a recipient’s obligations, eligibility or compliance.

## Private inputs

Use the exact UTF-8 text version reviewed when the section boundaries were set.
Pass its previously recorded SHA-256 digest to `extract_clauses` as
`expected_sha256`. A changed line ending changes the digest. Positions are
one-based, inclusive and separated by newlines. Page breaks do not advance
the line counter. Overlapping and out-of-bounds sections raise an error.

Supply a `Section` for each reviewed range with its first and last lines and a
`Role`. Set program to an opaque local key and year to the reviewed program year.
Omit either field if unclear. A publication date alone cannot resolve the program
year. Mark a common annex with `shared=True` even if the title names a program.

| Role | Default search |
| --- | --- |
| PLAN | Hiring target per KRW 100 million |
| NOTICE | Hiring window before the notice |
| STAFF_FORM | Prior hiring window requested in a staffing form |
| RECOGNITION | Funding-based criterion and pre-agreement window |
| INDICATOR | Agency indicator per KRW 100 million |
| REPORT | Explicitly labeled count of hires reported |
| OTHER | No automatic search |

Blank lines and list markers end a paragraph. Wrapped lines are joined and
whitespace is removed. An indicator label may join a rate after up to two blank
lines within its section. A custom `patterns` mapping replaces the defaults.
Map a role to predicate names and compiled expressions. A named `value` capture
must be an unsigned decimal. Omit the capture for a presence flag. Repeated
matches of the same predicate and value in one passage count once. The built-in
expressions identify candidates. Review negation, units and table columns in the
source before using them. A missing match says nothing about the absence of a rule.

## Evidence links

`evidence_graph(clauses)` returns an in-memory SQLite connection. The `clause`
table retains the document digest, line range, role, predicate and decimal text.
Use the `edge` view to follow a document to its clauses and then to a program
year and program. Shared passages and incomplete assignments stop at the clause.
The graph has no firm nodes. Close the connection after review.

```python
from contextlib import closing

from ulsan_rd.policy import evidence_graph, extract_clauses

clauses = extract_clauses(text, sections, expected_sha256=reviewed_digest)
with closing(evidence_graph(clauses)) as db:
    pending = db.execute(
        "SELECT digest, first_line, last_line, role FROM clause WHERE code IS NULL"
    ).fetchall()
```

Keep source text, program keys, section inventories, custom rules and graph
exports private. The public patterns cover a subset of the reviewed conditions.
