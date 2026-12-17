"""业务设计契约（design.json）schema。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DesignPayload(BaseModel):
    contract: dict[str, Any] = Field(default_factory=dict)
    scenarios: list[dict[str, Any]] = Field(default_factory=list)
    flows: list[dict[str, Any]] = Field(default_factory=list)
    implementation_map: list[dict[str, Any]] = Field(default_factory=list)


class DesignOut(DesignPayload):
    issues: list[dict[str, Any]] = Field(default_factory=list)
