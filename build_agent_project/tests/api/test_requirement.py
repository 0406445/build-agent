"""需求确认门禁：GET/PUT requirement、confirm、build 409。"""

from __future__ import annotations

import httpx


async def _put(client: httpx.AsyncClient, agent_id: str, **body) -> httpx.Response:
    return await client.put(f"/api/agents/{agent_id}/requirement", json=body)


async def test_new_agent_requirement_empty(client: httpx.AsyncClient, agent: dict) -> None:
    resp = await client.get(f"/api/agents/{agent['id']}/requirement")
    assert resp.status_code == 200
    body = resp.json()
    assert not body["goal"]
    assert body["confirmed_at"] is None


async def test_build_blocked_until_confirmed(client: httpx.AsyncClient, agent: dict) -> None:
    resp = await client.post(f"/api/agents/{agent['id']}/builds", json={})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "REQUIREMENT_NOT_CONFIRMED"


async def test_requirement_lifecycle(client: httpx.AsyncClient, agent: dict) -> None:
    aid = agent["id"]

    resp = await _put(
        client,
        aid,
        goal="回答订单问题",
        acceptance=["能查询订单"],
        open_questions=[{"text": "支持退款吗？", "resolved": False}],
    )
    assert resp.status_code == 200
    assert resp.json()["confirmed_at"] is None

    # 有未解决问题 -> 400
    resp = await client.post(f"/api/agents/{aid}/requirement/confirm")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # 解决后 confirm -> 200
    resp = await _put(
        client,
        aid,
        goal="回答订单问题",
        acceptance=["能查询订单"],
        open_questions=[{"text": "支持退款吗？", "resolved": True}],
    )
    assert resp.status_code == 200
    resp = await client.post(f"/api/agents/{aid}/requirement/confirm")
    assert resp.status_code == 200
    assert resp.json()["confirmed_at"] is not None

    # 只改 constraints 不重置
    resp = await _put(
        client,
        aid,
        goal="回答订单问题",
        acceptance=["能查询订单"],
        open_questions=[{"text": "支持退款吗？", "resolved": True}],
        constraints=["仅中文"],
    )
    assert resp.status_code == 200
    assert resp.json()["confirmed_at"] is not None
    assert (await client.get(f"/api/agents/{aid}/requirement")).json()["confirmed_at"] is not None

    # 改 goal 重置
    resp = await _put(
        client,
        aid,
        goal="回答订单与物流问题",
        acceptance=["能查询订单"],
        open_questions=[{"text": "支持退款吗？", "resolved": True}],
        constraints=["仅中文"],
    )
    assert resp.status_code == 200
    assert resp.json()["confirmed_at"] is None


async def test_confirm_empty_goal_rejected(client: httpx.AsyncClient, agent: dict) -> None:
    resp = await client.post(f"/api/agents/{agent['id']}/requirement/confirm")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
