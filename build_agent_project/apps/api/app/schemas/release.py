"""发布 / 回滚 schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PublishRequest(BaseModel):
    agent_version_id: uuid.UUID
    note: str | None = None


class RollbackRequest(BaseModel):
    release_id: uuid.UUID


class ReleaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_id: uuid.UUID
    agent_version_id: uuid.UUID
    active: bool
    note: str | None
    published_at: datetime
