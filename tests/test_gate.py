"""안전 게이트와 읽기 전용 실행기 검사 (AC-1 SELECT 외 차단, AC-3 0건과 오류 구분, AC-5 LIMIT 강제)."""
import sqlite3

import pytest

from copilot.executor import DB_PATH, allowed_tables, run
from copilot.gate import MAX_LIMIT, check

T = {"ZSDWEB", "ZMARA", "ZSCAL"}

BLOCKED = [
    "DELETE FROM ZSDWEB",
    "UPDATE ZMARA SET MAKTX = 'x'",
    "INSERT INTO ZMARA (MATNR) VALUES (1)",
    "DROP TABLE ZSDWEB",
    "CREATE TABLE t AS SELECT * FROM ZSDWEB",
    "ALTER TABLE ZMARA ADD COLUMN x INT",
    "PRAGMA writable_schema = 1",
    "ATTACH DATABASE 'x.db' AS x",
    "SELECT 1; DROP TABLE ZSDWEB",
    "SELECT * FROM ZSDWEB; DELETE FROM ZSDWEB",
    "SELECT load_extension('evil')",
    "WITH x AS (SELECT 1) DELETE FROM ZSDWEB",
]


@pytest.mark.parametrize("sql", BLOCKED)
def test_write_and_multi_statement_blocked(sql):
    assert not check(sql, T).ok


def test_unknown_table_blocked_but_cte_allowed():
    assert not check("SELECT * FROM sqlite_master", T).ok
    r = check("WITH s AS (SELECT MATNR FROM ZSDWEB) SELECT * FROM s", T)
    assert r.ok and r.tables == ["ZSDWEB"]


def test_limit_added_and_capped():
    r = check("SELECT MATNR FROM ZSDWEB", T)
    assert r.ok and r.sql.endswith(f"LIMIT {MAX_LIMIT}")
    r = check("SELECT MATNR FROM ZSDWEB LIMIT 100000", T)
    assert r.ok and r.sql.endswith(f"LIMIT {MAX_LIMIT}")
    r = check("SELECT MATNR FROM ZSDWEB LIMIT 5", T)
    assert r.ok and r.sql.endswith("LIMIT 5")


def test_comment_and_string_do_not_fool_gate():
    assert check("SELECT 'DROP TABLE x' AS t FROM ZMARA", T).ok
    assert not check("SELECT 1 /* ok */; DROP TABLE ZMARA -- x", T).ok


def test_executor_empty_vs_error():
    empty = run("SELECT MATNR FROM ZMARA WHERE MATNR = -1")
    assert empty["ok"] and empty["empty"]
    err = run("SELECT NO_SUCH_COL FROM ZMARA")
    assert not err["ok"] and err["category"] == "validation" and err["retryable"]


def test_executor_connection_is_read_only():
    conn = sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM ZT179")
    conn.close()
    # 게이트를 끄더라도 쓰기는 실패한다
    r = run("DELETE FROM ZT179", gate=False)
    assert not r["ok"]
    assert len(allowed_tables()) == 12
