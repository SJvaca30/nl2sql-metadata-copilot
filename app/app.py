"""화면(Streamlit): 질의 · 메타데이터 승인 · 평가 · 보완 요청.

로컬 실행: .venv/bin/streamlit run app/app.py   (기본은 로컬 Ollama, COPILOT_LLM=azure 면 Azure OpenAI)
Azure 배포본은 COPILOT_PUBLIC_DEMO=1 로 돈다: 누구나 여는 공개 주소라 승인 기록을 바꾸지 않고, 세션당 질문 수를 제한한다.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from copilot import catalog  # noqa: E402
from copilot.agents.coordinator import answer_stream  # noqa: E402

st.set_page_config(page_title="NL2SQL 메타데이터 코파일럿", layout="wide")
st.title("NL2SQL 메타데이터 코파일럿")
st.caption("컬럼 이름이 코드뿐인 DW에서, 승인된 메타데이터만 근거로 SQL을 만들고 검증해 답합니다. "
           "데이터: Microsoft AdventureWorksDW(MIT) — 컬럼 이름을 SAP식 코드로 바꿈.")

PUBLIC_DEMO = os.environ.get("COPILOT_PUBLIC_DEMO") == "1"
MAX_QUESTIONS = 30  # 공개 데모에서 세션 하나가 보낼 수 있는 질문 수(모델 호출 비용 상한)
MODES = {"approved": "승인 메타데이터(서비스)", "draft": "승인 전 초안", "schema": "스키마만(비교 기준)"}
STEP_KO = {"retrieve": "검색", "generate": "SQL 생성", "validate": "검증 실패 → 다시 생성",
           "execute": "실행", "answer": "근거", "request": "메타데이터 보완 요청", "done": "끝"}

tab_q, tab_meta, tab_eval, tab_req = st.tabs(["질의", "메타데이터 승인", "평가", "보완 요청"])

with tab_q:
    mode = st.radio("근거", list(MODES), format_func=MODES.get, horizontal=True)
    examples = [json.loads(x)["question"] for x in (ROOT / "evals" / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x]
    pick = st.selectbox("예시 질문", ["(직접 입력)"] + examples)
    q = st.text_input("질문", "" if pick == "(직접 입력)" else pick)
    used = st.session_state.get("asked", 0)
    if PUBLIC_DEMO:
        st.caption(f"공개 데모: 이 세션에서 질문 {MAX_QUESTIONS - used}번 남음")
    if st.button("질문하기", type="primary", disabled=not q or (PUBLIC_DEMO and used >= MAX_QUESTIONS)):
        st.session_state["asked"] = used + 1
        final = None
        with st.status("처리 중…", expanded=True) as status:
            for ev in answer_stream(q, mode):
                label = STEP_KO.get(ev["step"], ev["step"])
                if ev["step"] == "retrieve" and ev.get("hits"):
                    st.write(f"**{label}**: " + ", ".join(f"{h['id']}({h['ko']})" for h in ev["hits"]))
                elif ev["step"] == "generate" and ev.get("sql"):
                    st.write(f"**{label}** (시도 {ev['attempt'] + 1})")
                    st.code(ev["sql"], language="sql")
                elif ev["step"] == "validate":
                    st.warning(f"{label}: [{ev['category']}] {ev['message']}")
                elif ev["step"] == "request":
                    st.error(f"{label}: {ev['request']['reason']}")
                elif ev["step"] == "done":
                    final = ev
            status.update(label="완료" if final and final.get("ok") else "답하지 못함",
                          state="complete" if final and final.get("ok") else "error")
        if final and final.get("ok"):
            st.subheader("결과")
            st.dataframe(pd.DataFrame(final["rows"], columns=final["columns"]), use_container_width=True)
            st.caption("실행한 SQL(게이트가 LIMIT 을 붙임)")
            st.code(final["sql"], language="sql")
        elif final:
            st.info("근거가 모자라거나 SQL 이 검증을 통과하지 못해 답하지 않았습니다. "
                    "「보완 요청」 탭에 기록됩니다." if final.get("reason") == "insufficient_metadata"
                    else f"실패: {final.get('reason')} {final.get('message', '')}")

with tab_meta:
    drafts = catalog.load(catalog.DRAFTS, {"tables": {}})
    approved = catalog.load(catalog.APPROVED, {"tables": {}})
    prof = catalog.load(catalog.PROFILE, {"tables": {}})
    if not drafts["tables"]:
        st.info("초안이 없습니다. `python -m copilot.agents.drafter` 로 만드세요.")
    else:
        t = st.selectbox("테이블", sorted(drafts["tables"]))
        d = drafts["tables"][t]
        st.write(f"**초안 테이블 설명**: {d.get('ko', '')} — {d.get('description', '')}")
        rows = []
        for c, info in prof["tables"].get(t, {}).get("columns", {}).items():
            dc = d["columns"].get(c, {})
            ac = approved.get("tables", {}).get(t, {}).get("columns", {}).get(c)
            rows.append({"컬럼": c, "초안 이름": dc.get("ko", ""), "초안 설명": dc.get("description", ""),
                         "승인": ("수정 승인" if ac.get("edited") else "승인") if ac else "대기",
                         "승인된 이름": ac.get("ko", "") if ac else "",
                         "신뢰도": dc.get("confidence", ""),
                         "자주 나오는 값": ", ".join(str(v) for v, _ in info["top_values"][:4])})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        st.markdown("#### 컬럼 하나 승인·수정")
        c = st.selectbox("컬럼", [r["컬럼"] for r in rows])
        dc = d["columns"].get(c, {})
        ko = st.text_input("한글 이름", dc.get("ko", ""), key=f"ko-{t}-{c}")
        desc = st.text_area("설명", dc.get("description", ""), key=f"desc-{t}-{c}")
        if PUBLIC_DEMO:
            st.caption("공개 데모에서는 승인 기록을 바꾸지 않습니다. 승인은 로컬 실행에서 동작합니다.")
        if st.button("승인", disabled=PUBLIC_DEMO):
            edited = ko != dc.get("ko", "") or desc != dc.get("description", "")
            catalog.approve(t, c, {"ko": ko, "description": desc, "codes": dc.get("codes", "")}, "화면 승인", edited)
            st.success(f"{t}.{c} 승인됨" + (" (수정)" if edited else ""))

with tab_eval:
    rep_path = ROOT / "evals" / "report.json"
    if rep_path.exists():
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        st.write(f"질문 {rep['questions']}개, 실행 정확도(EX)")
        st.dataframe(pd.DataFrame([{"방식": MODES.get(m, m), "EX": v["ex"], "맞음": v["correct"],
                                    "실행됨": v["executed"], "보완 요청": v["requests"], **v["by_trap"]}
                                   for m, v in rep["modes"].items()]), hide_index=True)
    rl = catalog.DIR / "review_log.json"
    if rl.exists():
        s = json.loads(rl.read_text(encoding="utf-8"))["summary"]
        st.write(f"초안 검토: 컬럼 {s['columns']}개 중 그대로 승인 {s['verdicts'].get('same', 0)}개 "
                 f"({s['accepted_as_is']:.0%}), 일부 맞음 {s['verdicts'].get('partial', 0)}개, "
                 f"틀림 {s['verdicts'].get('wrong', 0)}개")

with tab_req:
    if catalog.REQUESTS.exists():
        reqs = [json.loads(x) for x in catalog.REQUESTS.read_text(encoding="utf-8").splitlines() if x]
        st.dataframe(pd.DataFrame(reqs[::-1]), use_container_width=True, hide_index=True)
    else:
        st.info("보완 요청이 없습니다.")
