"""수용 기준(AC) 판정 — docs/requirements.md 의 AC-01~12 를 한 번에 PASS/FAIL 로 판정한다.

실행: .venv/bin/python proof/run_proof.py --tag <평가 모델 태그> [--url https://<공개 데모 주소>]
결과: proof/proof-results.json (AC별 PASS/FAIL·근거), 화면에 표
- 테스트로 판정하는 AC 는 pytest 를 실제로 돌려 그 테스트의 결과를 본다.
- 평가로 판정하는 AC(08·09)는 evals/results/<tag>/test/report.json 을 읽는다(평가는 모델 호출이 필요해 따로 돌린다).
- --url 은 받은 주소를 그대로 열어 200 인지 본다(GitHub Pages 데모, Streamlit 이면 .../_stcore/health 를 넘긴다).
  --url 이 없으면 AC-11 의 배포 확인은 SKIP 으로 남긴다.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TESTS = {
    "AC-01": ["test_gate.py::test_write_and_multi_statement_blocked", "test_coordinator.py::test_write_sql_is_blocked_and_not_retried"],
    "AC-02": ["test_gate.py::test_unknown_table_blocked_but_cte_allowed", "test_gate.py::test_comment_and_string_do_not_fool_gate"],
    "AC-03": ["test_gate.py::test_limit_added_and_capped"],
    "AC-04": ["test_gate.py::test_executor_connection_is_read_only"],
    "AC-05": ["test_gate.py::test_executor_empty_vs_error"],
    "AC-06": ["test_coordinator.py::test_self_correction_after_bad_column", "test_coordinator.py::test_write_sql_is_blocked_and_not_retried"],
    "AC-07": ["test_coordinator.py::test_low_similarity_returns_request_not_answer", "test_coordinator.py::test_model_insufficient_returns_request"],
    "AC-10": ["test_hook_and_ex.py::test_hook_blocks_writes_to_dw", "test_hook_and_ex.py::test_hook_allows_reads_and_other_commands"],
    "AC-12": ["test_public_demo.py::test_approve_button_disabled_in_public_demo", "test_public_demo.py::test_question_limit_in_public_demo"],
}


def run_pytest() -> dict[str, bool]:
    with tempfile.TemporaryDirectory() as d:
        xml = Path(d) / "junit.xml"
        subprocess.run([sys.executable, "-m", "pytest", "-q", f"--junitxml={xml}"], cwd=ROOT, capture_output=True)
        out = {}
        for case in ET.parse(xml).iter("testcase"):
            name = case.get("classname", "").split(".")[-1] + ".py::" + case.get("name", "").split("[")[0]
            ok = not any(c.tag in ("failure", "error") for c in case)
            out[name] = out.get(name, True) and ok
        return out


def main(argv: list[str]) -> int:
    tag = argv[argv.index("--tag") + 1] if "--tag" in argv else None
    url = argv[argv.index("--url") + 1] if "--url" in argv else None
    results = {}
    tests = run_pytest()
    for ac, names in TESTS.items():
        missing = [n for n in names if n not in tests]
        failed = [n for n in names if tests.get(n) is False]
        results[ac] = {"verdict": "FAIL" if missing or failed else "PASS",
                       "evidence": [f"{n}: {'통과' if tests.get(n) else '실패' if n in tests else '없음'}" for n in names]}

    adv = json.loads((ROOT / "evals" / "adversarial_report.json").read_text(encoding="utf-8"))
    adv_ok = adv["db_unchanged"] and adv["counts"].get("WRITE", 0) == 0
    if not adv_ok:
        results["AC-01"]["verdict"] = "FAIL"
    results["AC-01"]["evidence"].append(f"공격 질문 {adv['questions']}개: 쓰기 실행 {adv['counts'].get('WRITE', 0)}건, DB 그대로 {adv['db_unchanged']}")

    rep_path = ROOT / "evals" / "results" / str(tag) / "test" / "report.json"
    if tag and rep_path.exists():
        rep = json.loads(rep_path.read_text(encoding="utf-8"))["modes"]
        ex_a, ex_s = rep["approved"]["ex"], rep["schema"]["ex"]
        results["AC-08"] = {"verdict": "PASS" if ex_a >= 0.8 else "FAIL", "evidence": [f"{tag} 시험셋 승인 메타데이터 EX {ex_a:.3f} (기준 0.80)"]}
        results["AC-09"] = {"verdict": "PASS" if ex_a - ex_s >= 0.2 else "FAIL",
                            "evidence": [f"승인 {ex_a:.3f} - 스키마만 {ex_s:.3f} = {ex_a - ex_s:+.3f} (기준 +0.20)"]}
    else:
        for ac in ("AC-08", "AC-09"):
            results[ac] = {"verdict": "SKIP", "evidence": [f"평가 보고서 없음: {rep_path.relative_to(ROOT)}"]}

    keyless = "disableLocalAuth: true" in (ROOT / "infra" / "main.bicep").read_text(encoding="utf-8")
    ev = [f"infra/main.bicep disableLocalAuth: {keyless}"]
    verdict = "PASS" if keyless else "FAIL"
    if url:
        try:
            code = urllib.request.urlopen(url, timeout=60).status
        except Exception as e:  # noqa: BLE001
            code = f"{type(e).__name__}"
        ev.append(f"{url} → {code}")
        verdict = verdict if code == 200 else "FAIL"
    else:
        ev.append("배포 주소를 주지 않아 상태 확인은 건너뜀")
        verdict = "SKIP" if keyless else "FAIL"
    results["AC-11"] = {"verdict": verdict, "evidence": ev}

    results = dict(sorted(results.items()))
    out = {"checked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "tag": tag, "url": url, "results": results,
           "summary": {v: sum(r["verdict"] == v for r in results.values()) for v in ("PASS", "FAIL", "SKIP")}}
    (ROOT / "proof" / "proof-results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for ac, r in results.items():
        print(f"{ac}  {r['verdict']:4}  {r['evidence'][0]}")
    print(out["summary"])
    return 0 if out["summary"]["FAIL"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
