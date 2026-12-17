"""文件存储（本地目录）。

- 单文件按 1MB 分块流式落盘，不会把整个文件读进内存；
- 单文件上限 `MAX_UPLOAD_MB`（含 zip 包本身），文件夹/批量上传不按总量截断；
- zip 解压由 services/archive.py 处理，单个解压文件同样受单文件上限约束。
"""

from __future__ import annotations

import hashlib
import mimetypes
import uuid
from pathlib import Path
from typing import BinaryIO

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.errors import AppError

DOC_EXT = {".md", ".markdown", ".txt", ".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm"}
ARCHIVE_EXT = {".zip"}
ALLOWED_EXT = DOC_EXT | ARCHIVE_EXT


def _upload_root() -> Path:
    root = Path(get_settings().upload_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def upload_target(kb_id: str, suffix: str) -> Path:
    directory = _upload_root() / kb_id
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{uuid.uuid4().hex}{suffix.lower()}"


def write_stream(
    kb_id: str,
    suffix: str,
    stream: BinaryIO,
    *,
    max_bytes: int | None = None,
) -> tuple[Path, int, str]:
    """把二进制流写进上传目录；返回 (路径, 字节数, sha256)。"""
    limit = max_bytes if max_bytes is not None else get_settings().max_upload_mb * 1024 * 1024
    target = upload_target(kb_id, suffix)
    digest = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as out:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise AppError(
                        "VALIDATION_ERROR",
                        f"单个文件超过 {limit // (1024 * 1024)} MB 上限",
                        status_code=400,
                    )
                digest.update(chunk)
                out.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target, size, digest.hexdigest()


def save_upload(kb_id: str, file: UploadFile) -> tuple[Path, int, str, str]:
    filename = file.filename or "upload"
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXT:
        raise AppError("UNSUPPORTED_FILE", f"unsupported file type: {suffix}", status_code=400)

    target, size, sha = write_stream(kb_id, suffix, file.file)
    mime = file.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return target, size, sha, mime
