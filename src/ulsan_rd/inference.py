"""Run both paragraph classifiers on CPU with previously installed local model files."""

import argparse
import json
import math
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .text import TYPES, _prepare, classify, paragraph_key

THRESHOLD = 0.36
TYPE_CODES = dict(zip("ABCDEF", TYPES, strict=True))

# Fixed reference phrases and prompts used at inference time.
TYPE_ANCH = {
    "기술개발(R&D)": [
        "새로운 기술과 제품, 소프트웨어, 시스템을 연구개발하고 실증한다",
        "인공지능 알고리즘과 플랫폼 기술을 개발하고 성능을 검증한다",
        "핵심 기술 개발과 시제품 제작, 특허 확보",
    ],
    "사업화·판로": [
        "개발한 제품과 서비스의 상용화와 사업화, 매출 증대를 지원한다",
        "마케팅, 전시회 참가, 수출과 해외 판로 개척을 지원한다",
        "인증 취득과 품질 검증으로 제품의 시장 진출을 돕는다",
    ],
    "인력양성·교육": [
        "재직자와 대학생을 교육하여 전문 인력을 양성한다",
        "교육과정을 운영하고 수료생을 배출한다",
        "소프트웨어 교육과 실무 훈련 프로그램 운영",
    ],
    "기반구축·장비": [
        "센터와 시설, 장비를 구축하고 운영한다",
        "시험 장비와 실증 인프라, 데이터 플랫폼 기반을 조성한다",
        "입주 공간과 공용 장비를 기업에 제공한다",
    ],
    "고용창출": [
        "일자리를 창출하고 신규 채용을 늘린다",
        "청년 고용과 취업을 확대한다",
        "기업의 신규 고용 인원을 늘려 지역 일자리를 만든다",
    ],
    "기타": [
        "정책과 전략을 수립하고 협의체와 포럼을 운영한다",
        "행사와 세미나를 개최하고 홍보한다",
        "예산 집행과 만족도 조사, 사업 관리",
    ],
}
KIND_ANCH = {
    "신규채용·고용": ["신규 채용 인원", "신규 고용 창출 인원(명)", "일자리 창출 수"],
    "매출": ["매출액 증가", "매출 증가율", "사업화 매출 실적"],
    "특허·지재권": ["특허 출원 및 등록 건수", "프로그램 등록, 저작권 등록", "지식재산권 확보"],
    "지원기업 수": ["지원기업 수", "수혜기업 개사", "기업 지원 건수"],
    "교육 인원": ["교육 수료 인원", "교육생 수, 인력양성 인원", "교육과정 운영 실적"],
    "기타": [
        "만족도 점수",
        "예산 집행률",
        "행사 개최 횟수",
        "인증 취득 건수",
        "현장 적용 건수",
        "기술 성능 목표 정확도",
    ],
}
SPLIT = re.compile(
    r"[○ㅇ◦❍□■▢•ž∘▪➀-➉①-⑳]|(?<=[다함음임됨])\.\s|\s[-–*]\s|(?<=[명건회점%])\s+(?=[가-힣A-Za-z(\[])|(?<=이상)\s+(?=[가-힣])"
)
P_OBJ = (
    "너는 정부 지원사업 문서를 분류한다. 아래 '단락'은 어떤 지원사업이나 과제의 목적을 적은 글이다. 이 사업의 주된 목적을 여섯 가지 가운데 하나로 고르고 JSON 한 줄로만 답하라.\n"
    'A = 기술개발: 새 기술·제품·소프트웨어·시스템을 개발하거나 실증한다. (예: "AI 기반 검사 시스템을 개발하고 현장에서 실증한다")\n'
    'B = 사업화·판로: 이미 있는 제품의 상용화, 마케팅, 수출, 판로 개척, 인증 취득을 돕는다. (예: "지역 기업 제품의 해외 전시회 참가와 판로 개척을 지원한다")\n'
    'C = 인력양성·교육: 사람을 가르쳐 인력을 기른다. (예: "재직자와 대학생에게 실무 교육을 제공해 전문 인력을 양성한다")\n'
    'D = 기반구축·장비: 센터·시설·장비·플랫폼 같은 기반을 만들거나 운영한다. (예: "시험 장비와 실증 센터를 구축해 기업이 함께 쓰게 한다")\n'
    'E = 고용창출: 일자리를 만드는 것이 주된 목적이다. (예: "청년 일자리를 창출하고 기업의 신규 채용을 늘린다")\n'
    "F = 기타: 정책·전략 수립, 협의체·행사 운영, 또는 목적이 적혀 있지 않은 글.\n"
    '형식: {"유형": "A"} 처럼 글자 하나만. 추측하지 말고 단락에 적힌 내용으로만 고르라.\n단락: '
)
P_IND = (
    "너는 정부 지원사업 문서를 분류한다. 아래 '단락'은 어떤 지원사업이나 과제의 성과지표·성과목표 부분이다(표를 한 줄로 편 글이라 낱말이 이어져 있다). 세 가지를 JSON 한 줄로만 답하라.\n"
    "1) 유형: 지표들이 주로 무엇을 재는가. A = 기술개발(기술 성능, 시제품, 특허, 프로그램 등록) / B = 사업화·판로(매출, 수출, 계약, 상용화, 인증) / C = 인력양성·교육(교육 인원, 수료생) / "
    "D = 기반구축·장비(장비·센터·플랫폼 구축, 지원기업 수, 활용 건수) / E = 고용창출(신규 채용, 일자리) / F = 기타(만족도, 예산 집행률, 행사, 계획 수립 등).\n"
    '2) 종류: 지표 목록에 실제로 들어 있는 것만 모두 고른다. "고용"(신규 채용·고용·일자리 인원), "매출", "특허"(특허·프로그램 등록·지식재산), "기업수"(지원·수혜 기업 수), "교육"(교육·양성 인원), "기타".\n'
    "3) 채용목표: 신규 채용·고용·일자리 목표 인원이 적혀 있으면 그 숫자, 없으면 null.\n"
    '예1) "매출증가율 10% 재무제표, 특허출원 2건, 신규인력채용 3명 재직증명서, 만족도 90점" → {"유형": "B", "종류": ["매출", "특허", "고용", "기타"], "채용목표": 3}\n'
    '예2) "교육 수료 120명, 교육과정 운영 6회, 만족도 85점" → {"유형": "C", "종류": ["교육", "기타"], "채용목표": null}\n'
    '예3) "시험장비 구축 5종, 장비 활용 40건, 지원기업 20개사" → {"유형": "D", "종류": ["기업수", "기타"], "채용목표": null}\n'
    '예4) "검출 정확도 95%, 처리속도 1초 이내, 프로그램등록 1건" → {"유형": "A", "종류": ["특허", "기타"], "채용목표": null}\n'
    "단락에 없는 것은 넣지 마라.\n단락: "
)


def phrases(text: str) -> list[str]:
    parts = [part.strip(" :：-·,") for part in SPLIT.split(text)]
    return [part[:150] for part in parts if len(part) >= 6][:20] or [text[:150]]


def parse_answer(answer: str, side: str) -> tuple[str, int | None]:
    """Read only the requested fields. Recover partial JSON at the token limit."""
    if side not in ("obj", "ind"):
        raise ValueError("Invalid side")
    found = re.search(r"\{.*?\}", answer, re.S)
    try:
        record = json.loads(found[0]) if found else {}
    except json.JSONDecodeError:
        record = {}
    if not record:
        if code := re.search(r'"유형"\s*:\s*"?([A-F])', answer):
            record["유형"] = code[1]
        if kinds := re.search(r'"종류"\s*:\s*\[(.*?)\]', answer, re.S):
            record["종류"] = re.findall(r'"([^"]+)"', kinds[1])
        if amount := re.search(r'"채용목표"\s*:\s*(\d+(?:\.\d+)?)', answer):
            record["채용목표"] = amount[1]
    label = TYPE_CODES.get(str(record.get("유형", "")).strip().upper()[:1])
    if label is None:
        raise ValueError("The model did not return a recognized class")
    if side == "obj":
        return label, None
    kinds = record.get("종류")
    try:
        numeric = math.isfinite(float(record.get("채용목표")))
    except (TypeError, ValueError):
        numeric = False
    present = (isinstance(kinds, list) and "고용" in kinds) or numeric
    if "채용" in record:
        present = str(record["채용"]).strip().startswith("있")
    return label, int(present)


def _local_path(directory: Path) -> str:
    if str(directory).startswith(("//", "\\\\")) or not (directory / "config.json").is_file():
        raise ValueError("Supply a local model directory containing config.json")
    return str(directory.resolve(strict=True))


def _offline() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def _scores(vectors: np.ndarray, anchors: dict) -> np.ndarray:
    return np.stack([(vectors @ refs.T).max(axis=1) for refs in anchors.values()], axis=1)


def embedding_labels(paragraphs: pd.DataFrame, directory: Path) -> list[tuple[str, int | None]]:
    path = _local_path(directory)
    _offline()
    from sentence_transformers import SentenceTransformer

    encoder = SentenceTransformer(
        path, device="cpu", local_files_only=True, trust_remote_code=False
    )
    encoder.max_seq_length = 128

    def encode(parts):
        return encoder.encode(
            parts, batch_size=64, normalize_embeddings=True, show_progress_bar=False
        )

    type_refs = {key: encode(TYPE_ANCH[key]) for key in TYPES}
    kind_refs = {key: encode(values) for key, values in KIND_ANCH.items()}
    hire_index = list(kind_refs).index("신규채용·고용")
    groups = [phrases(text) for text in paragraphs.text]
    vectors = encode([part for group in groups for part in group])
    scores = _scores(vectors, type_refs)
    kinds = _scores(vectors, kind_refs)
    hires = (kinds.argmax(axis=1) == hire_index) & (kinds.max(axis=1) >= THRESHOLD)
    labels = []
    offset = 0
    for side, parts in zip(paragraphs.side, groups, strict=True):
        end = offset + len(parts)
        label = TYPES[scores[offset:end].mean(axis=0).argmax()]
        labels.append((label, int(hires[offset:end].any()) if side == "ind" else None))
        offset = end
    return labels


def language_labels(paragraphs: pd.DataFrame, directory: Path) -> list[tuple[str, int | None]]:
    path = _local_path(directory)
    _offline()
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        path,
        dtype=torch.bfloat16,
        local_files_only=True,
        trust_remote_code=False,
        use_safetensors=True,
    ).eval()
    labels = []
    with torch.inference_mode():
        for row in paragraphs.itertuples():
            prefix = P_OBJ if row.side == "obj" else P_IND
            tokens = tokenizer.apply_chat_template(
                [{"role": "user", "content": prefix + row.text[:600]}],
                add_generation_prompt=True,
                return_tensors="pt",
                enable_thinking=False,
            )
            ids = tokens if torch.is_tensor(tokens) else tokens["input_ids"]
            output = model.generate(
                ids, max_new_tokens=14 if row.side == "obj" else 64, do_sample=False
            )
            answer = tokenizer.decode(output[0, ids.shape[1] :], skip_special_tokens=True)
            labels.append(parse_answer(answer, row.side))
    return labels


def infer_labels(frame: pd.DataFrame, encoder: Path, language_model: Path) -> pd.DataFrame:
    """Keep paragraph text and decisions in memory. Retain the source row order."""
    _local_path(encoder)
    _local_path(language_model)
    rows = _prepare(frame)
    if rows.empty or rows.text.eq("").any():
        raise ValueError("Expected nonempty paragraphs")
    rows["key"] = paragraph_key(rows)
    unique = rows.drop_duplicates("key")
    for method, run, path in (
        ("emb", embedding_labels, encoder),
        ("llm", language_labels, language_model),
    ):
        predictions = pd.DataFrame(run(unique, path), index=unique.key, columns=["type", "hire"])
        rows[method + "_type"] = rows.key.map(predictions["type"])
        rows[method + "_hire"] = rows.key.map(predictions["hire"]).astype("Int64")
    return rows.drop(columns="key")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--encoder", required=True, type=Path)
    parser.add_argument("--language-model", required=True, type=Path)
    args = parser.parse_args()
    frame = pd.read_csv(args.csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    labels = infer_labels(frame, args.encoder, args.language_model)
    print(json.dumps(classify(labels), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
