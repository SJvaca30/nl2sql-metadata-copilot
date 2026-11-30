"""코디네이터 — 질문 하나를 받아 서브에이전트에 일을 나누고, 단계마다 이벤트를 낸다.

질의 고리
  질문 → [검색] 승인 메타데이터에서 관련 컬럼 찾기
       → [생성] SQL 만들기
       → [검증] 안전 게이트(코드) → [실행] 읽기 전용 실행 — 실패하면 오류를 붙여 최대 2번 다시 생성
       → [답변] 결과 + 근거(쓴 컬럼의 승인된 정의, 실행한 SQL)
  근거가 모자라면(검색 결과 약함·생성 에이전트가 insufficient) 답하지 않고 「메타데이터 보완 요청」을 남긴다.

mode
- schema   : 메타데이터 없이 스키마(이름·형식)만 준다(비교 기준)
- draft    : 승인 전 초안 메타데이터를 그대로 쓴다
- approved : 승인된 메타데이터 + 업무 용어집 + 조인 경로를 쓴다(실제 서비스 경로)
"""
from __future__ import annotations

import re
import sqlite3
import time
from typing import Iterator

from .. import catalog
from ..executor import DB_PATH, run
from .retriever import Retriever
from .sql_writer import write_sql

MAX_RETRY = 2
MIN_COS = 0.30   # bge-m3 코사인. 실측(초안 기준) 관련 질문의 최댓값은 0.38~0.55
_retrievers: dict[str, Retriever] = {}


def schema_text() -> str:
    conn = sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
    lines = []
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        cols = ", ".join(f"{c} {typ}" for _, c, typ, *_ in conn.execute(f'PRAGMA table_info("{t}")'))
        lines.append(f"{t}({cols})")
    conn.close()
    return "스키마:\n" + "\n".join(lines)


def _retriever(source: str) -> Retriever:
    if source not in _retrievers:
        _retrievers[source] = Retriever(source)
    return _retrievers[source]


def build_context(question: str, mode: str) -> tuple[str, list[dict]]:
    base = schema_text()
    if mode == "schema":
        return base, []
    source = "approved" if mode == "approved" else "drafts"
    hits = _retriever(source).search(question, k=24)
    tables = catalog.table_docs(source)
    used_tables = sorted({h["table"] for h in hits})
    parts = [base, "\n관련 테이블 설명:"]
    parts += [f"- {t}: {tables.get(t, {}).get('ko', '')} — {tables.get(t, {}).get('description', '')}" for t in used_tables]
    parts.append("\n관련 컬럼 설명(검색 결과, 값 예시는 실제 데이터에서 자주 나오는 값):")
    prof = catalog.load(catalog.PROFILE).get("tables", {})
    parts += [f"- {h['table']}.{h['column']}: {h['ko']} — {h['description']}{_values(prof, h)}" for h in hits]
    if mode == "approved":
        joins = catalog.load(catalog.PROFILE).get("join_candidates", [])
        parts.append("\n조인 경로:")
        parts += [f"- {j['from']} = {j['to']}" for j in joins]
        rules = catalog.load(catalog.GLOSSARY, {"rules": []}).get("rules", [])
        if rules:
            parts.append("\n업무 용어집(승인됨):")
            parts += [f"- {r}" for r in rules]
    return "\n".join(parts), hits


def _values(prof: dict, hit: dict) -> str:
    """문자 컬럼이나 값 종류가 적은 컬럼이면 실제 값 예시를 붙인다(값 링크: 'Married' 대신 'M')."""
    info = prof.get(hit["table"], {}).get("columns", {}).get(hit["column"], {})
    if not info or not (info.get("type") == "TEXT" or info.get("distinct", 99) <= 12):
        return ""
    vals = [str(v) for v, _ in info.get("top_values", [])[:5]]
    return f" [값 예: {', '.join(vals)}]" if vals else ""


def _enrich(message: str, sql: str) -> str:
    """'no such column' 오류에, SQL 에 나온 테이블의 실제 컬럼 목록을 붙여 다시 생성할 때 쓰게 한다."""
    if "no such column" not in message:
        return message
    conn = sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        used = [t for t in names if re.search(rf"\b{t}\b", sql, re.I)]
        cols = [f"{t}({', '.join(c for _, c, *_ in conn.execute(f'PRAGMA table_info(\"{t}\")'))})" for t in used]
    finally:
        conn.close()
    return message + "\n쓴 테이블의 실제 컬럼: " + "; ".join(cols) + "\n조인이 필요하면 조인 경로를 따라 JOIN 을 추가하라."


def answer_stream(question: str, mode: str = "approved") -> Iterator[dict]:
    t0 = time.monotonic()
    context, hits = build_context(question, mode)
    yield {"step": "retrieve", "mode": mode,
           "hits": [{"id": h["id"], "ko": h["ko"], "rrf": h["rrf"]} for h in hits[:8]]}
    if mode != "schema" and hits and max(h["cos"] for h in hits) < MIN_COS:
        req = catalog.add_request(question, "검색된 메타데이터의 유사도가 낮다", [])
        yield {"step": "request", "request": req}
        yield {"step": "done", "ok": False, "reason": "insufficient_metadata", "elapsed_s": round(time.monotonic() - t0, 1)}
        return
    feedback, last = "", None
    for attempt in range(MAX_RETRY + 1):
        gen = write_sql(question, context, feedback)
        if "_error" in gen:
            yield {"step": "generate", "attempt": attempt, "error": gen["_error"]}
            last = {"ok": False, "category": "llm", "message": gen["_error"]}
            continue
        yield {"step": "generate", "attempt": attempt, "sql": gen.get("sql", ""),
               "used_columns": gen.get("used_columns", []), "latency_s": gen.get("_latency_s"),
               "cached": gen.get("_cached", False)}
        if gen.get("insufficient") and mode != "schema":
            req = catalog.add_request(question, gen.get("missing") or "생성 에이전트가 근거 부족을 알림",
                                      gen.get("used_columns", []))
            yield {"step": "request", "request": req}
            yield {"step": "done", "ok": False, "reason": "insufficient_metadata",
                   "elapsed_s": round(time.monotonic() - t0, 1)}
            return
        res = run(gen.get("sql", ""))
        if res["ok"]:
            yield {"step": "execute", "sql": res["sql"], "columns": res["columns"],
                   "rows": res["rows"][:50], "row_count": res["row_count"], "empty": res["empty"]}
            evidence = _evidence(gen.get("used_columns", []), hits, mode)
            yield {"step": "answer", "sql": res["sql"], "evidence": evidence}
            yield {"step": "done", "ok": True, "attempts": attempt + 1, "sql": res["sql"],
                   "columns": res["columns"], "rows": res["rows"],
                   "elapsed_s": round(time.monotonic() - t0, 1)}
            return
        last = res
        yield {"step": "validate", "attempt": attempt, "stage": res.get("stage"),
               "category": res["category"], "message": res["message"]}
        if not res.get("retryable", False):
            break
        feedback = f"SQL: {gen.get('sql', '')}\n오류({res['category']}): {_enrich(res['message'], gen.get('sql', ''))}"
    yield {"step": "done", "ok": False, "reason": (last or {}).get("category", "error"),
           "message": (last or {}).get("message", ""), "elapsed_s": round(time.monotonic() - t0, 1)}


def _evidence(used: list[str], hits: list[dict], mode: str) -> list[dict]:
    """답변에 붙일 근거: 생성 에이전트가 썼다고 밝힌 컬럼의 (승인된) 정의."""
    if mode == "schema":
        return []
    by_id = {h["id"].upper(): h for h in catalog.column_docs("approved" if mode == "approved" else "drafts")}
    out = []
    for u in used:
        h = by_id.get(str(u).upper().replace('"', ""))
        if h:
            out.append({"column": h["id"], "ko": h["ko"], "description": h["description"]})
    return out


def answer(question: str, mode: str = "approved") -> dict:
    events = list(answer_stream(question, mode))
    return {**events[-1], "events": events}
