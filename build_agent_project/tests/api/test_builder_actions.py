"""Builder 消息操作：分支新对话 / 撤回代码。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import select

from app.models.agent import Draft
from app.models.build import WorkspaceSnapshot
from app.models.builder import BuilderMessage
from app.services.code_source import workspace_dir
from app.services.workspace import commit_turn, git_diff


async def _create_session(client: httpx.AsyncClient, agent_id: str) -> dict:
    resp = await client.post(
        f"/api/agents/{agent_id}/builder/sessions", json={"title": "测试会话"}
    )
    assert resp.status_code == 201
    return resp.json()


async def test_branch_from_message(
    client: httpx.AsyncClient, agent: dict, db
) -> None:
    session = await _create_session(client, agent["id"])
    sid = uuid.UUID(session["id"])
    first = uuid.uuid4()
    second = uuid.uuid4()
    third = uuid.uuid4()
    base_time = datetime.now(timezone.utc)
    db.add_all(
        [
            BuilderMessage(
                id=first,
                session_id=sid,
                role="user",
                content="第一问",
                created_at=base_time,
            ),
            BuilderMessage(
                id=second,
                session_id=sid,
                role="assistant",
                content="第一答",
                created_at=base_time + timedelta(seconds=1),
            ),
            BuilderMessage(
                id=third,
                session_id=sid,
                role="user",
                content="第二问",
                created_at=base_time + timedelta(seconds=2),
            ),
        ]
    )
    await db.commit()

    resp = await client.post(
        f"/api/builder/sessions/{sid}/messages/{second}/branch"
    )
    assert resp.status_code == 201
    body = resp.json()
    new_session = body["session"]
    assert new_session["id"] != session["id"]
    assert "分支" in new_session["title"]
    assert new_session["external_session_id"] is None
    assert [m["content"] for m in body["messages"]] == ["第一问", "第一答"]

    # 新会话独立存在且只包含截至所选消息的历史
    detail = await client.get(f"/api/builder/sessions/{new_session['id']}")
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 2


async def test_branch_from_tool_message_rejected(
    client: httpx.AsyncClient, agent: dict, db
) -> None:
    session = await _create_session(client, agent["id"])
    sid = uuid.UUID(session["id"])
    tool_id = uuid.uuid4()
    db.add(
        BuilderMessage(
            id=tool_id, session_id=sid, role="tool", content="tool output"
        )
    )
    await db.commit()
    resp = await client.post(
        f"/api/builder/sessions/{sid}/messages/{tool_id}/branch"
    )
    assert resp.status_code == 400


async def test_revert_message_code(
    client: httpx.AsyncClient, agent: dict, db
) -> None:
    aid = uuid.UUID(agent["id"])
    draft = await db.scalar(select(Draft).where(Draft.agent_id == aid))
    assert draft is not None
    workspace: Path = workspace_dir(draft)
    graph = workspace / "agent" / "graph.py"
    original = graph.read_text(encoding="utf-8")
    graph.write_text(original + "\n# builder change\n", encoding="utf-8")
    commit = commit_turn(workspace, "builder turn test")
    assert commit
    assert any(item["path"] == "agent/graph.py" for item in git_diff(workspace)["files"])

    session = await _create_session(client, agent["id"])
    sid = uuid.UUID(session["id"])
    assistant_id = uuid.uuid4()
    db.add(
        BuilderMessage(
            id=assistant_id,
            session_id=sid,
            role="assistant",
            content="改好了",
        )
    )
    db.add(
        WorkspaceSnapshot(
            session_id=sid,
            draft_id=draft.id,
            message_id=assistant_id,
            git_commit=commit,
            diff="test",
        )
    )
    await db.commit()

    detail = await client.get(f"/api/builder/sessions/{sid}")
    messages = detail.json()["messages"]
    assert messages[0]["code_changed"] is True

    resp = await client.post(
        f"/api/builder/sessions/{sid}/messages/{assistant_id}/revert-code"
    )
    assert resp.status_code == 200
    assert resp.json()["files"] == []
    assert graph.read_text(encoding="utf-8") == original

    detail = await client.get(f"/api/builder/sessions/{sid}")
    assert detail.json()["messages"][0]["code_changed"] is False
    # 再次撤回 -> 400
    resp = await client.post(
        f"/api/builder/sessions/{sid}/messages/{assistant_id}/revert-code"
    )
    assert resp.status_code == 400
