"""컬럼 프로파일링 — 메타데이터 초안 에이전트에게 줄 '근거'를 데이터에서 직접 뽑는다.

컬럼마다: 형식, NULL 비율, 고유값 수, 자주 나오는 값(따옴표로 감싸 끝 공백도 보이게), 최소·최대.
테이블 사이: 이름이 같고 값이 겹치는 컬럼을 조인 후보로 낸다.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .executor import DB_PATH

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "catalog" / "profile.json"


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def profile(db_path: Path = DB_PATH) -> dict:
    conn = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    out: dict = {"tables": {}}
    distinct_sets: dict[tuple[str, str], set] = {}
    for t in tables:
        n = conn.execute(f"SELECT COUNT(*) FROM {_q(t)}").fetchone()[0]
        cols = conn.execute(f"PRAGMA table_info({_q(t)})").fetchall()
        tinfo = {"rows": n, "columns": {}}
        for _, c, typ, *_ in cols:
            nulls, ndist = conn.execute(
                f"SELECT SUM({_q(c)} IS NULL), COUNT(DISTINCT {_q(c)}) FROM {_q(t)}").fetchone()
            top = conn.execute(
                f"SELECT {_q(c)}, COUNT(*) k FROM {_q(t)} WHERE {_q(c)} IS NOT NULL "
                f"GROUP BY 1 ORDER BY k DESC, 1 LIMIT 8").fetchall()
            info = {"type": typ, "null_ratio": round((nulls or 0) / n, 3) if n else 0,
                    "distinct": ndist,
                    "top_values": [[repr(v) if isinstance(v, str) else v, k] for v, k in top]}
            if typ in ("INTEGER", "REAL"):
                mn, mx, avg = conn.execute(
                    f"SELECT MIN({_q(c)}), MAX({_q(c)}), AVG({_q(c)}) FROM {_q(t)}").fetchone()
                info.update(min=mn, max=mx, avg=round(avg, 3) if avg is not None else None)
            else:
                mn, mx = conn.execute(f"SELECT MIN({_q(c)}), MAX({_q(c)}) FROM {_q(t)}").fetchone()
                info.update(min=mn, max=mx)
            tinfo["columns"][c] = info
            if typ == "INTEGER" and ndist and ndist <= 50000:
                distinct_sets[(t, c)] = {r[0] for r in conn.execute(
                    f"SELECT DISTINCT {_q(c)} FROM {_q(t)} WHERE {_q(c)} IS NOT NULL")}
        out["tables"][t] = tinfo
    # 조인 후보: 한쪽(to)이 그 테이블의 기본 키처럼 값이 모두 다르고, 다른 쪽(from) 값의 95% 이상이 to 에 있을 때.
    # 이름이 같은 컬럼끼리 먼저 보고, 날짜 키(YYYYMMDD 정수)는 이름이 달라도 달력 키와 비교한다.
    def unique(tc):
        t, c = tc
        return out["tables"][t]["columns"][c]["distinct"] == out["tables"][t]["rows"]
    joins = []
    for a, sa in distinct_sets.items():
        for b, sb in distinct_sets.items():
            if a[0] == b[0] or not sa or not unique(b) or unique(a) and len(sa) > len(sb):
                continue
            same_name = a[1] == b[1]
            date_like = 19000101 <= min(sa) <= 21001231 and len(sb) >= 1000
            if not (same_name or date_like):
                continue
            overlap = len(sa & sb) / len(sa)
            if overlap >= 0.95:
                joins.append({"from": f"{a[0]}.{a[1]}", "to": f"{b[0]}.{b[1]}", "overlap": round(overlap, 3),
                              "by": "same_name" if same_name else "date_key"})
    out["join_candidates"] = joins
    conn.close()
    return out


def save(prof: dict) -> Path:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
    return OUT


if __name__ == "__main__":
    p = profile()
    print("saved", save(p), "| tables", len(p["tables"]), "| join candidates", len(p["join_candidates"]))
    for j in p["join_candidates"]:
        print("  ", j)
