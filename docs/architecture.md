# 구조 설명

## 풀려는 문제

SAP BW 같은 데이터 웨어하우스(DW)는 테이블·컬럼 이름이 `MATNR`, `NETWR`, `GJAHR` 같은 약어 코드뿐이고 설명이 비어 있는 경우가 많다. 이 스키마만 LLM에 주고 "2013년 매출"을 물으면, 그럴듯하지만 틀린 SQL이 나온다.

- 매출이 할인 전 금액(`BRTWR`)인지 할인 후 금액(`NETWR`)인지 모른다.
- 연도가 달력 연도(`ZKJAHR`)인지 7월에 시작하는 회계 연도(`GJAHR`)인지 모른다.
- 같은 이름 `KUNNR`이 인터넷 판매에서는 개인 고객, 리셀러 판매에서는 리셀러를 가리킨다.

그렇다고 수백 개 컬럼의 설명을 사람이 처음부터 다 쓰기는 너무 느리다.

## 해결: 두 개의 고리

### ① 메타데이터 고리 (`copilot/profiler.py` → `copilot/agents/drafter.py` → 승인)

1. **프로파일링**: 컬럼마다 형식, NULL 비율, 고유값 수, 자주 나오는 값, 최소·최대를 뽑는다. 값이 겹치는 컬럼 쌍으로 조인 후보도 찾는다(한쪽이 기본 키처럼 값이 모두 다르고, 다른 쪽 값의 95% 이상이 그 안에 있을 때).
2. **초안 에이전트**: 프로파일을 근거로 컬럼의 한글 이름·설명·코드값 뜻 초안을 만든다(신뢰도·근거 포함).
3. **승인**: 데이터 담당자가 컬럼 단위로 승인하거나 고친다. 질의 고리는 **승인된 것만** 근거로 쓴다.

### ② 질의 고리 (`copilot/agents/coordinator.py`)

| 단계 | 담당 | 하는 일 |
|---|---|---|
| 검색 | `retriever.py` | 승인 메타데이터에서 질문과 관련된 컬럼 설명을 찾는다. BM25(키워드)와 bge-m3 임베딩(의미)을 RRF로 합친다 |
| 생성 | `sql_writer.py` | 스키마 + 검색된 설명 + 조인 경로 + 업무 용어집으로 SELECT 하나를 만든다 |
| 검증 | `gate.py` | sqlglot으로 구문 트리를 검사한다. 문장 하나, 조회만, 허용 테이블만, 위험 함수 금지, LIMIT 강제 |
| 실행 | `executor.py` | 읽기 전용 연결(`mode=ro`), 시간 제한, EXPLAIN 먼저. 0건과 오류를 구분한다 |
| 자기교정 | 코디네이터 | 실행이 실패하면 오류 메시지를 붙여 최대 2번 다시 생성한다. 쓰기 시도처럼 다시 해도 안 되는 오류는 바로 멈춘다 |
| 답변 | 코디네이터 | 결과 표와 근거(생성 에이전트가 쓴 컬럼의 승인된 정의, 실행한 SQL)를 함께 낸다 |
| 보완 요청 | `catalog.py` | 근거가 모자라면 답하지 않고 `catalog/requests.jsonl`에 남겨 ①로 돌려보낸다 |

## 안전장치는 프롬프트가 아니라 코드

| 층 | 무엇이 막나 | 확인 |
|---|---|---|
| 게이트(`gate.py`) | 쓰기·관리 문법, 여러 문장, 허용 밖 테이블, 위험 함수, LIMIT 없음 | `tests/test_gate.py` |
| 읽기 전용 연결 | 게이트를 끄더라도 쓰기 실패 | `test_executor_connection_is_read_only` |
| Claude Code 훅(`hooks/block_dml.py`) | 개발 중 에이전트가 셸에서 DW 파일에 쓰는 명령(exit 2로 차단) | `tests/test_hook_and_ex.py` |

## 데이터

Microsoft AdventureWorksDW(MIT)의 12개 테이블을 SAP ECC 필드 이름 관례로 바꿨다(`scripts/mapping.py`). 바꾸기 전 이름과 직접 쓴 한글 설명은 정답(`evals/gold_catalog.json`)으로만 쓰고, 앱은 읽지 않는다. 고객 이름·메일·전화·주소 컬럼은 싣지 않았다.

| 코드 | 원래 이름 | 뜻 |
|---|---|---|
| ZSDWEB / ZSDRSL | FactInternetSales / FactResellerSales | 인터넷 / 리셀러 판매 실적 |
| ZMARA, ZT023, ZT179 | DimProduct, …Subcategory, …Category | 제품, 하위 분류, 분류 |
| ZKNA1 / ZKNVV | DimCustomer / DimReseller | 개인 고객 / 리셀러 |
| ZSCAL | DimDate | 달력(회계 연도는 7월 시작) |
| ZADRC, ZTVKO, ZKONP, ZTCURC | Geography, SalesTerritory, Promotion, Currency | 지역, 판매 지역, 프로모션, 통화 |

## 평가 방법

- 질문 45개(한국어)와 정답 SQL(`evals/questions.jsonl`). 메타데이터 없이 틀리기 쉬운 이유로 나눴다: 업무 규칙 10, 코드값 10, 날짜·회계연도 7, 조인 경로 13, 단순 집계 5.
- 같은 질문을 세 방식으로 돌린다: 스키마만 / 승인 전 초안 / 승인 메타데이터.
- 실행 정확도(EX): 정답 SQL과 예측 SQL의 실행 결과가 같으면 맞음. 숫자는 소수 둘째 자리로 맞추고, 정답에 ORDER BY 가 없으면 행 순서는 보지 않는다. 예측이 정답 컬럼을 모두 포함하면 맞음으로 본다(`evals/ex.py`).
- 승인 단계 시뮬레이션: 데이터 담당자 대신 Claude(AI 코딩 도우미)가 컬럼 142개의 초안을 정답표와 대조해 same / partial / wrong 으로 판정하고 이유를 적었다(`catalog/review_verdicts.json`). same 은 초안 그대로, 나머지는 정답 설명으로 고쳐 승인한 것으로 기록했다(`scripts/review_drafts.py`, `catalog/review_log.json`).
  - 처음에는 로컬 7B 모델에게 판정을 맡겼지만 「운송비」와 「운임」을 다르다고 하는 등 판정이 불안정해 쓰지 않았다.
  - 판정 기준: same = 같은 대상, partial = 비슷하지만 SQL에서 다른 컬럼·값을 고르게 만드는 차이(금액 종류, 달력/회계 연도, 코드값 누락), wrong = 다른 대상.
