"""答案侧评测指标（R379）：无需 LLM 的启发式指标。

- answer_relevancy：答案与问题的词项 F1；
- faithfulness：答案词项被检索上下文支持的比例；
- answer_f1 / answer_exact：有 expected_answer 时与标准答案比较。

这些指标不替代人工/RAGAS，但能在每次评测中稳定回归，避免只看检索命中。
"""

from __future__ import annotations

import re
from typing import Any

from app.services.retrieval import query_terms

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[\s，。！？；：、,.!?;:\"'“”‘’（）()\[\]【】<>《》]+")


def normalize_text(text: str) -> str:
    return _PUNCT.sub("", (text or "").lower())


def term_f1(predicted: str, expected: str) -> float:
    pred_terms = set(query_terms(predicted))
    exp_terms = set(query_terms(expected))
    if not pred_terms or not exp_terms:
        return 0.0
    overlap = len(pred_terms & exp_terms)
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred_terms)
    recall = overlap / len(exp_terms)
    return round(2 * precision * recall / (precision + recall), 4)


def support_ratio(answer: str, context: str) -> float:
    """答案词项在上下文中出现的比例，作为 faithfulness 的近似。"""
    terms = set(query_terms(answer))
    if not terms:
        return 0.0
    haystack = (context or "").lower()
    supported = sum(1 for term in terms if term in haystack)
    return round(supported / len(terms), 4)


def exact_match(predicted: str, expected: str) -> float:
    left = normalize_text(predicted)
    right = normalize_text(expected)
    return 1.0 if left and left == right else 0.0


def evaluate_answer(
    answer: str,
    question: str,
    context: str,
    expected_answer: str | None = None,
) -> dict[str, float]:
    metrics = {
        "answer_relevancy": term_f1(answer, question),
        "faithfulness": support_ratio(answer, context),
    }
    if expected_answer:
        metrics["answer_f1"] = term_f1(answer, expected_answer)
        metrics["answer_exact"] = exact_match(answer, expected_answer)
    return metrics


def extractive_answer(context_items: list[dict[str, Any]], limit: int = 3) -> str:
    if not context_items:
        return ""
    lines = []
    for index, item in enumerate(context_items[: max(1, limit)], start=1):
        content = _WS.sub(" ", str(item.get("content") or "")).strip()
        if content:
            lines.append(f"[{index}] {content}")
    return "\n\n".join(lines)
