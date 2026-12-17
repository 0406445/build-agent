"""评测 schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EvalSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class EvalRunCreate(BaseModel):
    k: int = Field(default=5, ge=1, le=50)
    # 可比较不同检索配置：rewrite / multi_query / hyde / compression /
    # min_score / rerank / rerank_top_n / filters / answer_mode / context_*
    config: dict[str, Any] = Field(default_factory=dict)


class EvalCaseCreate(BaseModel):
    question: str = Field(min_length=1)
    expected_chunk_ids: list[str] = Field(default_factory=list)
    expected_answer: str | None = None


class EvalSetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kb_id: uuid.UUID
    name: str
    created_at: datetime


class EvalCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    eval_set_id: uuid.UUID
    question: str
    expected_chunk_ids: list[str]
    expected_answer: str | None
    created_at: datetime


class EvalRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    eval_set_id: uuid.UUID
    status: str
    metrics: dict[str, Any]
    details: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None


class EvalSetDetail(BaseModel):
    eval_set: EvalSetOut
    cases: list[EvalCaseOut]
    runs: list[EvalRunOut]
