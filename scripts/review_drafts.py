"""승인 단계 — 초안을 컬럼 단위로 승인하거나 고쳐 승인 카탈로그를 만든다.

실제 서비스에서는 데이터 담당자가 화면(app/app.py 「메타데이터 승인」 탭)에서 초안을 보고 승인·수정한다.
이 저장소의 평가에서는 그 사람 역할을 아래처럼 대신했다(README·발표 자료에 그대로 밝힘).

- 판정 기록: catalog/review_verdicts.json — 컬럼 142개를 정답표(evals/gold_catalog.json)와 대조한 결과.
  처음에는 로컬 7B 모델에게 판정을 시켰지만 '운송비'와 '운임'을 다르다고 하는 등 판정이 불안정해서,
  Claude(AI 코딩 도우미)가 담당자 역할로 직접 판정하고 이유를 적었다.
- same 이면 초안을 그대로 승인, partial·wrong 이면 담당자가 정답 설명으로 고쳐 승인한 것으로 기록한다.
- 업무 용어집(규칙 7줄)은 업무 담당자가 따로 준 것으로 보고 그대로 승인한다.

결과: catalog/approved.json, catalog/glossary.json, catalog/review_log.json(초안 정확도 집계 포함)
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from copilot import catalog  # noqa: E402


def main() -> None:
    gold = json.loads((ROOT / "evals" / "gold_catalog.json").read_text(encoding="utf-8"))
    drafts = catalog.load(catalog.DRAFTS)
    review = json.loads((catalog.DIR / "review_verdicts.json").read_text(encoding="utf-8"))
    approved = {"reviewer": review["reviewer"], "tables": {}}
    log, counts, by_table = [], Counter(), {}
    for t, g in gold["tables"].items():
        d = drafts["tables"].get(t, {"columns": {}})
        cols = {}
        for c, gc in g["columns"].items():
            dc = d["columns"].get(c)
            v = review["verdicts"][f"{t}.{c}"] if dc else {"verdict": "missing", "reason": "초안 없음"}
            counts[v["verdict"]] += 1
            by_table.setdefault(t, Counter())[v["verdict"]] += 1
            if v["verdict"] == "same":
                entry, edited = {"ko": dc["ko"], "description": dc["description"], "codes": dc.get("codes", "")}, False
            else:
                entry, edited = {"ko": gc["ko"], "description": gc["description"], "codes": ""}, True
            cols[c] = {**entry, "edited": edited}
            log.append({"column": f"{t}.{c}", "verdict": v["verdict"], "reason": v["reason"], "draft": dc,
                        "gold": {"orig": gc["orig"], "ko": gc["ko"], "description": gc["description"]}})
        # 테이블 설명은 담당자가 정답 설명으로 확정한다
        approved["tables"][t] = {"ko": g["ko"], "description": g["description"], "columns": cols}
    catalog.save(catalog.APPROVED, approved)
    catalog.save(catalog.GLOSSARY, {"rules": gold["rules"], "approved_by": "업무 담당자(시뮬레이션)"})
    total = sum(counts.values())
    summary = {"columns": total, "verdicts": dict(counts), "accepted_as_is": round(counts["same"] / total, 3),
               "by_table": {t: dict(v) for t, v in by_table.items()}, "reviewer": review["reviewer"]}
    catalog.save(catalog.DIR / "review_log.json", {"summary": summary, "log": log})
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
