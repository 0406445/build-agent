"""Project-local metadata: `.agentbuilder/agent.json`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT_NAME = ".agentbuilder"
CONFIG_FILE = "agent.json"


def config_path(root: Path) -> Path:
    return root / ROOT_NAME / CONFIG_FILE


def read_config(root: Path) -> dict[str, Any]:
    path = config_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_config(root: Path, data: dict[str, Any]) -> None:
    path = config_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = read_config(root)
    merged = {**existing, **{k: v for k, v in data.items() if v is not None}}
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def find_project_root(start: Path | None = None) -> Path | None:
    """Find the nearest ancestor containing langgraph.json or .agentbuilder/."""
    current = (start or Path.cwd()).expanduser().resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / "langgraph.json").is_file() or (candidate / ROOT_NAME).is_dir():
            return candidate
    return None
