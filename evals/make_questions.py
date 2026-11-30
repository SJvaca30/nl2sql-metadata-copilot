"""평가셋: 한국어 질문 + 정답 SQL(코드 이름 스키마 기준). 실행해서 결과가 비지 않는지 확인하고 jsonl로 쓴다.

분류(trap): 각 질문이 메타데이터 없이는 틀리기 쉬운 이유
- rule     : 업무 규칙(매출=NETWR, 주문 건수=COUNT DISTINCT, 총이익=NETWR-WAVWR)
- code     : 코드값 뜻(M/F, M/S, R/M/T/S …)과 끝 공백(TRIM)
- date     : 달력 연도(ZKJAHR) vs 회계 연도(GJAHR), 날짜 키 조인
- join     : 조인 경로(KUNNR 이 채널마다 다른 마스터를 가리킴, 제품 분류 3단)
- plain    : 비교적 단순한 집계
"""
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W = "ZSDWEB s JOIN ZSCAL d ON s.ERDAT = d.DATUM"
R = "ZSDRSL s JOIN ZSCAL d ON s.ERDAT = d.DATUM"
CAT = "ZSDWEB s JOIN ZMARA m ON s.MATNR = m.MATNR JOIN ZT023 g ON m.MATKL = g.MATKL JOIN ZT179 c ON g.PRODH = c.PRODH"

Q = [
    ("인터넷 판매의 전체 매출 합계는?", "SELECT ROUND(SUM(NETWR), 2) FROM ZSDWEB", "rule"),
    ("리셀러 판매의 전체 매출 합계는?", "SELECT ROUND(SUM(NETWR), 2) FROM ZSDRSL", "rule"),
    ("2013년 인터넷 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {W} WHERE d.ZKJAHR = 2013", "date"),
    ("회계연도 2013년 인터넷 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {W} WHERE d.GJAHR = 2013", "date"),
    ("인터넷 판매의 연도별 매출을 연도 순으로 보여줘", f"SELECT d.ZKJAHR, ROUND(SUM(s.NETWR), 2) FROM {W} GROUP BY d.ZKJAHR ORDER BY d.ZKJAHR", "date"),
    ("인터넷 판매 주문 건수는?", "SELECT COUNT(DISTINCT VBELN) FROM ZSDWEB", "rule"),
    ("2012년 리셀러 주문 건수는?", f"SELECT COUNT(DISTINCT s.VBELN) FROM {R} WHERE d.ZKJAHR = 2012", "rule"),
    ("인터넷 매출 상위 5개 제품명과 매출은?", "SELECT m.MAKTX, ROUND(SUM(s.NETWR), 2) AS amt FROM ZSDWEB s JOIN ZMARA m ON s.MATNR = m.MATNR GROUP BY m.MAKTX ORDER BY amt DESC LIMIT 5", "join"),
    ("제품 분류별 인터넷 매출은?", f"SELECT c.VTEXT, ROUND(SUM(s.NETWR), 2) FROM {CAT} GROUP BY c.VTEXT", "join"),
    ("Mountain Bikes 하위 분류의 인터넷 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZMARA m ON s.MATNR = m.MATNR JOIN ZT023 g ON m.MATKL = g.MATKL WHERE g.WGBEZ = 'Mountain Bikes'", "join"),
    ("인터넷 판매의 총이익(매출에서 매출원가를 뺀 금액) 합계는?", "SELECT ROUND(SUM(NETWR - WAVWR), 2) FROM ZSDWEB", "rule"),
    ("리셀러 채널의 총이익 합계는?", "SELECT ROUND(SUM(NETWR - WAVWR), 2) FROM ZSDRSL", "rule"),
    ("인터넷 판매의 할인 전 총매출 합계는?", "SELECT ROUND(SUM(BRTWR), 2) FROM ZSDWEB", "rule"),
    ("인터넷 판매의 세금 합계는?", "SELECT ROUND(SUM(MWSBP), 2) FROM ZSDWEB", "plain"),
    ("인터넷 판매의 운임 합계는?", "SELECT ROUND(SUM(ZFRACHT), 2) FROM ZSDWEB", "plain"),
    ("여성 고객의 인터넷 매출 합계는?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZKNA1 k ON s.KUNNR = k.KUNNR WHERE k.ZGESCH = 'F'", "code"),
    ("기혼 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE FAMST = 'M'", "code"),
    ("집을 소유한 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE ZEIGHM = 1", "code"),
    ("연 소득이 10만 달러 이상인 고객 수는?", "SELECT COUNT(*) FROM ZKNA1 WHERE ZJEINK >= 100000", "plain"),
    ("고객 수가 가장 많은 국가 3개와 고객 수는?", "SELECT a.LANDX, COUNT(*) AS n FROM ZKNA1 k JOIN ZADRC a ON k.ADRNR = a.ADRNR GROUP BY a.LANDX ORDER BY n DESC LIMIT 3", "join"),
    ("판매 지역의 국가별 인터넷 매출은?", "SELECT t.LAND1, ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZTVKO t ON s.VKORG = t.VKORG GROUP BY t.LAND1", "join"),
    ("대륙 그룹별 리셀러 매출은?", "SELECT t.ZREGGRP, ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZTVKO t ON s.VKORG = t.VKORG GROUP BY t.ZREGGRP", "join"),
    ("유럽 그룹의 인터넷 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZTVKO t ON s.VKORG = t.VKORG WHERE t.ZREGGRP = 'Europe'", "join"),
    ("제품 마스터에서 제품 라인이 로드인 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE TRIM(SPART) = 'R'", "code"),
    ("고급 등급 제품의 평균 정가는?", "SELECT ROUND(AVG(ZLPREIS), 2) FROM ZMARA WHERE TRIM(ZKLASSE) = 'H'", "code"),
    ("여성용 스타일 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE TRIM(ZSTIL) = 'W'", "code"),
    ("빨간색 제품의 평균 표준원가는?", "SELECT ROUND(AVG(STPRS), 2) FROM ZMARA WHERE ZFARBE = 'Red'", "plain"),
    ("현재 판매 중인 제품은 몇 개야?", "SELECT COUNT(*) FROM ZMARA WHERE MSTAE = 'Current'", "code"),
    ("업태가 Warehouse 인 리셀러는 몇 곳이야?", "SELECT COUNT(*) FROM ZKNVV WHERE KDGRP = 'Warehouse'", "plain"),
    ("리셀러 매출 상위 5곳의 이름과 매출은?", "SELECT r.NAME1, ROUND(SUM(s.NETWR), 2) AS amt FROM ZSDRSL s JOIN ZKNVV r ON s.KUNNR = r.KUNNR GROUP BY r.NAME1 ORDER BY amt DESC LIMIT 5", "join"),
    ("연간 단위로 주문하는 리셀러는 몇 곳이야?", "SELECT COUNT(*) FROM ZKNVV WHERE ZBESTF = 'A'", "code"),
    ("2013년 월별 인터넷 주문 건수를 월 순서로 보여줘", f"SELECT d.MONAT, COUNT(DISTINCT s.VBELN) FROM {W} WHERE d.ZKJAHR = 2013 GROUP BY d.MONAT ORDER BY d.MONAT", "rule"),
    ("할인 프로모션이 적용된 리셀러 판매의 매출 합계는?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZKONP p ON s.KNUMH = p.KNUMH WHERE p.KSCHL <> 'No Discount'", "join"),
    ("프로모션 유형별 리셀러 할인 금액 합계는?", "SELECT p.KSCHL, ROUND(SUM(s.ZRABAT), 2) FROM ZSDRSL s JOIN ZKONP p ON s.KNUMH = p.KNUMH GROUP BY p.KSCHL", "join"),
    ("인터넷 판매의 주문당 평균 매출은?", "SELECT ROUND(SUM(NETWR) / COUNT(DISTINCT VBELN), 2) FROM ZSDWEB", "rule"),
    ("2014년 1월 인터넷 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {W} WHERE d.ZKJAHR = 2014 AND d.MONAT = 1", "date"),
    ("토요일에 들어온 인터넷 주문 건수는?", f"SELECT COUNT(DISTINCT s.VBELN) FROM {W} WHERE d.ZTAGTX = 'Saturday'", "date"),
    ("출고일 기준으로 2013년 리셀러 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZSCAL d ON s.WADAT = d.DATUM WHERE d.ZKJAHR = 2013", "date"),
    ("인터넷과 리셀러를 합친 전체 매출은?", "SELECT ROUND((SELECT SUM(NETWR) FROM ZSDWEB) + (SELECT SUM(NETWR) FROM ZSDRSL), 2)", "rule"),
    ("회계연도 2012년 4분기 리셀러 매출은?", f"SELECT ROUND(SUM(s.NETWR), 2) FROM {R} WHERE d.GJAHR = 2012 AND d.ZGQUART = 4", "date"),
    ("자녀가 없는 고객의 인터넷 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDWEB s JOIN ZKNA1 k ON s.KUNNR = k.KUNNR WHERE k.ZKINDER = 0", "join"),
    ("Bikes 분류 제품의 평균 정가는?", "SELECT ROUND(AVG(m.ZLPREIS), 2) FROM ZMARA m JOIN ZT023 g ON m.MATKL = g.MATKL JOIN ZT179 c ON g.PRODH = c.PRODH WHERE c.VTEXT = 'Bikes'", "join"),
    ("통근 거리가 10마일 넘는 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE ZPENDL = '10+ Miles'", "code"),
    ("미국 판매 지역의 리셀러 매출은?", "SELECT ROUND(SUM(s.NETWR), 2) FROM ZSDRSL s JOIN ZTVKO t ON s.VKORG = t.VKORG WHERE t.LAND1 = 'United States'", "join"),
    ("남성 고객 중 미혼인 고객은 몇 명이야?", "SELECT COUNT(*) FROM ZKNA1 WHERE ZGESCH = 'M' AND FAMST = 'S'", "code"),
]


def main() -> None:
    conn = sqlite3.connect((ROOT / "data" / "awdw_coded.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    out = []
    for i, (q, sql, trap) in enumerate(Q, 1):
        rows = conn.execute(sql).fetchall()
        assert rows and rows[0][0] is not None, (i, q, rows)
        out.append({"id": f"Q{i:02d}", "question": q, "gold_sql": sql, "trap": trap,
                    "gold_preview": [list(r) for r in rows[:3]]})
    path = ROOT / "evals" / "questions.jsonl"
    path.write_text("\n".join(json.dumps(o, ensure_ascii=False) for o in out) + "\n", encoding="utf-8")
    from collections import Counter
    print(len(out), "questions", dict(Counter(o["trap"] for o in out)))
    for o in out[:8]:
        print(o["id"], o["question"], o["gold_preview"][:2])


if __name__ == "__main__":
    main()
