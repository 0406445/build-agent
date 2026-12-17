"""Document / Chunk schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kb_id: uuid.UUID
    filename: str
    mime: str
    size: int
    sha256: str
    status: str
    version: int
    parent_id: uuid.UUID | None
    is_latest: bool
    content_hash: str | None
    error: str | None
    meta: dict[str, Any]
    created_at: datetime
    processed_at: datetime | None


class DocumentDetail(DocumentOut):
    raw_text: str | None
    cleaned_text: str | None


class DocumentPatch(BaseModel):
    meta: dict[str, Any] | None = None


class DocumentUploadResult(BaseModel):
    filename: str
    status: str  # created / duplicate / failed
    document_id: uuid.UUID | None = None
    error: str | None = None


class DocumentBatchOut(BaseModel):
    files: int
    created: int
    duplicates: int
    failed: int
    documents: list[DocumentOut]
    results: list[DocumentUploadResult]


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kb_id: uuid.UUID
    document_id: uuid.UUID
    ordinal: int
    content: str
    heading: str | None
    tokens: int
    meta: dict[str, Any]


class ChunkPatch(BaseModel):
    content: str | None = None
    meta: dict[str, Any] | None = None


class CleanPreview(BaseModel):
    document_id: uuid.UUID
    raw_chars: int
    cleaned_chars: int
    removed_lines: int
    diff: str
