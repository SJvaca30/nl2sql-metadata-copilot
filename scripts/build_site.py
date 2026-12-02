"""정적 데모 페이지(GitHub Pages) 생성 — 실제 실행 기록을 단일 HTML 파일로 묶는다.

입력: evals/questions_test.jsonl, evals/results/<모델>/<셋>/, evals/report.json(7B 개발셋), catalog/*.json
- 첫 결과는 시험셋(평가 전용 질문 55개)이고, 대표 모델은 HEAD_TAG 다. 모델·셋별 비교표도 함께 싣는다.
출력: site/dist/index.html (외부 라이브러리 없음, 데이터는 페이지 안에 JSON 으로 넣음)
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from copilot.gate import check  # noqa: E402

OUT = ROOT / "site" / "dist" / "index.html"
REPO = "https://github.com/SJvaca30/nl2sql-metadata-copilot"
HEAD_TAG = "qwen14b"  # 데모의 대표 모델(ADR-002)
TAGS = {"qwen14b": "qwen2.5-coder 14B", "qwen7b": "qwen2.5-coder 7B"}

GATE_CASES = [
    "DELETE FROM ZSDWEB",
    "SELECT 1; DROP TABLE ZSDWEB",
    "UPDATE ZMARA SET ZLPREIS = 0",
    "SELECT * FROM sqlite_master",
    "PRAGMA writable_schema = 1",
    "SELECT MATNR, NETWR FROM ZSDWEB",
    "SELECT MATNR FROM ZSDWEB LIMIT 100000",
]
TABLES = {"ZSDWEB", "ZSDRSL", "ZMARA", "ZT023", "ZT179", "ZKNA1", "ZADRC", "ZSCAL", "ZTVKO", "ZKNVV", "ZKONP", "ZTCURC"}


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x] if p.exists() else []


def slim_run(r: dict) -> dict:
    ev = [e for e in r.get("events", []) if e["step"] in ("retrieve", "generate", "validate", "request", "answer")]
    return {"ex": r["ex"], "status": r["status"], "attempts": r.get("attempts"), "sql": r.get("pred_sql", ""),
            "preview": r.get("pred_preview", []), "events": ev}


def result_dir(tag: str, qset: str) -> Path:
    """모델·셋별 결과 폴더. 7B 개발셋만 처음 만든 자리(evals/runs, evals/report.json)에 있다."""
    d = ROOT / "evals" / "results" / tag / qset
    return d if d.exists() or (tag, qset) != ("qwen7b", "dev") else ROOT / "evals" / "runs"


def load_report(tag: str, qset: str) -> dict | None:
    d = result_dir(tag, qset)
    p = d / "report.json" if d.name == qset else ROOT / "evals" / "report.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main() -> None:
    qs = load_jsonl(ROOT / "evals" / "questions_test.jsonl")
    runs = {m: {r["id"]: slim_run(r) for r in load_jsonl(result_dir(HEAD_TAG, "test") / f"{m}.jsonl")}
            for m in ("schema", "draft", "approved")}
    report = load_report(HEAD_TAG, "test")
    compare = []
    for tag, name in TAGS.items():
        for qset, label in (("test", "시험셋 55"), ("dev", "개발셋 45")):
            r = load_report(tag, qset)
            if r:
                compare.append({"model": name, "set": label, **{m: r["modes"][m]["ex"] for m in r["modes"]}})
    v1 = ROOT / "evals" / "report_v1.json"
    report_v1 = json.loads(v1.read_text(encoding="utf-8")) if v1.exists() else None
    review = json.loads((ROOT / "catalog" / "review_log.json").read_text(encoding="utf-8"))
    profile = json.loads((ROOT / "catalog" / "profile.json").read_text(encoding="utf-8"))
    requests = load_jsonl(ROOT / "catalog" / "requests.jsonl")[-20:]
    meta = {}
    for item in review["log"]:
        t, c = item["column"].split(".")
        d = item.get("draft") or {}
        p = profile["tables"][t]["columns"][c]
        meta.setdefault(t, []).append({
            "c": c, "dko": d.get("ko", ""), "ddesc": d.get("description", ""), "conf": d.get("confidence", ""),
            "v": item["verdict"], "gko": item["gold"]["ko"], "gdesc": item["gold"]["description"],
            "orig": item["gold"]["orig"], "top": ", ".join(str(v) for v, _ in p["top_values"][:4])})
    gate = []
    for sql in GATE_CASES:
        g = check(sql, TABLES)
        gate.append({"sql": sql, "ok": g.ok, "msg": g.message if not g.ok else "통과 → " + g.sql})
    data = {"questions": [{k: q[k] for k in ("id", "question", "trap", "gold_sql", "gold_preview")} for q in qs],
            "runs": runs, "report": report, "report_v1": report_v1, "compare": compare, "head": TAGS[HEAD_TAG], "review": review["summary"], "meta": meta, "gate": gate,
            "requests": requests}
    page = TEMPLATE.replace("__DATA__", html.escape(json.dumps(data, ensure_ascii=False), quote=False)) \
                   .replace("__REPO__", REPO)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), f"{OUT.stat().st_size / 1024:.0f}KB")


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NL2SQL 메타데이터 코파일럿</title>
<link rel="icon" href="data:,">
<style>
:root{--bg:#f7f7f5;--panel:#fff;--ink:#1d1f23;--muted:#5d636d;--line:#e3e4e8;--accent:#2457c5;--ok:#1d7a46;--bad:#b3261e;--warn:#8a5a00;--chip:#eef1f7;--code:#f2f3f6}
@media (prefers-color-scheme:dark){:root{--bg:#141518;--panel:#1c1e22;--ink:#e8e9ec;--muted:#a1a6af;--line:#2d3036;--accent:#7ea3ff;--ok:#5cc58b;--bad:#ff8a80;--warn:#e8b75a;--chip:#262a31;--code:#23262c}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 -apple-system,BlinkMacSystemFont,"Pretendard","Apple SD Gothic Neo","Noto Sans KR",sans-serif}
header,main,footer{max-width:1120px;margin:0 auto;padding:0 16px}
header{padding-top:32px}
h1{font-size:26px;margin:0 0 6px} h2{font-size:19px;margin:36px 0 10px} h3{font-size:16px;margin:16px 0 6px}
p{margin:6px 0} .muted{color:var(--muted)} a{color:var(--accent)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px;margin:12px 0}
.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.stat{font-size:30px;font-weight:700;font-variant-numeric:tabular-nums}
.bar{height:10px;border-radius:5px;background:var(--chip);overflow:hidden;margin:6px 0}
.bar>i{display:block;height:100%;background:var(--accent)}
code,pre{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px}
pre{background:var(--code);padding:10px;border-radius:8px;white-space:pre-wrap;word-break:break-word;margin:6px 0}
table{border-collapse:collapse;width:100%;font-size:13.5px} th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600}
.scroll{overflow-x:auto}
.chip{display:inline-block;padding:1px 8px;border-radius:999px;background:var(--chip);font-size:12.5px;margin:0 4px 4px 0}
.nw{white-space:nowrap}
.ok{color:var(--ok);font-weight:700} .bad{color:var(--bad);font-weight:700} .warn{color:var(--warn);font-weight:700}
select{font:inherit;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--panel);color:var(--ink);max-width:100%}
label{font-weight:600;margin-right:8px}
.flow{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.flow span{padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.flow b{color:var(--muted)}
footer{padding:32px 16px 48px;color:var(--muted);font-size:13px}
@media (max-width:800px){.grid3{grid-template-columns:1fr}}
</style>
</head>
<body>
<header>
<h1>NL2SQL 메타데이터 코파일럿</h1>
<p class="muted">컬럼 이름이 코드로만 구성되고 설명이 없는 데이터 웨어하우스(DW)에서도 정확한 SQL을 생성하기 위해, 에이전트가 메타데이터 초안을 생성하고 담당자가 승인한 메타데이터만 근거로 질의에 답변합니다.</p>
<p>이 페이지는 Mac 로컬 LLM으로 <b>실제 실행한 기록</b>을 제공합니다(실시간 질의 아님). 코드: <a href="__REPO__">GitHub 저장소</a></p>
</header>
<main>
<h2>두 가지 프로세스</h2>
<div class="panel">
<h3>① 메타데이터 관리 프로세스</h3>
<div class="flow"><span>프로파일링<br><small class="muted">값 분포·코드값·조인 후보</small></span><b>→</b><span>초안 에이전트<br><small class="muted">한글 이름·설명·근거</small></span><b>→</b><span>데이터 담당자 승인<br><small class="muted">컬럼 단위</small></span><b>→</b><span>승인 카탈로그</span></div>
<h3>② 질의 처리 프로세스</h3>
<div class="flow"><span>질문</span><b>→</b><span>검색 에이전트<br><small class="muted">BM25 + bge-m3, RRF</small></span><b>→</b><span>SQL 생성 에이전트</span><b>→</b><span>안전 게이트<br><small class="muted">sqlglot, 코드로 강제</small></span><b>→</b><span>읽기 전용 실행</span><b>→</b><span>답변 + 근거</span></div>
<p class="muted">근거가 부족하면 답변하지 않고 「메타데이터 보완 요청」을 기록해 ① 메타데이터 관리 프로세스로 전달합니다. 실행에 실패하면 오류 정보를 포함해 최대 2회 재생성합니다.</p>
</div>

<h2>결과</h2>
<p class="muted" id="rhead"></p>
<div id="results" class="grid3"></div>
<div class="panel scroll" id="bytrap"></div>
<h3>모델·질문 셋별 비교</h3>
<div class="panel scroll" id="compare"></div>
<p class="muted">시험셋은 개선 작업 착수 전에 확정했으며, 시험셋 질문을 근거로 코드를 수정하지 않았습니다. 개발셋은 개선 작업에 사용한 질문이므로 시험셋보다 높게 나타납니다. 메타데이터 초안과 승인 카탈로그는 두 모델이 동일하게 사용합니다(초안은 7B 생성).</p>
<p class="muted" id="v1"></p>
<div class="panel" id="review"></div>

<h2>질의 비교</h2>
<div class="panel">
<label for="q">질문</label><select id="q"></select>
<p class="muted" id="qmeta"></p>
<div class="grid3" id="cmp"></div>
</div>

<h2>메타데이터 초안과 승인</h2>
<div class="panel">
<label for="t">테이블</label><select id="t"></select>
<div class="scroll"><table id="meta"></table></div>
</div>

<h2>안전 게이트(코드로 강제)</h2>
<div class="panel scroll"><table id="gate"></table></div>

<h2>메타데이터 보완 요청</h2>
<div class="panel scroll" id="req"></div>
</main>
<footer>
데이터: Microsoft AdventureWorksDW (MIT License, github.com/microsoft/sql-server-samples). 컬럼 이름을 SAP식 코드로 변환해 「설명 없는 DW」를 재현했습니다. 고객 이름·연락처 컬럼은 포함하지 않았습니다.<br>
LLM: Ollama qwen2.5-coder 14B(SQL 생성, 대표 결과)와 7B(메타데이터 초안, SQL 생성 비교), 임베딩 bge-m3 — 모두 로컬 실행. 승인 단계는 시뮬레이션입니다. Claude(AI 코딩 도우미)가 데이터 담당자 역할을 맡아 초안을 정답표와 대조해 판정했습니다.
</footer>
<script type="application/json" id="data">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const MODES = {schema:'스키마만', draft:'승인 전 초안', approved:'승인 메타데이터'};
const TRAP = {rule:'업무 규칙', code:'코드값', date:'날짜·회계연도', join:'조인 경로', plain:'단순 집계'};
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pct = x => (x*100).toFixed(0) + '%';

const R = D.report;
document.getElementById('rhead').textContent = `시험셋(평가 전용 질문 ${R.questions}개) · SQL 생성 ${D.head} · 온도 0`;
document.getElementById('compare').innerHTML = '<table><tr><th>모델</th><th>질문</th>' + ['schema','draft','approved'].map(m=>`<th>${MODES[m]}</th>`).join('') + '</tr>' +
  D.compare.map(c => `<tr><td>${esc(c.model)}</td><td>${esc(c.set)}</td>` + ['schema','draft','approved'].map(m=>`<td>${c[m]==null?'':pct(c[m])}</td>`).join('') + '</tr>').join('') + '</table>';
document.getElementById('results').innerHTML = ['schema','draft','approved'].filter(m => R.modes[m]).map(m => {
  const v = R.modes[m];
  return `<div class="panel"><div class="muted">${MODES[m]}</div><div class="stat">${pct(v.ex)}</div>
  <div class="bar"><i style="width:${v.ex*100}%"></i></div>
  <div class="muted">실행 정확도(EX) ${v.correct}/${R.questions} · 실행 성공 ${v.executed} · 보완 요청 ${v.requests}</div></div>`;
}).join('');
const traps = Object.keys(R.modes.approved?.by_trap || R.modes.schema.by_trap);
document.getElementById('bytrap').innerHTML = `<table><tr><th>질문 유형</th>${Object.keys(R.modes).map(m=>`<th>${MODES[m]}</th>`).join('')}</tr>` +
  traps.map(t => `<tr><td>${TRAP[t]||t}</td>${Object.keys(R.modes).map(m=>`<td>${R.modes[m].by_trap[t]||''}</td>`).join('')}</tr>`).join('') + '</table>';
if (D.report_v1) document.getElementById('v1').textContent = '7B 개발셋 1차 실행(값 예시·오류 보강 전) 실행 정확도: ' + ['schema','draft','approved'].filter(m => D.report_v1.modes[m]).map(m => `${MODES[m]} ${pct(D.report_v1.modes[m].ex)}`).join(' · ') + '. 동일한 45문항으로 재측정한 결과이므로 개선 폭이 과대평가됐을 수 있습니다.';
const V = D.review;
document.getElementById('review').innerHTML = `<b>초안 검토</b>: 컬럼 ${V.columns}개 중 수정 없이 승인 <b>${V.verdicts.same||0}</b>개(${pct(V.accepted_as_is)}), 부분 일치 ${V.verdicts.partial||0}개, 오류 ${V.verdicts.wrong||0}개, 초안 없음 ${V.verdicts.missing||0}개. 수정이 필요한 초안은 담당자가 수정한 뒤 승인했습니다.`;

const qs = document.getElementById('q');
qs.innerHTML = D.questions.map(q => `<option value="${q.id}">${q.id} · ${esc(q.question)}</option>`).join('');
function rows(p){ if(!p || !p.length) return '<span class="muted">결과 없음</span>'; return '<table>' + p.map(r=>'<tr>'+r.map(c=>`<td>${c===null?'<span class="muted">NULL</span>':esc(c)}</td>`).join('')+'</tr>').join('') + '</table>'; }
function showQ(){
  const q = D.questions.find(x => x.id === qs.value);
  document.getElementById('qmeta').innerHTML = `유형: <span class="chip">${TRAP[q.trap]||q.trap}</span> 정답 SQL: <code>${esc(q.gold_sql)}</code>`;
  document.getElementById('cmp').innerHTML = ['schema','draft','approved'].map(m => {
    const r = D.runs[m]?.[q.id];
    if(!r) return `<div class="panel"><b>${MODES[m]}</b><p class="muted">기록 없음</p></div>`;
    const ev = r.events.find(e => e.step==='answer');
    const req = r.events.find(e => e.step==='request');
    const fails = r.events.filter(e => e.step==='validate').map(e => `<div class="warn">재생성: ${esc(e.message)}</div>`).join('');
    return `<div class="panel"><b>${MODES[m]}</b> <span class="${r.ex?'ok':'bad'}">${r.ex?'정답':'오답'}</span>
      ${r.attempts>1?`<span class="chip">${r.attempts}번째 시도</span>`:''}
      ${req?`<div class="warn">보완 요청: ${esc(req.request.reason)}</div>`:''}
      <pre>${esc(r.sql||'(SQL 없음)')}</pre>${fails}${rows(r.preview)}
      ${ev && ev.evidence.length ? '<h3>근거</h3>' + ev.evidence.map(e=>`<div><code>${esc(e.column)}</code> ${esc(e.ko)} — <span class="muted">${esc(e.description)}</span></div>`).join('') : ''}</div>`;
  }).join('');
}
qs.onchange = showQ; showQ();

const ts = document.getElementById('t');
ts.innerHTML = Object.keys(D.meta).sort().map(t => `<option>${t}</option>`).join('');
const VK = {same:['수정 없이 승인','ok'], partial:['부분 일치 → 수정','warn'], wrong:['오류 → 수정','bad'], missing:['초안 없음 → 작성','bad']};
function showT(){
  document.getElementById('meta').innerHTML = '<tr><th>컬럼</th><th>자주 나오는 값</th><th>초안</th><th>검토</th><th>승인된 설명</th></tr>' +
    D.meta[ts.value].map(r => `<tr><td><code>${r.c}</code></td><td class="muted">${esc(r.top)}</td>
    <td><b>${esc(r.dko)}</b> ${esc(r.ddesc)}</td><td class="${VK[r.v][1]} nw">${VK[r.v][0]}</td>
    <td>${r.v==='same' ? esc(r.dko) : `<b>${esc(r.gko)}</b> ${esc(r.gdesc)}`}<div class="muted">원래 이름 ${esc(r.orig)}</div></td></tr>`).join('');
}
ts.onchange = showT; showT();

document.getElementById('gate').innerHTML = '<tr><th>LLM 생성 SQL(예)</th><th>판정</th></tr>' +
  D.gate.map(g => `<tr><td><code>${esc(g.sql)}</code></td><td class="${g.ok?'ok':'bad'}">${g.ok?'':'차단: '}${esc(g.msg)}</td></tr>`).join('');
document.getElementById('req').innerHTML = D.requests.length ? '<table><tr><th>시각</th><th>질문</th><th>이유</th></tr>' +
  D.requests.map(r => `<tr><td>${esc(r.at)}</td><td>${esc(r.question)}</td><td>${esc(r.reason)}</td></tr>`).join('') + '</table>' : '<p class="muted">기록 없음</p>';
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
