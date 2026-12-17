"""重排（Rerank）：本地 cross-encoder（fastembed）或远端 rerank API。

设计要点：
- 与查询改写一致：重排是增强项，任何失败（未安装 / 模型下载失败 / 超时 / 返回格式不对）
  都返回 `RerankResult(applied=False, error=...)`，由调用方回退到 RRF 排序，绝不阻塞检索；
- 统一输出 [0,1] 的相关度 `score`：cross-encoder 原始 logits 用 sigmoid 归一化，
  远端 API 若已给 [0,1] 分则直接使用；
- 本地模型懒加载 + 进程内单例（按模型名缓存），推理放在线程里避免阻塞事件循环。
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

PROVIDER_LOCAL = "local"
PROVIDER_API = "api"
PROVIDER_NONE = "none"

_MODELS: dict[str, Any] = {}
_MODEL_LOCK = threading.Lock()
_LOADING: set[str] = set()
_LOAD_FAILED: dict[str, tuple[float, str]] = {}
_LOAD_RETRY_SECONDS = 120.0


@dataclass(slots=True)
class RerankResult:
    """一次重排的结果；`scores` 以调用方传入的 key 为键。"""

    applied: bool = False
    provider: str = PROVIDER_NONE
    model: str = ""
    scores: dict[str, float] = field(default_factory=dict)
    error: str | None = None
    ms: int = 0


def sigmoid(value: float) -> float:
    """把 cross-encoder 原始 logits 压到 [0,1]；极端值做数值保护。"""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return 0.0
    if x >= 0:
        z = math.exp(-min(x, 60.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(x, -60.0))
    return z / (1.0 + z)


def _normalize_score(raw: Any) -> float:
    """远端/本地统一成 [0,1]：不在 [0,1] 的值按 logits 做 sigmoid。"""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(value) or math.isinf(value):
        return 0.0
    if 0.0 <= value <= 1.0:
        return round(value, 6)
    return round(sigmoid(value), 6)


def _truncate(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit]


# --------------------------------------------------------------------------- #
# 本地 cross-encoder
# --------------------------------------------------------------------------- #


def _load_cross_encoder(model_name: str) -> Any:
    """进程内按模型名缓存 TextCrossEncoder（懒加载 + 加锁）。"""
    encoder = _MODELS.get(model_name)
    if encoder is not None:
        return encoder
    with _MODEL_LOCK:
        encoder = _MODELS.get(model_name)
        if encoder is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            logger.info("loading rerank model: %s", model_name)
            encoder = TextCrossEncoder(model_name=model_name)
            _MODELS[model_name] = encoder
            logger.info("rerank model loaded: %s", model_name)
    return encoder


def _start_background_load(model_name: str) -> None:
    """后台线程加载模型（首次需下载），不阻塞当前检索请求。"""
    if model_name in _LOADING:
        return
    failed = _LOAD_FAILED.get(model_name)
    if failed is not None and time.monotonic() - failed[0] < _LOAD_RETRY_SECONDS:
        return
    _LOADING.add(model_name)

    def _worker() -> None:
        try:
            _load_cross_encoder(model_name)
            _LOAD_FAILED.pop(model_name, None)
        except Exception as exc:  # noqa: BLE001
            _LOAD_FAILED[model_name] = (time.monotonic(), f"{type(exc).__name__}: {exc}"[:200])
            logger.warning("rerank model load failed (%s): %s", model_name, exc)
        finally:
            _LOADING.discard(model_name)

    threading.Thread(target=_worker, name=f"rerank-load-{model_name}", daemon=True).start()


def _ready_encoder(model_name: str) -> tuple[Any | None, str | None]:
    """非阻塞获取已就绪模型；未就绪时触发后台加载并立即返回原因。"""
    encoder = _MODELS.get(model_name)
    if encoder is not None:
        return encoder, None
    failed = _LOAD_FAILED.get(model_name)
    if failed is not None and time.monotonic() - failed[0] < _LOAD_RETRY_SECONDS:
        return None, f"model load failed: {failed[1]}"
    _start_background_load(model_name)
    return None, "model loading"


def _local_rerank_sync(
    encoder: Any, query: str, documents: list[str]
) -> list[float]:
    raw = encoder.rerank(query, documents)
    return [float(value) for value in raw]


# --------------------------------------------------------------------------- #
# 远端 rerank API
# --------------------------------------------------------------------------- #


def _api_endpoint(url: str) -> str:
    url = (url or "").rstrip("/")
    if not url:
        return ""
    if url.endswith("/rerank"):
        return url
    return f"{url}/rerank"


def _parse_api_scores(payload: Any, keys: list[str]) -> dict[str, float]:
    """兼容常见 rerank 响应：`results/data` 列表 + `index` + `relevance_score/score`。"""
    if not isinstance(payload, dict):
        return {}
    raw = payload.get("results")
    if raw is None:
        raw = payload.get("data")
    scores: dict[str, float] = {}
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                index = int(item.get("index"))
            except (TypeError, ValueError):
                continue
            if index < 0 or index >= len(keys):
                continue
            value = item.get("relevance_score", item.get("score"))
            scores[keys[index]] = _normalize_score(value)
    elif isinstance(raw, dict):
        for key, value in raw.items():
            if key in keys:
                scores[key] = _normalize_score(value)
    return scores


async def _api_rerank(
    url: str,
    api_key: str,
    model_name: str,
    query: str,
    keys: list[str],
    documents: list[str],
    timeout: float,
) -> dict[str, float] | None:
    endpoint = _api_endpoint(url)
    if not endpoint:
        return None
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body: dict[str, Any] = {
        "model": model_name,
        "query": query,
        "documents": documents,
        "top_n": len(documents),
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(endpoint, json=body, headers=headers)
        response.raise_for_status()
        payload = response.json()
    scores = _parse_api_scores(payload, keys)
    return scores or None


# --------------------------------------------------------------------------- #
# 对外入口
# --------------------------------------------------------------------------- #


async def rerank_documents(
    query: str,
    items: list[dict[str, Any]],
    *,
    provider: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
    max_doc_chars: int | None = None,
) -> RerankResult:
    """对候选按 query 重排；`items` 需含 `chunk_id` 与 `content`。

    返回 `scores: {chunk_id: [0,1]}`；未生效时 `applied=False` 并给出 `error`。
    """
    started = time.monotonic()
    settings = get_settings()
    provider = (provider if provider is not None else settings.rerank_provider or "").strip().lower()
    model_name = (model if model is not None else settings.rerank_model or "").strip()
    timeout = float(timeout if timeout is not None else settings.rerank_timeout_s)
    max_doc_chars = int(
        max_doc_chars if max_doc_chars is not None else settings.rerank_max_doc_chars
    )

    if provider in ("", PROVIDER_NONE, "off", "false"):
        return RerankResult(provider=PROVIDER_NONE, model=model_name, error="disabled")
    if not items or not (query or "").strip():
        return RerankResult(provider=provider, model=model_name, error="empty input")

    keys: list[str] = []
    documents: list[str] = []
    for item in items:
        key = str(item.get("chunk_id") or "")
        if not key or key in keys:
            continue
        keys.append(key)
        documents.append(_truncate(str(item.get("content") or ""), max_doc_chars))
    if not documents:
        return RerankResult(provider=provider, model=model_name, error="no documents")

    try:
        if provider == PROVIDER_LOCAL:
            if not model_name:
                return RerankResult(provider=provider, model=model_name, error="no model")
            encoder, reason = _ready_encoder(model_name)
            if encoder is None:
                # 模型尚未就绪（首次下载/加载中）：立即回退 RRF，不拖慢本次检索
                return RerankResult(
                    provider=provider,
                    model=model_name,
                    error=reason or "model not ready",
                    ms=int((time.monotonic() - started) * 1000),
                )
            raw_scores = await asyncio.wait_for(
                asyncio.to_thread(_local_rerank_sync, encoder, query, documents),
                timeout=timeout,
            )
            if len(raw_scores) != len(documents):
                return RerankResult(
                    provider=provider,
                    model=model_name,
                    error=f"score count mismatch: {len(raw_scores)} != {len(documents)}",
                    ms=int((time.monotonic() - started) * 1000),
                )
            scores = {
                key: _normalize_score(value) for key, value in zip(keys, raw_scores, strict=False)
            }
        elif provider == PROVIDER_API:
            url = (settings.rerank_api_url or "").strip()
            if not url:
                return RerankResult(provider=provider, model=model_name, error="no api url")
            api_scores = await asyncio.wait_for(
                _api_rerank(
                    url,
                    (settings.rerank_api_key or "").strip(),
                    model_name,
                    query,
                    keys,
                    documents,
                    timeout,
                ),
                timeout=timeout + 0.5,
            )
            if not api_scores:
                return RerankResult(
                    provider=provider,
                    model=model_name,
                    error="empty api response",
                    ms=int((time.monotonic() - started) * 1000),
                )
            scores = api_scores
        else:
            return RerankResult(
                provider=provider, model=model_name, error=f"unknown provider: {provider}"
            )
    except TimeoutError:
        logger.info("rerank 超时（%.1fs, provider=%s），回退 RRF", timeout, provider)
        return RerankResult(
            provider=provider,
            model=model_name,
            error="timeout",
            ms=int((time.monotonic() - started) * 1000),
        )
    except Exception as exc:  # noqa: BLE001  重排是增强项，任何异常都回退
        logger.warning("rerank 失败（provider=%s），回退 RRF: %s", provider, exc)
        return RerankResult(
            provider=provider,
            model=model_name,
            error=f"{type(exc).__name__}: {exc}"[:200],
            ms=int((time.monotonic() - started) * 1000),
        )

    return RerankResult(
        applied=bool(scores),
        provider=provider,
        model=model_name,
        scores=scores,
        ms=int((time.monotonic() - started) * 1000),
    )


def clear_models() -> None:
    """清空已加载的本地模型（测试用）。"""
    _MODELS.clear()
    _LOAD_FAILED.clear()
    _LOADING.clear()
