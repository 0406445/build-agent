"""草稿调试 schema。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DebugRunRequest(BaseModel):
    input: dict[str, Any] | None = None
    thread_id: str | None = None
    version_id: str | None = None


class DebugResumeRequest(BaseModel):
    resume: Any = None
    version_id: str | None = None


class SelfTestEventIn(BaseModel):
    at: float | None = None
    event: str
    data: Any = None


class SelfTestEventsIn(BaseModel):
    run_id: str | None = None
    input: str | None = None
    version_id: str | None = None
    status: str | None = None
    thread_id: str | None = None
    interrupted: bool | None = None
    error: str | None = None
    events: list[SelfTestEventIn] = Field(default_factory=list)
