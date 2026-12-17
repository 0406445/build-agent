"""发布 / 回滚状态机（CONTRACTS §2.5 / §3.1 / §3.2 / §9）。"""

from __future__ import annotations

import uuid

import pytest_asyncio
from sqlalchemy import select

from app.models import AgentVersion


async def _make_version(db, agent_id: str, number: int, status: str) -> str:
    v = AgentVersion(
        agent_id=uuid.UUID(agent_id), number=number, status=status, source="local"
    )
    db.add(v)
    await db.commit()
    return str(v.id)


async def _statuses(client, agent_id: str) -> dict[int, str]:
    r = await client.get(f"/api/agents/{agent_id}/versions")
    assert r.status_code == 200
    return {v["number"]: v["status"] for v in r.json()["items"]}


async def _publish(client, agent_id: str, version_id: str, note: str | None = None):
    body = {"agent_version_id": version_id}
    if note:
        body["note"] = note
    return await client.post(f"/api/agents/{agent_id}/publish", json=body)


async def _active_count(client, agent_id: str) -> int:
    r = await client.get(f"/api/agents/{agent_id}/releases", params={"limit": 100})
    return sum(1 for x in r.json()["items"] if x["active"])


@pytest_asyncio.fixture
async def v1(db, agent) -> str:
    """agent 创建时自带 number=1 的 draft 版本，直接置为 draft_validated。"""
    row = await db.scalar(
        select(AgentVersion).where(
            AgentVersion.agent_id == uuid.UUID(agent["id"]), AgentVersion.number == 1
        )
    )
    row.status = "draft_validated"
    await db.commit()
    return str(row.id)


async def test_active_404_when_unpublished(client, agent):
    r = await client.get(f"/api/agents/{agent['id']}/releases/active")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


async def test_publish_draft_rejected(client, db, agent):
    vid = await _make_version(db, agent["id"], 2, "draft")
    r = await _publish(client, agent["id"], vid)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "PUBLISH_REQUIRES_VALIDATION"
    assert (await client.get(f"/api/agents/{agent['id']}/releases")).json()["items"] == []
    assert (await _statuses(client, agent["id"]))[2] == "draft"


async def test_publish_validated_and_duplicate(client, agent, v1):
    r = await _publish(client, agent["id"], v1, note="first")
    assert r.status_code == 201
    body = r.json()
    assert body["active"] is True
    assert body["agent_version_id"] == v1
    assert body["agent_id"] == agent["id"]
    assert body["note"] == "first"
    assert (await _statuses(client, agent["id"]))[1] == "published"

    active = await client.get(f"/api/agents/{agent['id']}/releases/active")
    assert active.status_code == 200
    assert active.json()["id"] == body["id"]

    dup = await _publish(client, agent["id"], v1)
    assert dup.status_code == 409
    assert (await _active_count(client, agent["id"])) == 1


async def test_publish_unknown_or_foreign_version_404(client, db, agent, v1):
    r = await _publish(client, agent["id"], str(uuid.uuid4()))
    assert r.status_code == 404

    other = (
        await client.post("/api/agents", json={"name": "Other"})
    ).json()
    foreign = await _make_version(db, other["id"], 2, "draft_validated")
    r = await _publish(client, agent["id"], foreign)
    assert r.status_code == 404


async def test_publish_v2_archives_v1_then_rollback(client, db, agent, v1):
    aid = agent["id"]
    rel1 = (await _publish(client, aid, v1)).json()

    v2 = await _make_version(db, aid, 2, "draft_validated")
    r2 = await _publish(client, aid, v2)
    assert r2.status_code == 201
    rel2 = r2.json()
    assert rel2["active"] is True

    assert await _statuses(client, aid) == {1: "archived", 2: "published"}
    active = (await client.get(f"/api/agents/{aid}/releases/active")).json()
    assert active["id"] == rel2["id"]
    assert active["agent_version_id"] == v2

    # releases：两条、最新在前，仅 v2 active
    items = (await client.get(f"/api/agents/{aid}/releases")).json()["items"]
    assert [i["id"] for i in items] == [rel2["id"], rel1["id"]]
    assert [i["active"] for i in items] == [True, False]

    # 回滚到 v1
    rb = await client.post(f"/api/agents/{aid}/rollback", json={"release_id": rel1["id"]})
    assert rb.status_code == 200
    assert rb.json()["id"] == rel1["id"]
    assert rb.json()["active"] is True
    assert await _statuses(client, aid) == {1: "published", 2: "archived"}
    assert await _active_count(client, aid) == 1
    active = (await client.get(f"/api/agents/{aid}/releases/active")).json()
    assert active["id"] == rel1["id"]

    # release 记录不可变：回滚后仍是两条，顺序不变
    items = (await client.get(f"/api/agents/{aid}/releases")).json()["items"]
    assert [i["id"] for i in items] == [rel2["id"], rel1["id"]]

    # 回滚到已 active 的 release
    again = await client.post(f"/api/agents/{aid}/rollback", json={"release_id": rel1["id"]})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CONFLICT"
    assert await _active_count(client, aid) == 1

    # 再前滚回 v2
    fwd = await client.post(f"/api/agents/{aid}/rollback", json={"release_id": rel2["id"]})
    assert fwd.status_code == 200
    assert await _statuses(client, aid) == {1: "archived", 2: "published"}
    assert await _active_count(client, aid) == 1


async def test_rollback_foreign_release_404(client, db, agent, v1):
    other = (
        await client.post("/api/agents", json={"name": "Other"})
    ).json()
    ov = await _make_version(db, other["id"], 2, "draft_validated")
    other_rel = (await _publish(client, other["id"], ov)).json()
    await _publish(client, agent["id"], v1)

    r = await client.post(
        f"/api/agents/{agent['id']}/rollback", json={"release_id": other_rel["id"]}
    )
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"
    # 他人 release 不受影响，本 agent active 不变
    assert (await client.get(f"/api/agents/{other['id']}/releases/active")).json()["id"] == other_rel["id"]
    assert await _active_count(client, agent["id"]) == 1


async def test_rollback_unknown_release_404(client, agent):
    r = await client.post(
        f"/api/agents/{agent['id']}/rollback", json={"release_id": str(uuid.uuid4())}
    )
    assert r.status_code == 404


async def test_releases_unknown_agent_404(client):
    missing = uuid.uuid4()
    assert (await client.get(f"/api/agents/{missing}/releases")).status_code == 404
    assert (await client.get(f"/api/agents/{missing}/releases/active")).status_code == 404
