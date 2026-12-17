"""Local RAG example: keyword retrieval over a small knowledge base.

No external embedding service needed, so it works offline and is a valid
starting point for the ``add-rag`` skill. Replace ``DOCS`` / ``_score`` with a
real vector store when needed.
"""

from __future__ import annotations

import re

from langchain_core.tools import tool

DOCS: list[dict[str, str]] = [
    {
        "id": "returns",
        "title": "退货政策",
        "text": "签收后 7 天内可申请退货，商品需保持完好；定制商品不支持退货。",
    },
    {
        "id": "shipping",
        "title": "物流时效",
        "text": "默认顺丰发货，江浙沪次日达，其他地区 2-3 天；偏远地区 3-5 天。",
    },
    {
        "id": "payment",
        "title": "支付方式",
        "text": "支持微信、支付宝、银联；企业客户可申请月结，需要审核。",
    },
    {
        "id": "refund",
        "title": "退款时效",
        "text": "退款审核通过后原路退回，银行卡 1-3 个工作日，余额实时到账。",
    },
]


def _grams(text: str) -> set[str]:
    """中文按 2-gram、英文按单词切分，够用且不引入分词依赖。"""
    lowered = text.lower()
    words = set(re.findall(r"[a-z0-9]+", lowered))
    chinese = re.findall(r"[\u4e00-\u9fff]", lowered)
    words.update("".join(pair) for pair in zip(chinese, chinese[1:]))
    return words


def _score(query: str, doc: dict[str, str]) -> int:
    query_grams = _grams(query)
    doc_grams = _grams(doc["title"] + doc["text"])
    return len(query_grams & doc_grams)


@tool
def knowledge_search(query: str, top_k: int = 2) -> dict:
    """Search the local knowledge base (returns / shipping / payment / refund).

    Args:
        query: Natural-language question, e.g. "退货要几天".
        top_k: Number of documents to return (1-4).
    """
    limit = max(1, min(int(top_k), 4))
    ranked = sorted(DOCS, key=lambda doc: _score(query, doc), reverse=True)
    results = [
        {"id": doc["id"], "title": doc["title"], "text": doc["text"]}
        for doc in ranked[:limit]
        if _score(query, doc) > 0
    ]
    return {"query": query, "results": results}
