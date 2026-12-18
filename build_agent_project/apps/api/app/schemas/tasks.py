"""Builder 任务板 schema：需求/设计面板里的「要做 / 做完」任务。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

TaskStatus = Literal["todo", "doing", "done", "blocked"]
TaskSource = Literal["builder", "user"]


def _now() -> datetime:
    return datetime.now(UTC)


class TaskInput(BaseModel):
    id: str | None = None
    title: str = Field(min_length=1, max_length=200)
    status: TaskStatus = "todo"
    detail: str = Field(default="", max_length=2000)
    source: TaskSource = "builder"
    archived: bool = False

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value


class TaskOut(BaseModel):
    id: str
    title: str
    status: TaskStatus = "todo"
    detail: str = ""
    source: TaskSource = "builder"
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    archived_at: datetime | None = None


class TaskListOut(BaseModel):
    items: list[TaskOut] = Field(default_factory=list)
    archived: list[TaskOut] = Field(default_factory=list)


class TaskListInput(BaseModel):
    tasks: list[TaskInput] = Field(default_factory=list)
