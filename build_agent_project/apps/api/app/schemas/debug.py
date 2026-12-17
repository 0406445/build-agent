"""草稿调试 schema。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class DebugRunRequest(BaseModel):
    input: dict[str, Any] | None = None
    thread_id: str | None = None
    version_id: str | None = None


class DebugResumeRequest(BaseModel):
    resume: Any = None
    version_id: str | None = None
