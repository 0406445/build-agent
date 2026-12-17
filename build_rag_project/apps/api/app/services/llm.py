"""LLM 客户端（Ollama / OpenAI 兼容）。

- `chat_completion`：只要文本，行为与历史版本一致（标注、改写等服务在用）；
- `chat_completion_with_usage`：额外返回 usage（R370 观测/计价用）；
- `stream_chat_completion`：流式逐段产出文本 delta，并把 usage 写回 `usage_out`。
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError
from app.services.observability import extract_usage


async def _chat_request(
    messages: list[dict[str, str]], model: str | None = None
) -> tuple[str, dict[str, Any]]:
    """发请求并返回 (文本, 原始响应 JSON)。"""
    settings = get_settings()
    provider = settings.llm_provider.lower()
    base = settings.llm_base_url.rstrip("/")
    model_name = model or settings.llm_model
    headers = (
        {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    )

    try:
        async with httpx.AsyncClient(timeout=120) as client:
            if provider == "ollama":
                resp = await client.post(
                    f"{base}/api/chat",
                    headers=headers,
                    json={
                        "model": model_name,
                        "messages": messages,
                        "stream": False,
                        "options": {"temperature": 0.2},
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
                return (payload.get("message") or {}).get("content") or "", payload

            resp = await client.post(
                f"{base}/chat/completions",
                headers=headers,
                json={"model": model_name, "messages": messages, "temperature": 0.2},
            )
            resp.raise_for_status()
            payload = resp.json()
            content = (payload.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            return content, payload
    except httpx.HTTPError as exc:
        raise AppError("LLM_ERROR", f"llm request failed: {exc}", status_code=502) from exc


async def chat_completion(messages: list[dict[str, str]], model: str | None = None) -> str:
    content, _ = await _chat_request(messages, model)
    return content


async def chat_completion_with_usage(
    messages: list[dict[str, str]], model: str | None = None
) -> tuple[str, dict[str, int]]:
    """返回 (文本, usage)；usage = {prompt_tokens, completion_tokens, total_tokens}。"""
    content, payload = await _chat_request(messages, model)
    return content, extract_usage(payload, get_settings().llm_provider)


async def _iter_openai_stream(
    response: httpx.Response, usage_out: dict[str, int] | None
) -> AsyncIterator[str]:
    """解析 OpenAI 兼容的 SSE 流：`data: {...}` 行，遇到 `[DONE]` 结束。"""
    async for raw_line in response.aiter_lines():
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            payload = json.loads(data)
        except ValueError:
            continue
        choices = payload.get("choices") or []
        if choices:
            delta = (choices[0].get("delta") or {}).get("content") or ""
            if delta:
                yield delta
        if isinstance(payload.get("usage"), dict) and usage_out is not None:
            usage_out.update(extract_usage(payload, "openai"))


async def stream_chat_completion(
    messages: list[dict[str, str]],
    model: str | None = None,
    usage_out: dict[str, int] | None = None,
) -> AsyncIterator[str]:
    """流式对话：逐段 yield 文本 delta；结束时把 usage 写入 `usage_out`（若提供）。

    兼容 Ollama `/api/chat`（NDJSON）与 OpenAI 兼容 `/chat/completions`（SSE）；
    部分网关不接受 `stream_options`，遇到 400 会去掉该字段重试一次。
    """
    settings = get_settings()
    provider = settings.llm_provider.lower()
    base = settings.llm_base_url.rstrip("/")
    model_name = model or settings.llm_model
    headers = (
        {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    )
    timeout = httpx.Timeout(120.0, connect=10.0)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if provider == "ollama":
                async with client.stream(
                    "POST",
                    f"{base}/api/chat",
                    headers=headers,
                    json={
                        "model": model_name,
                        "messages": messages,
                        "stream": True,
                        "options": {"temperature": 0.2},
                    },
                ) as resp:
                    resp.raise_for_status()
                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            payload = json.loads(line)
                        except ValueError:
                            continue
                        delta = (payload.get("message") or {}).get("content") or ""
                        if delta:
                            yield delta
                        if payload.get("done"):
                            if usage_out is not None:
                                usage_out.update(extract_usage(payload, "ollama"))
                            return
                return

            body: dict[str, Any] = {
                "model": model_name,
                "messages": messages,
                "temperature": 0.2,
                "stream": True,
                "stream_options": {"include_usage": True},
            }
            async with client.stream(
                "POST", f"{base}/chat/completions", headers=headers, json=body
            ) as resp:
                if resp.status_code == 400:
                    await resp.aread()
                    body.pop("stream_options", None)
                    async with client.stream(
                        "POST", f"{base}/chat/completions", headers=headers, json=body
                    ) as retry:
                        retry.raise_for_status()
                        async for delta in _iter_openai_stream(retry, usage_out):
                            yield delta
                    return
                resp.raise_for_status()
                async for delta in _iter_openai_stream(resp, usage_out):
                    yield delta
    except httpx.HTTPError as exc:
        raise AppError("LLM_ERROR", f"llm request failed: {exc}", status_code=502) from exc
