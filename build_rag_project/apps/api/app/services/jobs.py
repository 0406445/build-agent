"""作业系统（R365）：DB 队列 + 进程内 worker。

设计：
- Job 落在 Postgres（`job` 表），状态 `queued/running/succeeded/failed/cancelled`；
- worker 由 `start_worker()` 在 API 进程内启动（asyncio 任务），DB 轮询 +
  `SELECT ... FOR UPDATE SKIP LOCKED` 抢占，`asyncio.Semaphore(2)` 控制并发；
- 启动时把上次进程残留的 `running` 任务重新排队（单进程自用场景安全）；
- 失败自动重试：`attempts <= 2` 时重新排队，超过标记 failed（最多 3 次）；
- 取消：`cancel_requested=true`，queued 任务直接置 cancelled，running 任务在
  流水线阶段之间检查并置 cancelled。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import SessionLocal
from app.models import Document
from app.models.entities import Job
from app.services import processing

logger = logging.getLogger(__name__)

JOB_PROCESS_DOCUMENT = "process_document"
ACTIVE_STATUSES = ("queued", "running")
TERMINAL_STATUSES = ("succeeded", "failed", "cancelled")

WORKER_CONCURRENCY = 2
POLL_INTERVAL = 0.5
MAX_ATTEMPTS = 2  # attempts <= 2 时重排队；> 2 标记 failed（共 3 次尝试）
RETRY_DELAY_SECONDS = 5

_worker_task: asyncio.Task[None] | None = None
_semaphore: asyncio.Semaphore | None = None
_running: set[asyncio.Task[None]] = set()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# 序列化 / 查询
# --------------------------------------------------------------------------- #
def job_to_dict(job: Job) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "type": job.type,
        "status": job.status,
        "target_id": str(job.target_id) if job.target_id is not None else None,
        "progress": job.progress or {},
        "payload": job.payload or {},
        "result": job.result or {},
        "error": job.error,
        "attempts": job.attempts,
        "cancel_requested": job.cancel_requested,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


async def active_job_for(
    session: AsyncSession, job_type: str, target_id: uuid.UUID
) -> Job | None:
    """同一 target 已存在的 queued/running 任务（幂等用）。"""
    return await session.scalar(
        select(Job)
        .where(
            Job.type == job_type,
            Job.target_id == target_id,
            Job.status.in_(ACTIVE_STATUSES),
        )
        .order_by(Job.created_at.desc())
        .limit(1)
    )


async def create_job(
    session: AsyncSession,
    job_type: str,
    *,
    target_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> Job:
    job = Job(
        type=job_type,
        status="queued",
        target_id=target_id,
        payload=payload or {},
        progress={},
        result={},
        attempts=0,
    )
    session.add(job)
    await session.flush()
    return job


async def enqueue_process_document(
    session: AsyncSession, document: Document
) -> tuple[Job, bool]:
    """创建（或复用）文档处理任务。返回 (job, created)。"""
    existing = await active_job_for(session, JOB_PROCESS_DOCUMENT, document.id)
    if existing is not None:
        return existing, False
    job = await create_job(
        session,
        JOB_PROCESS_DOCUMENT,
        target_id=document.id,
        payload={"document_id": str(document.id), "kb_id": str(document.kb_id)},
    )
    await session.commit()
    await session.refresh(job)
    _ensure_worker()
    return job, True


def _ensure_worker() -> None:
    """兜底：作业入队时若 worker 还没启动，就地拉起（start_worker 幂等）。

    Integration 应该在 main 的 lifespan 里显式 `await start_worker()`；这里保证
    即便忘了挂也能跑，避免任务永远停在 queued。
    """
    if worker_running():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:  # 没有事件循环（脚本直调服务层）时交给调用方
        return
    logger.warning("job worker 未启动，入队时自动拉起（建议在 lifespan 里 start_worker）")
    loop.create_task(start_worker())


async def get_job(session: AsyncSession, job_id: uuid.UUID) -> Job | None:
    return await session.get(Job, job_id)


async def list_jobs(
    session: AsyncSession,
    *,
    status: str | None = None,
    job_type: str | None = None,
    target_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[Job]:
    stmt = select(Job).order_by(Job.created_at.desc()).limit(max(1, min(limit, 200)))
    if status:
        stmt = stmt.where(Job.status == status)
    if job_type:
        stmt = stmt.where(Job.type == job_type)
    if target_id is not None:
        stmt = stmt.where(Job.target_id == target_id)
    return list((await session.scalars(stmt)).all())


async def cancel_job(session: AsyncSession, job: Job) -> Job:
    if job.status in TERMINAL_STATUSES:
        return job
    job.cancel_requested = True
    if job.status == "queued":
        # 还没被取走：直接取消，避免 worker 白跑
        job.status = "cancelled"
        job.finished_at = _now()
        job.error = job.error or "cancelled before start"
        job.progress = {**(job.progress or {}), "stage": "cancelled"}
    await session.commit()
    await session.refresh(job)
    return job


async def _finish(
    job_id: uuid.UUID,
    status: str,
    *,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    async with SessionLocal() as session:
        job = await session.get(Job, job_id)
        if job is None or job.status in TERMINAL_STATUSES:
            return
        job.status = status
        job.finished_at = _now()
        if result is not None:
            job.result = result
        job.error = error
        if status == "cancelled":
            job.progress = {**(job.progress or {}), "stage": "cancelled"}
        await session.commit()


async def _requeue(job_id: uuid.UUID, error: str) -> None:
    async with SessionLocal() as session:
        job = await session.get(Job, job_id)
        if job is None or job.status in TERMINAL_STATUSES:
            return
        job.status = "queued"
        job.started_at = None
        job.error = error
        job.payload = {
            **(job.payload or {}),
            "retry_at": (_now() + timedelta(seconds=RETRY_DELAY_SECONDS)).isoformat(),
        }
        job.progress = {
            **(job.progress or {}),
            "stage": "retry",
            "retry_at": job.payload["retry_at"],
        }
        await session.commit()


# --------------------------------------------------------------------------- #
# 进度 / 取消回调
# --------------------------------------------------------------------------- #
class JobReporter:
    """processing 阶段回调：写 job.progress，阶段之间检查取消。"""

    def __init__(self, job_id: uuid.UUID) -> None:
        self.job_id = job_id

    async def stage(
        self, status: str, *, stage: str, extra: dict[str, Any] | None = None
    ) -> None:
        async with SessionLocal() as session:
            job = await session.get(Job, self.job_id)
            if job is None:
                return
            job.progress = {
                **(extra or {}),
                "stage": stage,
                "document_status": status,
                "updated_at": _now().isoformat(),
            }
            await session.commit()

    async def checkpoint(self) -> None:
        async with SessionLocal() as session:
            job = await session.get(Job, self.job_id)
            if job is not None and job.cancel_requested:
                raise processing.ProcessCancelled("cancel requested")


# --------------------------------------------------------------------------- #
# 处理器
# --------------------------------------------------------------------------- #
async def _handle_process_document(job: Job, reporter: JobReporter) -> dict[str, Any]:
    document_id = job.target_id or (job.payload or {}).get("document_id")
    if document_id is None:
        raise ValueError("process_document job without target_id")
    if isinstance(document_id, str):
        document_id = uuid.UUID(document_id)
    return await processing.process_document(document_id, reporter=reporter)


_HANDLERS: dict[str, Callable[[Job, JobReporter], Awaitable[dict[str, Any]]]] = {
    JOB_PROCESS_DOCUMENT: _handle_process_document,
}


async def _mark_document_cancelled(document_id: uuid.UUID | None) -> None:
    if document_id is None:
        return
    async with SessionLocal() as session:
        document = await session.get(Document, document_id)
        if document is None:
            return
        document.status = "failed"
        document.error = "cancelled by user"
        await session.commit()


async def _run_job(job_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        job = await session.get(Job, job_id)
        if job is None or job.status != "running":
            return
        job_type = job.type
        target_id = job.target_id
        attempts = job.attempts
        cancel_requested = job.cancel_requested
        payload = dict(job.payload or {})

    if cancel_requested:
        await _finish(job_id, "cancelled", error="cancelled before start")
        await _mark_document_cancelled(target_id)
        return

    handler = _HANDLERS.get(job_type)
    if handler is None:
        await _finish(job_id, "failed", error=f"unknown job type: {job_type}")
        return

    reporter = JobReporter(job_id)
    try:
        # 处理器只需要 id / type / target / payload；用轻量快照避免跨会话用 ORM 对象
        stub = Job(id=job_id, type=job_type, status="running", target_id=target_id, payload=payload)
        result = await handler(stub, reporter)
    except processing.ProcessCancelled:
        await _finish(job_id, "cancelled", error="cancelled by user")
        await _mark_document_cancelled(target_id)
        return
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        logger.warning("job %s failed (attempt %s): %s", job_id, attempts, message)
        if attempts <= MAX_ATTEMPTS:
            await _requeue(job_id, message)
        else:
            await _finish(job_id, "failed", error=message)
        return

    await _finish(job_id, "succeeded", result=result)


async def _run_guarded(job_id: uuid.UUID) -> None:
    assert _semaphore is not None
    async with _semaphore:
        try:
            await _run_job(job_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("job %s crashed", job_id)
            await _finish(job_id, "failed", error="worker crashed")


# --------------------------------------------------------------------------- #
# worker
# --------------------------------------------------------------------------- #
def _retry_ready(job: Job) -> bool:
    retry_at = (job.payload or {}).get("retry_at")
    if not retry_at:
        return True
    try:
        when = datetime.fromisoformat(str(retry_at))
    except ValueError:
        return True
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when <= _now()


async def _claim_jobs(limit: int) -> list[uuid.UUID]:
    """抢占最多 limit 个 queued 任务。"""
    claimed: list[uuid.UUID] = []
    async with SessionLocal() as session:
        rows = list(
            (
                await session.scalars(
                    select(Job)
                    .where(Job.status == "queued")
                    .order_by(Job.created_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
        )
        for job in rows:
            if job.cancel_requested:
                job.status = "cancelled"
                job.finished_at = _now()
                job.error = job.error or "cancelled before start"
                continue
            if not _retry_ready(job):
                continue
            job.status = "running"
            job.started_at = _now()
            job.attempts = (job.attempts or 0) + 1
            job.error = None
            claimed.append(job.id)
        await session.commit()
    return claimed


async def _recover_running_jobs() -> None:
    """上次进程残留的 running 任务重新排队（单进程自用场景）。"""
    async with SessionLocal() as session:
        rows = list((await session.scalars(select(Job).where(Job.status == "running"))).all())
        for job in rows:
            job.status = "queued"
            job.started_at = None
            job.progress = {**(job.progress or {}), "stage": "recovered"}
        if rows:
            await session.commit()
            logger.info("recovered %d running job(s) after restart", len(rows))


async def _worker_loop(poll_interval: float) -> None:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(WORKER_CONCURRENCY)
    logger.info("job worker started (concurrency=%d)", WORKER_CONCURRENCY)
    while True:
        try:
            await _reap_finished()
            capacity = WORKER_CONCURRENCY - len(_running)
            if capacity > 0:
                job_ids = await _claim_jobs(capacity)
                for job_id in job_ids:
                    task = asyncio.create_task(_run_guarded(job_id))
                    _running.add(task)
                    task.add_done_callback(_running.discard)
            await asyncio.sleep(poll_interval)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            message = str(exc).lower()
            if (
                isinstance(exc, (OSError, ConnectionError))
                or "connection refused" in message
                or "connect call failed" in message
                or "database" in message
                or "asyncpg" in message
            ):
                # 数据库暂时不可用（容器刚启动/被重启）：安静退避，不刷完整 traceback
                logger.warning("job worker: database unavailable, retry in 5s: %s", exc)
                await asyncio.sleep(5.0)
                continue
            logger.exception("job worker loop error")
            await asyncio.sleep(1.0)


async def _reap_finished() -> None:
    for task in list(_running):
        if task.done():
            _running.discard(task)


async def start_worker(
    *, concurrency: int | None = None, poll_interval: float = POLL_INTERVAL
) -> None:
    """在 API 进程内启动 worker（幂等）。Integration 在 main 的 lifespan 里调用。"""
    global _worker_task, _semaphore, WORKER_CONCURRENCY
    if _worker_task is not None and not _worker_task.done():
        return
    if concurrency is not None:
        WORKER_CONCURRENCY = concurrency
    _semaphore = asyncio.Semaphore(WORKER_CONCURRENCY)
    await _recover_running_jobs()
    _worker_task = asyncio.create_task(_worker_loop(poll_interval), name="job-worker")


async def stop_worker() -> None:
    global _worker_task
    if _worker_task is None:
        return
    _worker_task.cancel()
    try:
        await _worker_task
    except (asyncio.CancelledError, Exception):
        pass
    _worker_task = None
    for task in list(_running):
        task.cancel()
    _running.clear()


def worker_running() -> bool:
    return _worker_task is not None and not _worker_task.done()
