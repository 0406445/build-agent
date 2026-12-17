"""Build Agent 路由（R371-R374）。

- Build session / step 状态推导；
- 步骤执行（复用现有 jobs / labels / engines / retrieval / eval / agent 服务）；
- Build Chat SSE 代理（OpenCode sidecar）；
- 审计事件（build_event）。
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import SessionLocal, get_session
from app.engines import get_engine
from app.models import (
    KB,
    Agent,
    BuildEvent,
    BuildMessage,
    BuildSession,
    BuildStep,
    Chunk,
    Document,
    EngineConfig,
    EvalCase,
    EvalSet,
    Label,
    RetrievalRun,
)
from app.schemas.build import (
    BuildChatRequest,
    BuildEventOut,
    BuildMessageOut,
    BuildSessionCreate,
    BuildSessionOut,
    BuildStatusOut,
    BuildStepAction,
    BuildStepRunOut,
)
from app.services import jobs as jobs_service
from app.services.agent_runtime import generate_api_key
from app.services.build_status import STEP_INDEX, build_status, step_definition
from app.services.evaluation import run_eval
from app.services.labeling import auto_label_document
from app.services.retrieval import retrieve

logger = logging.getLogger(__name__)
router = APIRouter(tags=["build"])
Session = Annotated[AsyncSession, Depends(get_session)]

DEFAULT_ENGINES = ("pg_bm25", "pg_vector")


_API_KEY_RE = re.compile(r"\brg_[A-Za-z0-9_-]{8,}\b")
_API_KEY_FIELD_RE = re.compile(r'("api_key"\s*:\s*)"[^"]*"')


def _redact_text(value: str) -> str:
    """脱敏日志/审计里的明文 Key，避免持久化。"""
    value = _API_KEY_FIELD_RE.sub(r'\1"***"', value)
    return _API_KEY_RE.sub("rg_***", value)


def _redact(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            if key in ("api_key", "plain_key") and item:
                redacted[key] = "***"
            else:
                redacted[key] = _redact(item)
        return redacted
    return value


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _get_build(session: AsyncSession, session_id: uuid.UUID) -> BuildSession:
    build = await session.get(BuildSession, session_id)
    if build is None:
        raise AppError("NOT_FOUND", "build session not found", status_code=404)
    return build


async def _record_event(
    session: AsyncSession,
    session_id: uuid.UUID,
    event_type: str,
    message: str,
    data: dict[str, Any] | None = None,
) -> BuildEvent:
    event = BuildEvent(
        session_id=session_id,
        type=event_type,
        message=message,
        data=data or {},
    )
    session.add(event)
    return event


async def _upsert_step(
    session: AsyncSession,
    session_id: uuid.UUID,
    key: str,
    status: str,
    *,
    data: dict[str, Any] | None = None,
    error: str | None = None,
) -> BuildStep:
    step = await session.scalar(
        select(BuildStep).where(BuildStep.session_id == session_id, BuildStep.key == key)
    )
    if step is None:
        step = BuildStep(session_id=session_id, key=key)
        session.add(step)
    step.status = status
    step.data = data or {}
    step.error = error
    await session.flush()
    return step


@router.post("/kbs/{kb_id}/build-sessions", response_model=BuildSessionOut, status_code=201)
async def create_build_session(
    kb_id: uuid.UUID, payload: BuildSessionCreate, session: Session
) -> BuildSessionOut:
    kb = await session.get(KB, kb_id)
    if kb is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)

    if payload.reuse:
        existing = await session.scalar(
            select(BuildSession)
            .where(BuildSession.kb_id == kb_id)
            .order_by(BuildSession.created_at.desc())
            .limit(1)
        )
        if existing is not None:
            if payload.goal and payload.goal != existing.goal:
                existing.goal = payload.goal
                await session.commit()
                await session.refresh(existing)
            return BuildSessionOut.model_validate(existing)

    build = BuildSession(
        kb_id=kb_id,
        goal=payload.goal or f"把「{kb.name}」建成可问答的知识库",
        status="active",
        current_step="upload",
    )
    session.add(build)
    await session.commit()
    await session.refresh(build)
    await _record_event(
        session, build.id, "session.created", "创建构建会话", {"kb_id": str(kb_id)}
    )
    await session.commit()
    return BuildSessionOut.model_validate(build)


@router.get("/kbs/{kb_id}/build-sessions", response_model=list[BuildSessionOut])
async def list_build_sessions(kb_id: uuid.UUID, session: Session) -> list[BuildSessionOut]:
    rows = list(
        (
            await session.scalars(
                select(BuildSession)
                .where(BuildSession.kb_id == kb_id)
                .order_by(BuildSession.created_at.desc())
            )
        ).all()
    )
    return [BuildSessionOut.model_validate(row) for row in rows]


@router.get("/build-sessions/{session_id}", response_model=BuildSessionOut)
async def get_build_session(session_id: uuid.UUID, session: Session) -> BuildSessionOut:
    return BuildSessionOut.model_validate(await _get_build(session, session_id))


@router.get("/build-sessions/{session_id}/status", response_model=BuildStatusOut)
async def get_build_status(
    session_id: uuid.UUID,
    session: Session,
    check_health: Annotated[bool, Query()] = False,
) -> BuildStatusOut:
    build = await _get_build(session, session_id)
    return BuildStatusOut.model_validate(
        await build_status(session, build, check_health=check_health)
    )


@router.get("/build-sessions/{session_id}/events", response_model=list[BuildEventOut])
async def list_build_events(
    session_id: uuid.UUID,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[BuildEventOut]:
    await _get_build(session, session_id)
    rows = list(
        (
            await session.scalars(
                select(BuildEvent)
                .where(BuildEvent.session_id == session_id)
                .order_by(BuildEvent.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    return [BuildEventOut.model_validate(row) for row in rows]


@router.get("/build-sessions/{session_id}/messages", response_model=list[BuildMessageOut])
async def list_build_messages(session_id: uuid.UUID, session: Session) -> list[BuildMessageOut]:
    await _get_build(session, session_id)
    rows = list(
        (
            await session.scalars(
                select(BuildMessage)
                .where(BuildMessage.session_id == session_id)
                .order_by(BuildMessage.created_at)
            )
        ).all()
    )
    return [BuildMessageOut.model_validate(row) for row in rows]


# --------------------------------------------------------------------------- #
# 步骤执行
# --------------------------------------------------------------------------- #
async def _action_process(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    docs = list(
        (
            await session.scalars(
                select(Document).where(
                    Document.kb_id == build.kb_id,
                    Document.is_latest.is_(True),
                    Document.status != "ready",
                )
            )
        ).all()
    )
    if not docs:
        return {"message": "所有文档都已处理完成。", "jobs": []}

    jobs: list[dict[str, Any]] = []
    for document in docs:
        if document.status == "failed":
            document.status = "uploaded"
            document.error = None
        job, created = await jobs_service.enqueue_process_document(session, document)
        jobs.append(
            {
                "job_id": str(job.id),
                "document_id": str(document.id),
                "filename": document.filename,
                "created": created,
                "status": job.status,
            }
        )
    await session.commit()
    return {"message": f"已排队处理 {len(jobs)} 个文档。", "jobs": jobs}


async def _documents_missing_labels(
    session: AsyncSession, kb_id: uuid.UUID, document_ids: list[uuid.UUID] | None = None
) -> list[Document]:
    docs = list(
        (
            await session.scalars(
                select(Document).where(
                    Document.kb_id == kb_id,
                    Document.is_latest.is_(True),
                    Document.status == "ready",
                )
            )
        ).all()
    )
    if document_ids:
        allowed = set(document_ids)
        docs = [doc for doc in docs if doc.id in allowed]
    if not docs:
        return []

    labeled = set(
        (
            await session.scalars(
                select(Label.target_id)
                .where(Label.kb_id == kb_id, Label.target_type == "document")
                .distinct()
            )
        ).all()
    )
    chunk_rows = (
        await session.execute(
            select(Chunk.document_id)
            .join(Label, Label.target_id == Chunk.id)
            .where(Label.kb_id == kb_id, Label.target_type == "chunk")
            .distinct()
        )
    ).all()
    labeled.update(row[0] for row in chunk_rows)
    return [doc for doc in docs if doc.id not in labeled]


async def _action_labels(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    max_docs = int(params.get("max_docs") or 3)
    document_ids = [uuid.UUID(str(item)) for item in params.get("document_ids", [])]
    docs = await _documents_missing_labels(session, build.kb_id, document_ids or None)
    selected = docs[: max(1, min(max_docs, 20))]
    if not selected:
        return {"message": "所有 ready 文档都已有标注。", "documents": 0, "labels": 0}

    total = 0
    failed: list[dict[str, str]] = []
    for document in selected:
        try:
            labels = await auto_label_document(session, document)
            total += len(labels)
        except Exception as exc:
            logger.warning("auto label failed for %s", document.id, exc_info=True)
            await session.rollback()
            failed.append({"document_id": str(document.id), "error": str(exc)})
    return {
        "message": f"已自动标注 {len(selected) - len(failed)} 个文档，生成 {total} 条标注。",
        "documents": len(selected),
        "labels": total,
        "failed": failed,
        "remaining_documents": max(0, len(docs) - len(selected)),
    }


async def _action_engines(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    names = params.get("engines") or list(DEFAULT_ENGINES)
    configs = list(
        (await session.scalars(select(EngineConfig).where(EngineConfig.kb_id == build.kb_id))).all()
    )
    by_name = {row.engine: row for row in configs}
    created: list[str] = []
    for name in names:
        if name not in by_name:
            row = EngineConfig(kb_id=build.kb_id, engine=name, config={}, enabled=True)
            session.add(row)
            by_name[name] = row
            created.append(name)
        else:
            by_name[name].enabled = True
    await session.commit()

    chunks = list(
        (await session.scalars(select(Chunk).where(Chunk.kb_id == build.kb_id))).all()
    )
    indexed: dict[str, Any] = {}
    for name, config in by_name.items():
        if not config.enabled:
            continue
        try:
            engine = get_engine(name, session=session)
            payload = chunks
            if "vector" in {c.value for c in engine.capabilities}:
                payload = [chunk for chunk in chunks if chunk.embedding is None]
                if not payload:
                    indexed[name] = {"indexed": 0, "skipped": len(chunks)}
                    continue
            stats = await engine.index(str(build.kb_id), payload, config.config)
            indexed[name] = {
                "indexed": stats.indexed,
                "skipped": stats.skipped,
                "errors": stats.errors,
            }
        except Exception as exc:  # noqa: BLE001
            indexed[name] = {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "message": f"已启用 {len(by_name)} 个引擎，索引 {len(chunks)} 个切片。",
        "created": created,
        "enabled": [name for name, row in by_name.items() if row.enabled],
        "indexed": indexed,
        "chunks": len(chunks),
    }


async def _action_retrieval(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    query = str(params.get("query") or "").strip()
    if not query:
        raise AppError(
            "VALIDATION_ERROR",
            "retrieval step requires params.query",
            status_code=422,
        )
    top_k = int(params.get("top_k") or 8)
    engines = params.get("engines")
    stages, fused, latency = await retrieve(
        session,
        str(build.kb_id),
        query,
        top_k,
        engines,
        rewrite=bool(params.get("rewrite", True)),
        multi_query=bool(params.get("multi_query", True)),
        hyde=bool(params.get("hyde", False)),
        compression=bool(params.get("compression", False)),
        min_score=float(params.get("min_score") or 0.0),
        rerank=bool(params.get("rerank", True)),
        filters=params.get("filters") if isinstance(params.get("filters"), dict) else None,
        history=params.get("history") if isinstance(params.get("history"), list) else None,
    )
    run = RetrievalRun(
        kb_id=build.kb_id,
        query=query,
        config={"top_k": top_k, "engines": engines, **params},
        stages=stages,
        latency_ms=latency,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return {
        "message": f"召回测试完成：{len(fused)} 条命中，{latency} ms。",
        "run_id": str(run.id),
        "latency_ms": latency,
        "refused": bool(stages.get("refused")),
        "fused": len(fused),
        "hits": [
            {
                "chunk_id": item["chunk_id"],
                "document_id": item["document_id"],
                "score": item.get("score"),
                "content": (item.get("content") or "")[:200],
            }
            for item in fused[:10]
        ],
        "timings": stages.get("timings", {}),
    }


def _synthetic_question(chunk: Chunk) -> str:
    heading = (chunk.heading or "").strip()
    text = (chunk.content or "").strip().replace("\n", " ")
    if heading:
        return f"{heading}有哪些内容？"
    return f"{text[:40]}……这段内容说明了什么？"


async def _action_eval(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    eval_set = await session.scalar(
        select(EvalSet).where(EvalSet.kb_id == build.kb_id).order_by(EvalSet.created_at)
    )
    if eval_set is None:
        eval_set = EvalSet(kb_id=build.kb_id, name=params.get("name") or "自动评测集")
        session.add(eval_set)
        await session.commit()
        await session.refresh(eval_set)

    cases = list(
        (await session.scalars(select(EvalCase).where(EvalCase.eval_set_id == eval_set.id))).all()
    )
    generated = 0
    ground_truth_source = "existing"
    if not cases:
        max_cases = max(1, min(int(params.get("max_cases") or 5), 20))
        # 优先用已审核 qa_pairs 当标准答案；没有已审核的才退回 pending 草稿（仅作冒烟）
        qa_labels: list[Label] = []
        for status, source_name in (("approved", "approved_qa"), ("pending", "pending_qa")):
            qa_labels = list(
                (
                    await session.scalars(
                        select(Label)
                        .where(
                            Label.kb_id == build.kb_id,
                            Label.key == "qa_pairs",
                            Label.status == status,
                        )
                        .limit(max_cases)
                    )
                ).all()
            )
            if qa_labels:
                ground_truth_source = source_name
                break
        for label in qa_labels:
            values = label.value if isinstance(label.value, list) else []
            for item in values:
                if generated >= max_cases:
                    break
                question = item.get("q") if isinstance(item, dict) else None
                if not question:
                    continue
                expected: list[str] = []
                if label.target_type == "chunk":
                    expected = [str(label.target_id)]
                else:
                    doc_chunks = list(
                        (
                            await session.scalars(
                                select(Chunk.id)
                                .where(Chunk.document_id == label.target_id)
                                .limit(3)
                            )
                        ).all()
                    )
                    expected = [str(chunk_id) for chunk_id in doc_chunks]
                session.add(
                    EvalCase(
                        eval_set_id=eval_set.id,
                        question=str(question),
                        expected_chunk_ids=expected,
                        expected_answer=item.get("a") if isinstance(item, dict) else None,
                    )
                )
                generated += 1
        if generated == 0:
            ground_truth_source = "synthetic"
            chunks = list(
                (
                    await session.scalars(
                        select(Chunk)
                        .where(Chunk.kb_id == build.kb_id)
                        .order_by(Chunk.ordinal)
                        .limit(max_cases)
                    )
                ).all()
            )
            for chunk in chunks:
                session.add(
                    EvalCase(
                        eval_set_id=eval_set.id,
                        question=_synthetic_question(chunk),
                        expected_chunk_ids=[str(chunk.id)],
                    )
                )
                generated += 1
        await session.commit()

    run = await run_eval(session, eval_set.id)
    case_count = int(
        await session.scalar(
            select(func.count()).select_from(EvalCase).where(EvalCase.eval_set_id == eval_set.id)
        )
        or 0
    )
    return {
        "message": f"评测完成：hit@k={run.metrics.get('hit', 0):.2f}，MRR={run.metrics.get('mrr', 0):.2f}。",
        "eval_set_id": str(eval_set.id),
        "eval_run_id": str(run.id),
        "status": run.status,
        "metrics": run.metrics,
        "generated_cases": generated,
        "cases": case_count,
        "ground_truth_source": ground_truth_source,
    }


async def _action_agent(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    agent = await session.scalar(
        select(Agent).where(Agent.kb_id == build.kb_id).order_by(Agent.created_at)
    )
    if agent is None:
        kb = await session.get(KB, build.kb_id)
        agent = Agent(name=kb.name if kb else "知识库问答", kb_id=build.kb_id)
        session.add(agent)
        await session.flush()

    for field in ("name", "prompt", "model", "top_k", "monthly_quota_tokens", "memory_window"):
        if field in params and params[field] is not None:
            setattr(agent, field, params[field])

    api_key: str | None = None
    if params.get("rotate") or not agent.api_key_hash:
        api_key, key_hash, hint = generate_api_key()
        agent.api_key_hash = key_hash
        agent.api_key_hint = hint
    await session.commit()
    await session.refresh(agent)
    return {
        "message": "Agent 已发布。" if api_key else "Agent 已存在，沿用现有 Key。",
        "agent_id": str(agent.id),
        "name": agent.name,
        "api_key": api_key,
        "hint": agent.api_key_hint,
        "monthly_quota_tokens": agent.monthly_quota_tokens,
        "memory_window": agent.memory_window,
        "warning": "明文 API Key 只返回这一次，请立即保存。" if api_key else None,
    }


async def _action_manual(
    session: AsyncSession, build: BuildSession, key: str, params: dict[str, Any]
) -> dict[str, Any]:
    if key == "chunks":
        counts = {
            "chunks": int(
                (
                    await session.scalar(
                        select(Chunk.id).where(Chunk.kb_id == build.kb_id).limit(1)
                    )
                )
                is not None
            ),
        }
        return {
            "message": "切片已确认。",
            "manual": True,
            "counts": counts,
        }
    if key == "upload":
        return {
            "message": "上传需要选择文件：请在 Build 页面拖拽上传，或运行 ragctl docs upload。",
            "manual": True,
            "upload_url": f"/kbs/{build.kb_id}/build",
        }
    if key == "acceptance":
        agent = await session.scalar(
            select(Agent).where(Agent.kb_id == build.kb_id).order_by(Agent.created_at)
        )
        return {
            "message": "请用真实问题向 Agent 提问，完成验收。",
            "manual": True,
            "agent_id": str(agent.id) if agent else None,
            "chat_url": f"/kbs/{build.kb_id}?tab=chat",
            "suggested_questions": params.get("questions", []),
        }
    return {"message": "该步骤需要人工完成。", "manual": True}


async def _action_manual_chunks(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    return await _action_manual(session, build, "chunks", params)


async def _action_manual_upload(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    return await _action_manual(session, build, "upload", params)


async def _action_manual_acceptance(session: AsyncSession, build: BuildSession, params: dict[str, Any]) -> dict[str, Any]:
    return await _action_manual(session, build, "acceptance", params)


_ACTIONS = {
    "process": _action_process,
    "chunks": _action_manual_chunks,
    "labels": _action_labels,
    "engines": _action_engines,
    "retrieval": _action_retrieval,
    "eval": _action_eval,
    "agent": _action_agent,
    "upload": _action_manual_upload,
    "acceptance": _action_manual_acceptance,
}


@router.post("/build-sessions/{session_id}/steps/{key}/run", response_model=BuildStepRunOut)
async def run_build_step(
    session_id: uuid.UUID,
    key: str,
    payload: BuildStepAction,
    session: Session,
) -> BuildStepRunOut:
    build = await _get_build(session, session_id)
    definition = step_definition(key)
    if definition is None:
        raise AppError(
            "VALIDATION_ERROR",
            f"unknown build step: {key}",
            status_code=422,
            details={"steps": list(STEP_INDEX)},
        )

    # 前置门禁：前置步骤未完成时不允许执行，避免绕过状态机跳步
    current = await build_status(session, build)
    step_state = next((item for item in current["steps"] if item["key"] == key), None)
    if step_state and any(
        blocker.get("code") == "PREREQUISITE" for blocker in step_state.get("blockers", [])
    ):
        raise AppError(
            "PREREQUISITE",
            "前置步骤未完成，不能执行该步骤。",
            status_code=409,
            details={"step": key, "blockers": step_state.get("blockers", [])},
        )

    settings = get_settings()
    if definition.get("destructive") and settings.build_require_confirm and not payload.confirm:
        raise AppError(
            "CONFIRM_REQUIRED",
            "该动作会生成对外 API Key，必须显式确认。",
            status_code=409,
            details={"step": key, "actions": ["agent.publish"]},
        )

    await _record_event(
        session,
        build.id,
        "step.started",
        f"开始执行「{definition['title']}」",
        {"key": key, "params": payload.params, "confirm": payload.confirm},
    )
    await _upsert_step(session, build.id, key, "running")
    await session.commit()

    action = _ACTIONS.get(key)
    try:
        if action is None:
            raise AppError("VALIDATION_ERROR", f"step {key} is not executable", status_code=422)
        result = await action(session, build, payload.params)
    except Exception as exc:
        message = exc.message if isinstance(exc, AppError) else str(exc)
        await _upsert_step(session, build.id, key, "failed", error=message)
        await _record_event(
            session,
            build.id,
            "step.failed",
            f"「{definition['title']}」执行失败：{message}",
            {"key": key},
        )
        await session.commit()
        raise

    stored_result = _redact(result)
    if key == "chunks":
        await _upsert_step(session, build.id, key, "done", data=stored_result)
    elif key == "process":
        await _upsert_step(session, build.id, key, "running", data=stored_result)
    else:
        await _upsert_step(session, build.id, key, "done", data=stored_result)

    await _record_event(
        session,
        build.id,
        "step.succeeded",
        f"「{definition['title']}」执行完成",
        {"key": key, "result": stored_result},
    )
    await session.commit()

    snapshot = await build_status(session, build)
    return BuildStepRunOut(
        session_id=build.id,
        key=key,
        status="done" if key != "process" else "running",
        message=result.get("message", "完成"),
        result=result,
        status_snapshot=BuildStatusOut.model_validate(snapshot),
    )


@router.post("/build-sessions/{session_id}/steps/{key}/skip", response_model=BuildStatusOut)
async def skip_build_step(
    session_id: uuid.UUID, key: str, session: Session
) -> BuildStatusOut:
    build = await _get_build(session, session_id)
    definition = step_definition(key)
    if definition is None:
        raise AppError("VALIDATION_ERROR", f"unknown build step: {key}", status_code=422)
    await _upsert_step(session, build.id, key, "skipped")
    await _record_event(
        session, build.id, "step.skipped", f"跳过「{definition['title']}」", {"key": key}
    )
    await session.commit()
    return BuildStatusOut.model_validate(await build_status(session, build))


@router.post("/build-sessions/{session_id}/steps/{key}/reset", response_model=BuildStatusOut)
async def reset_build_step(
    session_id: uuid.UUID, key: str, session: Session
) -> BuildStatusOut:
    build = await _get_build(session, session_id)
    definition = step_definition(key)
    if definition is None:
        raise AppError("VALIDATION_ERROR", f"unknown build step: {key}", status_code=422)
    step = await session.scalar(
        select(BuildStep).where(BuildStep.session_id == build.id, BuildStep.key == key)
    )
    if step is not None:
        await session.delete(step)
    await _record_event(
        session, build.id, "step.reset", f"重置「{definition['title']}」", {"key": key}
    )
    await session.commit()
    return BuildStatusOut.model_validate(await build_status(session, build))


# --------------------------------------------------------------------------- #
# Build Chat（SSE 代理到 OpenCode sidecar）
# --------------------------------------------------------------------------- #
def _sidecar_payload(
    build: BuildSession, payload: BuildChatRequest, history: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    settings = get_settings()
    return {
        "message": payload.message,
        "history": history or [],
        "kb_id": str(build.kb_id),
        "session_id": str(build.id),
        "model": payload.model or settings.build_agent_model or None,
        "request_id": str(uuid.uuid4()),
    }


def _parse_sse_buffer(buffer: str) -> tuple[list[tuple[str, Any]], str]:
    frames: list[tuple[str, Any]] = []
    while "\n\n" in buffer:
        raw, buffer = buffer.split("\n\n", 1)
        event = "message"
        data_lines: list[str] = []
        for line in raw.split("\n"):
            if not line or line.startswith(":"):
                continue
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        text = "\n".join(data_lines)
        try:
            data: Any = json.loads(text)
        except json.JSONDecodeError:
            data = text
        frames.append((event, data))
    return frames, buffer


@router.post("/build-sessions/{session_id}/chat")
async def build_chat(
    session_id: uuid.UUID, payload: BuildChatRequest, session: Session
) -> StreamingResponse:
    build = await _get_build(session, session_id)
    settings = get_settings()

    # 单轮 opencode run 不保留会话：把最近消息作为上下文一并传给 sidecar
    history_rows = list(
        (
            await session.scalars(
                select(BuildMessage)
                .where(BuildMessage.session_id == build.id)
                .order_by(BuildMessage.created_at.desc())
                .limit(12)
            )
        ).all()
    )
    history_rows.reverse()
    history = [
        {"role": row.role, "content": row.content}
        for row in history_rows
        if (row.content or "").strip() and row.role in ("user", "assistant")
    ]

    user_message = BuildMessage(session_id=build.id, role="user", content=payload.message)
    session.add(user_message)
    await _record_event(
        session,
        build.id,
        "chat.user",
        _redact_text(payload.message[:500]),
        {"chars": len(payload.message)},
    )
    await session.commit()

    async def generate() -> AsyncIterator[str]:
        text = ""
        tools: list[dict[str, Any]] = []
        done: dict[str, Any] = {}
        error: str | None = None

        if not settings.build_agent_enabled:
            error = "Build Agent 未启用（BUILD_AGENT_ENABLED=false）。"
            yield _sse("error", {"code": "BUILD_AGENT_DISABLED", "message": error})
            yield _sse("done", {"reason": "disabled"})
        else:
            url = f"{settings.build_agent_url.rstrip('/')}/chat/stream"
            headers = {"content-type": "application/json"}
            if settings.build_agent_token:
                headers["x-build-token"] = settings.build_agent_token
            timeout = httpx.Timeout(
                connect=10.0,
                read=settings.build_agent_timeout_s,
                write=30.0,
                pool=10.0,
            )
            try:
                async with (
                    httpx.AsyncClient(timeout=timeout) as client,
                    client.stream(
                        "POST",
                        url,
                        json=_sidecar_payload(build, payload, history),
                        headers=headers,
                    ) as response,
                ):
                    if response.status_code >= 400:
                        body = (await response.aread()).decode("utf-8", "replace")
                        error = f"Build Agent sidecar 返回 {response.status_code}: {body[:500]}"
                        yield _sse("error", {"code": "BUILD_AGENT_ERROR", "message": error})
                        yield _sse("done", {"reason": "error"})
                    else:
                        buffer = ""
                        async for chunk in response.aiter_text():
                            buffer += chunk
                            frames, buffer = _parse_sse_buffer(buffer)
                            for event, data in frames:
                                if event == "text" and isinstance(data, dict):
                                    text += str(data.get("delta") or "")
                                elif event == "tool" and isinstance(data, dict):
                                    tools.append(data)
                                elif event == "done" and isinstance(data, dict):
                                    done = data
                                elif event == "error" and isinstance(data, dict):
                                    error = str(data.get("message") or "build agent error")
                                yield _sse(event, data)
            except httpx.HTTPError as exc:
                error = f"Build Agent sidecar 不可用：{exc}"
                yield _sse("error", {"code": "BUILD_AGENT_UNAVAILABLE", "message": error})
                yield _sse("done", {"reason": "unavailable"})

        # 落库前脱敏：工具输出/回复里即使出现明文 Key 也不进入审计与消息表
        stored_tools = _redact(tools)
        stored_done = _redact(done)
        stored_error = _redact_text(error) if error else None
        async with SessionLocal() as db:
            db.add(
                BuildMessage(
                    session_id=build.id,
                    role="assistant",
                    content=_redact_text(text),
                    tool_calls={"tools": stored_tools, "done": stored_done, "error": stored_error},
                )
            )
            db.add(
                BuildEvent(
                    session_id=build.id,
                    type="chat.assistant" if not error else "chat.error",
                    message=_redact_text(text or error or "")[:500],
                    data={"tools": len(tools), "done": stored_done, "error": stored_error},
                )
            )
            await db.commit()

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
