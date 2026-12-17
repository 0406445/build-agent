import uuid

from app.models import AgentVersion


async def test_list_versions(client, agent):
    r = await client.get(f"/api/agents/{agent['id']}/versions")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["number"] == 1
    assert items[0]["status"] == "draft"
    assert items[0]["agent_id"] == agent["id"]


async def test_list_versions_filter_by_status(client, db, agent):
    db.add(AgentVersion(agent_id=uuid.UUID(agent["id"]), number=2, status="published"))
    await db.commit()

    base = f"/api/agents/{agent['id']}/versions"
    all_items = (await client.get(base)).json()["items"]
    assert sorted(v["number"] for v in all_items) == [1, 2]

    pub = (await client.get(base, params={"status": "published"})).json()["items"]
    assert [v["number"] for v in pub] == [2]
    draft = (await client.get(base, params={"status": "draft"})).json()["items"]
    assert [v["number"] for v in draft] == [1]
    none = (await client.get(base, params={"status": "archived"})).json()["items"]
    assert none == []


async def test_list_versions_agent_404(client):
    r = await client.get(f"/api/agents/{uuid.uuid4()}/versions")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


async def test_get_version(client, agent):
    vid = (await client.get(f"/api/agents/{agent['id']}/versions")).json()["items"][0]["id"]
    r = await client.get(f"/api/versions/{vid}")
    assert r.status_code == 200
    assert r.json()["id"] == vid
    assert r.json()["status"] == "draft"


async def test_get_version_404(client):
    r = await client.get(f"/api/versions/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"
