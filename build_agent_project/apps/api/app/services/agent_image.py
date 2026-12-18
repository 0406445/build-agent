"""Agent 版本镜像命名工具。

镜像统一命名为：
    agent-builder/agent:<release|draft>-<agent-slug>-v<version-number>-<version-short-id>

例如：
    agent-builder/agent:draft-demo-v42-a88bc9c9
    agent-builder/agent:release-demo-v1-c0709e54
"""

from __future__ import annotations

import re
import uuid
from typing import Literal

REPO = "agent-builder/agent"
ImageKind = Literal["release", "draft"]
IMAGE_KINDS: tuple[ImageKind, ImageKind] = ("release", "draft")

_UNSAFE = re.compile(r"[^a-z0-9_.-]+")


def _safe_slug(agent_slug: str | None) -> str:
    slug = _UNSAFE.sub("-", (agent_slug or "agent").lower()).strip("-.")
    slug = slug[:40].rstrip("-.")
    return slug or "agent"


def normalize_kind(kind: str | None) -> ImageKind:
    return "release" if kind == "release" else "draft"


def image_tag(
    agent_slug: str | None,
    version_number: int,
    version_id: uuid.UUID | str,
    kind: ImageKind | str = "draft",
) -> str:
    prefix = normalize_kind(kind)
    short = str(version_id).replace("-", "")[:8]
    return f"{prefix}-{_safe_slug(agent_slug)}-v{version_number}-{short}"


def image_ref(
    agent_slug: str | None,
    version_number: int,
    version_id: uuid.UUID | str,
    kind: ImageKind | str = "draft",
) -> str:
    return f"{REPO}:{image_tag(agent_slug, version_number, version_id, kind)}"


def legacy_image_ref(version_id: uuid.UUID | str) -> str:
    return f"{REPO}:{version_id}"


def image_candidates(
    agent_slug: str | None,
    version_number: int,
    version_id: uuid.UUID | str,
    kind: ImageKind | str = "draft",
) -> list[str]:
    """按优先级返回该版本可能存在的镜像名（新命名 -> 反向 kind -> 旧 UUID tag）。"""
    preferred = image_ref(agent_slug, version_number, version_id, kind)
    other_kind = "draft" if normalize_kind(kind) == "release" else "release"
    other = image_ref(agent_slug, version_number, version_id, other_kind)
    legacy = legacy_image_ref(version_id)
    return [preferred, other, legacy]
