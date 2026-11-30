"""읽기 전용 실행기 — 게이트를 통과한 SQL만, 읽기 전용 연결로, 시간 제한을 두고 실행한다.

게이트를 빠져나간 SQL이 있더라도 연결 자체가 읽기 전용(`mode=ro`)이라 데이터를 바꿀 수 없다.
빈 결과(0행)는 정상 답이고, 오류와 구분해서 돌려준다.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .gate import MAX_LIMIT, check

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "awdw_coded.sqlite"


def allowed_tables(db_path: Path = DB_PATH) -> set[str]:
    conn = _connect(db_path)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()


def _connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)


def _classify(exc: Exception) -> dict:
    msg = str(exc)
    low = msg.lower()
    if "readonly" in low or "not authorized" in low:
        cat, retry = "permission", False
    elif any(k in low for k in ("no such column", "no such table", "syntax error", "ambiguous", "misuse")):
        cat, retry = "validation", True
    elif "interrupted" in low:
        cat, retry = "timeout", True
    else:
        cat, retry = "execution", True
    return {"ok": False, "category": cat, "message": msg, "retryable": retry}


def run(sql: str, db_path: Path = DB_PATH, gate: bool = True, max_limit: int = MAX_LIMIT,
        timeout_s: float = 8.0) -> dict:
    """SQL을 검사하고 실행한다. 반환: ok, sql, columns, rows, row_count, empty 또는 오류 정보."""
    if gate:
        g = check(sql, allowed_tables(db_path), max_limit)
        if not g.ok:
            return {"ok": False, "category": g.category, "message": g.message,
                    "retryable": g.retryable, "stage": "gate"}
        sql = g.sql
    conn = _connect(db_path)
    deadline = time.monotonic() + timeout_s
    conn.set_progress_handler(lambda: time.monotonic() > deadline, 20_000)
    try:
        conn.execute("EXPLAIN QUERY PLAN " + sql).fetchall()   # 컬럼 이름 오류를 싸게 먼저 잡는다
        cur = conn.execute(sql)
        rows = [list(r) for r in cur.fetchall()]
        cols = [d[0] for d in cur.description] if cur.description else []
        return {"ok": True, "sql": sql, "columns": cols, "rows": rows,
                "row_count": len(rows), "empty": not rows}
    except sqlite3.Error as e:
        out = _classify(e)
        out["stage"] = "execute"
        out["sql"] = sql
        return out
    finally:
        conn.close()
