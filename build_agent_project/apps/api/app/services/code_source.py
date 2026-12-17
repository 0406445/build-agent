"""代码来源：MVP 只支持本机目录（local），按白名单校验后复制进 workspace。"""

from __future__ import annotations

import re
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models.agent import Draft
from app.models.build import WorkspaceSnapshot

IGNORE = shutil.ignore_patterns(
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "*.pyc",
    "node_modules",
    "dist",
    ".pytest_cache",
    ".env",
    ".env.*",
)

MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_ARCHIVE_FILES = 500
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
ARCHIVE_SKIP_PARTS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "dist",
    ".DS_Store",
}


def _resolve_allowed_root(path: Path) -> None:
    settings = get_settings()
    roots = [Path(root).resolve() for root in settings.allowed_code_root_list]
    if not roots:
        raise AppError(
            "VALIDATION_ERROR",
            "ALLOWED_CODE_ROOTS is empty; local code source is disabled",
            status_code=400,
        )
    if not any(path.is_relative_to(root) for root in roots):
        raise AppError(
            "VALIDATION_ERROR",
            f"path {path} is not under ALLOWED_CODE_ROOTS",
            status_code=400,
        )


def workspace_dir(draft: Draft) -> Path:
    settings = get_settings()
    return Path(settings.workspaces_path) / draft.workspace.split("/")[-1]


RUNTIME_FILES = {
    "agent",
    "langgraph.json",
    "pyproject.toml",
    "uv.lock",
    ".gitignore",
    "AGENTS.md",
    "design.json",
}


def copy_code_into_workspace(source: Path, destination: Path) -> int:
    """只复制 Agent 运行时代码；Builder 的 skills/AGENTS/tests/scripts 不进工作区。"""
    if destination.exists():
        for child in destination.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    else:
        destination.mkdir(parents=True, exist_ok=True)

    files = 0
    for item in source.iterdir():
        if item.name not in RUNTIME_FILES:
            continue
        target = destination / item.name
        if item.is_dir():
            shutil.copytree(item, target, ignore=IGNORE, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)
        if item.is_dir():
            files += sum(1 for _ in target.rglob("*") if _.is_file())
        else:
            files += 1
    return files


async def _apply_code_dir(
    session: AsyncSession, draft: Draft, source: Path, description: str
) -> tuple[int, WorkspaceSnapshot]:
    destination = workspace_dir(draft)
    files = copy_code_into_workspace(source, destination)

    # 初始化 git，供 Builder 的 diff / 快照使用；失败不阻断
    from app.services.workspace import ensure_git

    try:
        ensure_git(destination, "import code")
    except Exception:  # noqa: BLE001 - git 不可用不应阻止上传
        pass

    snapshot = WorkspaceSnapshot(
        draft_id=draft.id,
        git_commit="",
        diff=description,
    )
    session.add(snapshot)
    await session.flush()
    return files, snapshot


async def set_code_source(
    session: AsyncSession, draft: Draft, source_path: str
) -> tuple[int, WorkspaceSnapshot]:
    source = Path(source_path).expanduser()
    if not source.is_absolute():
        raise AppError("VALIDATION_ERROR", "path must be absolute", status_code=400)
    source = source.resolve()
    if not source.is_dir():
        raise AppError("VALIDATION_ERROR", f"path is not a directory: {source}", status_code=400)
    _resolve_allowed_root(source)
    return await _apply_code_dir(session, draft, source, f"copied files from {source}")


def _archive_member_paths(archive: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, PurePosixPath]]:
    entries: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
    if len(archive.infolist()) > MAX_ARCHIVE_FILES * 4:
        raise AppError(
            "VALIDATION_ERROR",
            f"archive has too many entries (limit {MAX_ARCHIVE_FILES * 4})",
            status_code=400,
        )
    for info in archive.infolist():
        if info.is_dir():
            continue
        raw_name = info.filename.replace("\\", "/")
        if raw_name.startswith("/") or re.match(r"^[A-Za-z]:", raw_name):
            raise AppError("VALIDATION_ERROR", f"invalid archive path: {info.filename}", status_code=400)
        parts = [part for part in PurePosixPath(raw_name).parts if part not in ("", ".")]
        if not parts or any(part == ".." for part in parts):
            raise AppError("VALIDATION_ERROR", f"invalid archive path: {info.filename}", status_code=400)
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise AppError("VALIDATION_ERROR", f"symlink not allowed: {info.filename}", status_code=400)
        if parts[0] == "__MACOSX" or parts[-1] == ".DS_Store":
            continue
        entries.append((info, PurePosixPath(*parts)))

    if not entries:
        return []
    first_parts = {path.parts[0] for _, path in entries}
    # 允许用户直接压缩整个项目目录（所有文件都在同一个顶层目录下）
    if len(first_parts) == 1:
        only = next(iter(first_parts))
        if only not in RUNTIME_FILES:
            stripped: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
            for info, path in entries:
                if len(path.parts) > 1:
                    stripped.append((info, PurePosixPath(*path.parts[1:])))
            entries = stripped

    selected: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
    for info, path in entries:
        if path.parts[0] not in RUNTIME_FILES:
            continue
        if any(part in ARCHIVE_SKIP_PARTS or part.startswith(".env") for part in path.parts):
            continue
        if path.name == ".DS_Store" or path.suffix in {".pyc", ".pyo"}:
            continue
        selected.append((info, path))
    if len(selected) > MAX_ARCHIVE_FILES:
        raise AppError(
            "VALIDATION_ERROR",
            f"archive has too many runtime files (limit {MAX_ARCHIVE_FILES})",
            status_code=400,
        )
    return selected


def extract_archive_to_dir(archive_bytes: bytes, staging: Path) -> int:
    import io

    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise AppError(
            "VALIDATION_ERROR",
            f"archive too large (limit {MAX_ARCHIVE_BYTES // (1024 * 1024)}MB)",
            status_code=400,
        )
    try:
        archive = zipfile.ZipFile(io.BytesIO(archive_bytes))
    except zipfile.BadZipFile:
        raise AppError("VALIDATION_ERROR", "file is not a valid zip archive", status_code=400) from None

    with archive:
        selected = _archive_member_paths(archive)
        if not selected:
            raise AppError(
                "VALIDATION_ERROR",
                "archive contains no runtime files (agent/, langgraph.json, pyproject.toml, ...)",
                status_code=400,
            )
        total = 0
        written = 0
        root = staging.resolve()
        for info, path in selected:
            target = (staging / Path(*path.parts)).resolve()
            if not target.is_relative_to(root):
                raise AppError("VALIDATION_ERROR", f"invalid archive path: {info.filename}", status_code=400)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as sink:
                while chunk := source.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                        raise AppError(
                            "VALIDATION_ERROR",
                            f"archive expands beyond {MAX_ARCHIVE_UNCOMPRESSED_BYTES // (1024 * 1024)}MB",
                            status_code=400,
                        )
                    sink.write(chunk)
            written += 1
    return written


async def set_code_source_archive(
    session: AsyncSession, draft: Draft, archive_bytes: bytes
) -> tuple[int, WorkspaceSnapshot]:
    with tempfile.TemporaryDirectory(prefix="builder-archive-") as tmp:
        staging = Path(tmp)
        extract_archive_to_dir(archive_bytes, staging)
        return await _apply_code_dir(session, draft, staging, "uploaded code archive")
