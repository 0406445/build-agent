"""Zip archive upload: runtime whitelist, design.json, and security checks."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import httpx

from app.core.config import get_settings


def _zip(files: dict[str, bytes | str], *, symlinks: set[str] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            data = content.encode() if isinstance(content, str) else content
            if symlinks and name in symlinks:
                info = zipfile.ZipInfo(name)
                info.external_attr = (0o120777 << 16)
                archive.writestr(info, data)
            else:
                archive.writestr(name, data)
    return buffer.getvalue()


async def _upload(client: httpx.AsyncClient, agent_id: str, data: bytes) -> httpx.Response:
    return await client.post(
        f"/api/agents/{agent_id}/code/archive",
        files={"file": ("agent.zip", data, "application/zip")},
    )


async def test_archive_upload_filters_runtime_files(client: httpx.AsyncClient, agent: dict) -> None:
    data = _zip(
        {
            "langgraph.json": '{"dependencies":["."],"graphs":{"agent":"./agent/graph.py:graph"}}',
            "agent/graph.py": "graph = None\n",
            "agent/tools.py": "TOOLS = []\n",
            "design.json": '{"contract":{"outcome":"demo"}}',
            ".env": "LLM_API_KEY=secret\n",
            "agent/.env": "SECRET=1\n",
            "skills/x/SKILL.md": "should not upload",
            "agent/__pycache__/x.pyc": b"pyc",
            "README.md": "not runtime",
        }
    )
    resp = await _upload(client, agent["id"], data)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["files_count"] == 4
    assert body["snapshot_id"]

    workspace = Path(get_settings().workspaces_path) / body["draft"]["workspace"].split("/")[-1]
    assert (workspace / "langgraph.json").is_file()
    assert (workspace / "agent" / "graph.py").is_file()
    assert (workspace / "design.json").is_file()
    assert not (workspace / ".env").exists()
    assert not (workspace / "agent" / ".env").exists()
    assert not (workspace / "skills").exists()
    assert not (workspace / "agent" / "__pycache__").exists()
    assert not (workspace / "README.md").exists()


async def test_archive_upload_strips_common_root_folder(client: httpx.AsyncClient, agent: dict) -> None:
    data = _zip(
        {
            "my-agent/langgraph.json": "{}",
            "my-agent/agent/graph.py": "graph = None\n",
            "my-agent/design.json": "{}",
            "my-agent/ignore.txt": "no",
        }
    )
    resp = await _upload(client, agent["id"], data)
    assert resp.status_code == 202, resp.text
    assert resp.json()["files_count"] == 3


async def test_archive_upload_rejects_invalid_and_unsafe(client: httpx.AsyncClient, agent: dict) -> None:
    aid = agent["id"]

    resp = await _upload(client, aid, b"not a zip")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    resp = await _upload(client, aid, _zip({"../evil.txt": "x"}))
    assert resp.status_code == 400

    resp = await _upload(client, aid, _zip({"/etc/passwd": "x"}))
    assert resp.status_code == 400

    resp = await _upload(client, aid, _zip({"agent/link.py": "/etc/passwd"}, symlinks={"agent/link.py"}))
    assert resp.status_code == 400

    resp = await _upload(client, aid, _zip({"README.md": "nothing runtime"}))
    assert resp.status_code == 400


async def test_archive_upload_agent_404(client: httpx.AsyncClient) -> None:
    import uuid

    resp = await _upload(client, str(uuid.uuid4()), _zip({"langgraph.json": "{}"}))
    assert resp.status_code == 404
