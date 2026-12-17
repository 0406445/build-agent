"""需求确认 schema（CONTRACTS §2.2.1）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class OpenQuestion(BaseModel):
    text: str = Field(min_length=1)
    resolved: bool = False


class RequirementInput(BaseModel):
    goal: str = ""
    constraints: list[str] = Field(default_factory=list)
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    acceptance: list[str] = Field(default_factory=list)


class RequirementOut(RequirementInput):
    confirmed_at: datetime | None = None
