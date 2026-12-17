"""Build Agent schema（R371 / R374）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BuildSessionCreate(BaseModel):
    goal: str = ""
    # 同一 KB 已有 active 会话时直接复用，避免每次 ragctl status 都新建
    reuse: bool = True


class BuildSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kb_id: uuid.UUID
    goal: str
    status: str
    current_step: str
    created_at: datetime
    updated_at: datetime


class BuildStepAction(BaseModel):
    """步骤执行参数。

    - confirm：破坏性动作（发布 Agent / 生成 Key）必须显式确认；
    - params：动作参数（query、document_ids、engines、max_docs 等）。
    """

    confirm: bool = False
    params: dict[str, Any] = Field(default_factory=dict)


class BuildStepOut(BaseModel):
    key: str
    title: str
    description: str
    status: str
    requires: list[str] = []
    optional: bool = False
    manual: bool = False
    tool: str
    action_label: str
    blockers: list[dict[str, str]] = []
    next_action: dict[str, Any] | None = None
    details: dict[str, Any] = {}


class BuildStatusOut(BaseModel):
    id: uuid.UUID
    kb_id: uuid.UUID
    kb_name: str
    goal: str
    status: str
    current_step: str
    progress: int
    steps: list[BuildStepOut]
    stats: dict[str, Any]
    next: BuildStepOut | None = None
    created_at: str | None = None
    updated_at: str | None = None


class BuildStepRunOut(BaseModel):
    session_id: uuid.UUID
    key: str
    status: str
    message: str
    result: dict[str, Any] = Field(default_factory=dict)
    status_snapshot: BuildStatusOut | None = None


class BuildChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    model: str | None = None


class BuildMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    role: str
    content: str
    tool_calls: Any | None = None
    created_at: datetime


class BuildEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    type: str
    message: str
    data: dict[str, Any]
    created_at: datetime
