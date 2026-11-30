"""SQL 생성 에이전트 — 질문과 근거(스키마 또는 승인 메타데이터)를 받아 SQLite SELECT 하나를 만든다."""
from __future__ import annotations

from ..llm import chat_json

SYSTEM = """너는 SQLite 데이터 웨어하우스에 대한 NL2SQL 에이전트다.
질문에 답하는 SELECT 문 하나만 만든다(쓰기 문장 금지, 세미콜론으로 여러 문장 금지).
규칙:
- 주어진 테이블·컬럼 이름만 쓴다. 없는 컬럼을 지어내지 않는다.
- 메타데이터(컬럼 설명·업무 규칙·조인 경로)가 주어지면 그것을 우선 근거로 삼는다.
- 금액은 ROUND(…, 2), 결과 컬럼은 질문이 요구한 것만 낸다.
- 근거가 모자라 어떤 컬럼을 써야 할지 판단할 수 없으면 insufficient 를 true 로 하고 missing 에 무엇이 모자란지 적는다.
JSON 으로만 답한다: {"sql": "...", "used_columns": ["테이블.컬럼", ...], "insufficient": false, "missing": ""}"""

SCHEMA = {
    "type": "object",
    "properties": {"sql": {"type": "string"}, "used_columns": {"type": "array", "items": {"type": "string"}},
                   "insufficient": {"type": "boolean"}, "missing": {"type": "string"}},
    "required": ["sql", "used_columns", "insufficient", "missing"],
}


def write_sql(question: str, context: str, feedback: str = "") -> dict:
    user = f"{context}\n\n질문: {question}"
    if feedback:
        user += f"\n\n직전 SQL이 실패했다. 오류를 보고 고쳐라.\n{feedback}"
    return chat_json(SYSTEM, user, SCHEMA)
