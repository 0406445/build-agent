"""Workspace 操作：git 快照 / diff / 文件浏览 / 撤回代码。全部用 subprocess，不 import 用户代码。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from app.core.errors import AppError

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", ".pytest_cache"}
MAX_FILE_BYTES = 256 * 1024
# 草稿基线：diff 永远相对它（而不是每轮提交后的 HEAD），这样代码面板一直能看到草稿累计改动
BASE_REF = "refs/builder/base"


def _git(workspace: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )


def _rev_parse(workspace: Path, rev: str) -> str:
    result = _git(workspace, "rev-parse", "--verify", "--quiet", rev)
    return result.stdout.strip() if result.returncode == 0 else ""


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


def ensure_base(workspace: Path) -> str:
    """确保基线 ref 存在：记录第一次打基线时的 HEAD。"""
    if not workspace.is_dir():
        return ""
    ensure_repo(workspace)
    workspace_config = workspace / ".git" / "config"
    if workspace_config.exists():
        _git(workspace, "config", "user.email", "builder@local")
        _git(workspace, "config", "user.name", "Agent Builder")
    exclude = workspace / ".git" / "info" / "exclude"
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        text = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if ".attachments/" not in text:
            suffix = "" if not text or text.endswith("\n") else "\n"
            exclude.write_text(text + suffix + ".attachments/\n", encoding="utf-8")
    except OSError:
        pass
    base = _rev_parse(workspace, BASE_REF)
    if base:
        return base
    if not _rev_parse(workspace, "HEAD"):
        ensure_git(workspace, "init baseline")
    head = _rev_parse(workspace, "HEAD")
    if head:
        _git(workspace, "update-ref", BASE_REF, head)
    return head


def commit_snapshot(workspace: Path) -> str:
    ensure_git(workspace, "builder turn")
    result = _git(workspace, "rev-parse", "HEAD")
    return result.stdout.strip() if result.returncode == 0 else ""


def commit_turn(workspace: Path, label: str = "builder turn") -> str:
    """把工作区当前改动提交为一个 git commit；没有改动返回空字符串。"""
    ensure_base(workspace)
    status = _git(workspace, "status", "--porcelain", "-uall").stdout.strip()
    if not status:
        return ""
    _git(workspace, "add", "-A")
    result = _git(workspace, "commit", "-m", label)
    if result.returncode != 0:
        return ""
    return _rev_parse(workspace, "HEAD")


def revert_turn(workspace: Path, commit: str) -> None:
    """撤回某轮 Builder 的代码提交；后续提交改到同一文件时拒绝并提示先撤回更新的消息。"""
    ensure_base(workspace)
    if not commit or not _rev_parse(workspace, commit):
        raise AppError("VALIDATION_ERROR", "可撤回的代码快照不存在", status_code=400)
    # 先保存当前未提交改动，避免 reset / revert 丢失
    if _git(workspace, "status", "--porcelain", "-uall").stdout.strip():
        commit_turn(workspace, "checkpoint before revert")
    head = _rev_parse(workspace, "HEAD")
    if head == commit:
        parent = _rev_parse(workspace, f"{commit}^")
        if not parent:
            raise AppError("CONFLICT", "无法撤回初始基线提交", status_code=409)
        result = _git(workspace, "reset", "--hard", parent)
        if result.returncode != 0:
            raise AppError(
                "CONFLICT",
                f"撤回代码失败：{result.stderr.strip()[:200] or 'git reset 失败'}",
                status_code=409,
            )
        return
    ancestor = _git(workspace, "merge-base", "--is-ancestor", commit, head)
    if ancestor.returncode != 0:
        raise AppError(
            "CONFLICT",
            "该消息的代码快照已不在当前历史中，无法撤回",
            status_code=409,
        )
    result = _git(workspace, "revert", "--no-edit", commit)
    if result.returncode != 0:
        _git(workspace, "revert", "--abort")
        raise AppError(
            "CONFLICT",
            "撤回失败：后续消息也改动了相同文件，请先撤回更新的消息。",
            status_code=409,
        )


def _changed_files(workspace: Path, base: str) -> dict[str, str]:
    result = _git(workspace, "diff", "--name-status", base, "--", ".")
    statuses: dict[str, str] = {}
    code_map = {
        "A": "added",
        "M": "modified",
        "D": "deleted",
        "R": "renamed",
        "C": "copied",
        "T": "modified",
    }
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0][:1]
        path = parts[-1].strip()
        statuses[path] = code_map.get(code, "modified")
    # 补充 git status 里的未跟踪文件（含空文件等）
    untracked = _git(workspace, "status", "--porcelain", "-uall").stdout
    for line in untracked.splitlines():
        if len(line) < 4:
            continue
        code = line[:2].strip()
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path not in statuses:
            statuses[path] = "added" if code == "??" else code_map.get(code[:1], "modified")
    return statuses


def git_diff(workspace: Path) -> dict[str, Any]:
    if not workspace.is_dir():
        raise AppError("NOT_FOUND", "workspace not found", status_code=404)
    base = ensure_base(workspace) or "HEAD"
    # intent-to-add 让新文件也出现在 diff 里
    _git(workspace, "add", "-N", ".")
    patch = _git(workspace, "diff", "--no-color", base, "--", ".").stdout
    numstat = _git(workspace, "diff", "--numstat", base, "--", ".").stdout
    statuses = _changed_files(workspace, base)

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
