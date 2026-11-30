"""AC-12: 공개 데모(COPILOT_PUBLIC_DEMO=1)는 승인 기록을 바꾸지 않고, 세션당 질문 수를 제한한다."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "app.py")


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("COPILOT_PUBLIC_DEMO", "1")
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    return at


def test_approve_button_disabled_in_public_demo(demo):
    approve = [b for b in demo.button if b.label == "승인"]
    assert approve and approve[0].disabled


def test_question_limit_in_public_demo(demo):
    demo.session_state["asked"] = 30
    demo.text_input[0].input("인터넷 판매 주문 건수는?").run()
    ask = [b for b in demo.button if b.label == "질문하기"][0]
    assert ask.disabled


def test_local_run_keeps_approval(monkeypatch):
    monkeypatch.delenv("COPILOT_PUBLIC_DEMO", raising=False)
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    approve = [b for b in at.button if b.label == "승인"]
    assert approve and not approve[0].disabled
