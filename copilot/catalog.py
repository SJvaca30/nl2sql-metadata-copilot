"""메타데이터 카탈로그 — 초안(drafts) → 사람 승인(approved) → 질의 고리가 쓰는 근거 문서.

파일
- catalog/profile.json   : 프로파일러 결과(근거 데이터)
- catalog/drafts.json    : 초안 에이전트가 만든 컬럼 설명(신뢰도·근거 포함), 아직 승인 전
- catalog/approved.json  : 데이터 담당자가 승인한 것만. 질의 고리는 이 파일만 근거로 쓴다
- catalog/glossary.json  : 업무 용어집(승인된 업무 규칙)
- catalog/requests.jsonl : 근거가 모자라 질의 고리가 되돌려 보낸 「메타데이터 보완 요청」
"""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "catalog"
PROFILE = DIR / "profile.json"
DRAFTS = DIR / "drafts.json"
APPROVED = DIR / "approved.json"
GLOSSARY = DIR / "glossary.json"
REQUESTS = DIR / "requests.jsonl"


def load(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else (default if default is not None else {})


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def approve(table: str, column: str, entry: dict, approver: str, edited: bool) -> None:
    """컬럼 하나를 승인 카탈로그에 넣는다(승인은 컬럼 단위)."""
    cat = load(APPROVED, {"tables": {}})
    t = cat["tables"].setdefault(table, {"ko": "", "description": "", "columns": {}})
    t["columns"][column] = {**entry, "approved_by": approver, "edited": edited,
                            "approved_at": time.strftime("%Y-%m-%d %H:%M")}
    save(APPROVED, cat)


def add_request(question: str, reason: str, missing: list[str]) -> dict:
    req = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "question": question, "reason": reason, "missing": missing}
    REQUESTS.parent.mkdir(parents=True, exist_ok=True)
    with REQUESTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(req, ensure_ascii=False) + "\n")
    return req


def column_docs(source: str = "approved") -> list[dict]:
    """검색용 문서: 컬럼 1개 = 문서 1개. source = approved | drafts."""
    cat = load(APPROVED if source == "approved" else DRAFTS, {"tables": {}})
    prof = load(PROFILE, {"tables": {}, "join_candidates": []})
    joins: dict[str, list[str]] = {}
    for j in prof.get("join_candidates", []):
        joins.setdefault(j["from"], []).append(j["to"])
        joins.setdefault(j["to"], []).append(j["from"])
    docs = []
    for t, tinfo in cat.get("tables", {}).items():
        for c, e in tinfo.get("columns", {}).items():
            pinfo = prof["tables"].get(t, {}).get("columns", {}).get(c, {})
            codes = e.get("codes") or ""
            text = (f"{t}.{c} | {e.get('ko', '')} | {e.get('description', '')}"
                    + (f" | 코드값: {codes}" if codes else "")
                    + f" | 테이블 {t}: {tinfo.get('ko', '')}")
            docs.append({"id": f"{t}.{c}", "table": t, "column": c, "text": text,
                         "ko": e.get("ko", ""), "description": e.get("description", ""),
                         "type": pinfo.get("type", ""), "joins": sorted(set(joins.get(f"{t}.{c}", [])))})
    return docs


def table_docs(source: str = "approved") -> dict[str, dict]:
    cat = load(APPROVED if source == "approved" else DRAFTS, {"tables": {}})
    return {t: {"ko": v.get("ko", ""), "description": v.get("description", "")} for t, v in cat.get("tables", {}).items()}
