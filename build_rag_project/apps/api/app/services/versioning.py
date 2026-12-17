"""文档版本链 / 内容去重（R363）。

链结构：同 KB 同 filename 重新上传时生成新 document，
`version = 上一版 + 1`、`parent_id = 上一版 id`，旧版 `is_latest = false`。
所有"只有最新版才该被检索/评测命中"的语义由"旧版 chunk 在换版时被物理删除"保证，
因此不需要在 engines/ 里 JOIN document 过滤。
"""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document


def content_hash(text: str) -> str:
    """cleaned text 的 sha256（与上传时文件字节的 sha256 不同）。"""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


async def latest_by_filename(
    session: AsyncSession, kb_id: uuid.UUID, filename: str, *, exclude_id: uuid.UUID | None = None
) -> Document | None:
    """同 KB 同文件名的当前最新版（只看 is_latest，避免把已被改名的旧链续上）。"""
    stmt = (
        select(Document)
        .where(
            Document.kb_id == kb_id,
            Document.filename == filename,
            Document.is_latest.is_(True),
        )
        .order_by(Document.version.desc(), Document.created_at.desc())
        .limit(1)
    )
    if exclude_id is not None:
        stmt = stmt.where(Document.id != exclude_id)
    return await session.scalar(stmt)


async def previous_version(session: AsyncSession, document: Document) -> Document | None:
    """本版本的上一版（parent_id 指向的文档）。"""
    if document.parent_id is None:
        return None
    return await session.get(Document, document.parent_id)


async def previous_by_filename(session: AsyncSession, document: Document) -> Document | None:
    """兜底：老数据（上传时还没有版本概念）没有 parent_id 时按文件名+版本号找上一版。"""
    parent = await previous_version(session, document)
    if parent is not None:
        return parent
    if document.version <= 1:
        return None
    return await session.scalar(
        select(Document)
        .where(
            Document.kb_id == document.kb_id,
            Document.filename == document.filename,
            Document.version < document.version,
        )
        .order_by(Document.version.desc())
        .limit(1)
    )


async def _root_id(session: AsyncSession, document: Document) -> uuid.UUID:
    """沿 parent_id 走到链首。"""
    current = document
    seen = {current.id}
    while current.parent_id is not None and current.parent_id not in seen:
        parent = await session.get(Document, current.parent_id)
        if parent is None:
            break
        seen.add(parent.id)
        current = parent
    return current.id


async def chain_documents(session: AsyncSession, document: Document) -> list[Document]:
    """同一条版本链上的全部文档（递归 CTE 取根的子树），按 version desc。"""
    root = await _root_id(session, document)
    tree = (
        select(Document.id)
        .where(Document.id == root)
        .cte("document_chain", recursive=True)
    )
    tree = tree.union_all(select(Document.id).where(Document.parent_id == tree.c.id))
    return list(
        (
            await session.scalars(
                select(Document)
                .where(Document.id.in_(select(tree.c.id)))
                .order_by(Document.version.desc(), Document.created_at.desc())
            )
        ).all()
    )


async def superseded_documents(session: AsyncSession, document: Document) -> list[Document]:
    """本版本的旧版本（version 更小），其 chunk 在换版完成后应被清理。"""
    chain = await chain_documents(session, document)
    return [item for item in chain if item.version < document.version and item.id != document.id]


async def chunk_ids_of(session: AsyncSession, document_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if not document_ids:
        return []
    return list(
        (
            await session.scalars(
                select(Chunk.id).where(Chunk.document_id.in_(document_ids))
            )
        ).all()
    )


async def chunk_count(session: AsyncSession, document_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.document_id == document_id)
        )
        or 0
    )


async def mark_superseded(session: AsyncSession, previous: Document) -> None:
    """把上一版标记为非最新（不在此提交事务）。"""
    previous.is_latest = False
