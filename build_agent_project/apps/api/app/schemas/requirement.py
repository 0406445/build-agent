"""需求摘要 schema（仅作上下文参考，不再有确认门禁）。"""

from __future__ import annotations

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
    pass
