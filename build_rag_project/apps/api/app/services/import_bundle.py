"""导入本地 `ragctl local export` 生成的 bundle。

bundle 结构：
    manifest.json
    sources/<sha>.<ext>
    documents.jsonl
    chunks.jsonl
    labels.jsonl

服务端按 filename + sha256 去重/版本化，写入 Document/Chunk/Label，
再按目标 KB 已启用的引擎建索引。
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.engines.base import Capability
from app.engines import get_engine
from app.models import Chunk, Document, EngineConfig, KB, Label
from app.services.chunking import search_tokens, token_count
from app.services.storage import write_stream
from app.services.versioning import content_hash, latest_by_filename


def _safe_name(raw: str) -> str | None:
    name = raw.replace("\\", "/").strip()
    while name.startswith("./"):
        name = name[2:]
    if not name or name.startswith("/"):
        return None
    parts = PurePosixPath(name).parts
    if any(part in ("", ".", "..") for part in parts):
        return None
    return "/".join(parts)


def _read_jsonl(archive: zipfile.ZipFile, name: str) -> list[dict[str, Any]]:
    try:
        raw = archive.read(name)
    except KeyError:
        return []
    rows = []
    for line in raw.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _read_manifest(archive: zipfile.ZipFile) -> dict[str, Any]:
    try:
        data = json.loads(archive.read("manifest.json"))
    except KeyError as exc:
        raise AppError("VALIDATION_ERROR", "bundle 缺少 manifest.json", status_code=400) from exc
    except json.JSONDecodeError as exc:
        raise AppError("VALIDATION_ERROR", "manifest.json 不是合法 JSON", status_code=400) from exc
    if not isinstance(data, dict):
        raise AppError("VALIDATION_ERROR", "manifest.json 必须是对象", status_code=400)
    if str(data.get("schema_version")) != "1":
        raise AppError(
            "VALIDATION_ERROR",
            f"不支持的 bundle schema_version: {data.get('schema_version')}",
            status_code=400,
        )
    return data


async def _index_chunks(
    session: AsyncSession,
    kb_id: uuid.UUID,
    chunks: list[Chunk],
    *,
    embeddings_ready: bool,
) -> dict[str, Any]:
    configs = list(
        (
            await session.scalars(
                select(EngineConfig).where(
                    EngineConfig.kb_id == kb_id, EngineConfig.enabled.is_(True)
                )
            )
        ).all()
    )
    indexed: dict[str, Any] = {}
    for config in configs:
        try:
            engine = get_engine(config.engine, session=session)
            capabilities = set(getattr(engine, "capabilities", set()))
            payload = chunks
            if Capability.VECTOR in capabilities and embeddings_ready:
                indexed[config.engine] = {"indexed": 0, "skipped": len(chunks)}
                continue
            stats = await engine.index(str(kb_id), payload, config.config)
            indexed[config.engine] = {
                "indexed": stats.indexed,
                "skipped": stats.skipped,
                "errors": stats.errors,
            }
        except Exception as exc:  # noqa: BLE001
            indexed[config.engine] = {"error": f"{type(exc).__name__}: {exc}"}
    return indexed


async def import_bundle(
    session: AsyncSession,
    kb_id: uuid.UUID,
    zip_path: Path,
    *,
    dry_run: bool = False,
    prune: bool = False,
    with_embeddings: bool = False,
) -> dict[str, Any]:
    kb = await session.get(KB, kb_id)
    if kb is None:
        raise AppError("NOT_FOUND", "knowledge base not found", status_code=404)
    settings = get_settings()

    with zipfile.ZipFile(zip_path) as archive:
        manifest = _read_manifest(archive)
        documents = _read_jsonl(archive, "documents.jsonl")
        chunks_by_path: dict[str, list[dict[str, Any]]] = {}
        for item in _read_jsonl(archive, "chunks.jsonl"):
            path = str(item.get("path") or "")
            if path:
                chunks_by_path.setdefault(path, []).append(item)
        labels = _read_jsonl(archive, "labels.jsonl")

        preview = {
            "dry_run": dry_run,
            "kb_id": str(kb_id),
            "manifest": {
                "schema_version": manifest.get("schema_version"),
                "kb": manifest.get("kb"),
                "embedding": manifest.get("embedding"),
                "counts": manifest.get("counts"),
            },
            "documents": len(documents),
            "chunks": sum(len(items) for items in chunks_by_path.values()),
            "labels": len(labels),
        }
        if dry_run:
            return {**preview, "created": 0, "skipped": 0, "failed": 0, "errors": []}

        created = 0
        skipped = 0
        failed = 0
        errors: list[dict[str, str]] = []
        imported_paths: set[str] = set()
        indexed_all: dict[str, Any] = {}

        for document_data in documents:
            path = str(document_data.get("path") or document_data.get("filename") or "")
            if not path:
                failed += 1
                errors.append({"path": "", "error": "missing path"})
                continue
            source_name = str(document_data.get("source") or "")
            sha = str(document_data.get("sha256") or "")
            if not source_name or not sha:
                failed += 1
                errors.append({"path": path, "error": "missing source/sha256"})
                continue
            imported_paths.add(path)
            duplicate = await session.scalar(
                select(Document)
                .where(
                    Document.kb_id == kb_id,
                    Document.filename == path,
                    Document.sha256 == sha,
                    Document.is_latest.is_(True),
                )
                .limit(1)
            )
            if duplicate is not None:
                skipped += 1
                continue
            try:
                source_name = _safe_name(source_name)
                if source_name is None:
                    raise AppError("VALIDATION_ERROR", "unsafe source path", status_code=400)
                data = archive.read(source_name)
                suffix = Path(path).suffix.lower()
                target, size, actual_sha = write_stream(
                    str(kb_id),
                    suffix,
                    io.BytesIO(data),
                    max_bytes=settings.max_upload_mb * 1024 * 1024,
                )
                previous = await latest_by_filename(session, kb_id, path)
                version = (previous.version or 1) + 1 if previous is not None else 1
                parent_id = previous.id if previous is not None else None
                if previous is not None:
                    previous.is_latest = False

                cleaned = str(document_data.get("cleaned_text") or "")
                document = Document(
                    kb_id=kb_id,
                    filename=path,
                    mime=str(document_data.get("mime") or ""),
                    size=size,
                    sha256=actual_sha,
                    storage_path=str(target),
                    status="ready",
                    raw_text=cleaned,
                    cleaned_text=cleaned,
                    meta=dict(document_data.get("meta") or {}),
                    version=version,
                    parent_id=parent_id,
                    is_latest=True,
                    content_hash=content_hash(cleaned),
                    processed_at=datetime.now(timezone.utc),
                )
                session.add(document)
                await session.flush()

                chunk_rows: list[Chunk] = []
                embeddings_ready = True
                for item in sorted(
                    chunks_by_path.get(path, []), key=lambda row: int(row.get("ordinal") or 0)
                ):
                    content = str(item.get("content") or "")
                    if not content:
                        continue
                    embedding = item.get("embedding") if with_embeddings else None
                    vector = None
                    if isinstance(embedding, list) and len(embedding) == settings.embedding_dim:
                        vector = [float(value) for value in embedding]
                    else:
                        embeddings_ready = False
                    chunk = Chunk(
                        kb_id=kb_id,
                        document_id=document.id,
                        ordinal=int(item.get("ordinal") or 0),
                        heading=item.get("heading"),
                        content=content,
                        tokens=int(item.get("tokens") or token_count(content)),
                        search_tokens=search_tokens(content),
                        embedding=vector,
                        meta=dict(item.get("meta") or {}),
                    )
                    session.add(chunk)
                    chunk_rows.append(chunk)
                await session.flush()
                indexed = await _index_chunks(
                    session, kb_id, chunk_rows, embeddings_ready=embeddings_ready
                )
                for name, stats in indexed.items():
                    indexed_all[name] = stats

                # 旧版本 chunk / 索引清理（只处理上一版，避免全链扫描）
                if previous is not None:
                    old_chunks = list(
                        (
                            await session.scalars(
                                select(Chunk).where(Chunk.document_id == previous.id)
                            )
                        ).all()
                    )
                    if old_chunks:
                        configs = list(
                            (
                                await session.scalars(
                                    select(EngineConfig).where(
                                        EngineConfig.kb_id == kb_id,
                                        EngineConfig.enabled.is_(True),
                                    )
                                )
                            ).all()
                        )
                        for config in configs:
                            try:
                                await get_engine(config.engine, session=session).delete(
                                    str(kb_id), [str(chunk.id) for chunk in old_chunks]
                                )
                            except Exception:
                                continue
                        for chunk in old_chunks:
                            await session.delete(chunk)
                await session.commit()
                created += 1
            except Exception as exc:  # noqa: BLE001
                await session.rollback()
                failed += 1
                errors.append({"path": path, "error": f"{type(exc).__name__}: {exc}"})

        # labels：用 path + ordinal 映射，忽略找不到的目标
        labels_created = 0
        for item in labels:
            path = str(item.get("path") or "")
            key = str(item.get("key") or "")
            target_type = str(item.get("target_type") or "document")
            if not path or not key:
                continue
            document = await session.scalar(
                select(Document).where(
                    Document.kb_id == kb_id,
                    Document.filename == path,
                    Document.is_latest.is_(True),
                )
            )
            if document is None:
                continue
            target_id = document.id
            if target_type == "chunk":
                document_ordinal = int(item.get("ordinal") or 0)
                chunk = await session.scalar(
                    select(Chunk).where(
                        Chunk.document_id == document.id, Chunk.ordinal == document_ordinal
                    )
                )
                if chunk is None:
                    continue
                target_id = chunk.id
            if "value" not in item:
                continue
            existing = await session.scalar(
                select(Label).where(
                    Label.kb_id == kb_id,
                    Label.target_type == target_type,
                    Label.target_id == target_id,
                    Label.key == key,
                )
            )
            if existing is not None:
                existing.value = item.get("value")
                existing.status = str(item.get("status") or "pending")
                existing.source = str(item.get("source") or "llm")
                await session.flush()
                continue
            session.add(
                Label(
                    kb_id=kb_id,
                    target_type=target_type,
                    target_id=target_id,
                    key=key,
                    value=item.get("value"),
                    source=str(item.get("source") or "llm"),
                    confidence=item.get("confidence"),
                    status=str(item.get("status") or "pending"),
                )
            )
            labels_created += 1
        await session.commit()

        pruned = 0
        if prune:
            if not documents:
                raise AppError(
                    "VALIDATION_ERROR", "拒绝用空 bundle 执行 prune", status_code=400
                )
            latest_docs = list(
                (
                    await session.scalars(
                        select(Document).where(
                            Document.kb_id == kb_id, Document.is_latest.is_(True)
                        )
                    )
                ).all()
            )
            for document in latest_docs:
                if document.filename in imported_paths:
                    continue
                chunks = list(
                    (
                        await session.scalars(
                            select(Chunk).where(Chunk.document_id == document.id)
                        )
                    ).all()
                )
                configs = list(
                    (
                        await session.scalars(
                            select(EngineConfig).where(
                                EngineConfig.kb_id == kb_id,
                                EngineConfig.enabled.is_(True),
                            )
                        )
                    ).all()
                )
                for config in configs:
                    try:
                        await get_engine(config.engine, session=session).delete(
                            str(kb_id), [str(chunk.id) for chunk in chunks]
                        )
                    except Exception:
                        continue
                await session.delete(document)
                pruned += 1
            await session.commit()

    return {
        **preview,
        "created": created,
        "skipped": skipped,
        "failed": failed,
        "labels_created": labels_created,
        "pruned": pruned,
        "errors": errors,
        "indexed": indexed_all,
    }
