"""Compare wording across programs and check agreement of stored paragraph labels."""

import argparse
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

TYPES = ("기술개발(R&D)", "사업화·판로", "인력양성·교육", "기반구축·장비", "고용창출", "기타")
EMPLOYMENT = {"인력양성·교육", "고용창출"}
SEGMENTS = ("program_id", "year", "plan_type", "side", "text")
LABELS = ("emb_type", "llm_type", "emb_hire", "llm_hire")
HIRE = re.compile(
    r"신규\s*(?:고용|채용|인력|일자리)|고용\s*(?:창출|인원|증가|유지|실적|목표|계획)"
    r"|일자리\s*(?:창출|수)|채용\s*(?:인원|실적|목표|확인)|순\s*고용|직접\s*고용"
    r"|고용\s*\(?명|취업\s*(?:연계|자|률)"
)


def _headings(words: str) -> str:
    return "|".join(r"\s*".join(word) for word in words.split())


_PURPOSE = re.compile(
    _headings("사업목적 사업의목적 추진목적 지원목적 과제목적 운영목적 목적및필요성 추진배경및목적")
    + r"|(?<=[\n□○ㅇ◦❍▢■●\-·\uf000-\uf8ff\U000f0000-\U000fffff])\s*목\s*적\s*[:：]"
)
_GOAL = re.compile(_headings("최종목표 사업목표 과제목표 개발목표 비전및목표 추진목표"))
_INDICATOR = re.compile(
    _headings(
        "성과지표 성과목표 정량목표 정량성과 정량적목표 정량적성과 필수설정목표 공통목표 공통지표 과제공통목표 핵심성과"
    )
    + "|KPI"
)
_NEXT = re.compile(
    _headings(
        "사업기간 사업비 사업명 지원대상 추진근거 추진경위 사업내용 주요내용 지원내용 총사업비 수행기간 주관기관 추진체계 신청자격 지원규모 사업개요 추진일정"
    )
)
_PARTICLE = re.compile(
    r"\s*(?:에\s|에\s*대한|에\s*부합|과\s|와\s|을\s|를\s|이\s|의\s|으로|,|및\s*지원\s*범위|및\s*내용|달성|대비|설정|\)\s*달성)"
)
_UNIT = re.compile(r"\d[\d,.]*\s*(?:명|건|개\s*사|개소|개|%|％|억|백만|천\s*원|점|회|종|식|편)")


def _contents(text: str, match: re.Match[str]) -> bool:
    nearby = text[max(0, match.start() - 60) : match.end() + 160]
    before = text[max(0, match.start() - 400) : match.start()]
    return bool(
        re.search(r"[·.․‥…]{5,}|(?:\d\s+\d{1,2}\.\s){2,}", nearby)
        or (
            re.search(r"목\s*차", before)
            and re.search(r"\s\d{1,3}\s+(?:\d{1,2}|[ⅠⅡⅢⅣⅤ])[.\s]", nearby)
        )
    )


def _clean(text: str) -> str:
    return " ".join(re.sub(r"[\uf000-\uf8ff\U000f0000-\U000fffff]", " ", text).split())


def _objective(text: str) -> str | None:
    for heading in (_PURPOSE, _GOAL):
        for match in heading.finditer(text):
            if _contents(text, match) or _PARTICLE.match(text, match.end()):
                continue
            raw = text[match.end() : match.end() + 600]
            if boundary := _NEXT.search(raw, 40):
                raw = raw[: boundary.start()]
            body = _clean(raw)[:450].lstrip(":：-·)] ")
            if len(re.sub(r"[\d\W]", "", body)) >= 30:
                return body
    return None


def extract_segments(text: str, *, form_or_evaluation: bool) -> Iterator[tuple[str, str]]:
    """Yield a purpose and up to six indicator passages in source order within each side."""
    if len(text) < 800:
        return
    if not form_or_evaluation and (body := _objective(text)):
        yield "obj", body
    start = count = 0
    for match in _INDICATOR.finditer(text):
        if match.start() < start or _contents(text, match):
            continue
        body = _clean(text[max(0, match.start() - 20) : match.start() + 600])
        if len(re.sub(r"[\d\W]", "", body)) < 50 or len(_UNIT.findall(body)) < 3:
            continue
        yield "ind", body
        count += 1
        if count == 6:
            return
        start = match.start() + 600


def _prepare(frame: pd.DataFrame, *, labels: bool = False) -> pd.DataFrame:
    columns = SEGMENTS + LABELS if labels else SEGMENTS
    if missing := set(columns).difference(frame):
        raise ValueError(f"Missing columns: {sorted(missing)}")
    s = frame.loc[:, list(columns)].astype("string").fillna("")
    for key in columns:
        s[key] = s[key].str.strip()
    plan = s.plan_type.str.lower().map({"true": True, "false": False, "1": True, "0": False})
    if plan.isna().any() or not s.side.isin(["obj", "ind"]).all():
        raise ValueError("Invalid plan_type or side")
    s["plan_type"] = plan.astype(bool)
    if not s.year.str.fullmatch(r"(?:\d{4}(?:\.0+)?)?").all():
        raise ValueError("Expected a four-digit year or a blank")
    s["year"] = pd.to_numeric(s.year).astype("Int64")
    return s


def program_years(frame: pd.DataFrame) -> pd.DataFrame:
    """Keep the first copy of a passage within a program, year and side."""
    s = _prepare(frame)
    rows = s[s.plan_type & s.program_id.ne("") & s.year.between(2015, 2024) & s.text.ne("")].copy()
    rows["text"] = rows.text.str.replace(r"\s+", " ", regex=True)
    grouped = (
        rows.drop_duplicates(["program_id", "year", "side", "text"])
        .groupby(["year", "program_id", "side"])
        .text.agg("\n".join)
        .unstack("side")
        .reindex(columns=["obj", "ind"])
        .dropna()
    )
    return grouped.reset_index()


def within_year_pairs(years: Iterable[int]) -> list[tuple[int, int]]:
    groups: dict[int, list[int]] = defaultdict(list)
    for i, year in enumerate(years):
        groups[year].append(i)
    return [pair for indices in groups.values() for pair in combinations(indices, 2)]


def similarity(frame: pd.DataFrame) -> list[dict]:
    rows = program_years(frame)
    pairs = within_year_pairs(rows.year.tolist())
    if not pairs:
        raise ValueError("Need two complete programs in at least one year")
    left, right = np.asarray(pairs).T
    n = len(rows)
    results = []
    for analyzer, sizes in (("word", (1, 2)), ("char", (2, 4))):
        model = TfidfVectorizer(
            analyzer=analyzer,
            ngram_range=sizes,
            token_pattern=r"(?u)\b\w+\b" if analyzer == "word" else None,
            sublinear_tf=True,
            norm="l2",
            min_df=1,
            max_features=30000,
        )
        vectors = model.fit_transform(rows.obj.tolist() + rows.ind.tolist())
        obj, ind = (
            np.asarray(vectors[left + k].multiply(vectors[right + k]).sum(axis=1)).ravel()
            for k in (0, n)
        )
        results.append(
            dict(
                representation=f"{analyzer}_{sizes[0]}_{sizes[1]}",
                program_years=n,
                programs=int(rows.program_id.nunique()),
                same_year_pairs=len(pairs),
                objective_mean_cosine=float(obj.mean()),
                indicator_mean_cosine=float(ind.mean()),
                mean_paired_gap=float((ind - obj).mean()),
                indicator_more_similar_pairs=int((ind > obj).sum()),
                vocabulary_size=vectors.shape[1],
            )
        )
    return results


def agreement(counts) -> dict:
    """Cohen's unweighted kappa from a cross-tabulation with identical axis order."""
    table = np.asarray(counts)
    if (
        table.ndim != 2
        or table.shape[0] != table.shape[1]
        or table.dtype.kind not in "iu"
        or np.any(table < 0)
        or not table.any()
    ):
        raise ValueError("Expected a nonempty square table of nonnegative counts")
    table = table.astype(object)
    n, k = int(table.sum()), int(table.trace())
    chance = int(table.sum(axis=0) @ table.sum(axis=1))
    return {
        "n": n,
        "agree": k,
        "kappa": (n * k - chance) / (n * n - chance) if chance < n * n else None,
    }


def _compare(rows, a, b, categories):
    counts = pd.crosstab(rows[a], rows[b]).reindex(
        index=categories, columns=categories, fill_value=0
    )
    return agreement(counts.to_numpy(dtype=int))


def paragraph_key(frame: pd.DataFrame) -> pd.Series:
    return frame.side + frame.text.str.replace(r"\s+", "", regex=True).str.lower().str[:300]


def classify(frame: pd.DataFrame) -> dict:
    """Reassess stored model decisions and run the keyword classifier on canonical text."""
    s = _prepare(frame, labels=True)
    if s.text.eq("").any():
        raise ValueError("Missing paragraph text")
    s["key"] = paragraph_key(s)
    canonical = s.drop_duplicates("key").set_index("key")
    rows = s[s.plan_type].copy()
    for col in ("emb_type", "llm_type"):
        if not rows[col].isin(TYPES).all():
            raise ValueError(f"Missing or invalid {col}")
    for col in ("emb_hire", "llm_hire"):
        indicator = rows.side.eq("ind")
        if not rows.loc[indicator, col].str.fullmatch(r"[01](?:\.0+)?").all():
            raise ValueError(f"Missing or invalid {col}")
        rows[col] = pd.to_numeric(rows[col].where(indicator)).astype("Int64")
    if rows.groupby("key")[list(LABELS)].nunique().gt(1).any().any():
        raise ValueError("Inconsistent labels across duplicate paragraphs")
    rows["rx_hire"] = rows.key.map(canonical.text.str.contains(HIRE)).astype(int)
    unique = rows.drop_duplicates("key")
    obj, ind = (unique[unique.side == side] for side in ("obj", "ind"))
    if obj.empty or ind.empty:
        raise ValueError("Need both objective and indicator paragraphs")
    measures = {
        "objective_type": _compare(obj, "emb_type", "llm_type", TYPES),
        "indicator_type": _compare(ind, "emb_type", "llm_type", TYPES),
        "hire": _compare(ind, "emb_hire", "llm_hire", [0, 1]),
        "keyword_vs_llm": _compare(ind, "rx_hire", "llm_hire", [0, 1]),
        "keyword_vs_embedding": _compare(ind, "rx_hire", "emb_hire", [0, 1]),
    }
    keys = ["program_id", "year"]
    assigned = rows[rows.program_id.ne("") & rows.year.notna()].drop_duplicates([*keys, "key"])
    flags = []
    for _, group in assigned.groupby(keys):
        o, i = group[group.side == "obj"], group[group.side == "ind"]
        if o.empty or i.empty:
            continue
        flags.append(
            {
                method: bool(
                    o[method + "_type"].isin(EMPLOYMENT).mean() < 0.5 and i[method + "_hire"].any()
                )
                for method in ("emb", "llm")
            }
        )
    measures["program_years"] = {
        "complete": len(flags),
        "embedding": sum(f["emb"] for f in flags),
        "llm": sum(f["llm"] for f in flags),
        "both": sum(f["emb"] and f["llm"] for f in flags),
    }
    return measures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=["similarity", "classify"])
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    frame = pd.read_csv(args.csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    run = similarity if args.method == "similarity" else classify
    print(json.dumps(run(frame), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
