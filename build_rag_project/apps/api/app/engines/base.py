"""可插拔 RAG 引擎接口（CONTRACTS §4）。

新增引擎：继承 Engine，`@register_engine("name")` 注册即可；
业务层只依赖 `Engine` 与 `Hit`，不依赖具体实现。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel


class Capability(StrEnum):
    KEYWORD = "keyword"
    VECTOR = "vector"
    HYBRID = "hybrid"
    TREE = "tree"
    GRAPH = "graph"
    RERANK = "rerank"


@dataclass(slots=True)
class Hit:
    chunk_id: str
    document_id: str
    content: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class IndexStats:
    indexed: int = 0
    skipped: int = 0
    errors: int = 0


@dataclass(slots=True)
class Health:
    ok: bool
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


class EngineConfig(BaseModel):
    """引擎配置基类；各实现自行扩展。"""


class Engine(ABC):
    name: str = "base"
    capabilities: set[Capability] = set()
    config_model: type[BaseModel] = EngineConfig

    @abstractmethod
    async def index(
        self, kb_id: str, chunks: list[Any], config: dict[str, Any] | None = None
    ) -> IndexStats:
        """把 chunk 写入该引擎的索引。chunk 至少包含 id/document_id/content/metadata。"""

    @abstractmethod
    async def search(
        self,
        kb_id: str,
        query: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> list[Hit]:
        """返回按 score 倒序的命中。"""

    @abstractmethod
    async def delete(self, kb_id: str, chunk_ids: list[str]) -> None:
        """从索引删除 chunk。"""

    @abstractmethod
    async def health(self) -> Health:
        """健康检查。"""
