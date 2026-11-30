#!/usr/bin/env bash
# 전체 파이프라인: 프로파일 → 초안 → 승인(시뮬레이션) → 평가 3방식 → 정적 데모. Ollama 가 켜져 있어야 한다.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -f catalog/profile.json ] || $PY -m copilot.profiler
[ -f catalog/drafts.json ] || $PY -m copilot.agents.drafter
$PY scripts/review_drafts.py
$PY evals/run_eval.py schema draft approved
$PY scripts/build_site.py
