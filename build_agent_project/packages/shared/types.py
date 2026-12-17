"""契约共享类型（Python 侧，唯一来源）。

与 ``types.ts`` 一一对应；不依赖 pydantic/框架，方便 API 与 agent-template 共同引用。
字段增删必须先改 ``docs/CONTRACTS.md``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

# ---------------------------------------------------------------------------
# 状态枚举
# ---------------------------------------------------------------------------


class VersionStatus(StrEnum):
    DRAFT = "draft"
    BUILDING = "building"
    DRAFT_BUILT = "draft_built"
    DRAFT_VALIDATED = "draft_validated"
    PUBLISHED = "published"
    ARCHIVED = "archived"
    BUILD_FAILED = "build_failed"


class BuildStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RuntimeStatus(StrEnum):
    STARTING = "starting"
    READY = "ready"
    UNHEALTHY = "unhealthy"
    STOPPED = "stopped"
    FAILED = "failed"


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    ERROR = "error"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


RuntimeKind = Literal["draft", "prod"]
CodeSourceKind = Literal["local", "zip", "git"]
MessageRole = Literal["user", "assistant", "tool", "system"]
ErrorCode = Literal[
    "BUILD_FAILED",
    "GRAPH_INVALID",
    "RUNTIME_UNAVAILABLE",
    "PUBLISH_REQUIRES_VALIDATION",
    "VERSION_IMMUTABLE",
    "TOOL_ERROR",
    "NOT_FOUND",
    "CONFLICT",
    "VALIDATION_ERROR",
    "UNAUTHORIZED",
]

# ---------------------------------------------------------------------------
# 实体
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Project:
    id: str
    name: str
    created_at: str


@dataclass(slots=True)
class Agent:
    id: str
    project_id: str
    name: str
    slug: str
    created_at: str
    updated_at: str


@dataclass(slots=True)
class Draft:
    id: str
    agent_id: str
    workspace: str
    base_version_id: str | None
    created_at: str
    updated_at: str


@dataclass(slots=True)
class AgentVersion:
    id: str
    agent_id: str
    number: int
    status: VersionStatus
    source: CodeSourceKind
    image_digest: str | None
    created_at: str
    built_at: str | None = None
    validated_at: str | None = None


@dataclass(slots=True)
class Build:
    id: str
    agent_version_id: str
    status: BuildStatus
    image_digest: str | None = None
    error: dict[str, Any] | None = None
    created_at: str = ""
    finished_at: str | None = None
    duration_ms: int | None = None


@dataclass(slots=True)
class GraphNode:
    id: str
    name: str
    type: str
    parent: str | None = None


@dataclass(slots=True)
class GraphEdge:
    source: str
    target: str
    conditional: bool = False
    data: str | None = None


@dataclass(slots=True)
class GraphJSON:
    nodes: list[GraphNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)
    subgraphs: dict[str, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)


@dataclass(slots=True)
class GraphSnapshot:
    id: str
    agent_version_id: str
    graph_json: GraphJSON
    mermaid: str
    hash: str
    created_at: str


@dataclass(slots=True)
class Release:
    id: str
    agent_id: str
    agent_version_id: str
    active: bool
    published_at: str
    note: str | None = None


@dataclass(slots=True)
class RuntimeInstance:
    id: str
    agent_version_id: str
    kind: RuntimeKind
    container_id: str
    base_url: str
    status: RuntimeStatus
    created_at: str


@dataclass(slots=True)
class ThreadMap:
    id: str
    agent_id: str
    agent_version_id: str
    aegra_thread_id: str
    title: str
    created_at: str


@dataclass(slots=True)
class RunMap:
    id: str
    thread_map_id: str
    aegra_run_id: str
    status: RunStatus
    created_at: str
    trace_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    tokens: int | None = None
    cost: float | None = None
    latency_ms: int | None = None


@dataclass(slots=True)
class ToolInfo:
    name: str
    description: str
    args_schema: dict[str, Any]


# ---------------------------------------------------------------------------
# 错误
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class ErrorBody:
    code: ErrorCode
    message: str
    details: dict[str, Any] | None = None
    request_id: str | None = None


@dataclass(slots=True)
class ApiError:
    error: ErrorBody
