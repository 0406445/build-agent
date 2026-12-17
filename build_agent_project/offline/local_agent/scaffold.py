"""Scaffold a local Agent project from the bundled minimal template."""

from __future__ import annotations

import shutil
from pathlib import Path

from . import store

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates" / "agent-template-min"


class ScaffoldError(RuntimeError):
    pass


def template_files() -> list[str]:
    if not TEMPLATE_DIR.is_dir():
        raise ScaffoldError(f"bundled template not found: {TEMPLATE_DIR}")
    return sorted(
        str(path.relative_to(TEMPLATE_DIR))
        for path in TEMPLATE_DIR.rglob("*")
        if path.is_file()
    )


def init_project(
    target: Path,
    *,
    name: str,
    agent_id: str | None = None,
    server: str | None = None,
    force: bool = False,
) -> dict:
    target = target.expanduser().resolve()
    if not TEMPLATE_DIR.is_dir():
        raise ScaffoldError(f"bundled template not found: {TEMPLATE_DIR}")

    existing_markers = [target / "langgraph.json", target / "agent" / "graph.py"]
    if not force and any(marker.exists() for marker in existing_markers):
        raise ScaffoldError(
            f"{target} 已经是 Agent 项目（存在 langgraph.json 或 agent/graph.py）；"
            "如确认覆盖请加 --force"
        )

    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for source in sorted(TEMPLATE_DIR.rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(TEMPLATE_DIR)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied += 1

    store.write_config(
        target,
        {
            "name": name,
            "agent_id": agent_id,
            "server": server,
        },
    )
    return {
        "root": str(target),
        "name": name,
        "files_copied": copied,
        "config": str(store.config_path(target)),
    }
