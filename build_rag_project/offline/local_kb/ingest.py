"""本地导入 / 构建：解析 → 清洗 → 切片 → FTS → 可选 embedding。"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import struct
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from . import store

SUPPORTED_EXT = {".md", ".markdown", ".txt", ".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm"}
CHUNK_SIZE = 600
CHUNK_OVERLAP = 80
SENTENCE_RE = re.compile(r"(?<=[。！？.!?])\s*")
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_MODEL: Any | None = None


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def detect_language(text: str) -> str:
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    total = cjk + latin
    if total == 0:
        return "unknown"
    share = cjk / total
    if share >= 0.6:
        return "zh"
    if share <= 0.1:
        return "en"
    return "mixed"


def parse_file(path: Path) -> tuple[str, dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in {".md", ".markdown", ".txt"}:
        text = _decode(path.read_bytes())
        return text, {"language": detect_language(text)}
    if suffix == ".pdf":
        return _parse_pdf(path)
    if suffix == ".docx":
        return _parse_docx(path)
    if suffix == ".xlsx":
        return _parse_xlsx(path)
    if suffix == ".pptx":
        return _parse_pptx(path)
    if suffix in {".html", ".htm"}:
        return _parse_html(path)
    raise ValueError(f"unsupported file type: {suffix}")


def _parse_pdf(path: Path) -> tuple[str, dict[str, Any]]:
    try:
        from pypdf import PdfReader
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("解析 PDF 需要 pypdf：pip install pypdf") from exc
    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    text = "\n\n".join(pages)
    return text, {"language": detect_language(text), "pages": len(pages)}


def _parse_docx(path: Path) -> tuple[str, dict[str, Any]]:
    try:
        import docx
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("解析 DOCX 需要 python-docx：pip install python-docx") from exc
    document = docx.Document(str(path))
    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    text = "\n\n".join(parts)
    return text, {"language": detect_language(text)}


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # 去掉整行页码 / 纯分隔线
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.fullmatch(r"[-—_=]{3,}", stripped):
            continue
        if re.fullmatch(r"\d{1,4}", stripped):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _split_long(text: str, size: int) -> list[str]:
    if len(text) <= size:
        return [text]
    sentences = SENTENCE_RE.split(text)
    parts: list[str] = []
    buffer = ""
    for sentence in sentences:
        if not sentence:
            continue
        if len(buffer) + len(sentence) <= size:
            buffer += sentence
            continue
        if buffer:
            parts.append(buffer)
        if len(sentence) > size:
            for index in range(0, len(sentence), size):
                parts.append(sentence[index : index + size])
            buffer = ""
        else:
            buffer = sentence
    if buffer:
        parts.append(buffer)
    return parts


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[dict[str, str | None]]:
    heading: str | None = None
    chunks: list[dict[str, str | None]] = []
    buffer = ""

    def flush() -> None:
        nonlocal buffer
        if buffer.strip():
            chunks.append({"heading": heading, "content": buffer.strip()})
        buffer = ""

    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        first = block.splitlines()[0]
        if first.startswith("#"):
            flush()
            heading = first.lstrip("#").strip() or heading
            rest = "\n".join(block.splitlines()[1:]).strip()
            if not rest:
                continue
            block = rest
        for part in _split_long(block, size):
            if len(buffer) + len(part) + 2 > size and buffer:
                flush()
                if overlap and chunks:
                    buffer = chunks[-1]["content"][-overlap:]  # type: ignore[index]
            buffer = f"{buffer}\n\n{part}".strip() if buffer else part
    flush()
    return chunks


def token_count(text: str) -> int:
    try:
        import jieba

        return len([item for item in jieba.cut(text) if item.strip()])
    except Exception:
        return len(text) // 2


_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
_ASCII_WORD = re.compile(r"[A-Za-z0-9_]+")


def _fallback_search_tokens(text: str) -> str:
    """无 jieba 时的中文降级分词：ASCII 词 + 中文二元组（FTS5 unicode61 不切中文）。"""
    tokens: list[str] = [word.lower() for word in _ASCII_WORD.findall(text)]
    for run in _CJK_RUN.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return " ".join(tokens)


def search_tokens(text: str) -> str:
    try:
        import jieba

        return " ".join(item for item in jieba.cut_for_search(text) if item.strip())
    except Exception:
        return _fallback_search_tokens(text)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_zip_name(raw: str) -> str | None:
    name = raw.replace("\\", "/").strip()
    while name.startswith("./"):
        name = name[2:]
    if not name or name.startswith("/"):
        return None
    parts = PurePosixPath(name).parts
    if any(part in ("", ".", "..") for part in parts):
        return None
    if any(part.startswith(".") for part in parts):
        return None
    if parts[0] == "__MACOSX":
        return None
    return "/".join(parts)


def _add_bytes(root: Path, conn: sqlite3.Connection, name: str, data: bytes) -> bool:
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED_EXT:
        return False
    sha = _sha256(data)
    stored = f"{store.SOURCES_DIR}/{sha}{suffix}"
    target = root / stored
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(data)
    row = conn.execute("SELECT id FROM source WHERE path = ?", (stored,)).fetchone()
    if row:
        return False
    conn.execute(
        "INSERT INTO source(id, path, filename, mime, size, sha256, added_at) VALUES(?,?,?,?,?,?,?)",
        (
            str(uuid.uuid4()),
            stored,
            name,
            mimetypes.guess_type(name)[0] or "application/octet-stream",
            len(data),
            sha,
            store.now(),
        ),
    )
    return True


def add_paths(root: Path, paths: Iterable[str], include: str | None = None) -> dict[str, Any]:
    conn = store.connect(root)
    added = 0
    skipped = 0
    errors: list[dict[str, str]] = []
    try:
        for raw in paths:
            path = Path(raw).expanduser()
            if path.is_dir():
                for item in sorted(path.rglob("*")):
                    if not item.is_file() or item.suffix.lower() not in SUPPORTED_EXT | {".zip"}:
                        continue
                    if any(part.startswith(".") for part in item.relative_to(path).parts):
                        continue
                    if include and not item.match(include):
                        continue
                    try:
                        if item.suffix.lower() == ".zip":
                            added += _add_zip(root, conn, item)
                        else:
                            name = str(item.relative_to(path))
                            added += int(_add_bytes(root, conn, name, item.read_bytes()))
                    except Exception as exc:  # noqa: BLE001
                        errors.append({"path": str(item), "error": f"{type(exc).__name__}: {exc}"})
                continue
            if not path.is_file():
                errors.append({"path": str(path), "error": "not found"})
                continue
            try:
                if path.suffix.lower() == ".zip":
                    added += _add_zip(root, conn, path)
                elif path.suffix.lower() in SUPPORTED_EXT:
                    if include and not path.match(include):
                        skipped += 1
                        continue
                    added += int(_add_bytes(root, conn, path.name, path.read_bytes()))
                else:
                    skipped += 1
            except Exception as exc:  # noqa: BLE001
                errors.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})
        conn.commit()
    finally:
        conn.close()
    return {"added": added, "skipped": skipped, "errors": errors}


def _add_zip(root: Path, conn: sqlite3.Connection, path: Path) -> int:
    added = 0
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = _safe_zip_name(info.filename)
            if name is None or Path(name).suffix.lower() not in SUPPORTED_EXT:
                continue
            with archive.open(info) as stream:
                added += int(_add_bytes(root, conn, name, stream.read()))
    return added


def _load_model() -> Any:
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    from fastembed import TextEmbedding

    model_name = (
        os.environ.get("RAG_EMBEDDING_MODEL")
        or os.environ.get("EMBEDDING_MODEL")
        or "BAAI/bge-small-zh-v1.5"
    )
    _MODEL = TextEmbedding(model_name=model_name)
    return _MODEL


def embedding_model() -> str:
    return (
        os.environ.get("RAG_EMBEDDING_MODEL")
        or os.environ.get("EMBEDDING_MODEL")
        or "BAAI/bge-small-zh-v1.5"
    )


def embed_texts(texts: list[str], *, query: bool = False) -> list[list[float]] | None:
    if not texts:
        return []
    try:
        model = _load_model()
    except Exception:
        return None
    encoder = getattr(model, "query_embed", None) if query else getattr(model, "passage_embed", None)
    encoder = encoder or model.embed
    try:
        return [list(map(float, vector)) for vector in encoder(texts)]
    except Exception:
        return None


def pack_embedding(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def unpack_embedding(blob: bytes | None) -> list[float]:
    if not blob:
        return []
    count = len(blob) // 4
    return list(struct.unpack(f"{count}f", blob))


def build(root: Path, *, embed: bool = True, force: bool = False) -> dict[str, Any]:
    conn = store.connect(root)
    stats = {"documents": 0, "chunks": 0, "skipped": 0, "failed": 0, "embedded": 0, "embedding_error": ""}
    errors: list[dict[str, str]] = []
    embedding_vectors: list[tuple[str, list[float]]] = []
    try:
        sources = list(conn.execute("SELECT * FROM source ORDER BY added_at").fetchall())
        for source in sources:
            existing = conn.execute(
                "SELECT id FROM document WHERE source_id = ?", (source["id"],)
            ).fetchone()
            if existing and not force:
                stats["skipped"] += 1
                continue
            if existing:
                old_chunks = [row["id"] for row in conn.execute("SELECT id FROM chunk WHERE document_id = ?", (existing["id"],))]
                for chunk_id in old_chunks:
                    conn.execute("DELETE FROM chunk_fts WHERE chunk_id = ?", (chunk_id,))
                conn.execute("DELETE FROM document WHERE id = ?", (existing["id"],))
            try:
                text, meta = parse_file(root / source["path"])
                cleaned = clean_text(text)
                language = str(meta.get("language") or detect_language(cleaned))
                doc_id = str(uuid.uuid4())
                conn.execute(
                    "INSERT INTO document(id, source_id, path, filename, language, raw_text, cleaned_text, meta, created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        doc_id,
                        source["id"],
                        source["filename"],
                        source["filename"],
                        language,
                        text,
                        cleaned,
                        json.dumps(meta, ensure_ascii=False),
                        store.now(),
                    ),
                )
                chunks = chunk_text(cleaned)
                for ordinal, item in enumerate(chunks):
                    content = str(item["content"])
                    chunk_id = str(uuid.uuid4())
                    heading = item.get("heading")
                    tokens = token_count(content)
                    search_text = search_tokens(f"{heading or ''}\n{content}")
                    conn.execute(
                        "INSERT INTO chunk(id, document_id, ordinal, heading, content, tokens, search_tokens) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (chunk_id, doc_id, ordinal, heading, content, tokens, search_text),
                    )
                    conn.execute(
                        "INSERT INTO chunk_fts(chunk_id, search_text, heading) VALUES(?,?,?)",
                        (chunk_id, search_text, heading or ""),
                    )
                    if embed:
                        embedding_vectors.append((chunk_id, []))
                conn.commit()
                stats["documents"] += 1
                stats["chunks"] += len(chunks)
            except Exception as exc:  # noqa: BLE001
                stats["failed"] += 1
                errors.append({"path": source["filename"], "error": f"{type(exc).__name__}: {exc}"})
                conn.rollback()
        if embed and embedding_vectors:
            texts = [
                conn.execute("SELECT content FROM chunk WHERE id = ?", (chunk_id,)).fetchone()["content"]
                for chunk_id, _ in embedding_vectors
            ]
            vectors = embed_texts(texts)
            if vectors is None:
                stats["embedding_error"] = "fastembed 不可用或模型加载失败；已只建 FTS 索引"
            else:
                for (chunk_id, _), vector in zip(embedding_vectors, vectors, strict=False):
                    conn.execute(
                        "UPDATE chunk SET embedding = ? WHERE id = ?",
                        (pack_embedding(vector), chunk_id),
                    )
                stats["embedded"] = len(vectors)
                dim = len(vectors[0]) if vectors else 0
                store.set_meta(conn, "embedding_model", embedding_model())
                store.set_meta(conn, "embedding_dim", dim)
        conn.commit()
        kb = store.read_kb(root)
        if stats["embedded"]:
            kb["embedding"] = {
                "provider": "fastembed",
                "model": embedding_model(),
                "dim": int(store.get_meta(conn, "embedding_dim", "0") or 0),
            }
            store.write_kb(root, kb)
        store.set_meta(conn, "built_at", store.now())
        conn.commit()
    finally:
        conn.close()
    return {**stats, "errors": errors}


def _parse_xlsx(path: Path) -> tuple[str, dict[str, Any]]:
    try:
        from openpyxl import load_workbook
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("解析 XLSX 需要 openpyxl：pip install openpyxl") from exc
    workbook = load_workbook(filename=str(path), read_only=True, data_only=True)
    blocks: list[str] = []
    try:
        for sheet in workbook.worksheets[:100]:
            blocks.append(f"## {sheet.title}")
            rows = []
            for index, row in enumerate(sheet.iter_rows(values_only=True)):
                if index >= 5000:
                    break
                cells = ["" if cell is None else str(cell) for cell in row]
                if any(cell.strip() for cell in cells):
                    rows.append(cells)
            for row in rows[:2000]:
                blocks.append(" | ".join(row))
    finally:
        try:
            workbook.close()
        except Exception:
            pass
    text = "\n\n".join(blocks).strip()
    return text, {"language": detect_language(text)}


def _parse_pptx(path: Path) -> tuple[str, dict[str, Any]]:
    try:
        from pptx import Presentation
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("解析 PPTX 需要 python-pptx：pip install python-pptx") from exc
    presentation = Presentation(str(path))
    blocks: list[str] = []
    for index, slide in enumerate(presentation.slides, start=1):
        lines = [f"## Slide {index}"]
        title = slide.shapes.title
        if title is not None and getattr(title, "text", "").strip():
            lines.append(f"# {title.text.strip()}")
        for shape in slide.shapes:
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    lines.append(" | ".join(cell.text for cell in row.cells))
            elif getattr(shape, "has_text_frame", False):
                text = (shape.text or "").strip()
                if text and (title is None or shape.shape_id != title.shape_id):
                    lines.append(text)
        blocks.append("\n\n".join(lines))
    text = "\n\n".join(blocks).strip()
    return text, {"language": detect_language(text)}


def _parse_html(path: Path) -> tuple[str, dict[str, Any]]:
    raw = _decode(path.read_bytes())
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    text = re.sub(r"(?i)</(p|div|h[1-6]|li|tr)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, {"language": detect_language(text)}
