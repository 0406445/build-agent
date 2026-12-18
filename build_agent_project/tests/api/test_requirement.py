"""需求摘要：GET/PUT requirement，不再有确认门禁，也不拦 Build。"""

from __future__ import annotations

import httpx


async def _put(client: httpx.AsyncClient, agent_id: str, **body) -> httpx.Response:
    return await client.put(f"/api/agents/{agent_id}/requirement", json=body)


async def test_new_agent_requirement_empty(client: httpx.AsyncClient, agent: dict) -> None:
    resp = await client.get(f"/api/agents/{agent['id']}/requirement")
    assert resp.status_code == 200
    body = resp.json()
    assert not body["goal"]
    assert "confirmed_at" not in body


async def test_build_not_blocked_by_requirement(
    client: httpx.AsyncClient, agent: dict, monkeypatch
) -> None:
    """需求摘要不再是门禁：没写需求摘要也能发起 Build。"""
    import app.api.routes.builds as builds_module

    async def _noop(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr(builds_module, "run_build", _noop)
    resp = await client.post(f"/api/agents/{agent['id']}/builds", json={})
    assert resp.status_code == 202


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
    body = resp.json()
    assert body["goal"] == "回答订单问题"
    assert body["open_questions"][0]["text"] == "支持退款吗？"

    resp = await _put(
        client,
        aid,
        goal="回答订单与物流问题",
        acceptance=["能查询订单", "能查物流"],
        open_questions=[{"text": "支持退款吗？", "resolved": True}],
        constraints=["仅中文"],
    )
    assert resp.status_code == 200
    fetched = (await client.get(f"/api/agents/{aid}/requirement")).json()
    assert fetched["goal"] == "回答订单与物流问题"
    assert fetched["constraints"] == ["仅中文"]
    assert fetched["open_questions"][0]["resolved"] is True


async def test_confirm_endpoint_removed(client: httpx.AsyncClient, agent: dict) -> None:
    resp = await client.post(f"/api/agents/{agent['id']}/requirement/confirm")
    assert resp.status_code in (404, 405)
