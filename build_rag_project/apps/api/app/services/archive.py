"""安全解压 zip：只接受文档类型，防路径穿越 / zip bomb。"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.core.config import get_settings
from app.core.errors import AppError
from app.services.storage import DOC_EXT, write_stream


@dataclass(slots=True)
class ExtractedFile:
    filename: str
    path: Path
    size: int
    sha256: str


def _safe_name(raw: str) -> str | None:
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
    if len(name) > 500:
        return None
    return "/".join(parts)


def extract_zip(zip_path: Path, kb_id: str) -> tuple[list[ExtractedFile], list[dict[str, str]]]:
    """解压到上传目录；返回成功文件与逐条错误（坏文件不阻断其他文件）。"""
    settings = get_settings()
    max_file = settings.max_upload_mb * 1024 * 1024
    max_total = settings.max_archive_mb * 1024 * 1024
    max_entries = settings.max_archive_entries

    files: list[ExtractedFile] = []
    errors: list[dict[str, str]] = []
    total = 0

    try:
        with zipfile.ZipFile(zip_path) as archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if len(infos) > max_entries:
                raise AppError(
                    "VALIDATION_ERROR",
                    f"zip contains too many files (>{max_entries})",
                    status_code=400,
                )
            for info in infos:
                name = _safe_name(info.filename)
                if name is None:
                    errors.append({"filename": info.filename, "error": "unsafe path in zip"})
                    continue
                suffix = Path(name).suffix.lower()
                if suffix not in DOC_EXT:
                    errors.append(
                        {"filename": name, "error": f"unsupported file type: {suffix or '(none)'}"}
                    )
                    continue
                try:
                    with archive.open(info) as stream:
                        target, size, sha = write_stream(
                            kb_id, suffix, stream, max_bytes=max_file
                        )
                except AppError as exc:
                    errors.append({"filename": name, "error": exc.message})
                    continue
                except Exception as exc:  # noqa: BLE001
                    errors.append({"filename": name, "error": f"{type(exc).__name__}: {exc}"})
                    continue

                total += size
                if total > max_total:
                    target.unlink(missing_ok=True)
                    raise AppError(
                        "VALIDATION_ERROR",
                        f"extracted size exceeds {settings.max_archive_mb} MB",
                        status_code=400,
                    )
                files.append(ExtractedFile(filename=name, path=target, size=size, sha256=sha))
    except zipfile.BadZipFile as exc:
        raise AppError("VALIDATION_ERROR", "invalid zip file", status_code=400) from exc

    return files, errors
