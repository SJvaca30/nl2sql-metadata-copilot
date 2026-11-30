"""원본 AdventureWorksDW CSV → 코드 이름 SQLite + 정답 카탈로그.

실행: .venv/bin/python scripts/build_db.py
- 입력: data/raw/awdw/*.csv, instawdbdw.sql(컬럼 순서·형식)
- 출력: data/awdw_coded.sqlite (앱이 쓰는 DB, 코드 이름만 있음)
        evals/gold_catalog.json (정답 메타데이터, 평가·승인 시뮬레이션에만 씀)
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from mapping import RULES, TABLES  # noqa: E402

RAW = ROOT / "data" / "raw" / "awdw"
DB = ROOT / "data" / "awdw_coded.sqlite"
GOLD = ROOT / "evals" / "gold_catalog.json"


def source_columns(sql: str, table: str) -> list[tuple[str, str]]:
    m = re.search(r"CREATE TABLE \[dbo\]\.\[" + table + r"\]\s*\((.*?)\n\)\s*ON", sql, re.S)
    if not m:
        raise SystemExit(f"CREATE TABLE {table} not found")
    return re.findall(r"^\s*\[(\w+)\]\s+\[?(\w+)\]?", m.group(1), re.M)


def sqlite_type(sqltype: str) -> str:
    t = sqltype.lower()
    if t in ("int", "smallint", "tinyint", "bigint", "bit"):
        return "INTEGER"
    if t in ("money", "decimal", "numeric", "float", "real"):
        return "REAL"
    return "TEXT"


def convert(value: str, typ: str):
    if value == "":
        return None
    if typ == "INTEGER":
        return int(value)
    if typ == "REAL":
        return float(value)
    return value


def main() -> None:
    script = (RAW / "instawdbdw.sql").read_text(encoding="utf-8", errors="replace")
    if DB.exists():
        DB.unlink()
    conn = sqlite3.connect(DB)
    gold = {"source": "Microsoft AdventureWorksDW (MIT, github.com/microsoft/sql-server-samples)",
            "rules": RULES, "tables": {}}
    for spec in TABLES:
        src = source_columns(script, spec["orig"])
        index = {name: i for i, (name, _) in enumerate(src)}
        types = {name: sqlite_type(t) for name, t in src}
        cols = spec["columns"]
        ddl = ", ".join(f'"{code}" {types[orig]}' for orig, code, *_ in cols)
        conn.execute(f'CREATE TABLE "{spec["code"]}" ({ddl})')
        rows = []
        with open(RAW / f'{spec["orig"]}.csv', encoding="utf-8", errors="replace", newline="") as f:
            for line in f:
                parts = line.rstrip("\r\n").split("|")
                if len(parts) < len(src):
                    continue
                rows.append(tuple(convert(parts[index[orig]], types[orig]) for orig, *_ in cols))
        conn.executemany(f'INSERT INTO "{spec["code"]}" VALUES ({",".join("?" * len(cols))})', rows)
        gold["tables"][spec["code"]] = {
            "orig": spec["orig"], "ko": spec["ko"], "description": spec["desc"], "rows": len(rows),
            "columns": {code: {"orig": orig, "ko": ko, "description": desc, "type": types[orig]}
                        for orig, code, ko, desc in cols},
        }
        print(f'{spec["code"]:7} ← {spec["orig"]:22} {len(rows):>7} rows, {len(cols)} cols')
    conn.commit()
    conn.execute("VACUUM")
    conn.close()
    GOLD.parent.mkdir(parents=True, exist_ok=True)
    GOLD.write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", DB.relative_to(ROOT), f"{DB.stat().st_size / 1e6:.1f}MB", "and", GOLD.relative_to(ROOT))


if __name__ == "__main__":
    main()
