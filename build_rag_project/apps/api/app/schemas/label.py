"""Label schema（CONTRACTS §1.3 / R369 标注体系）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

LabelStatus = Literal["pending", "approved", "rejected"]
LabelSource = Literal["llm", "human"]
LabelTargetType = Literal["document", "chunk"]

LABEL_SCHEMA_VERSION = "1"


class LabelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kb_id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    key: str
    value: Any
    source: str
    confidence: float | None
    status: str
    created_at: datetime
    updated_at: datetime
    # R369
    schema_version: str = LABEL_SCHEMA_VERSION
    reviewed_by: str | None = None


class LabelPatch(BaseModel):
    """人工审核：修改 status 和/或 value；改 value 即视为人工标注。

    `reviewer` 也可从请求头 `X-Reviewer` 传入（头优先）。
    """

    status: LabelStatus | None = None
    value: Any | None = None
    reviewer: str | None = Field(default=None, max_length=120)


class LabelBulkRequest(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    status: LabelStatus
    reviewer: str | None = Field(default=None, max_length=120)


class LabelBulkResult(BaseModel):
    updated: int
    status: LabelStatus
    labels: list[LabelOut]


class LabelKeySchema(BaseModel):
    key: str
    value_type: str
    targets: list[LabelTargetType]
    description: str
    example: Any


class LabelSchemaOut(BaseModel):
    version: str = LABEL_SCHEMA_VERSION
    target_types: list[LabelTargetType]
    statuses: list[LabelStatus]
    sources: list[LabelSource]
    keys: list[LabelKeySchema] = Field(default_factory=list)


class LabelConsistencyGroup(BaseModel):
    target_type: str
    target_id: uuid.UUID
    key: str
    approved: int = 0
    rejected: int = 0
    pending: int = 0
    total: int = 0
    state: Literal["consistent", "mixed"] = "consistent"


class LabelConsistencyTotals(BaseModel):
    groups: int = 0
    labels: int = 0
    approved: int = 0
    rejected: int = 0
    pending: int = 0
    mixed: int = 0
    conflicts: int = 0


class LabelConsistencyOut(BaseModel):
    """简单一致性摘要：同 target+key 下 approved/rejected/pending 的分布。"""

    kb_id: uuid.UUID | None = None
    totals: LabelConsistencyTotals
    groups: list[LabelConsistencyGroup] = Field(default_factory=list)
