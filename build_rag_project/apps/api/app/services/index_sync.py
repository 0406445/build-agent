"""单 chunk 变更后的索引同步（R379）。

PATCH/DELETE chunk 不能只改数据库：
- pg_bm25 依赖 `search_tokens` 表达式索引，DB 更新即可；
- pg_vector 需要重算 embedding（或置空后由索引步骤补）；
- es_bm25 / sag2 / pageindex / graphrag 需要删除旧节点并写回新内容。

失败不阻断主流程：数据库是事实源，索引错误写入结果并由日志暴露。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines import Capability, get_engine
from app.models import Chunk, EngineConfig
from app.services.embedding import embed_texts

logger = logging.getLogger(__name__)


async def sync_chunk(
    session: AsyncSession,
    chunk: Chunk,
    *,
    deleted: bool = False,
    refresh_embedding: bool = True,
) -> dict[str, Any]:
    """同步单个 chunk 到该 KB 已启用的引擎。返回每个引擎的结果。"""
    configs = list(
        (
            await session.scalars(
                select(EngineConfig).where(
                    EngineConfig.kb_id == chunk.kb_id, EngineConfig.enabled.is_(True)
                )
            )
        ).all()
    )
    result: dict[str, Any] = {"engines": {}, "embedding": "unchanged"}
    vector_enabled = False
    for config in configs:
        try:
            capabilities = set(getattr(get_engine(config.engine, session=session), "capabilities", set()))
            if Capability.VECTOR in capabilities:
                vector_enabled = True
                break
        except Exception:
            continue

    if deleted:
        for config in configs:
            try:
                await get_engine(config.engine, session=session).delete(
                    str(chunk.kb_id), [str(chunk.id)]
                )
                result["engines"][config.engine] = "deleted"
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "chunk %s delete sync failed on %s: %s", chunk.id, config.engine, exc
                )
                result["engines"][config.engine] = f"error: {type(exc).__name__}: {exc}"[:200]
        return result

    if refresh_embedding and vector_enabled and (chunk.content or "").strip():
        try:
            vectors = await embed_texts([chunk.content])
            if vectors:
                chunk.embedding = vectors[0]
                result["embedding"] = "updated"
            else:
                chunk.embedding = None
                result["embedding"] = "empty"
        except Exception as exc:  # noqa: BLE001
            chunk.embedding = None
            result["embedding"] = f"error: {type(exc).__name__}: {exc}"[:200]
            logger.warning("chunk %s embedding failed: %s", chunk.id, exc)

    # pageindex/graphrag 会从 DB 重读整库 chunk，先 flush 让变更可见
    await session.flush()

    for config in configs:
        if config.engine == "pg_bm25":
            result["engines"][config.engine] = "db-expression"
            continue
        try:
            engine = get_engine(config.engine, session=session)
            capabilities = set(getattr(engine, "capabilities", set()))
            if Capability.VECTOR in capabilities and chunk.embedding is not None:
                # 向量已经写回 chunk.embedding，pg_vector 的检索直接读这列
                result["engines"][config.engine] = "embedding-only"
                continue
            await engine.delete(str(chunk.kb_id), [str(chunk.id)])
            await engine.index(str(chunk.kb_id), [chunk], config.config)
            result["engines"][config.engine] = "synced"
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "chunk %s sync failed on %s: %s", chunk.id, config.engine, exc
            )
            result["engines"][config.engine] = f"error: {type(exc).__name__}: {exc}"[:200]
    return result
