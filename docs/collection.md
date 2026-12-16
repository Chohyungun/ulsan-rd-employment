# 국민연금 사업장과 중기부 과제 자료 수집

공공데이터포털에서 [국민연금 가입 사업장 내역](https://www.data.go.kr/data/15083277/fileData.do)과
[중소기업기술개발과제정보](https://www.data.go.kr/data/3044610/fileData.do)를 받는다.
두 자료의 수집 단위는 게시 파일 한 개다. 한 파일에 여러 사업연도가 함께 실리기도 한다.

[수집 코드](../src/ulsan_rd/collect.py) · [사업장 연결과 조사표 정제](preparation.md)

## 실행

패키지를 설치한 환경에서 실행한다. 아래 PowerShell 예시의 `$private`에는 저장소 밖에 있는
접근 제한 폴더의 절대경로를 지정한다. 명령마다 새 출력 폴더를 사용한다. 정제본에도
사업장명과 등록번호 일부, 과제명 등이 남으므로 원본과 같은 수준으로 관리한다.

```powershell
$private = Read-Host "자료를 보관할 폴더의 절대경로"
python -m ulsan_rd.collect nps --download --output "$private/pension"
python -m ulsan_rd.collect mss --download --output "$private/projects"
```

현재 게시본을 먼저 받고 포털이 반환한 과거 게시본 목록을 순서대로 읽는다. 이 수집 절차는
인증키를 받지 않으며 과거 목록을 한 번에 반환하는 파일 게시판 형식에 의존한다.
파일 사이에 국민연금은 20초, 중기부는 5초를 둔다. `--limit 1`은 현재 게시본만 받는다.
내려받은 원본은 처리 후 지운다. `--keep-raw`를 쓰면 원본도 결과 폴더에 남는다.
지역을 제한해도 국민연금 **원본은 전국 자료**다.

보안문자, 접근 제한, 목록 형식 변경이나 잘못된 파일을 만나면 중단한다. 전체 처리를
마쳐야 결과 폴더가 생긴다. 직접 받은 CSV 또는 CSV.GZ가 있으면 `--download` 대신
`--input`에 최신 게시본부터 나열한다. 이때 네트워크 요청은 없으며 입력 파일은 유지한다.

```powershell
python -m ulsan_rd.collect nps --input "$private/new.csv" "$private/old.csv.gz" --output "$private/months"
python -m ulsan_rd.collect mss --input "$private/annual.csv" --output "$private/awards"
```

## 월별 사업장

시도 코드가 31이거나 주소가 ‘울산’으로 시작하는 행을 남긴다. `--nationwide`는 전국을
보존한다. 연구에서 사용한 지역 외 사업장 선별을 적용하려면 대신 `--register`에
`unit, biz, name` 열을 가진 별도 UTF-8 CSV를 지정한다. `biz`는 등록번호 전체,
`name`은 기업명이다. 한 기업의 명칭이 여럿이면 같은 `unit`에 여러 행을 둔다.
지역 밖에서는 등록번호 앞 여섯 자리와 정규화한 두 글자 이상의 이름이 모두 일치해야 한다.
이 조건으로 남긴 행은 기업 연결 후보이며, 동명이거나 같은 번호를 공유하는 사업장이 있을 수 있다.

`nps.csv.gz`에는 원자료의 사업장 행을 유지한다. 여러 파일에 같은 자료월이 있으면
먼저 읽은 파일을 쓴다. 같은 파일 안의 복수 행은 사업장 이력을 구성할 때 합산한다.

| 열 | 내용 |
| --- | --- |
| `ym`, `adpt`, `scsn` | 자료생성년월(YYYYMM), 적용일과 탈퇴일(YYYYMMDD) |
| `name`, `bn6`, `in_ulsan` | 사업장명, 등록번호 앞 여섯 자리, 울산 소재 여부 |
| `n`, `acq`, `loss` | 가입자 수, 신규 취득자 수, 상실 가입자 수 |
| `status`, `wtype`, `sgg`, `ind`, `indnm` | 가입 상태, 사업장 형태, 시군구, 업종 코드와 명칭 |

자료월 오류는 처리를 중단한다. 읽을 수 없는 날짜, 짧은 번호와 잘못된 인원수는 결측으로
남긴다. 연결 전에 결측을 확인한다. `ulsan_rd.linkage`가 이 파일과 기업 명부를 받아
사업장 이력을 구성하고 기업별 월 자료를 만든다. 후속 계산은 [가입자 증감](flows.md)과
[관측 기간별 비교](measurement.md)를 따른다.

```powershell
python -m ulsan_rd.collect nps --download --register "$private/register.csv" --output "$private/screened"
python -m ulsan_rd.linkage "$private/screened/nps.csv.gz" "$private/register.csv" --out "$private/linked"
```

## 연도별 과제

`mss.csv.gz`는 사업연도(`year`), 과제번호(`project_id`), 과제명(`title`), 사업명(`program`),
공고명(`notice`), 주관기관(`lead_org`), 관리기관(`mgmt_org`), 전문기관(`agency`),
기술분류(`tech_class`)를 담는다. 사업명이 없으면 세부사업, 내역사업명 순으로 쓴다.
세부공고는 공고명에 넣지 않는다. 사업연도는 행에서 읽으며 누락된 열은 비워 둔다.

연도, 과제번호, 공백을 뺀 과제명과 주관기관이 같은 경우 첫 행을 남긴다.
과제번호가 없는 두 행은 나머지 세 항목으로 비교한다. 이 세 항목 중 하나라도
결측이면 행을 유지한다. 이름을 기준으로 주관기관과 사업장을 연결할 때에는 동명 기관이
여럿일 수 있다. [지원 전후 분석](events.md)에 필요한 기업별 최초 지원연도와 대조군은
연결 결과를 검토한 뒤 별도로 구성한다.

## 수집 범위 점검

`manifest.csv`에 파일 순번, SHA-256, 문자 인코딩, 자료 기간, 원본 행 수와 최종 행 수를
기록한다. `incomplete`는 국민연금의 경우 이름·번호·적용일·인원수 중 하나 이상이
빠진 행 수이며, 과제의 경우 연도·과제명·주관기관 중 하나 이상이 빠진 행 수다.
같은 달의 재게시본이나 여러 해를 합친 게시본이 있을 수 있으므로 `periods`를 대조한다.

연구 당시 국민연금 추출본은 2015년 11월부터 2026년 10월까지 132개월이며 울산 소재
사업장 행은 1,174,960개였다. 중기부 합본은 게시 파일 17개에서 80,783행이었으며
기존 합본에 위 중복 기준을 적용하면 74,342행이 남는다. 이후 추가되거나 수정된
게시본에서는 수치가 달라질 수 있다. 이 저장소에는 원자료와 연결 명부를 포함하지 않는다.
