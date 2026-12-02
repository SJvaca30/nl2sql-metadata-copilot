# 구조 설명

## 해결하려는 문제

SAP BW 같은 데이터 웨어하우스(DW)는 테이블·컬럼 이름이 `MATNR`, `NETWR`, `GJAHR` 같은 약어 코드로만 구성되고 설명이 비어 있는 경우가 많다. 이 스키마만 LLM에 제공하고 "2013년 매출"을 질의하면, 문법상 유효하지만 결과가 틀린 SQL이 생성된다.

- 매출이 할인 전 금액(`BRTWR`)인지 할인 후 금액(`NETWR`)인지 구분할 수 없다.
- 연도가 달력 연도(`ZKJAHR`)인지 7월에 시작하는 회계 연도(`GJAHR`)인지 구분할 수 없다.
- 동일한 이름 `KUNNR`이 인터넷 판매에서는 개인 고객을, 리셀러 판매에서는 리셀러를 가리킨다.

반면 수백 개 컬럼의 설명을 사람이 처음부터 모두 작성하는 방식은 소요 시간이 과도하다.

## 해결 방안: 두 가지 프로세스

### ① 메타데이터 관리 프로세스 (`copilot/profiler.py` → `copilot/agents/drafter.py` → 승인)

1. **프로파일링**: 컬럼별로 형식, NULL 비율, 고유값 수, 빈도 상위 값, 최솟값·최댓값을 추출한다. 값이 겹치는 컬럼 쌍으로 조인 후보도 식별한다(한쪽 컬럼이 기본 키처럼 모든 값이 고유하고, 다른 쪽 값의 95% 이상이 그 안에 포함될 때).
2. **초안 에이전트**: 프로파일을 근거로 컬럼의 한글 이름·설명·코드값 의미 초안을 생성한다(신뢰도·근거 포함).
3. **승인**: 데이터 담당자가 컬럼 단위로 승인하거나 수정한다. 질의 처리 프로세스는 **승인된 메타데이터만** 근거로 사용한다.

### ② 질의 처리 프로세스 (`copilot/agents/coordinator.py`)

| 단계 | 담당 | 역할 |
|---|---|---|
| 검색 | `retriever.py` | 승인 메타데이터에서 질문과 관련된 컬럼 설명을 검색한다. BM25(키워드)와 bge-m3 임베딩(의미) 결과를 RRF로 결합한다 |
| 생성 | `sql_writer.py` | 스키마, 검색된 설명, 조인 경로, 업무 용어집을 바탕으로 SELECT 문 하나를 생성한다 |
| 검증 | `gate.py` | sqlglot으로 구문 트리를 검사한다. 단일 문장, 조회 전용, 허용 테이블 한정, 위험 함수 금지, LIMIT 강제 |
| 실행 | `executor.py` | 읽기 전용 연결(`mode=ro`), 시간 제한, EXPLAIN 선행. 결과 0건과 오류를 구분한다 |
| 자기교정 | 코디네이터 | 실행에 실패하면 오류 메시지를 포함해 최대 2회 재생성한다. 쓰기 시도처럼 재생성으로 해결되지 않는 오류는 즉시 중단한다 |
| 답변 | 코디네이터 | 결과 표와 근거(생성 에이전트가 사용한 컬럼의 승인된 정의, 실행한 SQL)를 함께 제공한다 |
| 보완 요청 | `catalog.py` | 근거가 부족하면 답변하지 않고 `catalog/requests.jsonl`에 기록해 ① 메타데이터 관리 프로세스로 전달한다 |

## 안전장치: 프롬프트가 아닌 코드로 강제

| 계층 | 차단 대상 | 검증 |
|---|---|---|
| 게이트(`gate.py`) | 쓰기·관리 문법, 다중 문장, 허용 목록 외 테이블, 위험 함수, LIMIT 누락 | `tests/test_gate.py` |
| 읽기 전용 연결 | 게이트를 비활성화해도 쓰기 실패 | `test_executor_connection_is_read_only` |
| Claude Code 훅(`hooks/block_dml.py`) | 개발 중 에이전트가 셸에서 DW 파일에 쓰는 명령(exit 2로 차단) | `tests/test_hook_and_ex.py` |

## 데이터

Microsoft AdventureWorksDW(MIT)의 12개 테이블을 SAP ECC 필드 명명 관례로 변경했다(`scripts/mapping.py`). 변경 전 이름과 직접 작성한 한글 설명은 정답 데이터(`evals/gold_catalog.json`)로만 사용하며, 앱은 이 파일을 읽지 않는다. 고객 이름·메일·전화·주소 컬럼은 포함하지 않았다.

| 코드 | 원래 이름 | 의미 |
|---|---|---|
| ZSDWEB / ZSDRSL | FactInternetSales / FactResellerSales | 인터넷 / 리셀러 판매 실적 |
| ZMARA, ZT023, ZT179 | DimProduct, …Subcategory, …Category | 제품, 하위 분류, 분류 |
| ZKNA1 / ZKNVV | DimCustomer / DimReseller | 개인 고객 / 리셀러 |
| ZSCAL | DimDate | 달력(회계 연도는 7월 시작) |
| ZADRC, ZTVKO, ZKONP, ZTCURC | Geography, SalesTerritory, Promotion, Currency | 지역, 판매 지역, 프로모션, 통화 |

## 평가 방법

- 개발셋 질문 45개(한국어)와 정답 SQL(`evals/questions.jsonl`). 메타데이터 없이 오답이 발생하기 쉬운 원인별로 분류했다: 업무 규칙 10, 코드값 10, 날짜·회계연도 7, 조인 경로 13, 단순 집계 5. 시험셋 55개(`evals/questions_test.jsonl`)도 같은 분류를 따른다: 업무 규칙 12, 코드값 12, 날짜·회계연도 10, 조인 경로 14, 단순 집계 7.
- 동일한 질문을 세 가지 방식으로 실행한다: 스키마만 / 승인 전 초안 / 승인 메타데이터.
- 실행 정확도(EX): 정답 SQL과 예측 SQL의 실행 결과가 같으면 정답으로 판정한다. 숫자는 소수 둘째 자리까지 비교하고, 정답 SQL에 ORDER BY가 없으면 행 순서는 비교하지 않는다. 예측 결과가 정답 컬럼을 모두 포함하면 정답으로 판정한다(`evals/ex.py`).
- 승인 단계 시뮬레이션: 데이터 담당자 대신 Claude(AI 코딩 도우미)가 컬럼 142개의 초안을 정답표와 대조해 same / partial / wrong으로 판정하고 사유를 기록했다(`catalog/review_verdicts.json`). same은 초안 그대로, 나머지는 정답 설명으로 수정해 승인한 것으로 기록했다(`scripts/review_drafts.py`, `catalog/review_log.json`).
  - 초기에는 로컬 7B 모델에 판정을 맡겼으나, 「운송비」와 「운임」을 서로 다른 개념으로 판정하는 등 결과가 불안정해 채택하지 않았다.
  - 판정 기준: same = 동일 대상, partial = 유사하지만 SQL에서 다른 컬럼·값을 선택하게 만드는 차이(금액 종류, 달력/회계 연도, 코드값 누락), wrong = 다른 대상.
