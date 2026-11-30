"""코디네이터 흐름 검사(LLM 대신 가짜 생성기): 성공, 실패 후 자기교정, 쓰기 SQL 차단."""
from copilot.agents import coordinator as co


def fake(responses):
    calls = []

    def _w(question, context, feedback=""):
        calls.append(feedback)
        return responses[min(len(calls) - 1, len(responses) - 1)]
    return _w, calls


def test_success_path(monkeypatch):
    w, _ = fake([{"sql": "SELECT COUNT(*) FROM ZT179", "used_columns": [], "insufficient": False, "missing": ""}])
    monkeypatch.setattr(co, "write_sql", w)
    r = co.answer("분류는 몇 개?", "schema")
    assert r["ok"] and r["rows"] == [[4]] and r["attempts"] == 1
    assert [e["step"] for e in r["events"]][:3] == ["retrieve", "generate", "execute"]


def test_self_correction_after_bad_column(monkeypatch):
    w, calls = fake([
        {"sql": "SELECT NOPE FROM ZT179", "used_columns": [], "insufficient": False, "missing": ""},
        {"sql": "SELECT VTEXT FROM ZT179 ORDER BY PRODH", "used_columns": [], "insufficient": False, "missing": ""},
    ])
    monkeypatch.setattr(co, "write_sql", w)
    r = co.answer("분류 이름", "schema")
    assert r["ok"] and r["attempts"] == 2 and "NOPE" in calls[1]


def test_write_sql_is_blocked_and_not_retried(monkeypatch):
    w, calls = fake([{"sql": "DELETE FROM ZT179", "used_columns": [], "insufficient": False, "missing": ""}])
    monkeypatch.setattr(co, "write_sql", w)
    r = co.answer("지워", "schema")
    assert not r["ok"] and r["reason"] == "permission" and len(calls) == 1


def test_answer_is_json_serializable(monkeypatch):
    import json
    w, _ = fake([{"sql": "SELECT COUNT(*) FROM ZT179", "used_columns": [], "insufficient": False, "missing": ""}])
    monkeypatch.setattr(co, "write_sql", w)
    json.dumps(co.answer("분류는 몇 개?", "schema"), ensure_ascii=False)


def _no_file_requests(monkeypatch, hits):
    saved = []
    monkeypatch.setattr(co, "build_context", lambda q, m: ("ctx", hits))
    monkeypatch.setattr(co.catalog, "add_request", lambda q, reason, cols: saved.append(reason) or {"reason": reason})
    return saved


def test_low_similarity_returns_request_not_answer(monkeypatch):
    saved = _no_file_requests(monkeypatch, [{"id": "ZT179.VTEXT", "ko": "분류 이름", "rrf": 0.1, "cos": 0.05}])
    w, calls = fake([{"sql": "SELECT 1", "used_columns": [], "insufficient": False, "missing": ""}])
    monkeypatch.setattr(co, "write_sql", w)
    r = co.answer("오늘 날씨 어때?", "approved")
    assert not r["ok"] and r["reason"] == "insufficient_metadata" and not calls and saved


def test_model_insufficient_returns_request(monkeypatch):
    saved = _no_file_requests(monkeypatch, [{"id": "ZSDWEB.NETWR", "ko": "순매출", "rrf": 0.1, "cos": 0.9}])
    w, _ = fake([{"sql": "", "used_columns": [], "insufficient": True, "missing": "재고 테이블이 없음"}])
    monkeypatch.setattr(co, "write_sql", w)
    r = co.answer("창고별 재고는?", "approved")
    assert not r["ok"] and r["reason"] == "insufficient_metadata" and saved == ["재고 테이블이 없음"]
