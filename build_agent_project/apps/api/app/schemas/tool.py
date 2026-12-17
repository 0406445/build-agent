"""工具 schema / 测试。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ToolInfoOut(BaseModel):
    name: str
    description: str
    args_schema: dict[str, Any]


class ToolTestRequest(BaseModel):
    tool: str = Field(min_length=1)
    args: dict[str, Any] = Field(default_factory=dict)


class ToolTestResult(BaseModel):
    ok: bool
    result: Any = None
    error: str | None = None
    latency_ms: int
