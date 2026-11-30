"""검색 에이전트 — 승인된 메타데이터에서 질문과 관련된 컬럼 설명을 찾는다(하이브리드 검색).

1. BM25: 낱말·코드(NETWR)와 한글 두 글자 조각으로 키워드 점수
2. 벡터: bge-m3 임베딩 코사인 유사도
3. RRF(Reciprocal Rank Fusion)로 두 순위를 합친다: 점수 = Σ 1 / (60 + 순위)
"""
from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np

from .. import catalog
from ..llm import embed


def tokens(text: str) -> list[str]:
    text = text.lower()
    words = re.findall(r"[a-z0-9_]+|[가-힣]+", text)
    out = []
    for w in words:
        out.append(w)
        if re.fullmatch(r"[가-힣]+", w) and len(w) > 2:
            out += [w[i:i + 2] for i in range(len(w) - 1)]
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.avg = sum(map(len, docs)) / max(len(docs), 1)
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in docs]

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for d, tf in zip(self.docs, self.tf):
            s = 0.0
            for t in query:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            out.append(s)
        return out


class Retriever:
    def __init__(self, source: str = "approved"):
        self.source = source
        self.docs = catalog.column_docs(source)
        self.tables = catalog.table_docs(source)
        self.bm25 = BM25([tokens(d["text"]) for d in self.docs]) if self.docs else None
        self.vecs = None
        if self.docs:
            v = np.array(embed([d["text"] for d in self.docs]), dtype=np.float32)
            self.vecs = v / np.linalg.norm(v, axis=1, keepdims=True)

    def search(self, question: str, k: int = 18) -> list[dict]:
        if not self.docs:
            return []
        bm = self.bm25.scores(tokens(question))
        q = np.array(embed([question])[0], dtype=np.float32)
        cos = (self.vecs @ (q / np.linalg.norm(q))).tolist()
        rank_bm = {i: r for r, i in enumerate(sorted(range(len(bm)), key=lambda i: -bm[i]))}
        rank_vec = {i: r for r, i in enumerate(sorted(range(len(cos)), key=lambda i: -cos[i]))}
        fused = {i: 1 / (60 + rank_bm[i]) + 1 / (60 + rank_vec[i]) for i in range(len(self.docs))}
        top = sorted(fused, key=lambda i: -fused[i])[:k]
        return [{**self.docs[i], "rrf": round(fused[i], 4), "bm25": round(bm[i], 2), "cos": round(cos[i], 3)}
                for i in top]
