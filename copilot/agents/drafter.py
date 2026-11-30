"""메타데이터 초안 에이전트 — 프로파일(값 분포·코드값·조인 후보)을 근거로 컬럼 설명 초안을 만든다.

초안은 확정이 아니다. 데이터 담당자가 컬럼 단위로 승인하거나 고쳐야 질의 고리가 쓸 수 있다.
"""
from __future__ import annotations

import json

from .. import catalog
from ..llm import chat_json

SYSTEM = """너는 데이터 웨어하우스(DW) 메타데이터 담당자를 돕는 에이전트다.
이 DW는 테이블·컬럼 이름이 SAP식 약어 코드(예: MATNR, NETWR)뿐이고 설명이 없다.
주어진 프로파일(형식, NULL 비율, 고유값 수, 자주 나오는 값, 최소·최대, 조인 후보)만 근거로
각 컬럼의 한글 이름과 설명(단위·코드값 뜻·조인 대상 포함)을 추정한다.
규칙:
- 근거가 약하면 confidence 를 0.5 미만으로 낮추고, 설명에 '추정'이라고 쓴다.
- evidence 에는 판단에 쓴 실제 값이나 조인 후보를 적는다.
- 코드값(예: 'M','F')이 보이면 codes 에 뜻을 적는다. 모르면 비워 둔다.
- 값 끝에 공백이 보이면(예: 'R ') 설명에 적는다.
- 지어내지 말고, 모든 컬럼에 대해 하나씩 답한다.
JSON 으로만 답한다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "table_ko": {"type": "string"},
        "table_description": {"type": "string"},
        "columns": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "code": {"type": "string"}, "ko": {"type": "string"}, "description": {"type": "string"},
                "codes": {"type": "string"}, "confidence": {"type": "number"}, "evidence": {"type": "string"},
            },
            "required": ["code", "ko", "description", "codes", "confidence", "evidence"],
        }},
    },
    "required": ["table_ko", "table_description", "columns"],
}


def _profile_text(table: str, prof: dict) -> str:
    t = prof["tables"][table]
    lines = [f"테이블 {table} (행 {t['rows']}개)"]
    for c, i in t["columns"].items():
        top = ", ".join(f"{v}×{k}" for v, k in i["top_values"][:6])
        rng = f" 범위 {i.get('min')}~{i.get('max')}" if i.get("min") is not None else ""
        lines.append(f"- {c} [{i['type']}] NULL {i['null_ratio']:.0%}, 고유값 {i['distinct']}{rng}; 자주: {top}")
    js = [f"{j['from']} → {j['to']} (겹침 {j['overlap']:.0%})" for j in prof["join_candidates"]
          if j["from"].startswith(table + ".") or j["to"].startswith(table + ".")]
    if js:
        lines.append("조인 후보: " + "; ".join(js))
    return "\n".join(lines)


def draft_table(table: str, prof: dict) -> dict:
    user = _profile_text(table, prof) + "\n\n위 테이블의 모든 컬럼에 대해 초안을 만들어라."
    out = chat_json(SYSTEM, user, SCHEMA)
    if "_error" in out:
        return {"ko": "", "description": "", "columns": {}, "_error": out["_error"]}
    cols = {}
    for c in out.get("columns", []):
        code = str(c.get("code", "")).strip()
        if code in prof["tables"][table]["columns"]:
            cols[code] = {k: c.get(k, "") for k in ("ko", "description", "codes", "confidence", "evidence")}
    missing = [c for c in prof["tables"][table]["columns"] if c not in cols]
    return {"ko": out.get("table_ko", ""), "description": out.get("table_description", ""),
            "columns": cols, "missing": missing, "latency_s": out.get("_latency_s"), "cached": out.get("_cached", False)}


def draft_all() -> dict:
    prof = catalog.load(catalog.PROFILE)
    drafts = {"model": None, "tables": {}}
    for table in prof["tables"]:
        d = draft_table(table, prof)
        drafts["tables"][table] = d
        print(f"{table:7} 컬럼 {len(d['columns']):>2}/{len(prof['tables'][table]['columns'])}"
              f" 누락 {d.get('missing')} {d.get('latency_s')}s{' (캐시)' if d.get('cached') else ''}"
              + (f" 오류 {d['_error']}" if d.get("_error") else ""), flush=True)
    from ..llm import CHAT_MODEL
    drafts["model"] = CHAT_MODEL
    catalog.save(catalog.DRAFTS, drafts)
    return drafts


if __name__ == "__main__":
    d = draft_all()
    print(json.dumps(d["tables"].get("ZT179", {}), ensure_ascii=False, indent=1)[:800])
