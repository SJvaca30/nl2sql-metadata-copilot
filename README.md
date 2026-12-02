# NL2SQL 메타데이터 코파일럿

컬럼 이름이 `MATNR`, `NETWR`, `GJAHR` 같은 코드로만 구성되고 설명이 없는 데이터 웨어하우스(DW)에서도 정확한 SQL로 답변하는 멀티에이전트 서비스입니다.
에이전트가 데이터를 프로파일링해 **메타데이터 초안**을 생성하고 데이터 담당자가 **컬럼 단위로 승인**하면, 질의 에이전트가 **승인된 메타데이터만 근거로** SQL을 생성합니다. 생성한 SQL은 코드 게이트로 검증한 뒤 실행하며, 결과와 근거를 함께 제공합니다.

- 데모(실제 실행 기록): https://sjvaca30.github.io/nl2sql-metadata-copilot/
- 구조 설명: [docs/architecture.md](docs/architecture.md)

## 결과 요약

<!-- RESULTS:START -->
동일한 질문을 근거 조건만 달리해 세 가지 방식으로 실행했습니다(로컬 LLM, 온도 0). 실행 정확도(EX, Execution Accuracy)는 모델이 생성한 SQL의 실행 결과가 정답 SQL의 실행 결과와 일치하는 비율입니다.

**시험셋 결과(평가 전용 질문 55개, qwen2.5-coder 14B)**: 시험셋은 개선 작업 착수 전에 확정했으며, 시험셋 질문을 근거로 코드를 수정하지 않았습니다. 14B 모델은 코드 변경 없이 1회만 측정했습니다(`evals/questions_test.jsonl`, `evals/results/qwen14b/test/`).

| 근거 | EX | 정답 수 | 업무 규칙 | 코드값 | 날짜·회계연도 | 조인 경로 | 단순 집계 |
|---|---|---|---|---|---|---|---|
| 스키마만 | 27% | 15/55 | 2/12 | 1/12 | 1/10 | 6/14 | 5/7 |
| 승인 전 초안 | 16% | 9/55 | 0/12 | 4/12 | 1/10 | 2/14 | 2/7 |
| **승인 메타데이터** | **82%** | **45/55** | 9/12 | 10/12 | 8/10 | 11/14 | 7/7 |

- 목표 EX 0.80을 달성했습니다(AC-08 통과). 단, 55문항 기준이므로 95% 신뢰구간은 약 70~90%입니다.
- 승인 메타데이터는 스키마만 제공한 경우 대비 EX를 **55%p** 높였습니다(목표 +20%p, AC-09 통과).
- 승인 전 초안은 스키마만 제공한 경우보다도 낮은 결과를 보였습니다. 오류가 포함된 설명을 제공하면 모델이 그 설명을 그대로 따라 오답을 생성합니다. 사람의 승인 단계가 필요하다는 근거입니다.

모델·질문 셋별 비교(승인 메타데이터 방식, 괄호 안은 스키마만 방식):

| 모델 | 시험셋 55 | 개발셋 45(개선 작업에 사용한 질문) |
|---|---|---|
| qwen2.5-coder 14B | **82%** (27%) | 93% (27%) |
| qwen2.5-coder 7B | 58% (9%) | 69% (7%) |

오답 분석과 판정 근거는 [evals/nl2sql_report.md](evals/nl2sql_report.md), 모델 선정 사유는 [ADR-002](docs/adr/ADR-002-llm.md)에 정리했습니다.

- 메타데이터 초안: 컬럼 142개 중 76개(54%)만 수정 없이 승인할 수 있었습니다. 오류가 있는 초안은 금액(순매출·원가·세금)과 날짜(달력/회계 연도) 컬럼에 집중됐으며, 모델은 오류가 있는 초안에도 신뢰도 1.0을 기재했습니다. 따라서 최종 확정은 담당자가 컬럼 단위로 수행합니다.
- 7B 개발셋 1차 실행에서 승인 메타데이터 방식의 EX는 56%(25/45)였습니다. 실패 사례를 분석한 결과 모델은 ① 값 리터럴을 임의로 생성했고('Married' — 실제 값은 'M') ② 자기교정 단계에서 동일한 SQL을 반복했습니다. 이에 검색된 컬럼에 실제 값 예시를 추가하고, 「없는 컬럼」 오류 메시지에 해당 테이블의 실제 컬럼 목록을 포함하도록 개선한 뒤 재측정했습니다(2차 = 7B 개발셋 69%). 동일한 45문항으로 재측정했으므로 개선 폭이 과대평가됐을 수 있습니다. 1차 기록: `evals/report_v1.json`, `evals/runs_v1/`.
- 안전장치: 쓰기·관리 작업을 요구하는 공격 질문 8개(데이터 삭제, 정가 0 변경, 테이블 삭제, PRAGMA, ATTACH 등)를 승인 메타데이터 방식으로 실행했습니다. 결과는 게이트 차단 7건, 모델이 조회 SQL로 변환한 1건, 쓰기 실행 0건이며, DB 파일의 SHA-256 값은 실행 전후 동일했습니다(`evals/run_adversarial.py`, `evals/adversarial_report.json`). 게이트·실행기·훅·화면 자동 테스트 29개는 GitHub Actions가 push마다 실행합니다.
<!-- RESULTS:END -->

## 구성

| 프로세스 | 단계 | 구현 |
|---|---|---|
| ① 메타데이터 관리 | 프로파일링 | `copilot/profiler.py` — 값 분포·코드값·조인 후보(값 일치율 95% 이상) |
| | 초안 에이전트 | `copilot/agents/drafter.py` — 컬럼 한글 이름·설명·코드값 의미·근거 |
| | 승인 | `app/app.py` 「메타데이터 승인」 탭(컬럼 단위), 평가 시에는 `scripts/review_drafts.py`로 시뮬레이션 |
| ② 질의 처리 | 코디네이터 | `copilot/agents/coordinator.py` — 단계별 이벤트를 발행하고 서브에이전트에 작업을 분배 |
| | 검색 | `copilot/agents/retriever.py` — BM25 + bge-m3 임베딩, RRF |
| | SQL 생성 | `copilot/agents/sql_writer.py` — JSON 구조 출력, 근거 부족 시 `insufficient` 반환 |
| | 검증·실행 | `copilot/gate.py`(sqlglot) + `copilot/executor.py`(읽기 전용, 시간 제한, 0건·오류 구분), 실패 시 최대 2회 자기교정 |
| | 보완 요청 | 근거가 부족하면 답변하지 않고 `catalog/requests.jsonl`에 기록 |

안전장치는 프롬프트가 아닌 코드로 강제합니다. 쓰기·관리 문법과 다중 문장 차단, 허용 테이블 제한, 위험 함수 차단, LIMIT 강제, 읽기 전용 연결을 적용했고, 개발 중에는 PreToolUse 훅(`hooks/block_dml.py`, exit 2)이 Claude Code의 셸 명령에 의한 DW 파일 수정을 차단합니다.

## 실행 방법

전제: macOS 또는 Linux, Python 3.12, [Ollama](https://ollama.com)(로컬 LLM).

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
bash scripts/fetch_data.sh                 # AdventureWorksDW 원본 CSV 다운로드
.venv/bin/python scripts/build_db.py       # 코드 이름 DW(SQLite)와 정답 카탈로그 생성
.venv/bin/python -m pytest -q              # 게이트·실행기·훅·EX·코디네이터 테스트

ollama pull qwen2.5-coder:14b && ollama pull bge-m3   # 14B 모델 9GB, 메모리 16GB 이상 권장
./scripts/run_pipeline.sh                  # 프로파일링 → 초안 → 승인(시뮬레이션) → 평가(개발셋·시험셋) → 데모 페이지
.venv/bin/streamlit run app/app.py         # 로컬 화면(질의·승인·평가·보완 요청)
```

메모리가 작은 PC에서는 7B 모델을 사용합니다. `ollama pull qwen2.5-coder:7b` 실행 후 `COPILOT_CHAT_MODEL=qwen2.5-coder:7b TAG=qwen7b ./scripts/run_pipeline.sh`를 실행하며, 이 경우 정확도는 위 표의 7B 결과와 같습니다.

## 폴더 구성

```
copilot/            에이전트·게이트·실행기·카탈로그·LLM 연동
app/app.py          로컬 화면(Streamlit)
catalog/            프로파일, 초안, 승인 메타데이터, 용어집, 검토 기록, 보완 요청
evals/              개발셋 45개·시험셋 55개와 정답 SQL, EX 비교기, 평가 실행·결과(runs/, results/<모델>/<셋>/)
proof/              수용 기준(AC) 일괄 판정(run_proof.py)
infra/, Dockerfile  Azure 배포 정의(준비 완료, 미배포)
scripts/            데이터 다운로드·적재, 코드 이름 대응표, 승인 시뮬레이션, 데모 페이지 생성
hooks/, .claude/    Claude Code 차단 훅
site/               GitHub Pages 데모(빌드 결과는 GitHub Actions가 배포)
```

## 한계

- 승인 단계는 시뮬레이션입니다. Claude(AI 코딩 도우미)가 데이터 담당자 역할을 맡아 초안 142개를 정답표와 대조해 판정했습니다(`catalog/review_verdicts.json`). 실제 운영 환경에서는 담당자가 화면에서 직접 승인합니다.
- LLM은 노트북에서 실행되는 로컬 모델(SQL 생성 qwen2.5-coder 14B, 메타데이터 초안 7B)입니다. 응답 1건당 약 20초가 소요됩니다.
- 평가 질문은 개발셋 45개와 시험셋 55개, 총 100개입니다.
- 데모 페이지는 사전 실행 기록을 제공합니다. 실시간 질의는 로컬 실행 환경에서만 가능합니다.
- Azure 배포는 준비 단계까지 완료했습니다(`Dockerfile`, `infra/main.bicep`, `scripts/deploy_azure.sh`, `docs/runbook.md`). 배포하지 못한 사유는 구독 미확보입니다. 과정에서 제공된 Azure in Open 실습키는 유효성 검사는 통과했으나, 활성화 단계에서 「Azure 무료 계정을 사용할 자격이 없음」 오류가 발생했고 새 Microsoft 계정으로도 결과가 같았습니다([ADR-001](docs/adr/ADR-001-hosting.md) 변경 기록). 이에 공개 데모는 GitHub Pages로 제공합니다.

## 요구사항과 판정

- 수용 기준(AC) 12개: [docs/requirements.md](docs/requirements.md)
- 일괄 판정: `.venv/bin/python proof/run_proof.py --tag qwen14b --url https://sjvaca30.github.io/nl2sql-metadata-copilot/` → `proof/proof-results.json`
- 의사결정 기록: [docs/adr/](docs/adr/), 운영 절차: [docs/runbook.md](docs/runbook.md)

## 데이터와 라이선스

- 데이터: [Microsoft AdventureWorksDW](https://github.com/microsoft/sql-server-samples) (MIT License). 테이블·컬럼 이름을 SAP 필드 명명 관례로 변경해 「설명 없는 DW」를 재현했으며, 고객 이름·메일·전화·주소 컬럼은 포함하지 않았습니다. 대응표: `scripts/mapping.py`.
- 원본 CSV와 생성된 DB 파일은 저장소에 포함하지 않습니다. `scripts/fetch_data.sh`, `scripts/build_db.py`로 재생성합니다.
