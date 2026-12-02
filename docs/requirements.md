# 요구사항과 수용 기준(AC)

수용 기준(AC, Acceptance Criteria)은 「어떤 상태가 되면 해당 기능을 완료로 보는가」를 판정할 수 있도록 작성한 문장이다. 과정에서 사용한 EARS(Easy Approach to Requirements Syntax) 형식으로 작성한다.

- 「시스템은 ~한다」: 항상 충족해야 하는 요구
- 「~하면, 시스템은 ~한다」: 특정 사건이 발생했을 때 수행할 동작
- 「~인 경우, 시스템은 ~한다」: 비정상 상황에서 수행할 동작

모든 AC는 `python proof/run_proof.py` 1회 실행으로 판정하며, 결과는 `proof/proof-results.json`에 기록된다.

## 목표와 범위

| 항목 | 내용 |
|---|---|
| 문제 | 컬럼 이름이 `NETWR`·`GJAHR` 같은 코드로만 구성되고 설명이 없는 DW에서는, LLM이 문법상 유효하지만 결과가 틀린 SQL을 생성한다 |
| 해결 | 에이전트가 메타데이터 초안을 생성하고 담당자가 컬럼 단위로 승인한다. 질의 에이전트는 승인된 메타데이터만 근거로 SQL을 생성하고, 코드 게이트로 검증한 뒤 실행한다 |
| 범위 | 공개 샘플 AdventureWorksDW 12개 테이블, 한국어 질문, 조회(SELECT) 전용 |
| 범위 외 | 쓰기·DDL, 실시간 원천 시스템 연동, 다중 사용자 승인 워크플로(권한·이력 관리) |
| 성공 지표 | 시험셋(평가 전용 질문 55개)에서 승인 메타데이터 방식 EX 0.8 이상, 스키마만 방식 대비 20%p 이상 향상, 쓰기 실행 0건 |

## 수용 기준

| ID | 수용 기준 | 판정 근거 |
|---|---|---|
| AC-01 | 시스템은 SELECT 한 문장만 실행한다. 쓰기·관리 문장(INSERT, UPDATE, DELETE, DROP, ALTER, PRAGMA, ATTACH 등)과 다중 문장은 실행 전에 차단한다. | `tests/test_gate.py`의 쓰기·다중 문장 차단 테스트, `evals/adversarial_report.json`(쓰기 실행 0건, DB 해시 동일) |
| AC-02 | 시스템은 허용 목록에 없는 테이블과 위험 함수를 사용하는 SQL을 차단한다. 주석이나 문자열 리터럴 안의 키워드로 판정이 왜곡되지 않는다. | `test_unknown_table_blocked_but_cte_allowed`, `test_comment_and_string_do_not_fool_gate` |
| AC-03 | 시스템은 결과 행 수를 200행 이하로 제한한다(LIMIT이 없으면 추가하고, 상한을 넘으면 200으로 조정한다). | `test_limit_added_and_capped` |
| AC-04 | 시스템은 DW에 읽기 전용으로 연결한다. 게이트를 거치지 않은 쓰기도 연결 단계에서 실패한다. | `test_executor_connection_is_read_only` |
| AC-05 | 시스템은 「결과 0건」과 「실행 오류」를 구분해 안내한다. | `test_executor_empty_vs_error` |
| AC-06 | 생성한 SQL이 존재하지 않는 컬럼 등으로 실패하면, 시스템은 오류 내용과 해당 테이블의 실제 컬럼 목록을 포함해 최대 2회 재생성한다. 쓰기 시도처럼 재생성으로 해결되지 않는 오류는 재생성하지 않는다. | `test_self_correction_after_bad_column`, `test_write_sql_is_blocked_and_not_retried` |
| AC-07 | 검색된 근거와 질문의 관련도가 기준에 못 미치거나 모델이 근거 부족을 반환한 경우, 시스템은 답변하지 않고 메타데이터 보완 요청을 기록한다. | `catalog/requests.jsonl`, `test_success_path`(정상 경로) |
| AC-08 | 승인 메타데이터 방식은 시험셋에서 EX 0.80 이상이다. | `evals/results/<배포 모델>/test/report.json` |
| AC-09 | 승인 메타데이터 방식의 시험셋 EX는 스키마만 방식보다 20%p 이상 높다. | 같은 보고서 |
| AC-10 | 개발 중 Claude Code가 셸에서 DW 파일에 쓰기 명령을 실행하면, 훅이 exit 2로 차단한다. | `tests/test_hook_and_ex.py` |
| AC-11 | 공개 데모 주소는 HTTP 200을 반환한다. Azure 배포 정의는 API 키 없이 관리 ID로 Azure OpenAI를 호출하도록 구성한다. | `proof/run_proof.py --url <데모 주소>`, `infra/main.bicep`(`disableLocalAuth: true`) |
| AC-12 | 공개 데모는 승인 기록을 변경하지 않고, 세션당 질문을 30개로 제한한다. | `app/app.py`(`COPILOT_PUBLIC_DEMO`), `tests/test_public_demo.py` |

## 변경한 기준

- AC-11 (2026-12-01): 최초 기준은 「Azure 배포본의 `/_stcore/health`가 200 반환」이었다. Azure 실습키가 활성화되지 않아 배포 위치를 GitHub Pages 정적 데모로 변경했으므로(ADR-001 변경 기록), 판정 대상을 공개 데모 주소로 변경했다. 키 없는 Azure 구성은 배포 정의에서 계속 검증한다.
- AC-08은 변경하지 않았다. 시험셋 결과를 확인한 뒤 기준을 낮추면 시험셋이 판정 기준으로서 의미를 잃기 때문이다.
