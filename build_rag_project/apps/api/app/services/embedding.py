"""本地向量化服务（fastembed 单例）。

- 模型名与维度来自配置：`EMBEDDING_MODEL` / `EMBEDDING_DIM`（默认 512，对应 chunk.embedding）。
- 首次调用会下载模型，耗时较长；在独立线程中执行，避免阻塞事件循环。
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_MODEL: Any | None = None
_MODEL_LOCK = threading.Lock()


def _load_model() -> Any:
    """返回进程内唯一的 fastembed TextEmbedding 实例（懒加载 + 加锁）。"""
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    with _MODEL_LOCK:
        if _MODEL is None:
            from fastembed import TextEmbedding

            settings = get_settings()
            logger.info("loading embedding model: %s", settings.embedding_model)
            _MODEL = TextEmbedding(model_name=settings.embedding_model)
            logger.info("embedding model loaded: %s", settings.embedding_model)
    return _MODEL


def _check_dim(vectors: list[list[float]], model_name: str) -> list[list[float]]:
    expected = get_settings().embedding_dim
    for index, vector in enumerate(vectors):
        if len(vector) != expected:
            raise AppError(
                "ENGINE_UNAVAILABLE",
                (
                    f"embedding 维度不匹配：模型 {model_name} 输出 {len(vector)} 维，"
                    f"但 EMBEDDING_DIM={expected}（chunk.embedding 为 vector({expected})）。"
                    "请改用 512 维模型，或同步修改 EMBEDDING_DIM 与表结构。"
                ),
                status_code=503,
                details={"model": model_name, "actual": len(vector), "expected": expected},
            )
    return vectors


def _encode(texts: list[str], *, query: bool) -> list[list[float]]:
    settings = get_settings()
    model = _load_model()
    source = [text or "" for text in texts]
    if query:
        encoder = getattr(model, "query_embed", None) or model.embed
    else:
        encoder = getattr(model, "passage_embed", None) or model.embed
    vectors = [list(map(float, vector)) for vector in encoder(source)]
    return _check_dim(vectors, settings.embedding_model)


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """批量向量化待入库文本，返回与输入等长的向量列表。"""
    if not texts:
        return []
    settings = get_settings()
    try:
        return await asyncio.to_thread(_encode, list(texts), query=False)
    except AppError:
        raise
    except Exception as exc:  # 模型下载/推理失败统一暴露为引擎不可用
        raise AppError(
            "ENGINE_UNAVAILABLE",
            f"embedding 失败（{settings.embedding_model}）：{type(exc).__name__}: {exc}",
            status_code=503,
            details={"model": settings.embedding_model},
        ) from exc


async def embed_query(text: str) -> list[float]:
    """向量化单条查询（带模型自带的 query 前缀时自动附加）。"""
    if not text:
        return [0.0] * get_settings().embedding_dim
    settings = get_settings()
    try:
        vectors = await asyncio.to_thread(_encode, [text], query=True)
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            "ENGINE_UNAVAILABLE",
            f"embedding 失败（{settings.embedding_model}）：{type(exc).__name__}: {exc}",
            status_code=503,
            details={"model": settings.embedding_model},
        ) from exc
    return vectors[0]
