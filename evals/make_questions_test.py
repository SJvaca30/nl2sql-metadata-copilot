"""시험용(held-out) 평가셋 55문항 — 개선 작업을 시작하기 전에 만들어 고정한다.

- 개발셋(`questions.jsonl`, Q01~Q45): 실패를 보고 고치는 데 쓴다. 2차까지 이 질문들로 고쳤다.
- 시험셋(`questions_test.jsonl`, T01~T55): 이 파일을 커밋한 뒤로는 질문·정답을 바꾸지 않고, 고칠 때 보지 않는다.
  최종 성능은 이 시험셋 점수로 보고한다. 개발셋과 합치면 주제 발표 때 목표로 적은 100문항이 된다.
분류(trap)는 make_questions.py 와 같다.
"""
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W = "ZSDWEB s JOIN ZSCAL d ON s.ERDAT = d.DATUM"
R = "ZSDRSL s JOIN ZSCAL d ON s.ERDAT = d.DATUM"
WCAT = "ZSDWEB s JOIN ZMARA m ON s.MATNR = m.MATNR JOIN ZT023 g ON m.MATKL = g.MATKL JOIN ZT179 c ON g.PRODH = c.PRODH"
RCAT = "ZSDRSL s JOIN ZMARA m ON s.MATNR = m.MATNR JOIN ZT023 g ON m.MATKL = g.MATKL JOIN ZT179 c ON g.PRODH = c.PRODH"

Q = [
    # rule — 업무 규칙
    ("2013년 전체 매출은?", f"SELECT ROUND((SELECT SUM(s.NETWR) FROM {W} WHERE d.ZKJAHR = 2013) + (SELECT SUM(s.NETWR) FROM {R} WHERE d.ZKJAHR = 2013), 2)", "rule"),
    ("2012년 인터넷 판매의 총이익은?", f"SELECT ROUND(SUM(s.NETWR - s.WAVWR), 2) FROM {W} WHERE d.ZKJAHR = 2012", "rule"),
    ("인터넷 판매의 총이익률(총이익 ÷ 매출, %)은?", "SELECT ROUND(100.0 * SUM(NETWR - WAVWR) / SUM(NETWR), 2) FROM ZSDWEB", "rule"),
    ("리셀러 판매의 주문당 평균 매출은?", "SELECT ROUND(SUM(NETWR) / COUNT(DISTINCT VBELN), 2) FROM ZSDRSL", "rule"),
    ("인터넷 주문 건수가 가장 많은 연도는?", f"SELECT d.ZKJAHR FROM {W} GROUP BY d.ZKJAHR ORDER BY COUNT(DISTINCT s.VBELN) DESC LIMIT 1", "rule"),
    ("리셀러 판매의 주문 품목 수(행 수)는?", "SELECT COUNT(*) FROM ZSDRSL", "rule"),
    ("연도별 전체 매출(인터넷+리셀러)을 연도 순으로 보여줘", f"SELECT yr, ROUND(SUM(amt), 2) FROM (SELECT d.ZKJAHR AS yr, s.NETWR AS amt FROM {W} UNION ALL SELECT d.ZKJAHR, s.NETWR FROM {R}) GROUP BY yr ORDER BY yr", "rule"),
    ("리셀러 판매의 할인 전 총매출은?", "SELECT ROUND(SUM(BRTWR), 2) FROM ZSDRSL", "rule"),
    ("리셀러 판매에서 할인 전 총매출과 순매출의 차이는?", "SELECT ROUND(SUM(BRTWR) - SUM(NETWR), 2) FROM ZSDRSL", "rule"),
    ("2013년 리셀러 판매의 총이익은?", f"SELECT ROUND(SUM(s.NETWR - s.WAVWR), 2) FROM {R} WHERE d.ZKJAHR = 2013", "rule"),
    ("인터넷 구매 고객 1인당 평균 매출은?", "SELECT ROUND(SUM(NETWR) / COUNT(DISTINCT KUNNR), 2) FROM ZSDWEB", "rule"),
    ("인터넷 판매의 매출원가 합계는?", "SELECT ROUND(SUM(WAVWR), 2) FROM ZSDWEB", "rule"),
    # code — 코드값 뜻·끝 공백
    ("기혼 고객의 인터넷 주문 건수는?", "SELECT COUNT(DISTINCT s.VBELN) FROM ZSDWEB s JOIN ZKNA1 k ON s.KUNNR = k.KUNNR WHERE k.FAMST = 'M'", "code"),
    ("집을 소유하지 않은 고객의 인터넷 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZKNA1 k ON s.KUNNR = k.KUNNR WHERE k.ZEIGHM = 0", "code"),
    ("제품 라인이 마운틴인 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE TRIM(SPART) = 'M'", "code"),
    ("제품 라인이 투어링인 제품의 평균 정가는?", "SELECT ROUND(AVG(ZLPREIS), 2) FROM ZMARA WHERE TRIM(SPART) = 'T'", "code"),
    ("저가 등급 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE TRIM(ZKLASSE) = 'L'", "code"),
    ("남성용 스타일 제품의 평균 정가는?", "SELECT ROUND(AVG(ZLPREIS), 2) FROM ZMARA WHERE TRIM(ZSTIL) = 'M'", "code"),
    ("남녀 공용 스타일 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE TRIM(ZSTIL) = 'U'", "code"),
    ("분기마다 주문하는 리셀러는 몇 곳이야?", "SELECT COUNT(*) FROM ZKNVV WHERE ZBESTF = 'Q'", "code"),
    ("반기마다 주문하는 리셀러의 매출 합계는?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZKNVV r ON s.KUNNR = r.KUNNR WHERE r.ZBESTF = 'S'", "code"),
    ("통근 거리가 1마일 이하(0-1 Miles)인 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE ZPENDL = '0-1 Miles'", "code"),
    ("완제품이 아닌 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE ZFERT = 0", "code"),
    ("현재 판매 중인 빨간색 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE MSTAE = 'Current' AND ZFARBE = 'Red'", "code"),
    # date — 달력/회계 연도, 날짜 키
    ("회계연도 2013년 리셀러 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {R} WHERE d.GJAHR = 2013", "date"),
    ("2013년 2분기 인터넷 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {W} WHERE d.ZKJAHR = 2013 AND d.ZQUART = 2", "date"),
    ("회계연도 2013년 1분기 인터넷 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {W} WHERE d.GJAHR = 2013 AND d.ZGQUART = 1", "date"),
    ("2013년 11월 리셀러 주문 건수는?", f"SELECT COUNT(DISTINCT s.VBELN) FROM {R} WHERE d.ZKJAHR = 2013 AND d.MONAT = 11", "date"),
    ("일요일에 들어온 리셀러 주문 건수는?", f"SELECT COUNT(DISTINCT s.VBELN) FROM {R} WHERE d.ZTAGTX = 'Sunday'", "date"),
    ("납기일 기준으로 2012년 인터넷 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZSCAL d ON s.VDATU = d.DATUM WHERE d.ZKJAHR = 2012", "date"),
    ("2013년 상반기 인터넷 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {W} WHERE d.ZKJAHR = 2013 AND d.ZKHJ = 1", "date"),
    ("회계연도별 리셀러 매출을 회계연도 순으로 보여줘", f"SELECT d.GJAHR, ROUND(SUM(s.NETWR), 2) FROM {R} GROUP BY d.GJAHR ORDER BY d.GJAHR", "date"),
    ("2014년에 처음 구매한 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE substr(ERDAT, 1, 4) = '2014'", "date"),
    ("1980년 1월 1일 또는 그 뒤에 태어난 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE GBDAT >= '1980-01-01'", "date"),
    # join — 조인 경로
    ("Road Bikes 하위 분류의 리셀러 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZMARA m ON s.MATNR = m.MATNR JOIN ZT023 g ON m.MATKL = g.MATKL WHERE g.WGBEZ = 'Road Bikes'", "join"),
    ("제품 분류별 리셀러 매출은?", f"SELECT c.VTEXT, ROUND(SUM(s.NETWR), 2) FROM {RCAT} GROUP BY c.VTEXT", "join"),
    ("Clothing 분류의 인터넷 판매 수량 합계는?", f"SELECT SUM(s.KWMENG) FROM {WCAT} WHERE c.VTEXT = 'Clothing'", "join"),
    ("리셀러 매출 상위 3개 판매 지역의 이름과 매출은?", "SELECT t.VTEXT, ROUND(SUM(s.NETWR), 2) AS amt FROM ZSDRSL s JOIN ZTVKO t ON s.VKORG = t.VKORG GROUP BY t.VTEXT ORDER BY amt DESC LIMIT 3", "join"),
    ("캐나다에 사는 고객의 인터넷 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZKNA1 k ON s.KUNNR = k.KUNNR JOIN ZADRC a ON k.ADRNR = a.ADRNR WHERE a.LANDX = 'Canada'", "join"),
    ("프랑스 판매 지역의 인터넷 주문 건수는?", "SELECT COUNT(DISTINCT s.VBELN) FROM ZSDWEB s JOIN ZTVKO t ON s.VKORG = t.VKORG WHERE t.LAND1 = 'France'", "join"),
    ("리셀러 업태별 매출은?", "SELECT r.KDGRP, ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZKNVV r ON s.KUNNR = r.KUNNR GROUP BY r.KDGRP", "join"),
    ("직원 수가 100명 이상인 리셀러의 매출 합계는?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZKNVV r ON s.KUNNR = r.KUNNR WHERE r.ZANZMA >= 100", "join"),
    ("인터넷 판매의 통화(ISO 코드)별 매출은?", "SELECT cu.ISOCD, ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZTCURC cu ON s.WAERK = cu.WAERK GROUP BY cu.ISOCD", "join"),
    ("리셀러 매출이 가장 많은 도시 3곳과 매출은?", "SELECT a.ORT01, ROUND(SUM(s.NETWR), 2) AS amt FROM ZSDRSL s JOIN ZKNVV r ON s.KUNNR = r.KUNNR JOIN ZADRC a ON r.ADRNR = a.ADRNR GROUP BY a.ORT01 ORDER BY amt DESC LIMIT 3", "join"),
    ("Helmets 하위 분류 제품의 인터넷 주문 건수는?", "SELECT COUNT(DISTINCT s.VBELN) FROM ZSDWEB s JOIN ZMARA m ON s.MATNR = m.MATNR JOIN ZT023 g ON m.MATKL = g.MATKL WHERE g.WGBEZ = 'Helmets'", "join"),
    ("프로모션 이름별 인터넷 매출은?", "SELECT p.ZAKTTX, ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZKONP p ON s.KNUMH = p.KNUMH GROUP BY p.ZAKTTX", "join"),
    ("학력이 Graduate Degree 인 고객의 인터넷 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZKNA1 k ON s.KUNNR = k.KUNNR WHERE k.ZBILD = 'Graduate Degree'", "join"),
    ("Accessories 분류에서 정가가 가장 비싼 제품명은?", "SELECT m.MAKTX FROM ZMARA m JOIN ZT023 g ON m.MATKL = g.MATKL JOIN ZT179 c ON g.PRODH = c.PRODH WHERE c.VTEXT = 'Accessories' ORDER BY m.ZLPREIS DESC LIMIT 1", "join"),
    # plain — 단순 집계
    ("제품 마스터에 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA", "plain"),
    ("인터넷 판매 수량 합계는?", "SELECT SUM(KWMENG) FROM ZSDWEB", "plain"),
    ("고객의 평균 연 소득은?", "SELECT ROUND(AVG(ZJEINK), 2) FROM ZKNA1", "plain"),
    ("리셀러는 모두 몇 곳이야?", "SELECT COUNT(*) FROM ZKNVV", "plain"),
    ("제품 하위 분류는 몇 개야?", "SELECT COUNT(*) FROM ZT023", "plain"),
    ("자동차를 3대 이상 가진 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE ZAUTOS >= 3", "plain"),
    ("검은색 제품의 평균 정가는?", "SELECT ROUND(AVG(ZLPREIS), 2) FROM ZMARA WHERE ZFARBE = 'Black'", "plain"),
]


def main() -> None:
    conn = sqlite3.connect((ROOT / "data" / "awdw_coded.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    out = []
    for i, (q, sql, trap) in enumerate(Q, 1):
        rows = conn.execute(sql).fetchall()
        assert rows and rows[0][0] is not None, (i, q, rows)
        if "LIMIT" in sql:  # 상위 N 질문은 N번째와 N+1번째가 같으면(동점) 정답이 하나로 정해지지 않는다
            n = int(sql.rsplit("LIMIT", 1)[1])
            more = conn.execute(sql.rsplit("LIMIT", 1)[0] + f"LIMIT {n + 1}").fetchall()
            assert len(more) <= n or more[n][-1] != more[n - 1][-1] or "ORDER BY COUNT" in sql, (i, q, more)
        out.append({"id": f"T{i:02d}", "question": q, "gold_sql": sql, "trap": trap,
                    "gold_preview": [list(r) for r in rows[:3]]})
    path = ROOT / "evals" / "questions_test.jsonl"
    path.write_text("\n".join(json.dumps(o, ensure_ascii=False) for o in out) + "\n", encoding="utf-8")
    from collections import Counter
    print(len(out), "questions", dict(Counter(o["trap"] for o in out)))
    for o in out:
        print(o["id"], o["question"], o["gold_preview"][:2])


if __name__ == "__main__":
    main()
