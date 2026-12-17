"""Job 路由（R365）：查询与取消。"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.services import jobs as jobs_service

router = APIRouter(tags=["jobs"])
Session = Annotated[AsyncSession, Depends(get_session)]

_JOB_STATUSES = {"queued", "running", "succeeded", "failed", "cancelled"}


@router.get("/jobs")
async def list_jobs(
    session: Session,
    status: str | None = Query(default=None),
    type: str | None = Query(default=None),
    target_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    if status is not None and status not in _JOB_STATUSES:
        raise AppError(
            "VALIDATION_ERROR",
            f"unknown job status: {status}",
            status_code=400,
            details={"allowed": sorted(_JOB_STATUSES)},
        )
    rows = await jobs_service.list_jobs(
        session, status=status, job_type=type, target_id=target_id, limit=limit
    )
    return [jobs_service.job_to_dict(row) for row in rows]


@router.get("/jobs/{job_id}")
async def get_job(job_id: uuid.UUID, session: Session) -> dict[str, Any]:
    job = await jobs_service.get_job(session, job_id)
    if job is None:
        raise AppError("NOT_FOUND", "job not found", status_code=404)
    return jobs_service.job_to_dict(job)


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: uuid.UUID, session: Session) -> dict[str, Any]:
    job = await jobs_service.get_job(session, job_id)
    if job is None:
        raise AppError("NOT_FOUND", "job not found", status_code=404)
    job = await jobs_service.cancel_job(session, job)
    return jobs_service.job_to_dict(job)
