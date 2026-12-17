"""对话附件上传。"""

from __future__ import annotations

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent
from app.schemas.attachment import AttachmentOut
from app.services.attachments import AttachmentError, IncomingFile, create

router = APIRouter(tags=["attachments"])

Session = Annotated[AsyncSession, Depends(get_session)]


@router.post("/agents/{agent_id}/attachments", response_model=AttachmentOut)
async def upload_attachments(
    agent_id: uuid.UUID,
    session: Session,
    files: Annotated[list[UploadFile], File(description="file or folder contents")],
    paths: Annotated[str, Form()] = "[]",
) -> AttachmentOut:
    if await session.get(Agent, agent_id) is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)

    try:
        parsed = json.loads(paths) if paths else []
    except json.JSONDecodeError as exc:
        raise AppError("VALIDATION_ERROR", "paths must be a JSON array", status_code=400) from exc
    if not isinstance(parsed, list):
        raise AppError("VALIDATION_ERROR", "paths must be a JSON array", status_code=400)

    incoming: list[IncomingFile] = []
    for index, upload in enumerate(files):
        raw_path = (
            str(parsed[index])
            if index < len(parsed) and isinstance(parsed[index], str)
            else (upload.filename or f"file-{index}")
        )
        data = await upload.read()
        incoming.append(IncomingFile(path=raw_path, data=data))

    try:
        meta = create(agent_id, incoming)
    except AttachmentError as exc:
        raise AppError("VALIDATION_ERROR", str(exc), status_code=400) from exc
    return AttachmentOut.from_meta(meta)
