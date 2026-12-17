"""评测：检索指标（hit@k / MRR / nDCG）+ 答案侧指标（R379）。

答案侧默认走抽取式，不依赖 LLM；`answer_mode=llm` 时可用 LLM 生成答案。
每次运行都记录 retrieval config 与 answer_mode，便于比较不同检索配置。
"""

from __future__ import annotations

import logging
import math
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import EvalCase, EvalRun, EvalSet, KB
from app.services.answer_metrics import evaluate_answer, extractive_answer
from app.services.context_builder import build_context
from app.services.llm import chat_completion
from app.services.retrieval import retrieve
from app.services.webhooks import EVENT_EVAL_COMPLETED, emit

logger = logging.getLogger(__name__)

_RETRIEVAL_KEYS = (
    "rewrite",
    "multi_query",
    "hyde",
    "compression",
    "min_score",
    "rerank",
    "rerank_top_n",
    "filters",
)


def _metrics(ranked: list[str], expected: set[str], k: int) -> dict[str, float]:
    if not expected:
        return {"hit": 0.0, "mrr": 0.0, "ndcg": 0.0}
    top = ranked[:k]
    hit = 1.0 if any(chunk in expected for chunk in top) else 0.0
    mrr = 0.0
    for index, chunk in enumerate(top, start=1):
        if chunk in expected:
            mrr = 1.0 / index
            break
    dcg = sum(
        1.0 / math.log2(index + 1)
        for index, chunk in enumerate(top, start=1)
        if chunk in expected
    )
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(expected), k) + 1))
    ndcg = dcg / ideal if ideal else 0.0
    return {"hit": hit, "mrr": mrr, "ndcg": ndcg}


def _retrieval_config(config: dict[str, Any]) -> dict[str, Any]:
    return {key: config.get(key) for key in _RETRIEVAL_KEYS if key in config}


async def _generate_answer(
    question: str,
    context: str,
    context_items: list[dict[str, Any]],
    answer_mode: str,
) -> tuple[str, str]:
    if answer_mode != "llm":
        return extractive_answer(context_items), "extractive"
    prompt = (
        "你是知识库评测助手。只根据给定资料回答问题；资料不足时明确说不知道，不要编造。\n\n"
        f"资料：\n{context}\n\n问题：{question}\n\n请用与问题相同的语言简短回答。"
    )
    try:
        answer = await chat_completion(
            [
                {"role": "system", "content": "你是严格依据资料回答的评测助手。"},
                {"role": "user", "content": prompt},
            ]
        )
        if (answer or "").strip():
            return answer.strip(), "llm"
    except Exception as exc:  # noqa: BLE001  LLM 失败回退抽取式，不中断评测
        logger.warning("eval llm answer failed, fallback extractive: %s", exc)
    return extractive_answer(context_items), "extractive"


async def run_eval(
    session: AsyncSession,
    eval_set_id: uuid.UUID,
    k: int = 5,
    config: dict[str, Any] | None = None,
) -> EvalRun:
    eval_set = await session.get(EvalSet, eval_set_id)
    if eval_set is None:
        raise AppError("NOT_FOUND", "eval set not found", status_code=404)
    if await session.get(KB, eval_set.kb_id) is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)

    settings = get_settings()
    config = dict(config or {})
    answer_mode = str(config.get("answer_mode") or settings.eval_answer_mode or "extractive")
    retrieval_config = _retrieval_config(config)
    context_max_items = int(config.get("context_max_items") or settings.context_max_items)
    context_token_budget = int(
        config.get("context_token_budget") or settings.context_token_budget
    )
    context_max_per_document = int(
        config.get("context_max_per_document") or settings.context_max_per_document
    )

    cases = list(
        (
            await session.scalars(
                select(EvalCase).where(EvalCase.eval_set_id == eval_set_id)
            )
        ).all()
    )
    run = EvalRun(eval_set_id=eval_set_id, status="running")
    session.add(run)
    await session.commit()

    details: list[dict[str, Any]] = []
    totals: dict[str, float] = {}
    metric_counts: dict[str, int] = {}
    try:
        for case in cases:
            _, fused, _ = await retrieve(
                session,
                str(eval_set.kb_id),
                case.question,
                top_k=k,
                rewrite=bool(retrieval_config.get("rewrite", False)),
                multi_query=bool(retrieval_config.get("multi_query", False)),
                hyde=bool(retrieval_config.get("hyde", False)),
                compression=bool(retrieval_config.get("compression", False)),
                min_score=float(retrieval_config.get("min_score") or 0.0),
                rerank=bool(retrieval_config.get("rerank", False)),
                rerank_top_n=retrieval_config.get("rerank_top_n"),
                filters=retrieval_config.get("filters"),
            )
            ranked = [item["chunk_id"] for item in fused]
            expected = set(case.expected_chunk_ids or [])
            metrics = _metrics(ranked, expected, k)

            context_payload = build_context(
                fused,
                max_items=context_max_items,
                token_budget=context_token_budget,
                max_per_document=context_max_per_document,
                merge_adjacent=settings.context_merge_adjacent,
                expand_parent=settings.context_expand_parent,
            )
            answer, actual_mode = await _generate_answer(
                case.question,
                context_payload["context"],
                context_payload["items"],
                answer_mode,
            )
            metrics.update(
                evaluate_answer(
                    answer,
                    case.question,
                    context_payload["context"],
                    case.expected_answer,
                )
            )
            for key, value in metrics.items():
                totals[key] = totals.get(key, 0.0) + float(value)
                metric_counts[key] = metric_counts.get(key, 0) + 1
            details.append(
                {
                    "case_id": str(case.id),
                    "question": case.question,
                    "expected": list(expected),
                    "ranked": ranked,
                    "answer": answer,
                    "answer_mode": actual_mode,
                    "context_tokens": context_payload["tokens"],
                    "context_chunk_ids": [
                        chunk_id
                        for item in context_payload["items"]
                        for chunk_id in item["chunk_ids"]
                    ],
                    "metrics": metrics,
                }
            )
        run.metrics = {
            key: round(value / max(metric_counts.get(key, 0), 1), 4)
            for key, value in totals.items()
        }
        run.details = {
            "k": k,
            "config": config,
            "retrieval_config": retrieval_config,
            "answer_mode": answer_mode,
            "cases": details,
        }
        run.status = "succeeded"
        run.finished_at = datetime.now(timezone.utc)
        await session.commit()

        try:
            await emit(
                EVENT_EVAL_COMPLETED,
                {
                    "eval_set_id": str(eval_set_id),
                    "eval_run_id": str(run.id),
                    "metrics": dict(run.metrics or {}),
                },
            )
        except Exception:
            logger.warning("eval.completed webhook failed", exc_info=True)
    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.details = {"error": str(exc), "config": config, "answer_mode": answer_mode}
        run.finished_at = datetime.now(timezone.utc)
        await session.commit()
        raise
    await session.refresh(run)
    return run
