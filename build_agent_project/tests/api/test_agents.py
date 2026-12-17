import asyncio
import uuid

from sqlalchemy import func, select

from app.models import AgentVersion, Draft


async def _create(client, **body):
    return await client.post("/api/agents", json=body)


async def test_create_agent(client):
    r = await _create(client, name="My Agent")
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "My Agent"
    assert body["slug"] == "my-agent"
    assert "project_id" not in body


async def test_auto_slug_dedup(client):
    s1 = (await _create(client, name="Agent")).json()["slug"]
    s2 = (await _create(client, name="Agent")).json()["slug"]
    assert (s1, s2) == ("agent", "agent-2")


async def test_explicit_duplicate_slug_conflict(client):
    assert (await _create(client, name="A", slug="dup")).status_code == 201
    r = await _create(client, name="B", slug="dup")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CONFLICT"


async def test_create_side_effects(client, db):
    agent = (await _create(client, name="A")).json()
    agent_id = uuid.UUID(agent["id"])

    drafts = (await db.scalars(select(Draft).where(Draft.agent_id == agent_id))).all()
    assert len(drafts) == 1
    assert drafts[0].workspace == f"workspaces/{agent_id}"

    versions = (
        await db.scalars(select(AgentVersion).where(AgentVersion.agent_id == agent_id))
    ).all()
    assert len(versions) == 1
    assert versions[0].number == 1
    assert versions[0].status == "draft"

    assert await db.scalar(select(func.count()).select_from(Draft)) == 1


async def test_get_agent_and_404(client, agent):
    r = await client.get(f"/api/agents/{agent['id']}")
    assert r.status_code == 200
    assert r.json()["id"] == agent["id"]
    r = await client.get(f"/api/agents/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


async def test_list_agents_paginated(client):
    ids = [
        (await _create(client, name=n)).json()["id"] for n in ("a", "b", "c")
    ]
    r = await client.get("/api/agents", params={"limit": 2})
    body = r.json()
    assert [a["id"] for a in body["items"]] == [ids[2], ids[1]]
    assert body["next_cursor"]
    r = await client.get(
        "/api/agents",
        params={"limit": 2, "cursor": body["next_cursor"]},
    )
    body = r.json()
    assert [a["id"] for a in body["items"]] == [ids[0]]
    assert body["next_cursor"] is None


async def test_patch_agent_renames_and_bumps_updated_at(client, agent):
    await asyncio.sleep(0.01)
    r = await client.patch(f"/api/agents/{agent['id']}", json={"name": "Renamed"})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Renamed"
    assert body["slug"] == agent["slug"]
    assert body["updated_at"] != agent["updated_at"]
    assert body["updated_at"] > agent["updated_at"]
    assert body["created_at"] == agent["created_at"]


async def test_patch_agent_404(client):
    r = await client.patch(f"/api/agents/{uuid.uuid4()}", json={"name": "x"})
    assert r.status_code == 404


async def test_patch_agent_blank_name_rejected(client, agent):
    r = await client.patch(f"/api/agents/{agent['id']}", json={"name": ""})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
