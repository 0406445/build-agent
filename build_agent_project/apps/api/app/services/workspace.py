"""Workspace 操作：git 快照 / diff / 文件浏览。全部用 subprocess，不 import 用户代码。"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.errors import AppError

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", ".pytest_cache"}
MAX_FILE_BYTES = 256 * 1024


def _git(workspace: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )


def ensure_repo(workspace: Path) -> None:
    """只做 git init，不提交。diff 前绝不能提交，否则看不到改动。"""
    if not workspace.is_dir():
        return
    if not (workspace / ".git").exists():
        _git(workspace, "init")
        _git(workspace, "config", "user.email", "builder@local")
        _git(workspace, "config", "user.name", "Agent Builder")


def ensure_git(workspace: Path, message: str = "snapshot") -> None:
    """git init + 提交当前内容；用于导入代码后的基线。"""
    ensure_repo(workspace)
    _git(workspace, "add", "-A")
    _git(workspace, "commit", "-m", message, "--allow-empty")


def commit_snapshot(workspace: Path) -> str:
    ensure_git(workspace, "builder turn")
    result = _git(workspace, "rev-parse", "HEAD")
    return result.stdout.strip() if result.returncode == 0 else ""


def _changed_files(workspace: Path) -> dict[str, str]:
    result = _git(workspace, "status", "--porcelain", "-uall")
    statuses: dict[str, str] = {}
    code_map = {
        "??": "added",
        "A": "added",
        "M": "modified",
        "D": "deleted",
        "R": "renamed",
        "C": "copied",
    }
    for line in result.stdout.splitlines():
        if len(line) < 4:
            continue
        code = line[:2].strip() or line[0]
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        statuses[path] = code_map.get(code, "modified")
    return statuses


def git_diff(workspace: Path) -> dict[str, Any]:
    if not workspace.is_dir():
        raise AppError("NOT_FOUND", "workspace not found", status_code=404)
    ensure_repo(workspace)
    # intent-to-add 让新文件也出现在 diff 里
    _git(workspace, "add", "-N", ".")
    patch = _git(workspace, "diff", "--no-color", "--", ".").stdout
    numstat = _git(workspace, "diff", "--numstat", "--", ".").stdout
    statuses = _changed_files(workspace)

    files: list[dict[str, Any]] = []
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        files.append(
            {
                "path": path,
                "status": statuses.get(path, "modified"),
                "additions": int(added) if added.isdigit() else 0,
                "deletions": int(deleted) if deleted.isdigit() else 0,
            }
        )
    # 纯新增文件 numstat 有值；状态表里可能有未进 diff 的（如空文件）
    for path, status in statuses.items():
        if not any(item["path"] == path for item in files):
            files.append({"path": path, "status": status, "additions": 0, "deletions": 0})
    return {"patch": patch, "files": files}


def list_files(workspace: Path) -> list[dict[str, Any]]:
    if not workspace.is_dir():
        raise AppError("NOT_FOUND", "workspace not found", status_code=404)
    out: list[dict[str, Any]] = []
    for path in sorted(workspace.rglob("*")):
        if path.is_dir():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(workspace).parts):
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        out.append({"path": str(path.relative_to(workspace)), "size": size})
    return out


def read_file(workspace: Path, relative: str) -> dict[str, Any]:
    if not relative or relative.startswith("/") or ".." in Path(relative).parts:
        raise AppError("VALIDATION_ERROR", "invalid path", status_code=400)
    target = (workspace / relative).resolve()
    if not target.is_relative_to(workspace.resolve()):
        raise AppError("VALIDATION_ERROR", "path escapes workspace", status_code=400)
    if not target.is_file():
        raise AppError("NOT_FOUND", f"file {relative} not found", status_code=404)
    if target.stat().st_size > MAX_FILE_BYTES:
        raise AppError("VALIDATION_ERROR", "file too large", status_code=400)
    return {"path": relative, "content": target.read_text(encoding="utf-8", errors="replace")}
