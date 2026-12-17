"""Thread / Run schema（CONTRACTS §2.6 / §6）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ThreadCreate(BaseModel):
    title: str | None = None


class ThreadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    agent_version_id: uuid.UUID
    aegra_thread_id: str
    title: str
    created_at: datetime


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_map_id: uuid.UUID
    status: str
    trace_id: str | None
    input_tokens: int | None
    output_tokens: int | None
    tokens: int | None
    cost: float | None
    latency_ms: int | None
    created_at: datetime


class ThreadDetail(BaseModel):
    thread: ThreadOut
    runs: list[RunOut]


class ThreadMessagesOut(BaseModel):
    messages: list[Any]


class ThreadBatchDeleteRequest(BaseModel):
    thread_ids: list[uuid.UUID] = Field(min_length=1)


class ThreadBatchDeleteResponse(BaseModel):
    deleted: list[uuid.UUID]
    skipped: list[uuid.UUID]


class RunStreamRequest(BaseModel):
    input: dict[str, Any] | None = None
    resume: Any = None
    config: dict[str, Any] | None = None
    attachment_ids: list[str] = []


class ResumeRequest(BaseModel):
    resume: Any = None


class RunTraceResponse(BaseModel):
    run_id: uuid.UUID
    trace_id: str | None
    langfuse_url: str | None
