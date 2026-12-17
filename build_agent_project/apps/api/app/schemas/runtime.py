"""Agent 运行时资源 schema。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AgentEnvIn(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
    )
    value: str = Field(min_length=1, max_length=20000)


class AgentEnvOut(BaseModel):
    name: str
    masked: str
    updated_at: datetime


class RuntimeConfig(BaseModel):
    memory_mb: int = Field(default=1024, ge=256, le=8192)
    cpu: float = Field(default=2.0, ge=0.25, le=8)
    max_concurrency: int = Field(default=2, ge=1, le=10)
    idle_minutes: int = Field(default=30, ge=5, le=1440)
