"""RAG Studio 共享类型（与 types.ts 对应，零框架依赖）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PARSING = "parsing"
    PARSED = "parsed"
    CLEANING = "cleaning"
    CHUNKED = "chunked"
    INDEXING = "indexing"
    READY = "ready"
    FAILED = "failed"


class LabelStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class LabelSource(StrEnum):
    LLM = "llm"
    HUMAN = "human"


class LabelTarget(StrEnum):
    DOCUMENT = "document"
    CHUNK = "chunk"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Capability(StrEnum):
    KEYWORD = "keyword"
    VECTOR = "vector"
    HYBRID = "hybrid"
    TREE = "tree"
    GRAPH = "graph"
    RERANK = "rerank"


@dataclass(slots=True)
class Hit:
    chunk_id: str
    document_id: str
    content: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class KnowledgeBase:
    id: str
    name: str
    description: str
    created_at: str
    updated_at: str


@dataclass(slots=True)
class Document:
    id: str
    kb_id: str
    filename: str
    mime: str
    size: int
    sha256: str
    status: DocumentStatus
    created_at: str
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    processed_at: str | None = None


@dataclass(slots=True)
class Chunk:
    id: str
    kb_id: str
    document_id: str
    ordinal: int
    content: str
    tokens: int
    heading: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Label:
    id: str
    kb_id: str
    target_type: LabelTarget
    target_id: str
    key: str
    value: Any
    source: LabelSource
    status: LabelStatus
    confidence: float | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(slots=True)
class Agent:
    id: str
    kb_id: str
    name: str
    prompt: str
    model: str
    top_k: int
    created_at: str
    updated_at: str


@dataclass(slots=True)
class ErrorBody:
    code: str
    message: str
    details: dict[str, Any] | None = None
    request_id: str | None = None


ChatRole = Literal["user", "assistant"]
