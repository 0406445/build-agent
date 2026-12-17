"""Agent / Conversation / Feedback schema（R367 生产化含 API Key / 配额 / 记忆）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kb_id: uuid.UUID
    prompt: str = ""
    model: str = ""
    top_k: int = Field(default=5, ge=1, le=20)
    # None = 用配置默认值；monthly_quota_tokens=0 表示不限
    monthly_quota_tokens: int | None = Field(default=None, ge=0)
    memory_window: int | None = Field(default=None, ge=0, le=50)


class AgentPatch(BaseModel):
    name: str | None = None
    prompt: str | None = None
    model: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    monthly_quota_tokens: int | None = Field(default=None, ge=0)
    memory_window: int | None = Field(default=None, ge=0, le=50)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kb_id: uuid.UUID
    name: str
    prompt: str
    model: str
    top_k: int
    created_at: datetime
    updated_at: datetime
    # R367：只暴露 hint，永远不返回明文 key
    api_key_hint: str | None = None
    monthly_quota_tokens: int = 0
    used_tokens: int = 0
    memory_window: int = 8


class AgentKeyOut(BaseModel):
    """明文 key 只在生成时返回这一次。"""

    api_key: str
    hint: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: uuid.UUID | None = None
    # 可选检索过滤：document_ids / exclude_document_ids / labels
    filters: dict[str, Any] | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    title: str
    created_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    citations: Any | None
    created_at: datetime
    # R367：历史会话可回读观测数据
    usage: dict[str, Any] | None = None
    cost: float | None = None
    latency_ms: int | None = None
    retrieval_ms: int | None = None
    llm_ms: int | None = None
    mode: str | None = None


class ConversationDetail(BaseModel):
    conversation: ConversationOut
    messages: list[MessageOut]


class FeedbackCreate(BaseModel):
    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=2000)


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    message_id: uuid.UUID
    rating: int
    comment: str | None
    created_at: datetime
