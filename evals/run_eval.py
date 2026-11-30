"""평가 실행 — 같은 질문을 세 방식(schema / draft / approved)으로 돌려 실행 정확도(EX)를 잰다.

실행: .venv/bin/python evals/run_eval.py schema draft approved
결과: evals/runs/<mode>.jsonl (질문별 기록), evals/report.json·report.md (요약)
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))
from copilot.agents.coordinator import answer  # noqa: E402
from copilot.executor import DB_PATH  # noqa: E402
from ex import same_result  # noqa: E402

RUNS = ROOT / "evals" / "runs"


def gold_rows(sql: str) -> list[list]:
    conn = sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return [list(r) for r in conn.execute(sql).fetchall()]
    finally:
        conn.close()


def run_mode(mode: str, questions: list[dict]) -> list[dict]:
    RUNS.mkdir(parents=True, exist_ok=True)
    out = []
    for q in questions:
        t0 = time.monotonic()
        res = answer(q["question"], mode)
        g = gold_rows(q["gold_sql"])
        ok = bool(res.get("ok")) and same_result(q["gold_sql"], g, res.get("rows", []))
        rec = {"id": q["id"], "trap": q["trap"], "question": q["question"], "mode": mode, "ex": ok,
               "status": "ok" if res.get("ok") else res.get("reason"), "attempts": res.get("attempts"),
               "pred_sql": res.get("sql", ""), "gold_sql": q["gold_sql"],
               "pred_preview": (res.get("rows") or [])[:3], "gold_preview": g[:3],
               "elapsed_s": round(time.monotonic() - t0, 1), "events": res.get("events", [])}
        out.append(rec)
        print(f"[{mode}] {q['id']} {'O' if ok else 'X'} {rec['status']} {rec['elapsed_s']}s", flush=True)
    (RUNS / f"{mode}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n",
                                       encoding="utf-8")
    return out


def summarize(results: dict[str, list[dict]]) -> dict:
    rep = {"questions": len(next(iter(results.values()))), "modes": {}}
    for mode, recs in results.items():
        by = defaultdict(lambda: [0, 0])
        for r in recs:
            by[r["trap"]][0] += r["ex"]
            by[r["trap"]][1] += 1
        n = len(recs)
        rep["modes"][mode] = {
            "ex": round(sum(r["ex"] for r in recs) / n, 3), "correct": sum(r["ex"] for r in recs),
            "executed": sum(r["status"] == "ok" for r in recs),
            "requests": sum(r["status"] == "insufficient_metadata" for r in recs),
            "retried": sum((r.get("attempts") or 1) > 1 for r in recs),
            "by_trap": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by.items())},
            "median_s": sorted(r["elapsed_s"] for r in recs)[n // 2],
        }
    return rep


def main(modes: list[str]) -> None:
    questions = [json.loads(line) for line in (ROOT / "evals" / "questions.jsonl").read_text(encoding="utf-8").splitlines() if line]
    results = {}
    for m in modes:
        results[m] = run_mode(m, questions)
    # 이전에 돌린 다른 방식 결과도 요약에 합친다
    for m in ("schema", "draft", "approved"):
        p = RUNS / f"{m}.jsonl"
        if m not in results and p.exists():
            results[m] = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x]
    rep = summarize({m: results[m] for m in ("schema", "draft", "approved") if m in results})
    (ROOT / "evals" / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:] or ["schema", "draft", "approved"])
