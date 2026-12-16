# 실행 방법과 입력 자료

## 집계표로 확인할 수 있는 결과

저장소에는 [여섯 개의 집계표](../results/)가 있다. 기업 식별자, 사업장별 가입자 기록, 조사 응답 원문, 지원 대장과 내부 문서는 포함하지 않았다. 프로젝트 루트에서 다음 명령을 실행한다.

```sh
uv sync --locked
uv run ulsan-rd verify
uv run ulsan-rd render --out outputs/figures
```

`verify`는 연도별 추정치로 지원 전 평균과 세 가지 기준의 추가 격차를 계산한다. 증가·유지·감소 건수의 합과 분석 대상별 분모를 대조하고, 고용이 줄어든 기업이 보고한 신규고용 인원의 비중도 산출한다. `render`는 동일한 검사를 마친 뒤 그림 두 개를 PNG와 PDF로 저장한다.

| 표 | 관측 단위 | 수록 내용 |
|---|---|---|
| [panel](../results/panel.csv) | 모형 | 조사와 연금 기준의 회귀계수 및 95% 신뢰구간 |
| [events](../results/events.csv) | 사업·상대 연도 | 수혜 기업 수와 대조군 대비 연간 고용증가율 격차 |
| [contrasts](../results/contrasts.csv) | 사업·비교 기준 | 지원 연도 추가 격차 및 95% 신뢰구간 |
| [flows](../results/flows.csv) | 분석 집단 | 연말 가입자 수가 증가·유지·감소한 관측 건수 |
| [totals](../results/totals.csv) | 분석 집단 | 신규 취득 건수 또는 보고 인원과 연말 가입자 수 증감 |
| [reports](../results/reports.csv) | 성과조사 표본 전체 | 신규고용을 보고한 기업 수, 관측 건수, 보고 인원 |

계수와 신뢰구간은 로그 단위로 소수점 여섯째 자리까지 기록했다. 연도별 추정치의 오차는 동일 기업에서 서로 상관될 수 있다. 추가 격차의 신뢰구간은 원자료로 추정한 공분산 행렬을 사용했다. 연도별 구간의 양 끝을 빼면 이 값을 복원할 수 없다.

## 기업별 자료로 모형 추정하기

아래 명령은 자료 이용 권한이 있는 연구자를 위한 것이다. 분석 단위와 시점을 맞춘 UTF-8 CSV를 저장소 밖에 준비한다. 파일명은 경로 예시이며, 입력 변수와 표본 선정 기준은 각 방법 문서에 정리했다.

```sh
uv run ulsan-rd fit panel ../inputs/survey.csv --out outputs/survey
uv run ulsan-rd fit panel ../inputs/pension.csv --inference cluster_t --out outputs/pension
uv run ulsan-rd fit events ../inputs/events.csv --out outputs/events
uv run ulsan-rd fit flows ../inputs/flows.csv --out outputs/flows
```

| 입력 | 주요 준비 과정 | 비교할 출력 |
|---|---|---|
| [survey](panel.md) | 기업별 연간 지출과 전년 매출을 이듬해 종사자 수에 연결 | `panel.csv`의 `survey_continuous` |
| [pension](panel.md#samples-and-inference) | 월별 자료가 확보된 244건을 선별하고 두 연말 가입자 수를 추가 | `panel.csv`의 `pension_continuous`, `pension_binary` |
| [events](events.md) | 연도별 인원과 사업별 적격 명부를 `build_event_stack`으로 결합 | `events.csv`에서 `sample=available`, `contrasts.csv`에서 같은 표본의 `window=award` |
| [flows](flows.md) | 월별 취득·상실을 연간 집계하고, 사업별 신규고용 실적을 기업·연도 단위로 합산 | `flows.csv`, `totals.csv`, 보조 분석 `rank.csv` |

`fit`은 표준오차, 추가 사양과 표본 진단을 포함해 분석별 결과를 저장한다. 기존 출력 파일을 보호하기 위해 재실행할 때는 새 디렉터리를 지정한다. 새 자료에 적용할 때는 사업별 대조군의 정의, 관측 기간, 업종 분류부터 맞춰야 한다.

## 검증

```sh
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

공개 테스트는 집계표 간 일치 여부, 통계량 계산, 입력 오류 처리와 그림 생성을 검사한다. 아래 환경 변수에 해당 입력 파일의 경로를 지정하면 논문 표본을 다시 추정해 관측 건수, 계수, 신뢰구간과 고용 실적을 비교하는 테스트도 실행한다.

| 환경 변수 | 파일 |
|---|---|
| `ULSAN_RD_SURVEY_CSV` | survey.csv |
| `ULSAN_RD_PENSION_CSV` | pension.csv |
| `ULSAN_RD_EVENTS_CSV` | events.csv |
| `ULSAN_RD_FLOWS_CSV` | flows.csv |

## 부가 분석

[측정 기준 비교](measurement.md)는 지출을 응답한 회차와 고용자료의 출처를 각각 바꿔 본다. 네 가지 기준에서 동시 증가로 집계된 건수와 개별 관측의 판정이 달라지는 건수를 구분한다. 월별 전체 기록이 있으면 연말 기준과 연평균 기준도 비교할 수 있다.

[공고문 분석](policy.md)은 검토한 문단에서 고용 요건을 추출하고 문서, 조항, 사업 연도를 연결한다. 공통 부록의 조건은 적용 대상이 확인될 때까지 개별 사업에 배정하지 않는다. 원문과 내부 검토표는 별도의 접근 권한이 필요하다.
