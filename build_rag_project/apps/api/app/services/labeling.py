"""LLM 自动标注 + 标注落库（CONTRACTS §1.3）。

调用 `app.services.llm.chat_completion`，要求模型返回单个 JSON 对象；
解析失败/上游失败统一抛 `LLM_ERROR`（502），不写半成品标注。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import Chunk, Document, Label
from app.models.entities import LabelHistory
from app.schemas.label import LABEL_SCHEMA_VERSION
from app.services.llm import chat_completion

logger = logging.getLogger(__name__)

MAX_INPUT_CHARS = 6000
DEFAULT_CONFIDENCE = 0.7
DEFAULT_QA_CHUNKS = 20

DOC_KEYS = ("summary", "tags", "doc_type", "quality", "entities", "qa_pairs")
CHUNK_KEYS = ("summary", "tags", "quality", "qa_pairs")

LABEL_SCHEMA: dict[str, Any] = {
    "version": LABEL_SCHEMA_VERSION,
    "target_types": ["document", "chunk"],
    "statuses": ["pending", "approved", "rejected"],
    "sources": ["llm", "human"],
    "keys": [
        {
            "key": "summary",
            "value_type": "string",
            "targets": ["document", "chunk"],
            "description": "内容摘要；document 约 200 字，chunk 一两句话",
            "example": "本文件说明签收后 7 天内的退货条件与退款到账时效。",
        },
        {
            "key": "tags",
            "value_type": "array<string>",
            "targets": ["document", "chunk"],
            "description": "关键词/主题标签，3-8 个，去重",
            "example": ["退货", "退款", "物流"],
        },
        {
            "key": "doc_type",
            "value_type": "string",
            "targets": ["document"],
            "description": "文档类型：policy / faq / manual / tutorial / contract / report / other",
            "example": "policy",
        },
        {
            "key": "quality",
            "value_type": "number",
            "targets": ["document", "chunk"],
            "description": "质量分 0.0-1.0（结构完整度、信息密度、可读性）；同时作为该 label 的 confidence",
            "example": 0.86,
        },
        {
            "key": "entities",
            "value_type": "array<{text,type}>",
            "targets": ["document"],
            "description": "命名实体；type 如 产品/公司/人物/金额/时间/政策/其他",
            "example": [{"text": "顺丰", "type": "公司"}, {"text": "7 天", "type": "时间"}],
        },
        {
            "key": "qa_pairs",
            "value_type": "array<{q,a}>",
            "targets": ["document", "chunk"],
            "description": "可由文档/片段直接回答的问答对，答案必须出自原文，不得编造",
            "example": [{"q": "退货期限是多久？", "a": "签收后 7 天内可以申请退货。"}],
        },
    ],
}


def label_schema() -> dict[str, Any]:
    return LABEL_SCHEMA


# --------------------------------------------------------------------------- #
# LLM 输出解析
# --------------------------------------------------------------------------- #

_FENCE_RE = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*|\s*```\s*$")


def parse_json_object(raw: str) -> dict[str, Any]:
    """健壮解析 LLM 输出：去 ```json 包装、截取首个 {...}、容忍前后寒暄。"""
    if not isinstance(raw, str) or not raw.strip():
        raise AppError("LLM_ERROR", "llm returned empty response", status_code=502)

    text = raw.strip()
    candidates: list[str] = []
    stripped = _FENCE_RE.sub("", text).strip()
    candidates.append(stripped)

    start, end = stripped.find("{"), stripped.rfind("}")
    if start != -1 and end > start:
        candidates.append(stripped[start : end + 1])

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict):
            return data

    logger.warning("label json parse failed: %s", text[:300])
    raise AppError(
        "LLM_ERROR",
        "llm response is not a valid JSON object",
        status_code=502,
        details={"preview": text[:300]},
    )


async def _request_json(messages: list[dict[str, str]]) -> dict[str, Any]:
    raw = await chat_completion(messages)
    return parse_json_object(raw)


# --------------------------------------------------------------------------- #
# 字段归一化
# --------------------------------------------------------------------------- #


def _pick(payload: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in payload and payload[name] is not None:
            return payload[name]
    return None


def _as_text(value: Any, limit: int = 800) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        text = value.strip()
        return text[:limit] or None
    return None


def _as_tags(value: Any, limit: int = 12) -> list[str]:
    if isinstance(value, str):
        parts: list[Any] = re.split(r"[,，、;；\n]+", value)
    elif isinstance(value, (list, tuple, set)):
        parts = list(value)
    else:
        return []

    tags: list[str] = []
    for part in parts:
        tag = _as_text(part, limit=60)
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) >= limit:
            break
    return tags


def _as_score(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        percent = text.endswith("%")
        try:
            value = float(text.rstrip("%").strip())
        except ValueError:
            return None
        if percent:
            value = value / 100
    if not isinstance(value, (int, float)):
        return None
    score = float(value)
    if score > 1.0 and score <= 100.0:  # 容忍 82 这种百分制
        score = score / 100
    if score < 0.0 or score > 1.0:
        return None
    return round(score, 4)


def _as_entities(value: Any, limit: int = 50) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    entities: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in value:
        if isinstance(item, dict):
            text = _as_text(_pick(item, "text", "name", "entity", "value"), limit=120)
            etype = _as_text(_pick(item, "type", "label", "category"), limit=40) or "OTHER"
        else:
            text = _as_text(item, limit=120)
            etype = "OTHER"
        if not text:
            continue
        if text in seen:
            continue
        seen.add(text)
        entities.append({"text": text, "type": etype})
        if len(entities) >= limit:
            break
    return entities


def _as_qa_pairs(value: Any, limit: int = 20) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    pairs: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        question = _as_text(_pick(item, "q", "question", "query"), limit=300)
        answer = _as_text(_pick(item, "a", "answer", "response"), limit=800)
        if question and answer:
            pair = {"q": question, "a": answer}
            evidence = _as_text(_pick(item, "evidence", "quote", "source"), limit=500)
            if evidence:
                pair["evidence"] = evidence
            pairs.append(pair)
        if len(pairs) >= limit:
            break
    return pairs


# --------------------------------------------------------------------------- #
# prompt
# --------------------------------------------------------------------------- #

_SYSTEM_PROMPT = (
    "你是知识库标注专家。只输出一个 JSON 对象，不要输出解释、前后缀或 Markdown 代码块。"
    "所有字符串使用与待标注内容相同的主要语言（中文内容用中文，英文内容用英文），不要强行翻译。"
    "JSON 必须可被 json.loads 直接解析。"
)

_DOC_PROMPT = """请阅读文档并为知识库标注，严格按下面结构输出 JSON：
{{
  "summary": "摘要（与文档语言一致，中文 200 字以内 / 英文 150 词以内）",
  "tags": ["3-8 个与文档同语言的关键词"],
  "doc_type": "policy|faq|manual|tutorial|contract|report|other 之一",
  "quality": 0.0,
  "entities": [{{"text": "实体原文", "type": "产品|公司|人物|金额|时间|政策|其他（英文内容可用对应英文类型）"}}],
  "qa_pairs": [{{"q": "问题", "a": "仅依据文档内容的回答", "evidence": "支撑答案的原文原句"}}]
}}
要求：
1. quality 为 0.0-1.0 的质量分：0.0-0.3 结构残缺/几乎无信息；0.4-0.7 有信息但组织一般；0.8-1.0 结构清晰、信息密度高；
2. tags 去重，不要泛词（如“文档”“内容”），英文用英文小写关键词；
3. entities 只取文档中出现的实体，最多 20 个；没有就给空数组；
4. qa_pairs 最多 10 条，答案必须能在文档中找到依据，不得编造；没有就给空数组；
5. 如果文档内容被截断，只基于可见部分总结和出题，不要猜测未出现的内容。

文档名：{filename}
文档内容：
<document>
{content}
</document>"""

_CHUNK_PROMPT = """请阅读文档片段并为知识库标注，严格按下面结构输出 JSON：
{{
  "summary": "一两句话概括该片段（与片段语言一致）",
  "tags": ["3-6 个与片段同语言的关键词"],
  "quality": 0.0
}}
要求：
1. quality 为 0.0-1.0 的质量分（语义自洽、信息密度、可独立检索）；
2. tags 去重，只反映片段实际内容，不要泛词。

所属文档：{filename}
片段标题：{heading}
片段内容：
<chunk>
{content}
</chunk>"""

_QA_PROMPT = """请阅读文档片段，为知识库生成可由该片段直接回答的问答对，严格按下面结构输出 JSON：
{{
  "qa_pairs": [{{"q": "问题", "a": "仅依据片段的回答", "evidence": "支撑答案的原文原句"}}]
}}
要求：
1. 生成 1-3 组问答对；问题具体、可独立检索，使用与片段相同的语言；答案必须能在片段中找到依据，不得编造；
2. evidence 必须是片段中出现的原句（逐字摘录），不得改写或编造；
3. 片段信息不足时输出 {{"qa_pairs": []}}。

所属文档：{filename}
片段标题：{heading}
片段内容：
<chunk>
{content}
</chunk>"""


def _truncate(text: str, limit: int = MAX_INPUT_CHARS) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n……（内容已截断）"


# --------------------------------------------------------------------------- #
# 落库
# --------------------------------------------------------------------------- #


async def _upsert_label(
    session: AsyncSession,
    *,
    kb_id: Any,
    target_type: str,
    target_id: Any,
    key: str,
    value: Any,
    confidence: float | None,
    overwrite: bool = False,
) -> Label:
    """同 target+key 复用一行；人工标注优先，自动标注不覆盖（overwrite=True 时强制覆盖）。"""
    existing = await session.scalar(
        select(Label).where(
            Label.target_type == target_type,
            Label.target_id == target_id,
            Label.key == key,
        )
    )
    if existing is None:
        label = Label(
            kb_id=kb_id,
            target_type=target_type,
            target_id=target_id,
            key=key,
            value=value,
            source="llm",
            confidence=confidence,
            status="pending",
            schema_version=LABEL_SCHEMA_VERSION,
        )
        session.add(label)
        return label

    if existing.source == "human" and not overwrite:
        logger.info("skip auto label %s on %s %s: human label wins", key, target_type, target_id)
        return existing

    existing.kb_id = kb_id
    existing.value = value
    existing.source = "llm"
    existing.confidence = confidence
    existing.status = "pending"
    existing.schema_version = LABEL_SCHEMA_VERSION
    existing.reviewed_by = None
    return existing


async def auto_label_document(session: AsyncSession, document: Document) -> list[Label]:
    content = (document.cleaned_text or document.raw_text or "").strip()
    if not content:
        raise AppError(
            "VALIDATION_ERROR",
            "document has no text to label; run /process first",
            status_code=409,
        )

    payload = await _request_json(
        [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": _DOC_PROMPT.format(
                    filename=document.filename, content=_truncate(content)
                ),
            },
        ]
    )

    values: list[tuple[str, Any, float | None]] = []

    summary = _as_text(_pick(payload, "summary", "abstract", "摘要"), limit=1200)
    if summary:
        values.append(("summary", summary, DEFAULT_CONFIDENCE))

    tags = _as_tags(_pick(payload, "tags", "keywords", "关键词", "topics"))
    if tags:
        values.append(("tags", tags, DEFAULT_CONFIDENCE))

    doc_type = _as_text(_pick(payload, "doc_type", "doctype", "type", "category"), limit=40)
    if doc_type:
        values.append(("doc_type", doc_type.strip().lower(), DEFAULT_CONFIDENCE))

    quality = _as_score(_pick(payload, "quality", "score", "quality_score"))
    if quality is not None:
        values.append(("quality", quality, quality))

    entities = _as_entities(_pick(payload, "entities", "entity", "实体"))
    if entities:
        values.append(("entities", entities, DEFAULT_CONFIDENCE))

    qa_pairs = _as_qa_pairs(_pick(payload, "qa_pairs", "qas", "qa", "问答对"))
    if qa_pairs:
        values.append(("qa_pairs", qa_pairs, DEFAULT_CONFIDENCE))

    if not values:
        raise AppError(
            "LLM_ERROR",
            "llm response contains no labelable field",
            status_code=502,
            details={"keys": sorted(payload.keys())[:20]},
        )

    labels = [
        await _upsert_label(
            session,
            kb_id=document.kb_id,
            target_type="document",
            target_id=document.id,
            key=key,
            value=value,
            confidence=confidence,
        )
        for key, value, confidence in values
    ]
    await session.commit()
    for label in labels:
        await session.refresh(label)
    return labels


async def auto_label_chunk(session: AsyncSession, chunk: Chunk) -> list[Label]:
    content = (chunk.content or "").strip()
    if not content:
        raise AppError("VALIDATION_ERROR", "chunk has no content", status_code=409)

    filename = ""
    document = await session.get(Document, chunk.document_id)
    if document is not None:
        filename = document.filename

    payload = await _request_json(
        [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": _CHUNK_PROMPT.format(
                    filename=filename or "-",
                    heading=chunk.heading or "-",
                    content=_truncate(content),
                ),
            },
        ]
    )

    values: list[tuple[str, Any, float | None]] = []

    summary = _as_text(_pick(payload, "summary", "abstract", "摘要"), limit=600)
    if summary:
        values.append(("summary", summary, DEFAULT_CONFIDENCE))

    tags = _as_tags(_pick(payload, "tags", "keywords", "关键词", "topics"), limit=8)
    if tags:
        values.append(("tags", tags, DEFAULT_CONFIDENCE))

    quality = _as_score(_pick(payload, "quality", "score", "quality_score"))
    if quality is not None:
        values.append(("quality", quality, quality))

    if not values:
        raise AppError(
            "LLM_ERROR",
            "llm response contains no labelable field",
            status_code=502,
            details={"keys": sorted(payload.keys())[:20]},
        )

    labels = [
        await _upsert_label(
            session,
            kb_id=chunk.kb_id,
            target_type="chunk",
            target_id=chunk.id,
            key=key,
            value=value,
            confidence=confidence,
        )
        for key, value, confidence in values
    ]
    await session.commit()
    for label in labels:
        await session.refresh(label)
    return labels


# --------------------------------------------------------------------------- #
# R369：chunk QA 生成 / 审核流水 / 一致性
# --------------------------------------------------------------------------- #


async def generate_chunk_qa(
    session: AsyncSession,
    document: Document,
    *,
    max_chunks: int = DEFAULT_QA_CHUNKS,
    overwrite: bool = True,
) -> list[Label]:
    """按 chunk 生成 QA 对，落 `target_type=chunk, key=qa_pairs, source=llm, status=pending`。

    先完成全部 LLM 调用再写库：任一 chunk 的 LLM 失败都会抛 502，不会留下半成品标注。
    """
    chunks = list(
        (
            await session.scalars(
                select(Chunk)
                .where(Chunk.document_id == document.id)
                .order_by(Chunk.ordinal)
                .limit(max(1, max_chunks))
            )
        ).all()
    )
    if not chunks:
        raise AppError(
            "VALIDATION_ERROR",
            "document has no chunks to generate qa pairs; run /process first",
            status_code=409,
        )

    prepared: list[tuple[Chunk, list[dict[str, str]]]] = []
    for chunk in chunks:
        content = (chunk.content or "").strip()
        if not content:
            continue
        payload = await _request_json(
            [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": _QA_PROMPT.format(
                        filename=document.filename,
                        heading=chunk.heading or "-",
                        content=_truncate(content),
                    ),
                },
            ]
        )
        pairs = _as_qa_pairs(_pick(payload, "qa_pairs", "qas", "qa", "问答对"))
        if pairs:
            prepared.append((chunk, pairs))

    if not prepared:
        return []

    labels = [
        await _upsert_label(
            session,
            kb_id=document.kb_id,
            target_type="chunk",
            target_id=chunk.id,
            key="qa_pairs",
            value=pairs,
            confidence=DEFAULT_CONFIDENCE,
            overwrite=overwrite,
        )
        for chunk, pairs in prepared
    ]
    await session.commit()
    for label in labels:
        await session.refresh(label)
    return labels


def label_snapshot(label: Label) -> dict[str, Any]:
    """审核流水的 old/new 值快照（只留可审计字段）。"""
    return {
        "status": label.status,
        "value": label.value,
        "source": label.source,
        "confidence": label.confidence,
        "reviewed_by": label.reviewed_by,
    }


def record_label_history(
    session: AsyncSession,
    label: Label,
    *,
    action: str,
    actor: str | None,
    old_value: dict[str, Any] | None,
    new_value: dict[str, Any] | None,
) -> LabelHistory:
    entry = LabelHistory(
        label_id=label.id,
        action=action,
        actor=(actor or "human"),
        old_value=old_value,
        new_value=new_value,
    )
    session.add(entry)
    return entry


async def label_consistency(session: AsyncSession, kb_id: Any | None = None) -> dict[str, Any]:
    """按 target_type/target_id/key 汇总 approved/rejected/pending 数量。"""
    stmt = select(
        Label.target_type,
        Label.target_id,
        Label.key,
        Label.status,
        func.count().label("count"),
    ).group_by(Label.target_type, Label.target_id, Label.key, Label.status)
    if kb_id is not None:
        stmt = stmt.where(Label.kb_id == kb_id)

    groups: dict[tuple[str, Any, str], dict[str, Any]] = {}
    for target_type, target_id, key, status, count in (await session.execute(stmt)).all():
        bucket = groups.setdefault(
            (target_type, target_id, key),
            {
                "target_type": target_type,
                "target_id": target_id,
                "key": key,
                "approved": 0,
                "rejected": 0,
                "pending": 0,
                "total": 0,
                "state": "consistent",
            },
        )
        if status in ("approved", "rejected", "pending"):
            bucket[status] += int(count)
        bucket["total"] += int(count)

    items = sorted(groups.values(), key=lambda g: (g["target_type"], g["key"], str(g["target_id"])))
    for item in items:
        kinds = sum(1 for k in ("approved", "rejected", "pending") if item[k] > 0)
        item["state"] = "consistent" if kinds <= 1 else "mixed"

    totals = {
        "groups": len(items),
        "labels": sum(item["total"] for item in items),
        "approved": sum(item["approved"] for item in items),
        "rejected": sum(item["rejected"] for item in items),
        "pending": sum(item["pending"] for item in items),
        "mixed": sum(1 for item in items if item["state"] == "mixed"),
        "conflicts": sum(1 for item in items if item["approved"] > 0 and item["rejected"] > 0),
    }
    return {"kb_id": kb_id, "totals": totals, "groups": items}
