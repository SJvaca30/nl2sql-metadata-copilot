"""평가 실행 — 같은 질문을 세 방식(schema / draft / approved)으로 돌려 실행 정확도(EX)를 잰다.

실행: .venv/bin/python evals/run_eval.py schema draft approved
결과: evals/runs/<mode>.jsonl (질문별 기록), evals/report.json (요약) — 개발셋 45문항, 로컬 7B 2차 기록

시험셋·다른 모델: .venv/bin/python evals/run_eval.py --set test --tag <모델 이름> schema draft approved
결과: evals/results/<tag>/<set>/<mode>.jsonl, evals/results/<tag>/<set>/report.json
- --set dev  : questions.jsonl(Q01~Q45, 고칠 때 본 질문)
- --set test : questions_test.jsonl(T01~T55, 고정한 뒤 고칠 때 보지 않은 질문)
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
    done = {}
    part = RUNS / f"{mode}.partial.jsonl"
    if part.exists():  # 중간에 끊긴 실행은 이어서 돈다
        done = {r["id"]: r for r in map(json.loads, part.read_text(encoding="utf-8").splitlines()) if r}
    out = []
    for q in questions:
        if q["id"] in done:
            out.append(done[q["id"]])
            continue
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
        with part.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[{mode}] {q['id']} {'O' if ok else 'X'} {rec['status']} {rec['elapsed_s']}s", flush=True)
    (RUNS / f"{mode}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n",
                                       encoding="utf-8")
    part.unlink(missing_ok=True)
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


def main(argv: list[str]) -> None:
    global RUNS
    qfile, report = ROOT / "evals" / "questions.jsonl", ROOT / "evals" / "report.json"
    if "--set" in argv or "--tag" in argv:
        qset = argv[argv.index("--set") + 1] if "--set" in argv else "dev"
        tag = argv[argv.index("--tag") + 1]
        if qset == "test":
            qfile = ROOT / "evals" / "questions_test.jsonl"
        RUNS = ROOT / "evals" / "results" / tag / qset
        report = RUNS / "report.json"
        skip = {i for i, a in enumerate(argv) if a in ("--set", "--tag")}
        argv = [a for i, a in enumerate(argv) if i not in skip and i - 1 not in skip]
    modes = argv or ["schema", "draft", "approved"]
    questions = [json.loads(line) for line in qfile.read_text(encoding="utf-8").splitlines() if line]
    results = {}
    for m in modes:
        results[m] = run_mode(m, questions)
    # 이전에 돌린 다른 방식 결과도 요약에 합친다
    for m in ("schema", "draft", "approved"):
        p = RUNS / f"{m}.jsonl"
        if m not in results and p.exists():
            results[m] = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x]
    rep = summarize({m: results[m] for m in ("schema", "draft", "approved") if m in results})
    from copilot.llm import CHAT_MODEL, PROVIDER
    rep["model"] = f"{PROVIDER}:{CHAT_MODEL}"
    rep["question_set"] = qfile.name
    report.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
