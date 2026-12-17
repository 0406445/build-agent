"""agentbuilder-offline tests: scaffold / check / pack / push."""

from __future__ import annotations

import json
import os
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

OFFLINE_ROOT = Path(__file__).resolve().parents[1]
if str(OFFLINE_ROOT) not in sys.path:
    sys.path.insert(0, str(OFFLINE_ROOT))

from local_agent import bundle, check, cli, scaffold, store  # noqa: E402


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "my-agent"
    scaffold.init_project(root, name="报销助手")
    return root


def test_init_copies_template_and_config(tmp_path: Path) -> None:
    root = _project(tmp_path)
    assert (root / "langgraph.json").is_file()
    assert (root / "agent" / "graph.py").is_file()
    assert (root / "agent" / "tools.py").is_file()
    assert (root / "pyproject.toml").is_file()
    config = store.read_config(root)
    assert config["name"] == "报销助手"

    with pytest.raises(scaffold.ScaffoldError):
        scaffold.init_project(root, name="again")
    scaffold.init_project(root, name="again", force=True)


def test_check_static_ok_and_warnings(tmp_path: Path) -> None:
    root = _project(tmp_path)
    result = check.check_project(root, run_runtime=False)
    assert result["ok"] is True
    codes = {item["code"] for item in result["warnings"]}
    assert "DESIGN_MISSING" in codes
    assert "agent/graph.py" in result["files"]
    assert "langgraph.json" in result["files"]


def test_check_bad_langgraph_fails(tmp_path: Path) -> None:
    root = _project(tmp_path)
    (root / "langgraph.json").write_text('{"graphs": {"agent": "./agent/nope.py:graph"}}', encoding="utf-8")
    result = check.check_project(root, run_runtime=False)
    assert result["ok"] is False
    assert any(item["code"] == "GRAPH_FILE_MISSING" for item in result["errors"])


def test_check_design_issues_are_reported(tmp_path: Path) -> None:
    root = _project(tmp_path)
    (root / "design.json").write_text(
        json.dumps(
            {
                "contract": {"outcome": ""},
                "scenarios": [{"name": "报销", "disposition": "active"}],
                "flows": [],
                "implementation_map": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = check.check_project(root, run_runtime=False)
    codes = {item["code"] for item in result["warnings"]}
    assert "CONTRACT_OUTCOME_MISSING" in codes
    assert "SCENARIO_FLOW_MISSING" in codes


def test_check_runtime_strips_llm_env_and_parses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _project(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    payload = {
        "graphs": {
            "agent": {
                "module": "agent.graph",
                "attr": "graph",
                "nodes": 4,
                "edges": 4,
                "node_ids": ["__end__", "__start__", "agent", "tools"],
            }
        },
        "tools": [],
        "labels": {"agent": {"node_labels": True, "edge_labels": True}},
    }
    fake_uv.write_text(
        "#!/bin/sh\n"
        'if [ -n "$LLM_API_KEY" ]; then echo "LLM_API_KEY leaked" >&2; exit 1; fi\n'
        f"printf '%s\\n' '{json.dumps(payload)}'\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    monkeypatch.setenv("LLM_API_KEY", "secret-should-be-removed")

    result = check.check_project(root, run_runtime=True)
    assert result["ok"] is True, result["errors"]
    assert result["graphs"]["agent"]["nodes"] == 4
    assert result["tools"] == []


def test_pack_includes_runtime_and_excludes_secrets_and_junk(tmp_path: Path) -> None:
    root = _project(tmp_path)
    (root / ".env").write_text("LLM_API_KEY=secret\n", encoding="utf-8")
    (root / "agent" / ".env").write_text("OTHER=secret\n", encoding="utf-8")
    (root / "skills").mkdir()
    (root / "skills" / "x.md").write_text("not runtime", encoding="utf-8")
    (root / "agent" / "__pycache__").mkdir()
    (root / "agent" / "__pycache__" / "graph.pyc").write_bytes(b"pyc")
    (root / "design.json").write_text("{}", encoding="utf-8")

    archive_bytes, files = bundle.build_zip(root)
    with zipfile.ZipFile(__import__("io").BytesIO(archive_bytes)) as archive:
        names = set(archive.namelist())

    assert "agent/graph.py" in names
    assert "langgraph.json" in names
    assert "design.json" in names
    assert "pyproject.toml" in names
    assert ".env" not in names
    assert "agent/.env" not in names
    assert "skills/x.md" not in names
    assert not any(name.endswith(".pyc") for name in names)
    assert ".agentbuilder/agent.json" not in names
    assert set(files) == names


def test_push_dry_run_lists_files_without_network(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path)
    rc = cli.main(
        [
            "--json",
            "push",
            str(root),
            "--agent-id",
            "agent-1",
            "--server",
            "http://127.0.0.1:1",
            "--dry-run",
        ]
    )
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True
    assert "agent/graph.py" in data["files"]
    assert data["target"].endswith("/api/agents/agent-1/code/archive")


def test_push_confirm_uploads_multipart_and_saves_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _project(tmp_path)
    captured: dict[str, object] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            captured["path"] = self.path
            captured["token"] = self.headers.get("X-API-Key")
            captured["content_type"] = self.headers.get("Content-Type")
            captured["body"] = body
            payload = json.dumps(
                {"files_count": 3, "snapshot_id": "snap-1", "draft": {"id": "d1"}}
            ).encode()
            self.send_response(202)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args) -> None:  # noqa: D401
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        rc = cli.main(
            [
                "--json",
                "push",
                str(root),
                "--agent-id",
                "agent-1",
                "--server",
                f"http://127.0.0.1:{server.server_port}",
                "--token",
                "test-token",
                "--confirm",
            ]
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert rc == 0
    result = json.loads(capsys.readouterr().out)
    assert result["files_count"] == 3
    assert captured["path"] == "/api/agents/agent-1/code/archive"
    assert captured["token"] == "test-token"
    assert "multipart/form-data" in str(captured["content_type"])
    assert b'name="file"' in captured["body"]
    assert b"PK\x03\x04" in captured["body"]

    config = store.read_config(root)
    assert config["agent_id"] == "agent-1"
    assert config["server"].endswith(f"127.0.0.1:{server.server_port}/api")
