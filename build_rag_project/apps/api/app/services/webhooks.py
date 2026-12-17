"""出站 Webhook（R368）。

- `RAG_WEBHOOK_URL`：目标地址；为空 = 关闭（`emit` 直接返回）；
- `RAG_WEBHOOK_SECRET`：HMAC-SHA256 密钥；非空时签名头为
  `X-RAG-Signature: sha256=<hex>`（对原始 JSON body 签名）；
- 事件名走 `X-RAG-Event` 头。

契约：5s 超时；任何失败只记日志，绝不向调用方抛异常（不阻塞主流程）。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

WEBHOOK_URL_ENV = "RAG_WEBHOOK_URL"
WEBHOOK_SECRET_ENV = "RAG_WEBHOOK_SECRET"
TIMEOUT_SECONDS = 5.0

# 事件名（与文档 / SDK 保持一致）
EVENT_DOCUMENT_READY = "document.ready"
EVENT_EVAL_COMPLETED = "eval.completed"


def _url() -> str:
    return (os.getenv(WEBHOOK_URL_ENV) or "").strip()


def _secret() -> str:
    return (os.getenv(WEBHOOK_SECRET_ENV) or "").strip()


def sign(body: bytes, secret: str) -> str:
    """返回 `sha256=<hex>`；与 SDK/接收端校验逻辑一致。"""
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def build_headers(event: str, body: bytes) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "X-RAG-Event": event,
        "User-Agent": "rag-studio-webhook/0.1",
    }
    secret = _secret()
    if secret:
        headers["X-RAG-Signature"] = sign(body, secret)
    return headers


async def emit(event: str, payload: dict[str, Any]) -> bool:
    """POST 一个事件；未配置 URL 返回 False，成功返回 True，失败返回 False（不抛）。"""
    url = _url()
    if not url:
        return False

    body = json.dumps(
        payload or {}, ensure_ascii=False, separators=(",", ":"), default=str
    ).encode("utf-8")
    headers = build_headers(event, body)
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(url, content=body, headers=headers)
    except Exception as exc:  # noqa: BLE001 — webhook 失败绝不影响主流程
        logger.warning(
            "webhook %s failed after %.0fms: %s: %s",
            event,
            (time.monotonic() - started) * 1000,
            type(exc).__name__,
            exc,
        )
        return False

    elapsed_ms = (time.monotonic() - started) * 1000
    if response.status_code >= 400:
        logger.warning(
            "webhook %s rejected: status=%s body=%.200s",
            event,
            response.status_code,
            response.text,
        )
        return False
    logger.info("webhook %s delivered: status=%s elapsed=%.0fms", event, response.status_code, elapsed_ms)
    return True
