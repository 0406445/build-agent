"""对话附件 schema。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class AttachmentFileOut(BaseModel):
    path: str
    size: int
    text: bool
    content_type: str


class AttachmentOut(BaseModel):
    id: str
    agent_id: str
    created_at: str
    files: list[AttachmentFileOut]

    @classmethod
    def from_meta(cls, meta: dict[str, Any]) -> "AttachmentOut":
        return cls(
            id=meta["id"],
            agent_id=meta["agent_id"],
            created_at=meta["created_at"],
            files=[AttachmentFileOut(**item) for item in meta.get("files", [])],
        )
