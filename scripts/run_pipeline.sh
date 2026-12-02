#!/usr/bin/env bash
# 전체 파이프라인: 프로파일 → 초안 → 승인(시뮬레이션) → 평가 3방식 → 정적 데모. Ollama 가 켜져 있어야 한다.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -f catalog/profile.json ] || $PY -m copilot.profiler
[ -f catalog/drafts.json ] || $PY -m copilot.agents.drafter   # 저장소의 초안은 7B가 만든 것(ADR-002)
$PY scripts/review_drafts.py
TAG=${TAG:-qwen14b}   # 모델을 바꾸면 COPILOT_CHAT_MODEL 과 TAG 를 함께 바꾼다
$PY evals/run_eval.py --set dev --tag "$TAG" schema draft approved
$PY evals/run_eval.py --set test --tag "$TAG" schema draft approved
$PY scripts/build_site.py
