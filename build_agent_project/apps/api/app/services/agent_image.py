"""Agent 版本镜像命名工具。

镜像统一命名为：
    agent-builder/agent:<agent-slug>-v<version-number>-<version-short-id>

例如：agent-builder/agent:demo-v34-2cabf3f3
"""

from __future__ import annotations

import re
import uuid

REPO = "agent-builder/agent"

_UNSAFE = re.compile(r"[^a-z0-9_.-]+")


def _safe_slug(agent_slug: str | None) -> str:
    slug = _UNSAFE.sub("-", (agent_slug or "agent").lower()).strip("-.")
    slug = slug[:40].rstrip("-.")
    return slug or "agent"


def image_tag(
    agent_slug: str | None,
    version_number: int,
    version_id: uuid.UUID | str,
) -> str:
    short = str(version_id).replace("-", "")[:8]
    return f"{_safe_slug(agent_slug)}-v{version_number}-{short}"


def image_ref(
    agent_slug: str | None,
    version_number: int,
    version_id: uuid.UUID | str,
) -> str:
    return f"{REPO}:{image_tag(agent_slug, version_number, version_id)}"


def legacy_image_ref(version_id: uuid.UUID | str) -> str:
    return f"{REPO}:{version_id}"
