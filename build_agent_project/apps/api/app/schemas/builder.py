"""Builder Chat schema（CONTRACTS §2.9 / §6.1）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SessionCreate(BaseModel):
    title: str | None = None


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    title: str
    status: str
    external_session_id: str | None
    progress: dict[str, Any] | None = None
    created_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    role: str
    content: str
    tool_calls: dict[str, Any] | None
    created_at: datetime
    code_changed: bool = False
    streaming: bool = False


class SessionDetail(BaseModel):
    session: SessionOut
    messages: list[MessageOut]


class SessionBatchDeleteRequest(BaseModel):
    session_ids: list[uuid.UUID] = Field(min_length=1)


class SessionBatchDeleteResponse(BaseModel):
    deleted: list[uuid.UUID]
    skipped: list[uuid.UUID]


class ChatRequest(BaseModel):
    content: str = Field(min_length=1, max_length=20000)
    attachment_ids: list[str] = Field(default_factory=list, max_length=50)


class DiffFile(BaseModel):
    path: str
    status: str
    additions: int = 0
    deletions: int = 0


class DiffResponse(BaseModel):
    patch: str
    files: list[DiffFile]


class FileEntry(BaseModel):
    path: str
    size: int


class FileContent(BaseModel):
    path: str
    content: str
