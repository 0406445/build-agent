"""Build / Graph / 代码来源路由（CONTRACTS §2.2-§2.4）。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models.agent import Agent, AgentVersion, Draft
from app.models.build import Build, GraphSnapshot
from app.schemas.agent import DraftOut
from app.schemas.build import (
    BuildOut,
    CodeSourceRequest,
    CodeSourceResponse,
    CreateBuildRequest,
    GraphResponse,
    GraphValidateResponse,
)
from app.schemas.common import Page
from app.services.build_service import run_build
from app.services.code_source import (
    MAX_ARCHIVE_BYTES,
    set_code_source,
    set_code_source_archive,
)
from app.services.graph_normalize import validate_graph

router = APIRouter(tags=["builds"])

Session = Annotated[AsyncSession, Depends(get_session)]


async def _get_agent(session: AsyncSession, agent_id: uuid.UUID) -> Agent:
    agent = await session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"agent {agent_id} not found", status_code=404)
    return agent


async def _get_draft(session: AsyncSession, agent_id: uuid.UUID) -> Draft:
    draft = await session.scalar(select(Draft).where(Draft.agent_id == agent_id))
    if draft is None:
        raise AppError("NOT_FOUND", f"draft for agent {agent_id} not found", status_code=404)
    return draft


def _build_out(build: Build, version: AgentVersion) -> BuildOut:
    return BuildOut(
        id=build.id,
        agent_version_id=build.agent_version_id,
        status=build.status,
        image_digest=version.image_digest,
        error=build.error,
        created_at=build.created_at,
        finished_at=build.finished_at,
        duration_ms=build.duration_ms,
    )


@router.post("/agents/{agent_id}/code", response_model=CodeSourceResponse, status_code=202)
async def upload_code(
    agent_id: uuid.UUID, payload: CodeSourceRequest, session: Session
) -> CodeSourceResponse:
    await _get_agent(session, agent_id)
    draft = await _get_draft(session, agent_id)
    files, snapshot = await set_code_source(session, draft, payload.path)
    draft.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(draft)
    return CodeSourceResponse(
        draft=DraftOut.model_validate(draft),
        files_count=files,
        snapshot_id=snapshot.id,
    )


@router.post(
    "/agents/{agent_id}/code/archive", response_model=CodeSourceResponse, status_code=202
)
async def upload_code_archive(
    agent_id: uuid.UUID,
    session: Session,
    file: Annotated[UploadFile, File()],
) -> CodeSourceResponse:
    await _get_agent(session, agent_id)
    draft = await _get_draft(session, agent_id)
    payload = await file.read(MAX_ARCHIVE_BYTES + 1)
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise AppError(
            "VALIDATION_ERROR",
            f"archive too large (limit {MAX_ARCHIVE_BYTES // (1024 * 1024)}MB)",
            status_code=400,
        )
    files, snapshot = await set_code_source_archive(session, draft, payload)
    draft.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(draft)
    return CodeSourceResponse(
        draft=DraftOut.model_validate(draft),
        files_count=files,
        snapshot_id=snapshot.id,
    )


@router.get("/agents/{agent_id}/draft", response_model=DraftOut)
async def get_draft(agent_id: uuid.UUID, session: Session) -> DraftOut:
    await _get_agent(session, agent_id)
    draft = await _get_draft(session, agent_id)
    return DraftOut.model_validate(draft)


@router.post(
    "/agents/{agent_id}/builds", response_model=BuildOut, status_code=status.HTTP_202_ACCEPTED
)
async def create_build(
    agent_id: uuid.UUID,
    payload: CreateBuildRequest,
    background: BackgroundTasks,
    session: Session,
) -> BuildOut:
    await _get_agent(session, agent_id)
    draft = await _get_draft(session, agent_id)
    if draft.requirement_confirmed_at is None:
        raise AppError(
            "REQUIREMENT_NOT_CONFIRMED",
            "requirement is not confirmed; confirm it before building",
            status_code=409,
        )

    if payload.agent_version_id is not None:
        version = await session.get(AgentVersion, payload.agent_version_id)
        if version is None or version.agent_id != agent_id:
            raise AppError("NOT_FOUND", "version not found for this agent", status_code=404)
        if version.status != "draft":
            raise AppError(
                "VERSION_IMMUTABLE",
                f"version {version.number} is {version.status}; create a new draft build",
                status_code=409,
            )
    else:
        # 新建 Agent 时已经有一个未构建的 draft 版本；第一次构建直接复用它，
        # 避免版本列表里出现一个永远没有图的 v1。构建过（draft_built 及之后）
        # 则新建版本，保证旧版本不可变。
        latest = await session.scalar(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent_id)
            .order_by(AgentVersion.number.desc())
            .limit(1)
        )
        if latest is not None and latest.status == "draft":
            version = latest
        else:
            version = AgentVersion(
                agent_id=agent_id,
                number=(latest.number if latest else 0) + 1,
                status="draft",
                source="local",
            )
            session.add(version)
            await session.flush()

    version.status = "building"
    build = Build(agent_version_id=version.id, status="queued")
    session.add(build)
    await session.commit()
    await session.refresh(build)
    await session.refresh(version)

    background.add_task(run_build, build.id, version.id, agent_id)
    return _build_out(build, version)


@router.get("/builds/{build_id}", response_model=BuildOut)
async def get_build(build_id: uuid.UUID, session: Session) -> BuildOut:
    build = await session.get(Build, build_id)
    if build is None:
        raise AppError("NOT_FOUND", f"build {build_id} not found", status_code=404)
    version = await session.get(AgentVersion, build.agent_version_id)
    if version is None:
        raise AppError("NOT_FOUND", "version for build not found", status_code=404)

    # 僵尸构建回收：worker 崩了或进程重启后，不会永远停在 running
    if build.status in {"queued", "running"} and build.created_at is not None:
        from datetime import datetime, timezone

        from app.core.config import get_settings

        age = (datetime.now(timezone.utc) - build.created_at).total_seconds()
        if age > get_settings().build_timeout_seconds:
            build.status = "failed"
            build.error = {
                "code": "BUILD_FAILED",
                "message": "build worker lost or timed out",
                "details": {"age_seconds": int(age)},
            }
            build.finished_at = datetime.now(timezone.utc)
            version.status = "build_failed"
            await session.commit()

    return _build_out(build, version)


@router.get("/builds/{build_id}/logs")
async def get_build_logs(build_id: uuid.UUID, session: Session) -> Response:
    build = await session.get(Build, build_id)
    if build is None:
        raise AppError("NOT_FOUND", f"build {build_id} not found", status_code=404)
    return Response(content=build.logs or "", media_type="text/plain; charset=utf-8")


@router.get("/versions/{version_id}/builds", response_model=Page[BuildOut])
async def list_version_builds(version_id: uuid.UUID, session: Session) -> Page[BuildOut]:
    version = await session.get(AgentVersion, version_id)
    if version is None:
        raise AppError("NOT_FOUND", f"version {version_id} not found", status_code=404)
    rows = list(
        (
            await session.scalars(
                select(Build)
                .where(Build.agent_version_id == version_id)
                .order_by(Build.created_at.desc())
            )
        ).all()
    )
    return Page(items=[_build_out(row, version) for row in rows], next_cursor=None)


@router.get("/agents/{agent_id}/versions/{version_id}/graph", response_model=GraphResponse)
async def get_version_graph(
    agent_id: uuid.UUID, version_id: uuid.UUID, session: Session
) -> GraphResponse:
    version = await session.get(AgentVersion, version_id)
    if version is None or version.agent_id != agent_id:
        raise AppError("NOT_FOUND", "version not found for this agent", status_code=404)
    snapshot = await session.scalar(
        select(GraphSnapshot).where(GraphSnapshot.agent_version_id == version_id)
    )
    if snapshot is None:
        raise AppError("GRAPH_INVALID", "no graph snapshot for this version", status_code=422)
    return GraphResponse(
        agent_version_id=version_id,
        graph_json=snapshot.graph_json,
        mermaid=snapshot.mermaid,
        hash=snapshot.hash,
    )


@router.get("/agents/{agent_id}/draft/graph", response_model=GraphResponse)
async def get_draft_graph(agent_id: uuid.UUID, session: Session) -> GraphResponse:
    await _get_agent(session, agent_id)
    version = await session.scalar(
        select(AgentVersion)
        .join(GraphSnapshot, GraphSnapshot.agent_version_id == AgentVersion.id)
        .where(AgentVersion.agent_id == agent_id)
        .order_by(AgentVersion.number.desc())
        .limit(1)
    )
    if version is None:
        raise AppError("GRAPH_INVALID", "draft has no graph snapshot yet", status_code=422)
    snapshot = await session.scalar(
        select(GraphSnapshot).where(GraphSnapshot.agent_version_id == version.id)
    )
    if snapshot is None:
        raise AppError("GRAPH_INVALID", "draft has no graph snapshot yet", status_code=422)
    return GraphResponse(
        agent_version_id=version.id,
        graph_json=snapshot.graph_json,
        mermaid=snapshot.mermaid,
        hash=snapshot.hash,
    )


@router.post(
    "/agents/{agent_id}/versions/{version_id}/graph/validate",
    response_model=GraphValidateResponse,
    status_code=202,
)
async def validate_version_graph(
    agent_id: uuid.UUID, version_id: uuid.UUID, session: Session
) -> GraphValidateResponse:
    version = await session.get(AgentVersion, version_id)
    if version is None or version.agent_id != agent_id:
        raise AppError("NOT_FOUND", "version not found for this agent", status_code=404)
    snapshot = await session.scalar(
        select(GraphSnapshot).where(GraphSnapshot.agent_version_id == version_id)
    )
    if snapshot is None:
        raise AppError("GRAPH_INVALID", "no graph snapshot for this version", status_code=422)

    errors = validate_graph(snapshot.graph_json)
    if errors:
        version.status = "draft_built"
        version.validation_error = {"code": "GRAPH_INVALID", "errors": errors}
        version.validated_at = None
    elif version.status == "draft_built":
        version.status = "draft_validated"
        version.validation_error = None
        version.validated_at = datetime.now(timezone.utc)
    await session.commit()
    return GraphValidateResponse(status=version.status, errors=errors)
