"""LLM 호출(채팅·임베딩)과 디스크 캐시. 제공자는 환경변수 COPILOT_LLM 으로 고른다.

- ollama(기본): 노트북의 로컬 Ollama. 개발·1차 평가에 썼다.
- azure: Azure OpenAI. 키 없이 Entra ID 토큰으로 부른다(Azure 에서는 관리 ID, 노트북에서는 az login).
  AZURE_OPENAI_ENDPOINT · AZURE_OPENAI_CHAT_DEPLOYMENT · AZURE_OPENAI_EMBED_DEPLOYMENT 가 필요하다.
- 온도 0·시드 고정으로 같은 입력에는 같은 출력이 나오게 한다.
- 응답을 `data/cache/`에 저장해, 평가를 다시 돌리거나 정적 데모를 만들 때 같은 결과를 쓴다.
  캐시 키에는 제공자·모델 이름이 들어가 있어, 모델을 바꾸면 예전 답을 다시 쓰지 않는다.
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
CHAT_MODEL = os.environ.get("COPILOT_CHAT_MODEL", "qwen2.5-coder:14b")  # ADR-002
EMBED_MODEL = os.environ.get("COPILOT_EMBED_MODEL", "bge-m3")
PROVIDER = os.environ.get("COPILOT_LLM", "ollama")
# 추론형 모델 일부는 temperature 를 받지 않는다. 그런 모델이면 COPILOT_TEMPERATURE=none 으로 끈다.
_t = os.environ.get("COPILOT_TEMPERATURE", "0")
AZURE_TEMPERATURE = None if _t == "none" else float(_t)
if PROVIDER == "azure":
    CHAT_MODEL = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT", "")
    EMBED_MODEL = os.environ.get("AZURE_OPENAI_EMBED_DEPLOYMENT", "")
_azure_client = None


def _azure():
    """Azure OpenAI 클라이언트. API 키가 있으면 키로, 없으면 Entra ID 토큰으로 인증한다."""
    global _azure_client
    if _azure_client is None:
        from openai import AzureOpenAI
        kw = {"azure_endpoint": os.environ["AZURE_OPENAI_ENDPOINT"],
              "api_version": os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21"), "max_retries": 6}
        if os.environ.get("AZURE_OPENAI_API_KEY"):
            kw["api_key"] = os.environ["AZURE_OPENAI_API_KEY"]
        else:
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider
            kw["azure_ad_token_provider"] = get_bearer_token_provider(
                DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
        _azure_client = AzureOpenAI(**kw)
    return _azure_client


def _azure_chat(payload: dict) -> str:
    kw = {"model": payload["model"], "messages": payload["messages"], "seed": payload["seed"]}
    if payload.get("temperature") is not None:
        kw["temperature"] = payload["temperature"]
    schema = payload.get("schema")
    kw["response_format"] = ({"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": False}}
                             if schema else {"type": "json_object"})
    resp = _azure().chat.completions.create(**kw)
    return resp.choices[0].message.content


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
    if PROVIDER == "azure":
        payload = {"provider": "azure", "model": model, "messages": [{"role": "system", "content": system},
                                                                    {"role": "user", "content": user}],
                   "schema": schema, "temperature": AZURE_TEMPERATURE, "seed": 7}
    else:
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
        text = _azure_chat(payload) if PROVIDER == "azure" else _post("/api/chat", payload)["message"]["content"]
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
    if PROVIDER == "azure":
        payload["provider"] = "azure"
    path = _key("embed", payload)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if PROVIDER == "azure":
        vecs = []
        for i in range(0, len(texts), 256):
            resp = _azure().embeddings.create(model=model, input=texts[i:i + 256])
            vecs += [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
    else:
        vecs = _post("/api/embed", payload)["embeddings"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(vecs), encoding="utf-8")
    return vecs
