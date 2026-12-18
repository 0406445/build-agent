"""Builder 任务板：GET/PUT tasks（面板只读，Builder 脚本全量写入）。"""

from __future__ import annotations

import httpx


async def test_new_agent_tasks_empty(client: httpx.AsyncClient, agent: dict) -> None:
    resp = await client.get(f"/api/agents/{agent['id']}/tasks")
    assert resp.status_code == 200
    assert resp.json()["items"] == []


async def test_tasks_put_and_get(client: httpx.AsyncClient, agent: dict) -> None:
    aid = agent["id"]
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={
            "tasks": [
                {"title": "接知识库", "status": "doing", "detail": "RAG"},
                {"title": "补 smoke", "status": "todo"},
            ]
        },
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert [item["title"] for item in items] == ["接知识库", "补 smoke"]
    assert all(item["id"] for item in items)
    assert items[0]["status"] == "doing"
    assert items[0]["source"] == "builder"
    created_at = items[0]["created_at"]

    # 带回 id 更新：保留 created_at，替换状态和顺序
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={
            "tasks": [
                {"id": items[0]["id"], "title": "接知识库", "status": "done", "detail": "已通过"},
            ]
        },
    )
    assert resp.status_code == 200
    updated = resp.json()["items"]
    assert len(updated) == 1
    assert updated[0]["id"] == items[0]["id"]
    assert updated[0]["status"] == "done"
    assert updated[0]["detail"] == "已通过"
    assert updated[0]["created_at"] == created_at

    fetched = await client.get(f"/api/agents/{aid}/tasks")
    assert fetched.status_code == 200
    assert [item["id"] for item in fetched.json()["items"]] == [items[0]["id"]]


async def test_tasks_validation(client: httpx.AsyncClient, agent: dict) -> None:
    aid = agent["id"]
    # 非法状态
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={"tasks": [{"title": "x", "status": "unknown"}]},
    )
    assert resp.status_code == 422
    # 空白标题
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={"tasks": [{"title": "   "}]},
    )
    assert resp.status_code == 422
    # 重复 id 拒绝
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={"tasks": [{"id": "a", "title": "x"}, {"id": "a", "title": "y"}]},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_tasks_unknown_agent(client: httpx.AsyncClient) -> None:
    resp = await client.get(
        "/api/agents/00000000-0000-0000-0000-000000000000/tasks"
    )
    assert resp.status_code == 404
