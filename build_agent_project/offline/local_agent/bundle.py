"""Pack runtime Agent files into a zip archive accepted by the platform."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

TOP_FILES = (
    "langgraph.json",
    "pyproject.toml",
    "uv.lock",
    ".gitignore",
    "AGENTS.md",
    "design.json",
)

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "node_modules",
    "dist",
    "build",
    ".agentbuilder",
}

EXCLUDED_NAMES = {
    ".DS_Store",
    ".env",
}
EXCLUDED_SUFFIXES = (".pyc", ".pyo", ".zip")

MAX_FILES = 500
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024


class PackError(RuntimeError):
    pass


def _is_excluded(name: str) -> bool:
    if name in EXCLUDED_NAMES or name.startswith(".env."):
        return True
    return name.endswith(EXCLUDED_SUFFIXES)


def _walk_agent(root: Path) -> list[tuple[Path, str]]:
    agent_dir = root / "agent"
    if not agent_dir.is_dir():
        return []
    files: list[tuple[Path, str]] = []
    for path in sorted(agent_dir.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative_parts = path.relative_to(root).parts
        if any(part in EXCLUDED_DIRS for part in relative_parts[:-1]):
            continue
        if _is_excluded(path.name):
            continue
        files.append((path, path.relative_to(root).as_posix()))
    return files


def packable_files(root: Path) -> list[tuple[Path, str]]:
    root = root.expanduser().resolve()
    files: list[tuple[Path, str]] = []
    for name in TOP_FILES:
        path = root / name
        if path.is_file() and not path.is_symlink():
            files.append((path, name))
    files.extend(_walk_agent(root))
    return files


def build_zip(root: Path, destination: Path | None = None) -> tuple[bytes, list[str]]:
    root = root.expanduser().resolve()
    files = packable_files(root)
    if not files:
        raise PackError(f"没有可打包的运行时代码：{root}")

    if len(files) > MAX_FILES:
        raise PackError(f"文件数量 {len(files)} 超过平台上限 {MAX_FILES}")

    total = 0
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, arcname in files:
            data = path.read_bytes()
            total += len(data)
            if total > MAX_UNCOMPRESSED_BYTES:
                raise PackError(
                    f"代码解压后超过平台上限 {MAX_UNCOMPRESSED_BYTES // (1024 * 1024)}MB"
                )
            info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)

    payload = buffer.getvalue()
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise PackError(
            f"压缩包 {len(payload)} 字节超过平台上限 {MAX_ARCHIVE_BYTES // (1024 * 1024)}MB"
        )

    if destination is not None:
        destination = destination.expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)

    return payload, [arcname for _, arcname in files]
