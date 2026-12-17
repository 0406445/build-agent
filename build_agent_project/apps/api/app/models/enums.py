"""落库用的状态枚举（与 packages/shared/types.py 保持一致）。"""

from __future__ import annotations

from enum import StrEnum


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


VERSION_STATUSES = tuple(s.value for s in VersionStatus)
