"""Elasticsearch BM25 关键词引擎（CONTRACTS §4）。

每个知识库一个索引：`{ES_INDEX_PREFIX}-{kb_id}`。
- `content`：standard analyzer（兜底匹配）
- `search_tokens`：whitespace analyzer（上游 jieba 已分词，空格拼接）
- `document_id` / `chunk_id`：keyword

ES 未启动时 health 返回 ok=False，index/search 降级为空结果，不抛出未捕获异常。
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import re
from typing import Any

from pydantic import Field

from app.core.config import get_settings
from app.engines.base import Capability, Engine, EngineConfig, Health, Hit, IndexStats
from app.engines.registry import register_engine
from app.services.chunking import search_tokens

logger = logging.getLogger(__name__)

_CLIENTS: dict[str, Any] = {}

_MAPPINGS: dict[str, Any] = {
    "dynamic": False,
    "properties": {
        "chunk_id": {"type": "keyword"},
        "document_id": {"type": "keyword"},
        "content": {"type": "text", "analyzer": "standard"},
        "search_tokens": {"type": "text", "analyzer": "whitespace"},
        "metadata": {"type": "object", "enabled": False},
    },
}

_INVALID_NAME = re.compile(r"[^a-z0-9_\-]+")


class EsBm25Config(EngineConfig):
    """ES 引擎配置；缺省取 `ES_URL` / `ES_INDEX_PREFIX`。"""

    url: str | None = Field(default=None, description="Elasticsearch 地址")
    index_prefix: str | None = Field(default=None, description="索引前缀")
    timeout: float = Field(default=10.0, gt=0, description="请求超时（秒）")
    refresh: bool = Field(default=False, description="写入后是否强制 refresh")


def _field(chunk: Any, name: str, default: Any = None) -> Any:
    if isinstance(chunk, dict):
        return chunk.get(name, default)
    return getattr(chunk, name, default)


def _safe_index_name(raw: str) -> str:
    name = _INVALID_NAME.sub("-", raw.strip().lower())
    return name.strip("-_") or "kb"


def _client(url: str, timeout: float) -> Any:
    """按 url+超时复用 ES 客户端。

    优先 `AsyncElasticsearch`（原生异步）；但其 HTTP 层依赖 `aiohttp`，
    当前依赖清单里没有该包，故缺失时回退到同步客户端 + 线程桥接，
    保证引擎在现有依赖下仍可用。
    """
    key = f"{url}|{timeout}"
    client = _CLIENTS.get(key)
    if client is not None:
        return client

    try:
        from elasticsearch import AsyncElasticsearch

        client = AsyncElasticsearch(
            hosts=[url],
            request_timeout=timeout,
            max_retries=1,
            retry_on_timeout=False,
        )
    except (ImportError, ValueError) as exc:  # 缺少 aiohttp / 其他异步传输依赖
        logger.info("AsyncElasticsearch 不可用（%s），回退同步客户端", exc)
        from elasticsearch import Elasticsearch

        client = _AsyncBridge(
            Elasticsearch(
                hosts=[url],
                request_timeout=timeout,
                max_retries=1,
                retry_on_timeout=False,
            )
        )
    _apply_compat_shim(client, url, timeout)
    _CLIENTS[key] = client
    return client


def _client_major() -> int:
    try:
        from elasticsearch import __versionstr__

        return int(__versionstr__.split(".")[0])
    except Exception:  # noqa: BLE001  拿不到版本就当作同版本，不做额外处理
        return 0


def _server_major(url: str, timeout: float) -> int:
    """探测 ES 服务端主版本；探测失败返回 0。"""
    try:
        import httpx

        response = httpx.get(f"{url.rstrip('/')}/", timeout=min(timeout, 3.0))
        return int(str(response.json()["version"]["number"]).split(".")[0])
    except Exception:  # noqa: BLE001  ES 未启动/无权限时忽略
        return 0


def _apply_compat_shim(client: Any, url: str, timeout: float) -> None:
    """跨主版本兼容：客户端 9.x 的 Accept 头写死 `compatible-with=9`，
    连 8.x 服务端会 400 `media_type_header_exception`；这里把该值降级为服务端主版本。
    （compose 里是 elasticsearch:8.15.0，依赖解析到 9.x 客户端。）
    """
    server = _server_major(url, timeout)
    client_major = _client_major()
    if not server or not client_major or client_major <= server:
        return

    transport = getattr(client, "transport", None)
    if transport is None or not hasattr(transport, "perform_request"):
        return
    original = transport.perform_request
    bad = f"compatible-with={client_major}"
    good = f"compatible-with={server}"

    def rewrite(headers: Any) -> Any:
        if not headers:
            return headers
        return {
            key: value.replace(bad, good) if isinstance(value, str) and bad in value else value
            for key, value in headers.items()
        }

    if inspect.iscoroutinefunction(original):

        async def perform_request(method: str, target: str, **kwargs: Any) -> Any:
            kwargs["headers"] = rewrite(kwargs.get("headers"))
            return await original(method, target, **kwargs)

    else:

        def perform_request(method: str, target: str, **kwargs: Any) -> Any:
            kwargs["headers"] = rewrite(kwargs.get("headers"))
            return original(method, target, **kwargs)

    transport.perform_request = perform_request
    logger.info("es_bm25 客户端主版本 %s 对接服务端 %s，已降级 Accept 头", client_major, server)


class _AsyncBridge:
    """把同步 ES 客户端的方法桥接为协程，接口与 AsyncElasticsearch 对齐。"""

    def __init__(self, client: Any) -> None:
        self._client = client
        indices = getattr(client, "indices", None)
        if indices is not None:
            self.indices = _AsyncBridge(indices)

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._client, name)
        if not callable(attr):
            return attr

        async def call(*args: Any, **kwargs: Any) -> Any:
            return await asyncio.to_thread(attr, *args, **kwargs)

        return call


@register_engine("es_bm25")
class EsBm25Engine(Engine):
    capabilities = {Capability.KEYWORD, Capability.HYBRID}
    config_model = EsBm25Config

    def __init__(
        self,
        session: Any = None,
        url: str | None = None,
        index_prefix: str | None = None,
        timeout: float | None = None,
        **_: Any,
    ) -> None:
        # session 未使用，仅为与 pg_* 引擎统一注入方式
        self.session = session
        self._url = url
        self._index_prefix = index_prefix
        self._timeout = timeout

    # --- 配置解析 -------------------------------------------------------
    def _config(self, config: dict[str, Any] | None) -> EsBm25Config:
        settings = get_settings()
        merged: dict[str, Any] = {
            "url": self._url or settings.es_url,
            "index_prefix": self._index_prefix or settings.es_index_prefix,
        }
        if self._timeout is not None:
            merged["timeout"] = self._timeout
        for key, value in (config or {}).items():
            if key in EsBm25Config.model_fields and value not in (None, ""):
                merged[key] = value
        return EsBm25Config.model_validate(merged)

    def _index(self, kb_id: str, config: EsBm25Config) -> str:
        return f"{_safe_index_name(config.index_prefix or 'ragstudio')}-{_safe_index_name(kb_id)}"

    async def _ensure_index(self, client: Any, index: str) -> None:
        if await client.indices.exists(index=index):
            return
        try:
            await client.indices.create(index=index, mappings=_MAPPINGS)
            logger.info("es_bm25 创建索引 %s", index)
        except Exception as exc:  # 并发创建时忽略已存在
            if "resource_already_exists_exception" in str(exc):
                return
            raise

    # --- Engine 实现 ----------------------------------------------------
    async def index(
        self, kb_id: str, chunks: list[Any], config: dict[str, Any] | None = None
    ) -> IndexStats:
        cfg = self._config(config)
        chunks = [chunk for chunk in chunks if _field(chunk, "id") is not None]
        if not chunks:
            return IndexStats()

        try:
            client = _client(cfg.url or get_settings().es_url, cfg.timeout)
            index = self._index(kb_id, cfg)
            await self._ensure_index(client, index)

            operations: list[dict[str, Any]] = []
            for chunk in chunks:
                chunk_id = str(_field(chunk, "id"))
                content = str(_field(chunk, "content") or "")
                tokens = _field(chunk, "search_tokens") or search_tokens(content)
                # ORM 的 metadata 列映射在 `meta` 属性上；Base.metadata 是 MetaData，需排除
                metadata = _field(chunk, "meta")
                if not isinstance(metadata, dict):
                    metadata = _field(chunk, "metadata")
                if not isinstance(metadata, dict):
                    metadata = {}
                operations.append({"index": {"_index": index, "_id": chunk_id}})
                operations.append(
                    {
                        "chunk_id": chunk_id,
                        "document_id": str(_field(chunk, "document_id") or ""),
                        "content": content,
                        "search_tokens": tokens,
                        "metadata": metadata,
                    }
                )

            response = await client.bulk(operations=operations, refresh=cfg.refresh)
            indexed = 0
            errors = 0
            for item in response.get("items", []):
                result = item.get("index") or item.get("create") or {}
                status = int(result.get("status") or 0)
                if status >= 300 or result.get("error"):
                    errors += 1
                else:
                    indexed += 1
            if errors:
                logger.warning("es_bm25 索引 %s 有 %s 条写入失败", index, errors)
            return IndexStats(indexed=indexed, skipped=0, errors=errors)
        except Exception:  # ES 不可用时降级，健康检查负责暴露
            logger.warning("es_bm25 索引失败（ES 不可用？）", exc_info=True)
            return IndexStats(indexed=0, skipped=0, errors=len(chunks))

    async def search(
        self,
        kb_id: str,
        query: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> list[Hit]:
        if not query.strip():
            return []
        cfg = self._config(config)
        index = self._index(kb_id, cfg)

        multi_match: dict[str, Any] = {
            "query": query,
            "fields": ["search_tokens^3", "content"],
            "type": "best_fields",
            "operator": "or",
        }
        filters = filters or {}
        document_ids = filters.get("document_ids")
        if document_ids is None and filters.get("document_id"):
            document_ids = [filters["document_id"]]
        if document_ids:
            body: dict[str, Any] = {
                "bool": {
                    "must": [{"multi_match": multi_match}],
                    "filter": [{"terms": {"document_id": list(document_ids)}}],
                }
            }
        else:
            body = {"multi_match": multi_match}

        try:
            client = _client(cfg.url or get_settings().es_url, cfg.timeout)
            response = await client.search(
                index=index,
                query=body,
                size=max(1, min(int(top_k), 200)),
                allow_no_indices=True,
            )
        except Exception:  # ES 不可用时返回空结果
            logger.warning("es_bm25 检索失败（ES 不可用？）", exc_info=True)
            return []

        hits: list[Hit] = []
        for item in response.get("hits", {}).get("hits", []):
            source = item.get("_source") or {}
            content = str(source.get("content") or "")
            hits.append(
                Hit(
                    chunk_id=str(source.get("chunk_id") or item.get("_id") or ""),
                    document_id=str(source.get("document_id") or ""),
                    content=content,
                    score=float(item.get("_score") or 0.0),
                    metadata={**(source.get("metadata") or {}), "engine": "es_bm25"},
                )
            )
        return hits

    async def delete(self, kb_id: str, chunk_ids: list[str]) -> None:
        if not chunk_ids:
            return
        cfg = self._config(None)
        index = self._index(kb_id, cfg)
        ids = [str(item) for item in chunk_ids]
        try:
            client = _client(cfg.url or get_settings().es_url, cfg.timeout)
            await client.delete_by_query(
                index=index,
                query={
                    "bool": {
                        "should": [
                            {"terms": {"chunk_id": ids}},
                            {"terms": {"document_id": ids}},
                        ],
                        "minimum_should_match": 1,
                    }
                },
                conflicts="proceed",
                allow_no_indices=True,
            )
        except Exception:
            logger.warning("es_bm25 删除失败（ES 不可用？）", exc_info=True)

    async def health(self) -> Health:
        cfg = self._config(None)
        url = cfg.url or get_settings().es_url
        try:
            client = _client(url, cfg.timeout)
            ok = bool(await client.ping())
            if not ok:
                return Health(ok=False, message="elasticsearch ping failed", details={"url": url})
            info = await client.info()
            version = (info.get("version") or {}).get("number")
            return Health(
                ok=True,
                message=f"elasticsearch {version}",
                details={"url": url, "prefix": cfg.index_prefix, "version": version},
            )
        except Exception as exc:  # noqa: BLE001
            return Health(
                ok=False,
                message=f"{type(exc).__name__}: {exc}",
                details={"url": url},
            )
