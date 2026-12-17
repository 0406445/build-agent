"""对话附件：上传、存放、注入提示词、同步给 Builder / 运行时。"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from app.core.config import get_settings

MAX_FILES = 300
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_INLINE_CHARS = 20_000
MAX_INLINE_TOTAL = 60_000

TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env", ".xml", ".html",
    ".htm", ".css", ".scss", ".less", ".js", ".jsx", ".ts", ".tsx", ".mjs",
    ".cjs", ".py", ".pyi", ".java", ".kt", ".go", ".rs", ".rb", ".php", ".sh",
    ".bash", ".zsh", ".fish", ".sql", ".graphql", ".proto", ".dockerfile",
    ".gitignore", ".editorconfig", ".makefile", ".mk", ".ipynb", ".vue", ".svelte",
}


class AttachmentError(Exception):
    pass


@dataclass
class IncomingFile:
    path: str
    data: bytes


def _root() -> Path:
    root = Path(get_settings().attachments_path)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _agent_root(agent_id: uuid.UUID) -> Path:
    path = _root() / str(agent_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_parts(raw: str) -> list[str]:
    text = (raw or "").replace("\\", "/").strip()
    path = PurePosixPath(text)
    parts = [part for part in path.parts if part not in {"", ".", "..", "/"}]
    if not parts:
        parts = ["file"]
    return [re.sub(r"[^\w.\- ()\[\]]+", "_", part)[:120] for part in parts]


def _looks_text(path: str, data: bytes) -> bool:
    if b"\x00" in data:
        return False
    suffix = Path(path).suffix.lower()
    if suffix in TEXT_SUFFIXES or Path(path).name.lower() in TEXT_SUFFIXES:
        return True
    if not suffix:
        try:
            data.decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    return False


def create(agent_id: uuid.UUID, files: list[IncomingFile]) -> dict[str, Any]:
    if not files:
        raise AttachmentError("没有选择文件")
    if len(files) > MAX_FILES:
        raise AttachmentError(f"一次最多上传 {MAX_FILES} 个文件")

    total = sum(len(item.data) for item in files)
    if total > MAX_TOTAL_BYTES:
        raise AttachmentError("附件总大小超过 50MB")
    for item in files:
        if len(item.data) > MAX_FILE_BYTES:
            raise AttachmentError(f"{item.path} 超过 10MB")

    attachment_id = uuid.uuid4().hex[:16]
    base = _agent_root(agent_id) / attachment_id
    files_dir = base / "files"
    files_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    used: set[str] = set()
    for item in files:
        parts = _safe_parts(item.path)
        rel = "/".join(parts)
        candidate = rel
        counter = 2
        while candidate in used:
            parent = "/".join(parts[:-1])
            candidate = f"{parent + '/' if parent else ''}{parts[-1]}-{counter}"
            counter += 1
        used.add(candidate)
        target = files_dir / candidate
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(item.data)
        records.append(
            {
                "path": candidate,
                "size": len(item.data),
                "text": _looks_text(candidate, item.data),
                "content_type": mimetypes.guess_type(candidate)[0] or "application/octet-stream",
            }
        )

    meta = {
        "id": attachment_id,
        "agent_id": str(agent_id),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": records,
    }
    (base / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def load(agent_id: uuid.UUID, attachment_id: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{16}", attachment_id or ""):
        raise AttachmentError("附件 id 不合法")
    base = _agent_root(agent_id) / attachment_id
    meta_path = base / "meta.json"
    if not meta_path.is_file():
        raise AttachmentError(f"附件 {attachment_id} 不存在")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AttachmentError(f"附件 {attachment_id} 元数据损坏") from exc
    return meta


def load_many(agent_id: uuid.UUID, attachment_ids: list[str]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for attachment_id in attachment_ids:
        if attachment_id in seen:
            continue
        seen.add(attachment_id)
        result.append(load(agent_id, attachment_id))
    return result


def files_dir(agent_id: uuid.UUID, attachment_id: str) -> Path:
    return _agent_root(agent_id) / attachment_id / "files"


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def _human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def manifest(meta: dict[str, Any], *, base: str, inline: bool = True) -> str:
    """生成附件清单 + 文本内容；base 是 Agent 实际可访问的目录。"""
    lines = [f"用户上传了附件（只读，目录：{base}）："]
    for item in meta.get("files", []):
        lines.append(f"- {item['path']} ({_human_size(int(item.get('size') or 0))})")

    if not inline:
        return "\n".join(lines)

    lines.append("")
    lines.append("下面是文本文件内容（过长会截断）；二进制文件只给路径。")
    total = 0
    agent_id = uuid.UUID(meta["agent_id"])
    for item in meta.get("files", []):
        if not item.get("text"):
            continue
        if total >= MAX_INLINE_TOTAL:
            lines.append("…（其余文件内容已省略，请用文件路径读取）")
            break
        content = _read_text(files_dir(agent_id, meta["id"]) / item["path"])
        if content is None:
            continue
        remaining = MAX_INLINE_TOTAL - total
        limit = min(MAX_INLINE_CHARS, remaining)
        clipped = content[:limit]
        total += len(clipped)
        lines.append(f"--- {item['path']} ---")
        lines.append(clipped)
        if len(content) > limit:
            lines.append(f"…（已截断，原文件 {len(content)} 字符）")
    return "\n".join(lines)


def copy_into_workspace(
    agent_id: uuid.UUID, metas: list[dict[str, Any]], workspace: Path
) -> Path:
    """把附件复制到 Builder 工作区 `.attachments/<id>/`，供 OpenCode 读取。"""
    target_root = workspace / ".attachments"
    target_root.mkdir(parents=True, exist_ok=True)
    for meta in metas:
        source = files_dir(agent_id, meta["id"])
        target = target_root / meta["id"]
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target, dirs_exist_ok=True)
    ignore = workspace / ".gitignore"
    try:
        current = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
        if ".attachments/" not in current:
            suffix = "" if current.endswith("\n") or not current else "\n"
            ignore.write_text(current + suffix + ".attachments/\n", encoding="utf-8")
    except OSError:
        pass
    return target_root


async def _cmd(*args: str) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await process.communicate()
    return process.returncode or 0, out.decode(errors="replace")


async def copy_into_container(
    container: str, agent_id: uuid.UUID, metas: list[dict[str, Any]]
) -> None:
    """把附件复制进 Aegra 容器；每次运行前覆盖，容器重建也不丢。"""
    docker = get_settings().docker_bin
    dest_root = "/tmp/agent-attachments"
    code, out = await _cmd(docker, "exec", container, "mkdir", "-p", dest_root)
    if code != 0:
        raise AttachmentError(f"运行时无法创建附件目录: {out[-300:]}")
    for meta in metas:
        source = files_dir(agent_id, meta["id"])
        dest = f"{dest_root}/{meta['id']}"
        await _cmd(docker, "exec", container, "rm", "-rf", dest)
        code, out = await _cmd(docker, "cp", str(source), f"{container}:{dest}")
        if code != 0:
            raise AttachmentError(f"附件复制到运行时失败: {out[-300:]}")
