"""召回测试 schema。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RetrievalRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=8, ge=1, le=50)
    engines: list[str] | None = None


class RetrievalResponse(BaseModel):
    query: str
    stages: dict[str, Any]
    latency_ms: int
