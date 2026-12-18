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


async def test_todo_limit_10(client: httpx.AsyncClient, agent: dict) -> None:
    aid = agent["id"]
    tasks = [{"title": f"待做 {index}", "status": "todo"} for index in range(10)]
    resp = await client.put(f"/api/agents/{aid}/tasks", json={"tasks": tasks})
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 10

    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={"tasks": tasks + [{"title": "第 11 条", "status": "todo"}]},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "10" in resp.json()["error"]["message"]


async def test_auto_archive_old_done(client: httpx.AsyncClient, agent: dict) -> None:
    aid = agent["id"]
    tasks = [{"title": f"完成 {index}", "status": "done"} for index in range(7)]
    resp = await client.put(f"/api/agents/{aid}/tasks", json={"tasks": tasks})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 5
    assert len(body["archived"]) == 2
    assert all(item["archived_at"] for item in body["archived"])

    # 归档任务保留，后续 PUT 不会丢失
    fetched = (await client.get(f"/api/agents/{aid}/tasks")).json()
    assert len(fetched["items"]) == 5
    assert len(fetched["archived"]) == 2


async def test_archive_task_and_preserve_updated_at(
    client: httpx.AsyncClient, agent: dict
) -> None:
    aid = agent["id"]
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={"tasks": [{"title": "做 A", "status": "todo"}]},
    )
    task = resp.json()["items"][0]
    updated_at = task["updated_at"]

    # 未改动的任务 updated_at 不变
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={
            "tasks": [
                {"id": task["id"], "title": "做 A", "status": "todo"},
                {"title": "做 B", "status": "todo"},
            ]
        },
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    first = next(item for item in items if item["id"] == task["id"])
    assert first["updated_at"] == updated_at

    # 手动归档
    resp = await client.put(
        f"/api/agents/{aid}/tasks",
        json={
            "tasks": [
                {"id": task["id"], "title": "做 A", "status": "todo", "archived": True},
            ]
        },
    )
    assert resp.status_code == 200
    assert resp.json()["items"] == []
    assert resp.json()["archived"][0]["id"] == task["id"]


async def test_tasks_unknown_agent(client: httpx.AsyncClient) -> None:
    resp = await client.get(
        "/api/agents/00000000-0000-0000-0000-000000000000/tasks"
    )
    assert resp.status_code == 404
