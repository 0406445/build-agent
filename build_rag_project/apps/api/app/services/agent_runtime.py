"""Agent 运行时（R367）：API Key 门禁 / 配额 / 多轮记忆 / 引用重排。

设计要点：
- API Key 明文只在生成时返回一次，库里只留 sha256 + 末 4 位 hint；
- 配额以 token 计（`monthly_quota_tokens=0` 表示不限），成功问答后累加 `usage.total_tokens`；
- 多轮记忆只取最近 `memory_window` 条 user/assistant 消息，超长直接截断，不做摘要；
- 引用按 document_id 去重（保留最高分）、score 降序、最多 `agent_max_citations` 条。
"""

from __future__ import annotations

import hashlib
import secrets
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.entities import Agent, Message

MEMORY_ROLES = ("user", "assistant")


# --------------------------------------------------------------------------- #
# API Key
# --------------------------------------------------------------------------- #


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """生成 `rg_` 前缀的 key；返回 (明文, sha256, hint)。明文只应返回给调用方一次。"""
    settings = get_settings()
    prefix = settings.agent_api_key_prefix or "rg_"
    token = secrets.token_urlsafe(max(16, settings.agent_api_key_bytes))
    api_key = f"{prefix}{token}"
    return api_key, hash_api_key(api_key), api_key[-4:]


def verify_api_key(agent: Agent, provided: str | None) -> bool:
    """agent 未配置 key 时永远放行（兼容匿名 chat）。"""
    if not agent.api_key_hash:
        return True
    if not provided:
        return False
    return secrets.compare_digest(hash_api_key(provided), agent.api_key_hash)


# --------------------------------------------------------------------------- #
# 配额
# --------------------------------------------------------------------------- #


def quota_exceeded(agent: Agent) -> bool:
    quota = agent.monthly_quota_tokens or 0
    if quota <= 0:
        return False
    return (agent.used_tokens or 0) >= quota


def charge_tokens(agent: Agent, usage: dict[str, Any] | None) -> int:
    """把本次 usage.total_tokens 计入已用量；返回本次计入的 token 数。"""
    try:
        total = int((usage or {}).get("total_tokens") or 0)
    except (TypeError, ValueError):
        total = 0
    if total > 0:
        agent.used_tokens = (agent.used_tokens or 0) + total
    return total


def quota_snapshot(agent: Agent) -> dict[str, int]:
    quota = agent.monthly_quota_tokens or 0
    used = agent.used_tokens or 0
    return {
        "monthly_quota_tokens": quota,
        "used_tokens": used,
        "remaining_tokens": max(0, quota - used) if quota > 0 else -1,
    }


# --------------------------------------------------------------------------- #
# 多轮记忆
# --------------------------------------------------------------------------- #


def memory_window(agent: Agent) -> int:
    """实际生效的记忆窗口：0 关闭记忆，超上限按配置截断。"""
    settings = get_settings()
    window = agent.memory_window
    if window is None:
        window = settings.agent_default_memory_window
    window = int(window)
    if window < 0:
        return 0
    return min(window, max(0, settings.agent_max_memory_window))


async def load_memory(
    session: AsyncSession, conversation_id: Any, agent: Agent
) -> list[dict[str, str]]:
    """取该会话最近 N 条 user/assistant 消息，按时间升序返回 LLM messages。"""
    window = memory_window(agent)
    if window <= 0:
        return []
    rows = list(
        (
            await session.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.role.in_(MEMORY_ROLES),
                )
                .order_by(Message.created_at.desc())
                .limit(window)
            )
        ).all()
    )
    rows.reverse()
    return [
        {"role": row.role, "content": row.content} for row in rows if (row.content or "").strip()
    ]


# --------------------------------------------------------------------------- #
# 引用重排
# --------------------------------------------------------------------------- #


def reorder_citations(
    fused: list[dict[str, Any]],
    filenames: dict[str, str] | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """按 document_id 去重（保留最高分）→ score 降序 → 最多 limit 条。"""
    if limit is None:
        limit = get_settings().agent_max_citations
    best: dict[str, dict[str, Any]] = {}
    for item in fused or []:
        doc_id = str(item.get("document_id") or "")
        score = float(item.get("score") or 0.0)
        current = best.get(doc_id)
        if current is None or score > float(current.get("score") or 0.0):
            best[doc_id] = item
    ordered = sorted(best.values(), key=lambda x: float(x.get("score") or 0.0), reverse=True)
    filenames = filenames or {}
    return [
        {
            "chunk_id": item.get("chunk_id"),
            "document_id": str(item.get("document_id") or ""),
            "filename": filenames.get(str(item.get("document_id") or ""), ""),
            "snippet": (item.get("content") or "")[:200],
            "score": float(item.get("score") or 0.0),
        }
        for item in ordered[: max(0, limit)]
    ]


# --------------------------------------------------------------------------- #
# 计价落库
# --------------------------------------------------------------------------- #


def cost_decimal(cost: float | None) -> Decimal | None:
    """numeric(12,6)：保留 6 位小数；None/0 都落 0。"""
    try:
        value = float(cost or 0.0)
    except (TypeError, ValueError):
        value = 0.0
    return Decimal(f"{value:.6f}")
