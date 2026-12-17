"""查询改写（R366/R378）：LLM 生成 query 变体 + 多轮指代消解 + 可选 HyDE 假设文档。

设计要点：
- 任何失败（无 key / 超时 / 返回非 JSON / 空结果）都**回退到原 query**，绝不阻塞检索；
- 带 `history` 时先把追问改写为不依赖上下文的独立问题（`standalone`），
  原问题仍保留在 `queries[0]` 之外作为兜底；不带 history 行为与旧版一致；
- 进程内 LRU 缓存（key = model|query|hyde|history 摘要），自用单租户场景足够；
- 只依赖 `llm.chat_completion`，不改动其行为。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections import OrderedDict
from dataclasses import dataclass, field

from app.core.config import get_settings
from app.core.errors import AppError
from app.services.llm import chat_completion

logger = logging.getLogger(__name__)

MAX_VARIANTS = 3
MAX_QUERY_CHARS = 60
MAX_HYDE_CHARS = 240
_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)
_FENCE_HEAD = re.compile(r"^```[a-zA-Z0-9_-]*\s*")
_FENCE_TAIL = re.compile(r"\s*```\s*$")

_PROMPT = """你是检索查询改写器。根据用户问题生成用于知识库检索的查询。

要求：
{standalone_rule}1. 生成 {n} 条与原问题语义一致、措辞不同的简短查询；使用与原问题相同的语言（中文每条不超过 30 字，英文每条不超过 12 个词）；
2. 保留关键实体、单号/型号/引号内术语、数字与限定条件并原样保留，不要新增原问题没有的实体或条件；不要解释、不要编号、不要加引号；
3. 不要输出与原文重复的条目，也不要直接回答问题；
4. 只输出 JSON，不要任何多余文字：{json_shape}{hyde_hint}
{history_block}
当前用户问题：{query}"""

_HYDE_HINT = """
5. 另外用与原问题相同的语言写一句到一段（中文不超过 120 字 / 英文不超过 80 词）"知识库里可能出现的答案"作为假设文档，
   放在 JSON 的 hyde 字段，用陈述句，不要提到"假设"：{{"queries": [...], "hyde": "..."}}"""

_STANDALONE_RULE = """0. 先结合最近对话，把当前问题改写成一个不依赖上下文、可独立检索的问题
   （消解"它/这个/那第二条/上面说的"等代词与省略），放入 JSON 的 standalone 字段；
   若当前问题本身已经独立，standalone 与原问题保持一致；
"""

_STANDALONE_JSON_HINT = '（JSON 增加 "standalone" 字段）'


@dataclass(slots=True)
class RewriteResult:
    """改写结果；`queries` 首位是可直接用于检索的查询（有 standalone 时为它）。"""

    queries: list[str]
    variants: list[str] = field(default_factory=list)
    hyde: str | None = None
    standalone: str | None = None
    source: str = "fallback"  # llm | cache | fallback
    error: str | None = None


_CACHE: OrderedDict[tuple[str, str, bool, str], RewriteResult] = OrderedDict()


def normalize_history(history: list[dict[str, str]] | None) -> list[tuple[str, str]]:
    """只保留最近 N 条 user/assistant，清洗并截断；无有效历史返回空列表。"""
    if not history:
        return []
    settings = get_settings()
    max_messages = max(0, int(getattr(settings, "query_rewrite_history_messages", 6)))
    max_chars = max(1, int(getattr(settings, "query_rewrite_history_chars", 300)))
    if max_messages == 0:
        return []
    cleaned: list[tuple[str, str]] = []
    for item in history:
        if isinstance(item, dict):
            role = str(item.get("role") or "").strip().lower()
            content = _clean(str(item.get("content") or ""))
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            # 兼容已归一化的 (role, content)，保证 normalize_history 幂等
            role = str(item[0] or "").strip().lower()
            content = _clean(str(item[1] or ""))
        else:
            continue
        if role not in ("user", "assistant") or not content:
            continue
        cleaned.append((role, content[:max_chars]))
    return cleaned[-max_messages:]


def _history_block(history: list[tuple[str, str]]) -> str:
    if not history:
        return ""
    lines = ["最近对话："]
    for role, content in history:
        label = "用户" if role == "user" else "助手"
        lines.append(f"{label}：{content}")
    return "\n".join(lines) + "\n"


def _history_signature(history: list[tuple[str, str]]) -> str:
    if not history:
        return ""
    raw = "\x1f".join(f"{role}:{content}" for role, content in history)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _cache_key(
    model: str, query: str, want_hyde: bool, history_sig: str
) -> tuple[str, str, bool, str]:
    return (model or "", query.strip(), want_hyde, history_sig)


def _cache_get(key: tuple[str, str, bool, str]) -> RewriteResult | None:
    cached = _CACHE.get(key)
    if cached is None:
        return None
    _CACHE.move_to_end(key)
    return cached


def _cache_put(key: tuple[str, str, bool, str], value: RewriteResult) -> None:
    _CACHE[key] = value
    _CACHE.move_to_end(key)
    limit = max(1, int(getattr(get_settings(), "query_rewrite_cache_size", 256)))
    while len(_CACHE) > limit:
        _CACHE.popitem(last=False)


def clear_cache() -> None:
    """清空缓存（测试/调试用）。"""
    _CACHE.clear()


def _clean(text: str) -> str:
    return " ".join(text.strip().split())


def _parse_json(text: str) -> dict | None:
    """从 LLM 输出里抠出 JSON 对象；容忍 ``` 围栏、单引号、中文逗号、尾逗号。"""
    cleaned = _FENCE_HEAD.sub("", text.strip())
    cleaned = _FENCE_TAIL.sub("", cleaned)
    match = _JSON_BLOCK.search(cleaned)
    if match is None:
        return None
    candidates = [match.group(0)]
    loose = match.group(0).replace("'", '"').replace("，", ",")
    loose = re.sub(r",\s*([}\]])", r"\1", loose)
    candidates.append(loose)
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict):
            return data
    return None


def _parse_payload(
    text: str, original: str, *, with_standalone: bool = False
) -> tuple[list[str], str | None, str | None]:
    data = _parse_json(text)
    if data is None:
        # 兜底：从文本里捞带引号的短句，仍比直接用原文好
        quoted = re.findall(r"[\"“]([^\"”\n]{2,40})[\"”]", text)
        return _dedupe(quoted, original), None, None

    raw_queries = data.get("queries") or data.get("query_variants") or data.get("variants") or []
    if isinstance(raw_queries, str):
        raw_queries = [raw_queries]
    queries: list[str] = []
    if isinstance(raw_queries, list):
        for item in raw_queries:
            if isinstance(item, str):
                queries.append(item)
            elif isinstance(item, dict):
                for key in ("query", "text", "q"):
                    if isinstance(item.get(key), str):
                        queries.append(item[key])
                        break

    hyde = data.get("hyde") or data.get("hypothetical_document") or data.get("hypothesis")
    hyde_text = (
        _clean(str(hyde))[:MAX_HYDE_CHARS]
        if isinstance(hyde, str) and hyde.strip()
        else None
    )

    standalone: str | None = None
    if with_standalone:
        raw_standalone = (
            data.get("standalone")
            or data.get("standalone_query")
            or data.get("resolved_query")
            or data.get("rewritten_question")
        )
        if isinstance(raw_standalone, str) and raw_standalone.strip():
            candidate = _clean(raw_standalone)[:MAX_QUERY_CHARS]
            if len(candidate) >= 2 and candidate.lower() != _clean(original).lower():
                standalone = candidate

    exclude = standalone or original
    return _dedupe(queries, exclude), hyde_text, standalone


def _dedupe(candidates: list[str], original: str) -> list[str]:
    """清洗 + 去重（含与原文重复）+ 截断，最多 MAX_VARIANTS 条。"""
    original_key = _clean(original).lower()
    seen = {original_key}
    variants: list[str] = []
    for candidate in candidates:
        text = _clean(str(candidate))[:MAX_QUERY_CHARS]
        key = text.lower()
        if len(text) < 2 or key in seen:
            continue
        seen.add(key)
        variants.append(text)
        if len(variants) >= MAX_VARIANTS:
            break
    return variants


def _fallback(query: str, error: str | None = None) -> RewriteResult:
    return RewriteResult(
        queries=[query],
        variants=[],
        hyde=None,
        standalone=None,
        source="fallback",
        error=error,
    )


def _heuristic_standalone(query: str, turns: list[tuple[str, str]]) -> str | None:
    """LLM 不可用时的多轮兜底：把最近一条用户问题拼到当前问题前，保留上下文词面。"""
    last_user = next((content for role, content in reversed(turns) if role == "user"), None)
    if not last_user:
        return None
    combined = _clean(f"{last_user} {query}")[: MAX_QUERY_CHARS * 2]
    return combined if combined.lower() != _clean(query).lower() else None


def _fallback_with_history(
    query: str, turns: list[tuple[str, str]], error: str | None = None
) -> RewriteResult:
    """改写失败时的多轮回退：有历史则给出确定性的合并查询，否则退回原 query。"""
    standalone = _heuristic_standalone(query, turns)
    if standalone:
        return RewriteResult(
            queries=[standalone, query],
            variants=[query],
            hyde=None,
            standalone=standalone,
            source="fallback",
            error=error,
        )
    return _fallback(query, error)


async def _call_llm(
    query: str, want_hyde: bool, history: list[tuple[str, str]] | None = None
) -> str:
    settings = get_settings()
    history = history or []
    with_standalone = bool(history)
    prompt = _PROMPT.format(
        n=MAX_VARIANTS,
        query=query,
        standalone_rule=_STANDALONE_RULE if with_standalone else "",
        json_shape=(
            '{"standalone": "独立问题", "queries": ["查询1", "查询2"]}'
            if with_standalone
            else '{"queries": ["查询1", "查询2"]}'
        ),
        hyde_hint=_HYDE_HINT if want_hyde else "",
        history_block=_history_block(history),
    )
    return await chat_completion(
        [
            {"role": "system", "content": "你是严谨的检索查询改写器，只输出合法 JSON。"},
            {"role": "user", "content": prompt},
        ],
        model=settings.query_rewrite_model or None,
    )


async def rewrite_query(
    query: str,
    *,
    want_hyde: bool = False,
    history: list[dict[str, str]] | None = None,
    use_cache: bool = True,
) -> RewriteResult:
    """生成 query 变体（+ 可选多轮指代消解 + 可选 HyDE）。永不抛错：失败回退原 query。"""
    original = _clean(query)
    if not original:
        return _fallback(query)

    turns = normalize_history(history)
    history_sig = _history_signature(turns)
    settings = get_settings()
    model = settings.query_rewrite_model or settings.llm_model
    key = _cache_key(model, original, want_hyde, history_sig)
    if use_cache:
        cached = _cache_get(key)
        if cached is not None:
            if cached.source != "fallback":
                return RewriteResult(
                    queries=list(cached.queries),
                    variants=list(cached.variants),
                    hyde=cached.hyde,
                    standalone=cached.standalone,
                    source="cache",
                    error=cached.error,
                )
            return cached

    if not settings.llm_api_key and settings.llm_provider.lower() != "ollama":
        result = _fallback_with_history(original, turns, "no api key")
        _cache_put(key, result)
        return result

    timeout = float(getattr(settings, "query_rewrite_timeout_s", 12.0))
    try:
        raw = await asyncio.wait_for(
            _call_llm(original, want_hyde, turns), timeout=timeout
        )
        variants, hyde, standalone = _parse_payload(
            raw, original, with_standalone=bool(turns)
        )
    except TimeoutError:
        logger.info("query rewrite 超时（%.1fs），回退原 query", timeout)
        return _fallback_with_history(original, turns, "timeout")
    except AppError as exc:
        logger.info("query rewrite 失败（%s），回退原 query", exc.code)
        return _fallback_with_history(original, turns, exc.code)
    except Exception as exc:  # noqa: BLE001  改写是增强项，任何异常都不阻塞检索
        logger.warning("query rewrite 异常，回退原 query: %s", exc)
        return _fallback_with_history(original, turns, type(exc).__name__)

    if not variants and not hyde and not standalone:
        result = _fallback_with_history(original, turns, "empty")
        _cache_put(key, result)
        return result

    first = standalone or original
    result = RewriteResult(
        queries=[first, *variants],
        variants=variants,
        hyde=hyde if want_hyde else None,
        standalone=standalone,
        source="llm",
    )
    _cache_put(key, result)
    return result
