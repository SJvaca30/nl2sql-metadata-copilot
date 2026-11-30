"""SQL 안전 게이트 — LLM이 만든 SQL을 실행 전에 결정적으로 검사한다.

프롬프트에 "SELECT만 써라"라고 적어도 모델은 가끔 어긴다. 그래서 규칙은 코드로 강제한다.

규칙
1. 문장은 하나만(세미콜론으로 이은 두 번째 문장 거부)
2. 최상위가 조회(SELECT / WITH … SELECT / UNION)여야 한다
3. 쓰기·관리 문법(INSERT·UPDATE·DELETE·DROP·CREATE·ALTER·PRAGMA·ATTACH …)은 트리 어디에 있어도 거부
4. 허용 목록 밖 테이블 거부(CTE 이름은 허용)
5. 위험 함수(load_extension 등) 거부
6. LIMIT 강제: 없으면 붙이고, 상한보다 크면 상한으로 줄인다
"""
from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

DIALECT = "sqlite"
MAX_LIMIT = 200

_WRITE_NODES = tuple(
    getattr(exp, name) for name in (
        "Insert", "Update", "Delete", "Drop", "Create", "Alter", "Merge", "Command",
        "Pragma", "Attach", "Detach", "TruncateTable", "Transaction", "Commit", "Rollback",
        "Grant", "Revoke", "Copy", "LoadData", "Set",
    ) if hasattr(exp, name)
)
_DENY_FUNCS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "zipfile"}


@dataclass
class GateResult:
    ok: bool
    sql: str = ""
    category: str = ""          # permission | validation
    message: str = ""
    retryable: bool = False
    tables: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"ok": self.ok, "sql": self.sql, "category": self.category,
                "message": self.message, "retryable": self.retryable, "tables": self.tables}


def _fail(category: str, message: str, retryable: bool) -> GateResult:
    return GateResult(ok=False, category=category, message=message, retryable=retryable)


def check(sql: str, allowed_tables: set[str], max_limit: int = MAX_LIMIT) -> GateResult:
    if not sql or not sql.strip():
        return _fail("validation", "SQL이 비어 있다", True)
    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
    except sqlglot.errors.ParseError as e:
        return _fail("validation", f"SQL 구문 오류: {str(e).splitlines()[0]}", True)
    if len(statements) != 1:
        return _fail("permission", "문장은 하나만 허용한다", False)
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        return _fail("permission", f"조회(SELECT)만 허용한다: {tree.key.upper()}", False)
    for node in tree.walk():
        if isinstance(node, _WRITE_NODES):
            return _fail("permission", f"쓰기·관리 문법은 허용하지 않는다: {node.key.upper()}", False)
        if isinstance(node, exp.Anonymous) and str(node.name).lower() in _DENY_FUNCS:
            return _fail("permission", f"허용하지 않는 함수: {node.name}", False)
    ctes = {c.alias_or_name.upper() for c in tree.find_all(exp.CTE)}
    allowed = {t.upper() for t in allowed_tables}
    used = sorted({t.name.upper() for t in tree.find_all(exp.Table) if t.name})
    unknown = [t for t in used if t not in allowed and t not in ctes]
    if unknown:
        return _fail("permission", f"허용 목록 밖 테이블: {', '.join(unknown)}", True)
    limit = tree.args.get("limit")
    if limit is None:
        tree = tree.limit(max_limit)
    else:
        value = limit.expression if isinstance(limit, exp.Limit) else None
        if isinstance(value, exp.Literal) and value.is_int:
            if int(value.this) > max_limit:
                limit.set("expression", exp.Literal.number(max_limit))
        else:
            return _fail("validation", "LIMIT 은 정수 상수여야 한다", True)
    return GateResult(ok=True, sql=tree.sql(dialect=DIALECT), tables=[t for t in used if t not in ctes])
