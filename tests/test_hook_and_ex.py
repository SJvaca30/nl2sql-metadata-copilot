"""Claude Code 차단 훅(exit 2)과 EX 비교기 검사."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from ex import same_result  # noqa: E402

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "block_dml.py"


def hook(cmd: str) -> int:
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_input": {"command": cmd}}),
                       text=True, capture_output=True)
    return p.returncode


def test_hook_blocks_writes_to_dw():
    assert hook('sqlite3 data/awdw_coded.sqlite "DELETE FROM ZT179"') == 2
    assert hook('sqlite3 data/awdw_coded.sqlite "DROP TABLE ZMARA"') == 2


def test_hook_allows_reads_and_other_commands():
    assert hook('sqlite3 data/awdw_coded.sqlite "SELECT COUNT(*) FROM ZT179"') == 0
    assert hook("pytest -q") == 0


def test_ex_rules():
    assert same_result("SELECT a, b FROM t ORDER BY b", [["x", 1.0]], [["x", 1.001]])
    assert same_result("SELECT a, b FROM t", [["x", 1.0], ["y", 2.0]], [[2.0, "y"], [1.0, "x"]])
    assert same_result("SELECT n, v FROM t ORDER BY v", [["a", 1]], [[10, "a", 1]])
    assert not same_result("SELECT v FROM t", [[1]], [[2]])
