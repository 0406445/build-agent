"""Build 流程状态推导（R371）。

原则：**状态机是主，LLM 只是解释器和执行器**。

- 步骤状态优先从 KB 的真实数据推导（文档 / chunk / 标注 / 引擎 / 召回 / 评测 / Agent）；
- `build_step` 只保存人工覆盖：skip、手工确认（切片）、执行失败；
- 任何一步都返回：status / counts / blockers / next_action / details。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines import get_engine
from app.models import (
    Agent,
    BuildSession,
    BuildStep,
    Chunk,
    Conversation,
    Document,
    EngineConfig,
    EvalCase,
    EvalRun,
    EvalSet,
    Job,
    KB,
    Label,
    Message,
    RetrievalRun,
)

STEP_DEFINITIONS: list[dict[str, Any]] = [
    {
        "key": "upload",
        "title": "提交文件",
        "description": "上传业务文档；支持 Markdown / TXT / PDF / DOCX，一次可传多个。",
        "requires": [],
        "optional": False,
        "manual": True,
        "tool": "docs.upload",
        "action_label": "上传文件",
    },
    {
        "key": "process",
        "title": "解析、清洗、切片",
        "description": "后台作业执行解析 → 清洗 → 切片 → 向量化；失败可重试。",
        "requires": ["upload"],
        "optional": False,
        "manual": False,
        "tool": "docs.process_pending",
        "action_label": "处理全部待处理文档",
    },
    {
        "key": "chunks",
        "title": "检查切片",
        "description": "查看每个文档切出的片段，必要时修改或删除；确认后才能继续。",
        "requires": ["process"],
        "optional": False,
        "manual": True,
        "tool": "docs.review_chunks",
        "action_label": "确认切片",
    },
    {
        "key": "labels",
        "title": "自动标注与人工审核",
        "description": "LLM 生成摘要/标签/质量分/QA；人工审核后作为评测与召回的依据。",
        "requires": ["chunks"],
        "optional": True,
        "manual": False,
        "tool": "labels.auto_all",
        "action_label": "自动标注全部文档",
    },
    {
        "key": "engines",
        "title": "配置检索引擎",
        "description": "启用关键词 / 向量 / ES / SAG2 / PageIndex / Graph 引擎并建立索引。",
        "requires": ["chunks"],
        "optional": False,
        "manual": False,
        "tool": "engines.configure",
        "action_label": "启用默认引擎并建索引",
    },
    {
        "key": "retrieval",
        "title": "召回测试",
        "description": "用真实问题测试每个引擎的命中、融合、timings 与拒答。",
        "requires": ["engines"],
        "optional": False,
        "manual": False,
        "tool": "retrieval.test",
        "action_label": "运行一次召回测试",
    },
    {
        "key": "eval",
        "title": "评测",
        "description": "建评测集，用 hit@k / MRR / nDCG 判断检索质量是否达标。",
        "requires": ["retrieval"],
        "optional": True,
        "manual": False,
        "tool": "eval.create_and_run",
        "action_label": "建评测集并跑分",
    },
    {
        "key": "agent",
        "title": "发布 Agent",
        "description": "绑定知识库、设置提示词/配额，生成对外 API Key。",
        "requires": ["retrieval"],
        "optional": False,
        "manual": False,
        "tool": "agent.publish",
        "action_label": "生成 Key 并发布",
        "destructive": True,
    },
    {
        "key": "acceptance",
        "title": "验收问答",
        "description": "用真实问题向 Agent 提问，确认引用正确、资料不足时会拒答。",
        "requires": ["agent"],
        "optional": False,
        "manual": True,
        "tool": "agent.acceptance",
        "action_label": "去问答验收",
    },
]

STEP_KEYS = [item["key"] for item in STEP_DEFINITIONS]
STEP_INDEX = {item["key"]: index for index, item in enumerate(STEP_DEFINITIONS)}
_STEP_BY_KEY = {item["key"]: item for item in STEP_DEFINITIONS}


def step_definition(key: str) -> dict[str, Any] | None:
    return _STEP_BY_KEY.get(key)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _next_action(
    step: dict[str, Any], status: str, details: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    if status in ("done", "skipped"):
        return None
    details = details or {}
    tool = step["tool"]
    label = step["action_label"]
    if step["key"] == "labels" and details.get("pending"):
        tool = "labels.review"
        label = f"审核 {details['pending']} 条待处理标注"
    elif step["key"] == "process" and details.get("failed"):
        tool = "docs.process_retry"
        label = "重试失败文档"
    elif step["key"] == "eval" and details.get("cases") and not details.get("succeeded"):
        tool = "eval.run"
        label = "运行评测"
    elif step["key"] == "engines" and details.get("configured") and not details.get("enabled"):
        tool = "engines.configure"
        label = "启用检索引擎"
    return {
        "tool": tool,
        "label": label,
        "manual": bool(step.get("manual")),
        "destructive": bool(step.get("destructive")),
    }


async def _document_stats(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    rows = list((await session.scalars(select(Document).where(Document.kb_id == kb_id))).all())
    latest = [row for row in rows if row.is_latest]
    by_status: dict[str, int] = {}
    for row in latest:
        by_status[row.status] = by_status.get(row.status, 0) + 1
    ready = [row for row in latest if row.status == "ready"]
    failed = [row for row in latest if row.status == "failed"]
    pending = [
        row
        for row in latest
        if row.status in ("uploaded", "parsing", "parsed", "cleaning", "chunked", "indexing")
    ]
    return {
        "total": len(latest),
        "all_versions": len(rows),
        "by_status": by_status,
        "ready": len(ready),
        "failed": len(failed),
        "pending": len(pending),
        "ready_ids": [str(row.id) for row in ready],
        "failed_ids": [str(row.id) for row in failed],
        "pending_ids": [str(row.id) for row in pending],
    }


async def _chunk_stats(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    total = int(
        await session.scalar(select(func.count()).select_from(Chunk).where(Chunk.kb_id == kb_id))
        or 0
    )
    rows = (
        await session.execute(
            select(Chunk.document_id, func.count(Chunk.id))
            .where(Chunk.kb_id == kb_id)
            .group_by(Chunk.document_id)
        )
    ).all()
    by_document = {str(document_id): int(count) for document_id, count in rows}
    return {"total": total, "by_document": by_document}


async def _label_stats(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(Label.status, func.count(Label.id))
            .where(Label.kb_id == kb_id)
            .group_by(Label.status)
        )
    ).all()
    by_status = {str(status): int(count) for status, count in rows}
    total = sum(by_status.values())

    document_targets = list(
        (
            await session.scalars(
                select(Label.target_id)
                .where(Label.kb_id == kb_id, Label.target_type == "document")
                .distinct()
            )
        ).all()
    )
    chunk_targets = list(
        (
            await session.scalars(
                select(Label.target_id)
                .where(Label.kb_id == kb_id, Label.target_type == "chunk")
                .distinct()
            )
        ).all()
    )
    chunk_to_doc: dict[str, str] = {}
    if chunk_targets:
        chunk_rows = (
            await session.execute(
                select(Chunk.id, Chunk.document_id).where(Chunk.id.in_(chunk_targets))
            )
        ).all()
        chunk_to_doc = {str(chunk_id): str(document_id) for chunk_id, document_id in chunk_rows}

    labeled_docs = {str(item) for item in document_targets}
    labeled_docs.update(chunk_to_doc.values())
    return {
        "total": total,
        "by_status": by_status,
        "pending": by_status.get("pending", 0),
        "approved": by_status.get("approved", 0),
        "rejected": by_status.get("rejected", 0),
        "labeled_documents": len(labeled_docs),
        "labeled_document_ids": sorted(labeled_docs),
    }


async def _engine_stats(
    session: AsyncSession, kb_id: uuid.UUID, *, check_health: bool = False
) -> dict[str, Any]:
    configs = list(
        (await session.scalars(select(EngineConfig).where(EngineConfig.kb_id == kb_id))).all()
    )
    enabled = [row for row in configs if row.enabled]
    health: list[dict[str, Any]] = []
    if check_health:
        for row in enabled:
            try:
                result = await get_engine(row.engine, session=session).health()
                health.append({"engine": row.engine, "ok": result.ok, "message": result.message})
            except Exception as exc:  # noqa: BLE001
                health.append({"engine": row.engine, "ok": False, "message": str(exc)})
    return {
        "configured": [row.engine for row in configs],
        "enabled": [row.engine for row in enabled],
        "health": health,
    }


async def _retrieval_stats(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    rows = list(
        (
            await session.scalars(
                select(RetrievalRun)
                .where(RetrievalRun.kb_id == kb_id)
                .order_by(RetrievalRun.created_at.desc())
            )
        ).all()
    )
    last = rows[0] if rows else None
    return {
        "runs": len(rows),
        "last_run_id": str(last.id) if last else None,
        "last_query": last.query if last else None,
        "last_latency_ms": last.latency_ms if last else None,
        "last_at": _iso(last.created_at) if last else None,
    }


async def _eval_stats(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    sets = list((await session.scalars(select(EvalSet).where(EvalSet.kb_id == kb_id))).all())
    set_ids = [row.id for row in sets]
    cases = (
        int(
            await session.scalar(
                select(func.count()).select_from(EvalCase).where(EvalCase.eval_set_id.in_(set_ids))
            )
            or 0
        )
        if set_ids
        else 0
    )
    runs = (
        list(
            (
                await session.scalars(
                    select(EvalRun)
                    .where(EvalRun.eval_set_id.in_(set_ids))
                    .order_by(EvalRun.created_at.desc())
                )
            ).all()
        )
        if set_ids
        else []
    )
    succeeded = [row for row in runs if row.status == "succeeded"]
    last = runs[0] if runs else None
    return {
        "sets": len(sets),
        "cases": cases,
        "runs": len(runs),
        "succeeded": len(succeeded),
        "failed": len([row for row in runs if row.status == "failed"]),
        "last_run_id": str(last.id) if last else None,
        "last_status": last.status if last else None,
        "last_metrics": last.metrics if last else {},
        "last_set_id": str(sets[0].id) if sets else None,
        "last_at": _iso(last.created_at) if last else None,
    }


async def _agent_stats(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    agent = await session.scalar(
        select(Agent).where(Agent.kb_id == kb_id).order_by(Agent.created_at)
    )
    if agent is None:
        return {"exists": False}
    conversations = list(
        (
            await session.scalars(
                select(Conversation)
                .where(Conversation.agent_id == agent.id)
                .order_by(Conversation.created_at.desc())
            )
        ).all()
    )
    conversation_ids = [row.id for row in conversations]
    assistant_messages = (
        int(
            await session.scalar(
                select(func.count())
                .select_from(Message)
                .where(
                    Message.conversation_id.in_(conversation_ids),
                    Message.role == "assistant",
                )
            )
            or 0
        )
        if conversation_ids
        else 0
    )
    return {
        "exists": True,
        "id": str(agent.id),
        "name": agent.name,
        "has_key": bool(agent.api_key_hash),
        "api_key_hint": agent.api_key_hint,
        "monthly_quota_tokens": agent.monthly_quota_tokens,
        "used_tokens": agent.used_tokens,
        "memory_window": agent.memory_window,
        "conversations": len(conversations),
        "assistant_messages": assistant_messages,
        "last_conversation_id": str(conversations[0].id) if conversations else None,
    }


async def _job_stats(session: AsyncSession, kb_id: uuid.UUID) -> dict[str, Any]:
    rows = list(
        (
            await session.scalars(
                select(Job)
                .where(Job.payload["kb_id"].astext == str(kb_id))
                .order_by(Job.created_at.desc())
                .limit(20)
            )
        ).all()
    )
    active = [row for row in rows if row.status in ("queued", "running")]
    failed = [row for row in rows if row.status == "failed"]
    return {
        "recent": len(rows),
        "active": len(active),
        "failed": len(failed),
        "active_ids": [str(row.id) for row in active],
        "failed_ids": [str(row.id) for row in failed],
        "last_error": failed[0].error if failed else None,
    }


def _blocker(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


async def _overrides(session: AsyncSession, session_id: uuid.UUID) -> dict[str, BuildStep]:
    rows = list(
        (await session.scalars(select(BuildStep).where(BuildStep.session_id == session_id))).all()
    )
    return {row.key: row for row in rows}


def _derive_status(
    key: str,
    stats: dict[str, Any],
    *,
    override: BuildStep | None = None,
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    docs, chunks, labels = stats["documents"], stats["chunks"], stats["labels"]
    engines, retrieval, evaluation = stats["engines"], stats["retrieval"], stats["evaluation"]
    agent, jobs = stats["agent"], stats["jobs"]

    status = "pending"
    blockers: list[dict[str, str]] = []
    details: dict[str, Any] = {}

    if key == "upload":
        details = {
            "documents": docs["total"],
            "ready": docs["ready"],
            "failed": docs["failed"],
            "pending": docs["pending"],
        }
        if docs["total"] == 0:
            status = "pending"
            blockers.append(_blocker("NO_DOCUMENTS", "还没有上传任何文档。"))
        else:
            status = "done"

    elif key == "process":
        details = {
            "ready": docs["ready"],
            "pending": docs["pending"],
            "failed": docs["failed"],
            "active_jobs": jobs["active"],
        }
        if docs["total"] == 0:
            status = "blocked"
            blockers.append(_blocker("UPLOAD_REQUIRED", "先上传文档，才能开始解析。"))
        elif docs["failed"] > 0:
            status = "failed"
            blockers.append(
                _blocker(
                    "PROCESS_FAILED",
                    f"{docs['failed']} 个文档处理失败：{jobs.get('last_error') or '请查看作业日志'}",
                )
            )
        elif docs["ready"] == docs["total"]:
            status = "done"
        elif docs["pending"] == 0 and jobs["active"] == 0:
            status = "pending"
            blockers.append(_blocker("PROCESS_REQUIRED", "文档尚未处理。"))
        else:
            status = "running"

    elif key == "chunks":
        details = {
            "chunks": chunks["total"],
            "documents_with_chunks": len(chunks["by_document"]),
            "ready_documents": docs["ready"],
        }
        if docs["ready"] == 0:
            status = "blocked"
            blockers.append(_blocker("PROCESS_REQUIRED", "文档处理完成后才能检查切片。"))
        elif chunks["total"] == 0:
            status = "pending"
            blockers.append(_blocker("NO_CHUNKS", "还没有切片，请先处理文档。"))
        elif docs["ready"] > len(chunks["by_document"]):
            status = "pending"
            blockers.append(
                _blocker(
                    "EMPTY_DOCUMENTS",
                    f"{docs['ready'] - len(chunks['by_document'])} 个 ready 文档没有切出内容。",
                )
            )
        else:
            status = "done"
            if override is not None and override.status == "done":
                details["confirmed_at"] = _iso(override.updated_at)

    elif key == "labels":
        details = {
            "total": labels["total"],
            "pending": labels["pending"],
            "approved": labels["approved"],
            "rejected": labels["rejected"],
            "labeled_documents": labels["labeled_documents"],
            "documents": docs["ready"],
        }
        if chunks["total"] == 0:
            status = "blocked"
            blockers.append(_blocker("CHUNKS_REQUIRED", "先完成切片，再自动标注。"))
        elif labels["total"] == 0:
            status = "pending"
            blockers.append(_blocker("NO_LABELS", "还没有标注，建议先跑一次自动标注。"))
        elif labels["pending"] > 0:
            status = "running"
            blockers.append(
                _blocker("LABELS_PENDING", f"{labels['pending']} 条标注待人工审核。")
            )
        elif labels["labeled_documents"] < docs["ready"]:
            status = "running"
            blockers.append(
                _blocker(
                    "LABELS_PARTIAL",
                    f"还有 {docs['ready'] - labels['labeled_documents']} 个文档没有标注。",
                )
            )
        else:
            status = "done"

    elif key == "engines":
        details = {
            "configured": engines["configured"],
            "enabled": engines["enabled"],
            "health": engines["health"],
        }
        if chunks["total"] == 0:
            status = "blocked"
            blockers.append(_blocker("CHUNKS_REQUIRED", "先完成切片，再配置引擎。"))
        elif not engines["enabled"]:
            status = "pending"
            blockers.append(_blocker("NO_ENGINE", "还没有启用任何检索引擎。"))
        elif engines["health"] and not all(item["ok"] for item in engines["health"]):
            status = "failed"
            for item in engines["health"]:
                if not item["ok"]:
                    blockers.append(
                        _blocker(
                            "ENGINE_UNHEALTHY",
                            f"{item['engine']} 健康检查失败：{item.get('message') or '未知错误'}",
                        )
                    )
        else:
            status = "done"

    elif key == "retrieval":
        details = retrieval
        if not engines["enabled"]:
            status = "blocked"
            blockers.append(_blocker("ENGINE_REQUIRED", "先配置引擎，再召回测试。"))
        elif retrieval["runs"] == 0:
            status = "pending"
            blockers.append(_blocker("NO_RETRIEVAL", "还没有跑过召回测试。"))
        else:
            status = "done"

    elif key == "eval":
        details = evaluation
        if retrieval["runs"] == 0:
            status = "blocked"
            blockers.append(_blocker("RETRIEVAL_REQUIRED", "先做一次召回测试，再评测。"))
        elif evaluation["sets"] == 0 or evaluation["cases"] == 0:
            status = "pending"
            blockers.append(_blocker("NO_EVAL_CASES", "还没有评测用例，建议自动生成。"))
        elif evaluation["succeeded"] == 0:
            status = "running" if evaluation["failed"] == 0 else "failed"
            blockers.append(_blocker("EVAL_NOT_RUN", "评测集已建好，但还没有成功的评测结果。"))
        else:
            status = "done"

    elif key == "agent":
        details = agent
        if retrieval["runs"] == 0:
            status = "blocked"
            blockers.append(_blocker("RETRIEVAL_REQUIRED", "先验证召回，再对外发布 Agent。"))
        elif not agent.get("exists"):
            status = "pending"
            blockers.append(_blocker("NO_AGENT", "还没有创建 Agent。"))
        elif not agent.get("has_key"):
            status = "pending"
            blockers.append(_blocker("NO_API_KEY", "Agent 还没有对外 API Key。"))
        else:
            status = "done"

    elif key == "acceptance":
        details = {
            "agent": agent.get("name") if agent.get("exists") else None,
            "conversations": agent.get("conversations", 0),
            "assistant_messages": agent.get("assistant_messages", 0),
            "last_conversation_id": agent.get("last_conversation_id"),
        }
        if not agent.get("has_key"):
            status = "blocked"
            blockers.append(_blocker("AGENT_REQUIRED", "先发布 Agent，再验收问答。"))
        elif agent.get("assistant_messages", 0) == 0:
            status = "pending"
            blockers.append(_blocker("NO_ACCEPTANCE_CHAT", "还没有对外问答记录。"))
        else:
            status = "done"

    return status, blockers, details


def _apply_override(
    key: str, status: str, blockers: list[dict[str, str]], override: BuildStep | None
) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    extra: dict[str, Any] = {}
    if override is None:
        return status, blockers, extra
    extra = {
        "override": {
            "status": override.status,
            "error": override.error,
            "updated_at": _iso(override.updated_at),
            "data": override.data or {},
        }
    }
    if override.status == "skipped":
        return "skipped", [], extra
    if override.status == "failed" and status != "done":
        merged = list(blockers)
        merged.append(
            _blocker("STEP_FAILED", override.error or f"{key} 执行失败，请重试。")
        )
        return "failed", merged, extra
    if key in ("chunks", "acceptance") and override.status == "done" and status != "blocked":
        return "done", [], extra
    return status, blockers, extra


async def build_status(
    session: AsyncSession,
    build: BuildSession,
    *,
    check_health: bool = False,
) -> dict[str, Any]:
    """返回一个 BuildSession 的完整状态（步骤 / 阻塞 / 建议 / 统计）。"""
    kb = await session.get(KB, build.kb_id)
    if kb is None:
        return {
            "id": str(build.id),
            "kb_id": str(build.kb_id),
            "goal": build.goal,
            "status": "failed",
            "current_step": "upload",
            "progress": 0,
            "steps": [],
            "error": "knowledge base not found",
        }

    stats = {
        "documents": await _document_stats(session, build.kb_id),
        "chunks": await _chunk_stats(session, build.kb_id),
        "labels": await _label_stats(session, build.kb_id),
        "engines": await _engine_stats(session, build.kb_id, check_health=check_health),
        "retrieval": await _retrieval_stats(session, build.kb_id),
        "evaluation": await _eval_stats(session, build.kb_id),
        "agent": await _agent_stats(session, build.kb_id),
        "jobs": await _job_stats(session, build.kb_id),
    }
    overrides = await _overrides(session, build.id)

    raw: dict[str, tuple[str, list[dict[str, str]], dict[str, Any]]] = {}
    for definition in STEP_DEFINITIONS:
        key = definition["key"]
        status, blockers, details = _derive_status(
            key, stats, override=overrides.get(key)
        )
        status, blockers, extra = _apply_override(
            key, status, blockers, overrides.get(key)
        )
        if extra:
            details = {**details, **extra}
        raw[key] = (status, blockers, details)

    # 前置门禁：前置步骤未完成时，当前步骤 blocked（skip 视为满足）
    steps: list[dict[str, Any]] = []
    for definition in STEP_DEFINITIONS:
        key = definition["key"]
        status, blockers, details = raw[key]
        if status != "skipped":
            unmet = [
                item
                for item in definition["requires"]
                if raw[item][0] not in ("done", "skipped")
            ]
            if unmet:
                status = "blocked"
                blockers = [
                    _blocker(
                        "PREREQUISITE",
                        "前置步骤未完成：" + "、".join(_STEP_BY_KEY[item]["title"] for item in unmet),
                    ),
                    *blockers,
                ]
        raw[key] = (status, blockers, details)
        steps.append(
            {
                **definition,
                "status": status,
                "blockers": blockers,
                "details": details,
                "next_action": _next_action(definition, status, details),
            }
        )

    completed = [item for item in steps if item["status"] in ("done", "skipped")]
    progress = round(len(completed) * 100 / len(steps)) if steps else 0
    current = next((item for item in steps if item["status"] not in ("done", "skipped")), None)
    current_step = current["key"] if current else (steps[-1]["key"] if steps else "upload")

    overall = "completed" if current is None else "active"
    if any(item["status"] == "failed" for item in steps):
        overall = "attention"

    # 会话状态落库，便于列表/审计（推导值不写，只写 current/overall）
    if build.current_step != current_step or build.status != overall:
        build.current_step = current_step
        build.status = overall
        build.updated_at = _now()
        await session.commit()

    return {
        "id": str(build.id),
        "kb_id": str(build.kb_id),
        "kb_name": kb.name,
        "goal": build.goal,
        "status": overall,
        "current_step": current_step,
        "progress": progress,
        "stats": stats,
        "steps": steps,
        "next": current,
        "created_at": _iso(build.created_at),
        "updated_at": _iso(build.updated_at),
    }
