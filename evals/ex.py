"""실행 정확도(EX, Execution Accuracy) 비교.

정답 SQL과 예측 SQL을 둘 다 실행해 결과가 같은지 본다.
- 숫자는 소수 둘째 자리로 맞춰 비교한다(ROUND 를 했는지 여부로 틀리지 않게).
- 행 순서: 정답 SQL에 ORDER BY 가 있으면 순서까지, 없으면 순서 무시(행 묶음 비교).
- 컬럼: 예측이 정답 컬럼을 모두 포함하면 맞음으로 본다(예: 정답은 이름·금액, 예측은 키·이름·금액).
  이때도 정답 컬럼 각각이 예측의 어떤 컬럼과 값 순서까지 같아야 한다.
"""
from __future__ import annotations

import re


def _norm(v):
    if isinstance(v, float):
        return round(v, 2) + 0.0
    if isinstance(v, int):
        return float(v)
    if isinstance(v, str):
        return v.strip()
    return v


def _cols(rows: list[list]) -> list[tuple]:
    if not rows:
        return []
    return [tuple(_norm(r[i]) for r in rows) for i in range(len(rows[0]))]


def same_result(gold_sql: str, gold_rows: list[list], pred_rows: list[list]) -> bool:
    if len(gold_rows) != len(pred_rows):
        return False
    if not gold_rows:
        return True
    ordered = bool(re.search(r"\border\s+by\b", gold_sql, re.I))
    if not ordered:
        key = lambda r: tuple(str(_norm(x)) for x in r)  # noqa: E731
        gold_rows = sorted(gold_rows, key=key)
        # 예측은 컬럼 순서가 다를 수 있어, 정답 컬럼에 맞춰 열을 고른 뒤 정렬한다
        pcols = _cols(pred_rows)
        gcols0 = _cols(gold_rows)
        pick = []
        for g in gcols0:
            gs = sorted(map(str, g))
            idx = next((j for j, p in enumerate(pcols) if j not in pick and sorted(map(str, p)) == gs), None)
            if idx is None:
                return False
            pick.append(idx)
        pred_rows = sorted(([r[j] for j in pick] for r in pred_rows), key=key)
    gcols, pcols = _cols(gold_rows), _cols(pred_rows)
    used = set()
    for g in gcols:
        j = next((j for j, p in enumerate(pcols) if j not in used and p == g), None)
        if j is None:
            return False
        used.add(j)
    return True


if __name__ == "__main__":
    s = "SELECT a, b FROM t ORDER BY b DESC"
    assert same_result(s, [["x", 1.0], ["y", 0.5]], [["x", 1.004], ["y", 0.5]])
    assert not same_result(s, [["x", 1.0], ["y", 0.5]], [["y", 0.5], ["x", 1.0]])
    assert same_result("SELECT a, b FROM t", [["x", 1.0], ["y", 0.5]], [[0.5, "y"], [1.0, "x"]])
    assert same_result("SELECT b FROM t", [[3.0]], [[3]])
    assert same_result("SELECT n, v FROM t ORDER BY v", [["a", 1], ["b", 2]], [[10, "a", 1], [11, "b", 2]])
    assert not same_result("SELECT v FROM t", [[1]], [[2]])
    assert not same_result("SELECT v FROM t", [[1]], [[1], [1]])
    print("ex.py self-check ok")
