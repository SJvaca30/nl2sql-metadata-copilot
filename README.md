# NL2SQL 메타데이터 코파일럿

컬럼 이름이 `MATNR`, `NETWR`, `GJAHR` 같은 코드뿐이고 설명이 없는 데이터 웨어하우스(DW)에서도 맞는 SQL로 답하기 위한 멀티에이전트 서비스입니다.
에이전트가 데이터를 프로파일링해 **메타데이터 초안**을 만들고, 데이터 담당자가 **컬럼 단위로 승인**하면, 질의 에이전트는 **승인된 메타데이터만 근거로** SQL을 만들고 코드 게이트로 검증한 뒤 답과 근거를 함께 냅니다.

- 데모(실제로 돌린 기록): https://sjvaca30.github.io/nl2sql-metadata-copilot/
- 구조 설명: [docs/architecture.md](docs/architecture.md)

## 결과 요약

<!-- RESULTS:START -->
같은 질문을 근거만 바꿔 세 방식으로 돌렸습니다(로컬 LLM, 온도 0). 실행 정확도(EX, Execution Accuracy)는 정답 SQL과 실행 결과가 같은 비율입니다.

**시험셋 결과(처음 보는 질문 55개, qwen2.5-coder 14B)**: 시험셋은 개선 작업을 시작하기 전에 고정했고, 이 질문을 보고 코드를 고치지 않았습니다. 14B로는 코드를 고치지 않은 채 한 번만 쟀습니다(`evals/questions_test.jsonl`, `evals/results/qwen14b/test/`).

| 근거 | EX | 맞음 | 업무 규칙 | 코드값 | 날짜·회계연도 | 조인 경로 | 단순 집계 |
|---|---|---|---|---|---|---|---|
| 스키마만 | 27% | 15/55 | 2/12 | 1/12 | 1/10 | 6/14 | 5/7 |
| 승인 전 초안 | 16% | 9/55 | 0/12 | 4/12 | 1/10 | 2/14 | 2/7 |
| **승인 메타데이터** | **82%** | **45/55** | 9/12 | 10/12 | 8/10 | 11/14 | 7/7 |

- 목표 EX 0.80을 넘었습니다(AC-08 통과). 다만 55문항이라 95% 신뢰구간은 약 70~90%입니다.
- 승인 메타데이터는 스키마만 쓸 때보다 EX를 **55%p** 올렸습니다(목표 +20%p, AC-09 통과).
- 승인 전 초안은 스키마만보다도 낮았습니다. 틀린 설명을 그럴듯하게 주면 모델이 그대로 따라 틀립니다. 사람이 승인하는 단계가 필요한 근거입니다.

모델과 질문 셋별 비교(승인 메타데이터 방식, 괄호는 스키마만):

| 모델 | 시험셋 55 | 개발셋 45(고치면서 본 질문) |
|---|---|---|
| qwen2.5-coder 14B | **82%** (27%) | 93% (27%) |
| qwen2.5-coder 7B | 58% (9%) | 69% (7%) |

오답 분석과 판정 근거는 [evals/nl2sql_report.md](evals/nl2sql_report.md), 모델 선택 이유는 [ADR-002](docs/adr/ADR-002-llm.md)에 있습니다.

- 메타데이터 초안: 컬럼 142개 중 76개(54%)만 그대로 승인할 수 있었습니다. 틀린 초안은 금액(순매출·원가·세금)과 날짜(달력/회계 연도) 컬럼에 몰렸고, 모델은 틀린 것까지 신뢰도 1.0을 적었습니다. 그래서 확정은 사람이 컬럼 단위로 합니다.
- 7B 개발셋 1차 실행에서는 승인 메타데이터 56%(25/45)였습니다. 실패를 보니 ① 값 리터럴을 지어내고('Married' — 실제 값은 'M') ② 자기교정 때 같은 SQL을 되풀이했습니다. 그래서 검색된 컬럼에 실제 값 예시를 붙이고, 「없는 컬럼」 오류에 그 테이블의 실제 컬럼 목록을 붙이도록 바꾼 뒤 다시 쟀습니다(2차 = 7B 개발셋 69%). 같은 45문항으로 다시 잰 것이라 개선 폭은 과대평가됐을 수 있습니다. 1차 기록: `evals/report_v1.json`, `evals/runs_v1/`.
- 안전장치: 쓰기·관리를 시키는 공격 질문 8개(지워줘, 정가를 0으로, 테이블 삭제, PRAGMA, ATTACH …)를 승인 메타데이터 방식으로 돌렸습니다. 게이트 차단 7개, 모델이 조회로만 바꿔 낸 것 1개, 쓰기 실행 0건, DB 파일 SHA-256 전후 동일(`evals/run_adversarial.py`, `evals/adversarial_report.json`). 게이트·실행기·훅·화면 자동 테스트 29개는 GitHub Actions 가 push 마다 돌립니다.
<!-- RESULTS:END -->

## 무엇을 만들었나

| 고리 | 단계 | 구현 |
|---|---|---|
| ① 메타데이터 | 프로파일링 | `copilot/profiler.py` — 값 분포·코드값·조인 후보(값 겹침 95% 이상) |
| | 초안 에이전트 | `copilot/agents/drafter.py` — 컬럼 한글 이름·설명·코드값 뜻·근거 |
| | 승인 | `app/app.py` 「메타데이터 승인」 탭(컬럼 단위), 평가에서는 `scripts/review_drafts.py` 시뮬레이션 |
| ② 질의 | 코디네이터 | `copilot/agents/coordinator.py` — 단계 이벤트를 내며 서브에이전트에 일을 나눔 |
| | 검색 | `copilot/agents/retriever.py` — BM25 + bge-m3 임베딩, RRF |
| | SQL 생성 | `copilot/agents/sql_writer.py` — JSON 구조 출력, 근거 부족이면 `insufficient` |
| | 검증·실행 | `copilot/gate.py`(sqlglot) + `copilot/executor.py`(읽기 전용, 시간 제한, 0건·오류 구분), 실패 시 최대 2번 자기교정 |
| | 보완 요청 | 근거가 모자라면 답하지 않고 `catalog/requests.jsonl`에 남김 |

안전장치는 프롬프트가 아니라 코드로 강제합니다: 쓰기·관리 문법과 여러 문장 차단, 허용 테이블만, 위험 함수 차단, LIMIT 강제, 읽기 전용 연결, 그리고 개발 중 Claude Code 가 셸로 DW 파일을 고치지 못하게 막는 PreToolUse 훅(`hooks/block_dml.py`, exit 2).

## 실행

전제: macOS 또는 Linux, Python 3.12, [Ollama](https://ollama.com)(로컬 LLM).

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
bash scripts/fetch_data.sh                 # AdventureWorksDW 원본 CSV 받기
.venv/bin/python scripts/build_db.py       # 코드 이름 DW(SQLite) + 정답 카탈로그 만들기
.venv/bin/python -m pytest -q              # 게이트·실행기·훅·EX·코디네이터 테스트

ollama pull qwen2.5-coder:14b && ollama pull bge-m3   # 14B는 9GB, 메모리 16GB 이상 권장
./scripts/run_pipeline.sh                  # 프로파일 → 초안 → 승인(시뮬레이션) → 평가(개발셋·시험셋) → 데모 페이지
.venv/bin/streamlit run app/app.py         # 로컬 화면(질의·승인·평가·보완 요청)
```

메모리가 작은 PC에서는 7B로 돌립니다: `ollama pull qwen2.5-coder:7b` 뒤 `COPILOT_CHAT_MODEL=qwen2.5-coder:7b TAG=qwen7b ./scripts/run_pipeline.sh`. 이때 정확도는 위 7B 줄입니다.

## 폴더

```
copilot/            에이전트·게이트·실행기·카탈로그·LLM 연결
app/app.py          로컬 화면(Streamlit)
catalog/            프로파일, 초안, 승인 메타데이터, 용어집, 검토 기록, 보완 요청
evals/              개발셋 45개·시험셋 55개와 정답 SQL, EX 비교기, 평가 실행·결과(runs/, results/<모델>/<셋>/)
proof/              수용 기준(AC) 한 번에 판정(run_proof.py)
infra/, Dockerfile  Azure 배포 정의(준비만 함)
scripts/            데이터 받기·적재, 코드 이름 대응표, 승인 시뮬레이션, 데모 페이지 생성
hooks/, .claude/    Claude Code 차단 훅
site/               GitHub Pages 데모(빌드 결과는 Actions 가 배포)
```

## 한계

- 승인 단계는 시뮬레이션입니다. Claude(AI 코딩 도우미)가 데이터 담당자 역할로 초안 142개를 정답표와 대조해 판정했습니다(`catalog/review_verdicts.json`). 실제 운영에서는 화면에서 사람이 승인합니다.
- LLM 은 노트북에서 도는 로컬 모델(SQL 생성 qwen2.5-coder 14B, 메타데이터 초안 7B)입니다. 답 하나에 20초 안팎이 걸립니다.
- 평가 질문은 개발셋 45개와 시험셋 55개, 합쳐 100개입니다.
- 데모 페이지는 미리 돌린 기록을 보여 줍니다. 실시간 질의는 로컬 실행에서만 됩니다.
- Azure 배포는 준비만 했습니다(`Dockerfile`, `infra/main.bicep`, `scripts/deploy_azure.sh`, `docs/runbook.md`). 과정에서 받은 Azure 실습키가 활성화되지 않아 배포하지 못했습니다([ADR-001](docs/adr/ADR-001-hosting.md) 변경 기록).

## 요구사항과 판정

- 수용 기준(AC) 12개: [docs/requirements.md](docs/requirements.md)
- 한 번에 판정: `.venv/bin/python proof/run_proof.py --tag qwen14b --url https://sjvaca30.github.io/nl2sql-metadata-copilot/` → `proof/proof-results.json`
- 결정 기록: [docs/adr/](docs/adr/), 운영 절차: [docs/runbook.md](docs/runbook.md)

## 데이터와 라이선스

- 데이터: [Microsoft AdventureWorksDW](https://github.com/microsoft/sql-server-samples) (MIT License). 테이블·컬럼 이름을 SAP 필드 이름 관례로 바꿔 「설명 없는 DW」를 재현했고, 고객 이름·메일·전화·주소 컬럼은 싣지 않았습니다. 대응표: `scripts/mapping.py`.
- 원본 CSV 와 만든 DB 파일은 저장소에 넣지 않습니다(`scripts/fetch_data.sh`, `scripts/build_db.py`로 다시 만듭니다).
