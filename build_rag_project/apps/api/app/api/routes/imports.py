"""Bundle 导入路由：`ragctl local push --mode bundle`。"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models import KB
from app.services.import_bundle import import_bundle
from app.services.storage import save_upload

router = APIRouter(tags=["imports"])
Session = Annotated[AsyncSession, Depends(get_session)]


@router.post("/kbs/{kb_id}/imports")
async def import_kb_bundle(
    kb_id: uuid.UUID,
    session: Session,
    file: UploadFile = File(...),
    mode: str = Query("bundle"),
    dry_run: bool = Query(False),
    prune: bool = Query(False),
    with_embeddings: bool = Query(False),
) -> dict[str, Any]:
    if await session.get(KB, kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    if mode != "bundle":
        raise AppError(
            "VALIDATION_ERROR",
            "imports 只接受 mode=bundle；source 模式请用 /documents/batch",
            status_code=400,
        )
    path, _size, _sha, _mime = save_upload(str(kb_id), file)
    try:
        return await import_bundle(
            session,
            kb_id,
            path,
            dry_run=dry_run,
            prune=prune,
            with_embeddings=with_embeddings,
        )
    finally:
        path.unlink(missing_ok=True)
