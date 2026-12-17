"""评测路由。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import get_session
from app.models import EvalCase, EvalRun, EvalSet, KB
from app.schemas.eval import (
    EvalCaseCreate,
    EvalCaseOut,
    EvalRunCreate,
    EvalRunOut,
    EvalSetCreate,
    EvalSetDetail,
    EvalSetOut,
)
from app.services.evaluation import run_eval

router = APIRouter(tags=["eval"])
Session = Annotated[AsyncSession, Depends(get_session)]


@router.post("/kbs/{kb_id}/eval-sets", response_model=EvalSetOut, status_code=201)
async def create_eval_set(
    kb_id: uuid.UUID, payload: EvalSetCreate, session: Session
) -> EvalSetOut:
    if await session.get(KB, kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    row = EvalSet(kb_id=kb_id, name=payload.name)
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return EvalSetOut.model_validate(row)


@router.get("/kbs/{kb_id}/eval-sets", response_model=list[EvalSetOut])
async def list_eval_sets(kb_id: uuid.UUID, session: Session) -> list[EvalSetOut]:
    rows = list(
        (await session.scalars(select(EvalSet).where(EvalSet.kb_id == kb_id))).all()
    )
    return [EvalSetOut.model_validate(row) for row in rows]


@router.post("/eval-sets/{eval_set_id}/cases", response_model=EvalCaseOut, status_code=201)
async def add_case(
    eval_set_id: uuid.UUID, payload: EvalCaseCreate, session: Session
) -> EvalCaseOut:
    if await session.get(EvalSet, eval_set_id) is None:
        raise AppError("NOT_FOUND", "eval set not found", status_code=404)
    row = EvalCase(
        eval_set_id=eval_set_id,
        question=payload.question,
        expected_chunk_ids=payload.expected_chunk_ids,
        expected_answer=payload.expected_answer,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return EvalCaseOut.model_validate(row)


@router.get("/eval-sets/{eval_set_id}", response_model=EvalSetDetail)
async def get_eval_set(eval_set_id: uuid.UUID, session: Session) -> EvalSetDetail:
    eval_set = await session.get(EvalSet, eval_set_id)
    if eval_set is None:
        raise AppError("NOT_FOUND", "eval set not found", status_code=404)
    cases = list(
        (await session.scalars(select(EvalCase).where(EvalCase.eval_set_id == eval_set_id))).all()
    )
    runs = list(
        (
            await session.scalars(
                select(EvalRun)
                .where(EvalRun.eval_set_id == eval_set_id)
                .order_by(EvalRun.created_at.desc())
            )
        ).all()
    )
    return EvalSetDetail(
        eval_set=EvalSetOut.model_validate(eval_set),
        cases=[EvalCaseOut.model_validate(c) for c in cases],
        runs=[EvalRunOut.model_validate(r) for r in runs],
    )


@router.post("/eval-sets/{eval_set_id}/run", response_model=EvalRunOut, status_code=201)
async def run_eval_set(
    eval_set_id: uuid.UUID,
    session: Session,
    payload: EvalRunCreate | None = None,
) -> EvalRunOut:
    request = payload or EvalRunCreate()
    run = await run_eval(session, eval_set_id, k=request.k, config=request.config)
    return EvalRunOut.model_validate(run)


@router.get("/eval-runs/{run_id}", response_model=EvalRunOut)
async def get_eval_run(run_id: uuid.UUID, session: Session) -> EvalRunOut:
    run = await session.get(EvalRun, run_id)
    if run is None:
        raise AppError("NOT_FOUND", "eval run not found", status_code=404)
    return EvalRunOut.model_validate(run)
