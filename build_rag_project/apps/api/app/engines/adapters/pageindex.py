"""PageIndex 树索引引擎（R360，CONTRACTS §4 `pageindex`）。

索引：按 `chunk.heading + document_id` 聚合两级树，落盘 `data/pageindex/<kb_id>.json`
（见 `app.services.tree_index`）；正文留在 Postgres，树里只有骨架 + 摘要。

检索：
1. `use_llm=true` 且 LLM 可用 → 把节点（id / 标题 / 摘要）交给 LLM 选 1-3 个节点（JSON），
   取节点 `chunk_ids` 回表；
2. 关闭 LLM / 无 key / 超时 / 解析失败 → 用 query 词项与节点 title+summary 词面匹配打分；
3. 没有树或节点命中全是脏 chunk → `LIKE` 粗筛兜底（分数压低，只作为弱命中）。

降级只体现在 `Hit.metadata["nav"]`（llm / lexical / like）与 `nav_error`，不抛错。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from typing import Any

from pydantic import Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.engines.base import Capability, Engine, EngineConfig, Health, Hit, IndexStats
from app.engines.registry import register_engine
from app.services import tree_index
from app.services.llm import chat_completion

logger = logging.getLogger(__name__)

MAX_TOP_K = 50
_PROMPT = """你是树索引的节点路由器。下面是知识库的节点树（每个节点有 id、路径与摘要）。

用户问题：{query}

请从给定节点中选出最可能直接回答该问题的 1-{n} 个节点，按相关度从高到低排序。
要求：
1. 只能使用下面列出的 id，不要编造；
2. 优先选具体小节，而不是整篇文档；
3. 只输出 JSON，不要任何解释：{{"node_ids": ["<id1>"]}}

节点列表：
{listing}"""

_FENCE = re.compile(r"^```[a-zA-Z0-9_-]*\s*|\s*```$")
_JSON_OBJ = re.compile(r"\{.*\}", re.DOTALL)
_JSON_ARR = re.compile(r"\[.*\]", re.DOTALL)
_QUOTED = re.compile(r"[\"“]([^\"”\n]{1,80})[\"”]")

_NODE_KEYS = ("node_ids", "nodes", "ids", "selected", "selected_nodes")
_ID_KEYS = ("id", "node_id", "node")


class PageIndexConfig(EngineConfig):
    """pageindex 引擎配置。"""

    use_llm: bool = Field(default=True, description="是否用 LLM 做节点导航；关闭则走词面匹配")
    llm_timeout: float = Field(default=12.0, gt=0, le=60, description="LLM 导航超时（秒）")
    max_nodes: int = Field(default=3, ge=1, le=3, description="LLM 最多选择的节点数")
    max_prompt_nodes: int = Field(
        default=40, ge=5, le=200, description="提示词里的候选节点上限（按词面分预筛）"
    )
    prompt_summary_chars: int = Field(
        default=120, ge=40, le=400, description="候选节点摘要截断长度"
    )
    model: str | None = Field(default=None, description="节点导航模型；空 = llm_model")
    data_dir: str | None = Field(
        default=None, description="树文件目录；空 = <UPLOAD_DIR>/../pageindex"
    )


def _field(chunk: Any, name: str, default: Any = None) -> Any:
    if isinstance(chunk, dict):
        return chunk.get(name, default)
    return getattr(chunk, name, default)


def _as_uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _doc_filter(filters: dict[str, Any] | None) -> set[str]:
    filters = filters or {}
    docs = filters.get("document_ids")
    if docs is None and filters.get("document_id"):
        docs = [filters["document_id"]]
    return {str(item) for item in docs} if docs else set()


def _llm_ready() -> bool:
    settings = get_settings()
    if settings.llm_api_key:
        return True
    return settings.llm_provider.lower() == "ollama"


def _flatten_ids(data: Any) -> list[str]:
    if isinstance(data, dict):
        for key in _NODE_KEYS:
            if key in data:
                return _flatten_ids(data[key])
        return [value for value in data.values() if isinstance(value, str)]
    if isinstance(data, list):
        out: list[str] = []
        for item in data:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for key in _ID_KEYS:
                    if isinstance(item.get(key), str):
                        out.append(item[key])
                        break
        return out
    if isinstance(data, str):
        return [data]
    return []


def _parse_node_ids(raw: str, allowed: set[str], limit: int) -> list[str]:
    """从 LLM 输出里抠节点 id；容忍 ``` 围栏、数组/对象、单引号与中文标点。"""
    cleaned = _FENCE.sub("", (raw or "").strip())
    candidates: list[str] = []
    for pattern in (_JSON_OBJ, _JSON_ARR):
        match = pattern.search(cleaned)
        if match is None:
            continue
        block = match.group(0)
        for variant in (block, block.replace("'", '"').replace("，", ",")):
            try:
                data = json.loads(variant)
            except (json.JSONDecodeError, TypeError):
                continue
            candidates = _flatten_ids(data)
            break
        if candidates:
            break
    if not candidates:
        candidates = _QUOTED.findall(cleaned)

    picked: list[str] = []
    for item in candidates:
        if item in allowed and item not in picked:
            picked.append(item)
    return picked[:limit]


@register_engine("pageindex")
class PageIndexEngine(Engine):
    capabilities = {Capability.TREE}
    config_model = PageIndexConfig

    def __init__(self, session: AsyncSession | None = None, **_: Any) -> None:
        self.session = session

    # --- 配置 -----------------------------------------------------------
    def _config(self, config: dict[str, Any] | None) -> PageIndexConfig:
        return PageIndexConfig.model_validate(config or {})

    # --- DB 辅助 --------------------------------------------------------
    async def _load_kb_chunks(self, kb_id: str) -> list[dict[str, Any]]:
        if self.session is None:
            return []
        rows = (
            await self.session.execute(
                text(
                    "SELECT id, document_id, ordinal, heading, content FROM chunk WHERE kb_id = :kb"
                ),
                {"kb": kb_id},
            )
        ).all()
        return [
            {
                "id": str(row.id),
                "document_id": str(row.document_id),
                "ordinal": int(row.ordinal or 0),
                "heading": row.heading,
                "content": row.content or "",
            }
            for row in rows
        ]

    async def _load_titles(self, kb_id: str) -> dict[str, str]:
        if self.session is None:
            return {}
        rows = (
            await self.session.execute(
                text("SELECT id, filename FROM document WHERE kb_id = :kb"), {"kb": kb_id}
            )
        ).all()
        return {str(row.id): str(row.filename or "") for row in rows}

    async def _fetch(self, chunk_ids: list[str]) -> dict[str, dict[str, Any]]:
        if self.session is None:
            return {}
        ids = [item for item in (_as_uuid(value) for value in chunk_ids) if item]
        if not ids:
            return {}
        rows = (
            await self.session.execute(
                text("SELECT id, document_id, content FROM chunk WHERE id = ANY(:ids)"),
                {"ids": ids},
            )
        ).all()
        return {
            str(row.id): {"document_id": str(row.document_id), "content": row.content or ""}
            for row in rows
        }

    @staticmethod
    def _as_row(chunk: Any) -> dict[str, Any] | None:
        chunk_id = str(_field(chunk, "id") or "")
        document_id = str(_field(chunk, "document_id") or "")
        content = str(_field(chunk, "content") or "")
        if not chunk_id or not document_id or not content.strip():
            return None
        return {
            "id": chunk_id,
            "document_id": document_id,
            "ordinal": int(_field(chunk, "ordinal") or 0),
            "heading": _field(chunk, "heading"),
            "content": content,
        }

    def _merge_rows(self, rows: list[dict[str, Any]], chunks: list[Any]) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {row["id"]: row for row in rows}
        for chunk in chunks:
            row = self._as_row(chunk)
            if row is not None:
                merged[row["id"]] = row
        return list(merged.values())

    # --- Engine 实现 ----------------------------------------------------
    async def index(
        self, kb_id: str, chunks: list[Any], config: dict[str, Any] | None = None
    ) -> IndexStats:
        cfg = self._config(config)
        stats = IndexStats()
        try:
            rows = await self._load_kb_chunks(kb_id)
            items = self._merge_rows(rows, chunks)
            if not items:
                return stats
            titles = await self._load_titles(kb_id)
            tree = tree_index.build_tree(
                kb_id,
                items,
                titles,
                existing=tree_index.load_tree(kb_id, cfg.data_dir),
                prune=bool(rows),  # 有 DB 快照时才敢丢弃快照外的文档节点
            )
            tree_index.save_tree(kb_id, tree, cfg.data_dir)
        except Exception:  # noqa: BLE001  索引失败只记错误，不打断切片/其它引擎
            logger.warning("pageindex 建树失败", exc_info=True)
            stats.errors = max(1, len(chunks))
            return stats
        stats.indexed = len(items)
        stats.skipped = max(0, len(chunks) - sum(1 for c in chunks if self._as_row(c)))
        return stats

    async def search(
        self,
        kb_id: str,
        query: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> list[Hit]:
        cfg = self._config(config)
        query = (query or "").strip()
        if not query:
            return []
        top_k = max(1, min(int(top_k), MAX_TOP_K))
        terms = tree_index.query_terms(query)

        tree = tree_index.load_tree(kb_id, cfg.data_dir)
        if tree is not None:
            node_ids, nav, error = await self._route(query, tree, terms, cfg)
            if node_ids:
                pairs = tree_index.collect_chunks(tree, node_ids)
                hits = await self._hits_from_nodes(
                    pairs, node_ids, nav, error, terms, top_k, filters
                )
                if hits:
                    return hits
            reason = "no_node" if not node_ids else "stale_nodes"
        else:
            reason = "no_tree"

        # 兜底：树缺失 / 节点全空 / 节点里的 chunk 已不在库
        return await self._like_hits(kb_id, query, terms, top_k, filters, reason)

    async def delete(self, kb_id: str, chunk_ids: list[str]) -> None:
        if not chunk_ids:
            return
        try:
            tree_index.remove_chunks(kb_id, [str(item) for item in chunk_ids])
        except Exception:  # noqa: BLE001  清理失败不影响主流程，检索侧会跳过脏 chunk
            logger.warning("pageindex 删除节点失败", exc_info=True)

    async def health(self) -> Health:
        cfg = self._config(None)
        root = tree_index.data_root(cfg.data_dir)
        try:
            root.mkdir(parents=True, exist_ok=True)
            probe = root / ".health"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            trees = sorted(path.name for path in root.glob("*.json"))
            return Health(
                ok=True,
                message=f"{len(trees)} tree file(s)",
                details={"root": str(root), "trees": trees[:20]},
            )
        except Exception as exc:  # noqa: BLE001
            return Health(
                ok=False,
                message=f"{type(exc).__name__}: {exc}",
                details={"root": str(root)},
            )

    # --- 节点路由 -------------------------------------------------------
    async def _route(
        self,
        query: str,
        tree: dict[str, Any],
        terms: list[str],
        cfg: PageIndexConfig,
    ) -> tuple[list[str], str, str | None]:
        """返回 (节点 id 列表, nav 来源, 失败原因)。"""
        limit = max(1, min(int(cfg.max_nodes), 3))
        if cfg.use_llm:
            nodes = tree_index.describe_nodes(tree, terms, limit=cfg.max_prompt_nodes)
            if nodes:
                picked, error = await self._navigate_llm(query, nodes, cfg)
                if picked:
                    return picked, "llm", None
            else:
                error = "empty_tree"
        else:
            error = "llm_off"

        fallback = tree_index.nav_lexical(tree, query, limit=limit)
        return [str(item["id"]) for item in fallback], "lexical", error

    async def _navigate_llm(
        self, query: str, nodes: list[dict[str, Any]], cfg: PageIndexConfig
    ) -> tuple[list[str] | None, str | None]:
        if not _llm_ready():
            return None, "no_llm_key"
        limit = max(1, min(int(cfg.max_nodes), 3))
        listing = "\n".join(
            f"- id: {node['id']} | 路径: {' > '.join(node['path'])} | "
            f"切片数: {node['chunks']} | 摘要: {node['summary'][: cfg.prompt_summary_chars]}"
            for node in nodes
        )
        prompt = _PROMPT.format(query=query, n=limit, listing=listing)
        try:
            raw = await asyncio.wait_for(
                chat_completion(
                    [
                        {
                            "role": "system",
                            "content": "你是严谨的树索引节点路由器，只输出合法 JSON。",
                        },
                        {"role": "user", "content": prompt},
                    ],
                    model=cfg.model or None,
                ),
                timeout=float(cfg.llm_timeout),
            )
        except TimeoutError:
            logger.info("pageindex LLM 导航超时（%.1fs），回退词面匹配", cfg.llm_timeout)
            return None, "timeout"
        except AppError as exc:
            logger.info("pageindex LLM 导航失败（%s），回退词面匹配", exc.code)
            return None, exc.code
        except Exception as exc:  # noqa: BLE001  导航是增强项，任何异常都不阻塞检索
            logger.warning("pageindex LLM 导航异常，回退词面匹配: %s", exc)
            return None, type(exc).__name__

        allowed = {str(node["id"]) for node in nodes}
        picked = _parse_node_ids(raw, allowed, limit)
        if not picked:
            logger.info("pageindex LLM 返回无法解析的节点 id，回退词面匹配")
            return None, "no_valid_node"
        return picked, None

    # --- 命中组装 -------------------------------------------------------
    async def _hits_from_nodes(
        self,
        pairs: list[tuple[str, list[str], str]],
        node_ids: list[str],
        nav: str,
        error: str | None,
        terms: list[str],
        top_k: int,
        filters: dict[str, Any] | None,
    ) -> list[Hit]:
        if not pairs:
            return []
        docs = _doc_filter(filters)
        fetched = await self._fetch([chunk_id for chunk_id, _, _ in pairs])
        if not fetched:
            return []

        rank = {str(node_id): index for index, node_id in enumerate(node_ids)}
        best: dict[str, dict[str, Any]] = {}
        for chunk_id, path, node_id in pairs:
            row = fetched.get(chunk_id)
            if row is None:
                continue
            if docs and row["document_id"] not in docs:
                continue
            # 节点排序越靠前权重越高；再加正文词面覆盖做细排
            weight = max(0.4, 1.0 - 0.2 * rank.get(str(node_id), 0))
            cover = tree_index.coverage(terms, row["content"])
            score = round(min(1.0, weight * (0.55 + 0.45 * cover)), 4)
            previous = best.get(chunk_id)
            if previous is None or previous["score"] < score:
                best[chunk_id] = {
                    "chunk_id": chunk_id,
                    "document_id": row["document_id"],
                    "content": row["content"],
                    "score": score,
                    "path": path,
                }

        ordered = sorted(
            best.values(), key=lambda item: (-item["score"], item["path"], item["chunk_id"])
        )
        hits: list[Hit] = []
        for item in ordered[:top_k]:
            metadata: dict[str, Any] = {
                "engine": "pageindex",
                "path": item["path"],
                "nav": nav,
                "node_ids": node_ids[:3],
            }
            if error:
                metadata["nav_error"] = error
            hits.append(
                Hit(
                    chunk_id=item["chunk_id"],
                    document_id=item["document_id"],
                    content=item["content"],
                    score=item["score"],
                    metadata=metadata,
                )
            )
        return hits

    async def _like_hits(
        self,
        kb_id: str,
        query: str,
        terms: list[str],
        top_k: int,
        filters: dict[str, Any] | None,
        reason: str,
    ) -> list[Hit]:
        """树不可用时的关键词粗筛（分数刻意压低，避免伪装成强命中）。"""
        if self.session is None:
            return []
        probes = [term for term in (terms or []) if len(term) >= 2][:6]
        if not probes:
            probes = [query] if query else []
        probes = [probe for probe in probes if probe]
        if not probes:
            return []

        params: dict[str, Any] = {f"p{index}": f"%{probe}%" for index, probe in enumerate(probes)}
        clauses = " OR ".join(f"content ILIKE :p{index}" for index in range(len(probes)))
        sql = f"SELECT id, document_id, content FROM chunk WHERE kb_id = :kb AND ({clauses})"
        docs = [item for item in (_as_uuid(value) for value in _doc_filter(filters)) if item]
        if docs:
            sql += " AND document_id = ANY(:docs)"
            params["docs"] = docs
        sql += " LIMIT :k"
        params.update({"kb": kb_id, "k": max(top_k * 3, top_k)})

        rows = (await self.session.execute(text(sql), params)).all()
        hits = [
            Hit(
                chunk_id=str(row.id),
                document_id=str(row.document_id),
                content=row.content or "",
                score=round(max(0.05, 0.5 * tree_index.coverage(terms, row.content or "")), 4),
                metadata={
                    "engine": "pageindex",
                    "path": [],
                    "nav": "like",
                    "fallback": reason,
                },
            )
            for row in rows
        ]
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits[:top_k]
