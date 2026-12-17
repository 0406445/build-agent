"""验收执行 schema。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class VerifyCase(BaseModel):
    scenario: str = ""
    input: str = Field(min_length=1, max_length=20000)
    expect: dict[str, Any] = Field(default_factory=dict)
    source: str = "user"


class VerifyRequest(BaseModel):
    version_id: str | None = None
    cases: list[VerifyCase] = Field(min_length=1, max_length=10)
