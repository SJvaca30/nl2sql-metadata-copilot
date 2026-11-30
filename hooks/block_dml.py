#!/usr/bin/env python3
"""Claude Code PreToolUse 훅: 셸에서 DW 파일(data/*.sqlite)에 쓰기 SQL을 보내는 명령을 막는다.

Claude Code 훅은 exit 2 만 차단한다(stderr 내용이 모델에 전달됨). exit 1 은 막지 않는 오류다.
"""
import json
import re
import sys

WRITE = re.compile(r"\b(insert|update|delete|drop|create|alter|replace|attach|pragma|vacuum|truncate)\b", re.I)

event = json.load(sys.stdin)
cmd = (event.get("tool_input") or {}).get("command", "")
if re.search(r"sqlite3?\b", cmd) and re.search(r"\.sqlite\b", cmd) and WRITE.search(cmd):
    print("차단: DW(data/*.sqlite)는 읽기 전용입니다. 조회(SELECT)만 실행하세요.", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
