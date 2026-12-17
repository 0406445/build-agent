"""观测与成本（R370）：LLM usage 提取 / 计价 / trace 汇总。

- usage 统一成 `{prompt_tokens, completion_tokens, total_tokens}`，
  兼容 Ollama（`prompt_eval_count` / `eval_count`）与 OpenAI（`usage.prompt_tokens`）；
- 价格来自配置（`MODEL_INPUT_PRICE_PER_MTOK` / `MODEL_OUTPUT_PRICE_PER_MTOK`，默认 0.27 / 1.10）；
- 不做持久化：只产出可放进 SSE / stages 的字典。
"""

from __future__ import annotations

import os
from typing import Any

from app.core.config import get_settings

DEFAULT_INPUT_PRICE_PER_MTOK = 0.27
DEFAULT_OUTPUT_PRICE_PER_MTOK = 1.10


def empty_usage() -> dict[str, int]:
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def _int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def extract_usage(payload: dict[str, Any] | None, provider: str | None = None) -> dict[str, int]:
    """从 LLM 原始响应里读 usage；读不到返回全 0。"""
    if not isinstance(payload, dict):
        return empty_usage()

    usage = payload.get("usage")
    if isinstance(usage, dict) and ("prompt_tokens" in usage or "completion_tokens" in usage):
        prompt = _int(usage.get("prompt_tokens"))
        completion = _int(usage.get("completion_tokens"))
        total = _int(usage.get("total_tokens")) or (prompt + completion)
        return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}

    # Ollama：prompt_eval_count / eval_count 在响应顶层
    if "prompt_eval_count" in payload or "eval_count" in payload:
        prompt = _int(payload.get("prompt_eval_count"))
        completion = _int(payload.get("eval_count"))
        return {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
        }

    # 有些网关把 usage 嵌在 message 里
    message = payload.get("message")
    if isinstance(message, dict) and isinstance(message.get("usage"), dict):
        return extract_usage({"usage": message["usage"]}, provider)

    return empty_usage()


def pricing() -> tuple[float, float]:
    """(input_per_mtok, output_per_mtok)，环境变量优先，其次配置默认值。"""
    settings = get_settings()
    input_price = getattr(settings, "model_input_price_per_mtok", None)
    output_price = getattr(settings, "model_output_price_per_mtok", None)
    if input_price is None:
        input_price = os.getenv("MODEL_INPUT_PRICE_PER_MTOK", DEFAULT_INPUT_PRICE_PER_MTOK)
    if output_price is None:
        output_price = os.getenv("MODEL_OUTPUT_PRICE_PER_MTOK", DEFAULT_OUTPUT_PRICE_PER_MTOK)
    try:
        return float(input_price), float(output_price)
    except (TypeError, ValueError):
        return DEFAULT_INPUT_PRICE_PER_MTOK, DEFAULT_OUTPUT_PRICE_PER_MTOK


def compute_cost(usage: dict[str, int] | None) -> float:
    """按百万 token 单价折算 USD，保留 8 位小数（够用的精度且避免浮点噪声）。"""
    if not usage:
        return 0.0
    input_price, output_price = pricing()
    prompt = _int(usage.get("prompt_tokens"))
    completion = _int(usage.get("completion_tokens"))
    cost = prompt / 1_000_000 * input_price + completion / 1_000_000 * output_price
    return round(cost, 8)


def trace_summary(
    *,
    latency_ms: int = 0,
    retrieval_ms: int = 0,
    llm_ms: int = 0,
    usage: dict[str, int] | None = None,
) -> dict[str, Any]:
    """一次问答的观测摘要，可直接塞进 SSE `done` 事件。"""
    resolved = usage or empty_usage()
    return {
        "latency_ms": int(latency_ms),
        "retrieval_ms": int(retrieval_ms),
        "llm_ms": int(llm_ms),
        "usage": resolved,
        "cost": compute_cost(resolved),
    }
