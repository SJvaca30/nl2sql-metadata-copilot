"""로컬 Ollama 호출(채팅·임베딩)과 디스크 캐시.

- 온도 0·시드 고정으로 같은 입력에는 같은 출력이 나오게 한다.
- 응답을 `data/cache/`에 저장해, 평가를 다시 돌리거나 정적 데모를 만들 때 같은 결과를 쓴다.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache"
OLLAMA = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
CHAT_MODEL = os.environ.get("COPILOT_CHAT_MODEL", "qwen2.5-coder:7b")
EMBED_MODEL = os.environ.get("COPILOT_EMBED_MODEL", "bge-m3")


def _post(path: str, body: dict, timeout: float = 600) -> dict:
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _key(kind: str, payload: dict) -> Path:
    h = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
    return CACHE / kind / f"{h}.json"


def chat_json(system: str, user: str, schema: dict | None = None, model: str = CHAT_MODEL,
              num_ctx: int = 8192) -> dict:
    """JSON 한 덩어리를 돌려받는다. 실패하면 {"_error": …}."""
    payload = {"model": model, "messages": [{"role": "system", "content": system},
                                            {"role": "user", "content": user}],
               "format": schema or "json", "stream": False,
               "options": {"temperature": 0, "seed": 7, "num_ctx": num_ctx}}
    path = _key("chat", payload)
    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        cached["_cached"] = True
        return cached
    t0 = time.monotonic()
    try:
        resp = _post("/api/chat", payload)
        text = resp["message"]["content"]
        out = json.loads(text)
        if not isinstance(out, dict):
            out = {"_error": "JSON 객체가 아님", "_raw": text}
    except Exception as e:  # noqa: BLE001 — 모델·네트워크 오류는 호출자가 다룬다
        out = {"_error": f"{type(e).__name__}: {e}"}
    out["_latency_s"] = round(time.monotonic() - t0, 2)
    out["_model"] = model
    if "_error" not in out:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def embed(texts: list[str], model: str = EMBED_MODEL) -> list[list[float]]:
    payload = {"model": model, "input": texts}
    path = _key("embed", payload)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    vecs = _post("/api/embed", payload)["embeddings"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(vecs), encoding="utf-8")
    return vecs
