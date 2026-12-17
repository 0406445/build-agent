"""Build / Graph / 代码来源 schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agent import DraftOut


class CodeSourceRequest(BaseModel):
    kind: Literal["local"] = "local"
    path: str = Field(min_length=1)


class CodeSourceResponse(BaseModel):
    draft: DraftOut
    files_count: int
    snapshot_id: uuid.UUID


class CreateBuildRequest(BaseModel):
    agent_version_id: uuid.UUID | None = None


class BuildOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_version_id: uuid.UUID
    status: str
    image_digest: str | None = None
    error: dict[str, Any] | None = None
    created_at: datetime
    finished_at: datetime | None
    duration_ms: int | None


class GraphResponse(BaseModel):
    agent_version_id: uuid.UUID
    graph_json: dict[str, Any]
    mermaid: str
    hash: str


class GraphValidateResponse(BaseModel):
    status: str
    errors: list[str]
