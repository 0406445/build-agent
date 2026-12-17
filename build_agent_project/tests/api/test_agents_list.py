async def test_list_agents_empty(client):
    r = await client.get("/api/agents")
    assert r.status_code == 200
    assert r.json() == {"items": [], "next_cursor": None}


async def test_list_agents_after_create(client):
    for n in ("a", "b"):
        assert (await client.post("/api/agents", json={"name": n})).status_code == 201
    r = await client.get("/api/agents")
    assert r.status_code == 200
    body = r.json()
    assert [a["name"] for a in body["items"]] == ["b", "a"]
    assert body["next_cursor"] is None
    for item in body["items"]:
        assert "project_id" not in item


async def test_list_agents_pagination_limit_1(client):
    ids = [
        (await client.post("/api/agents", json={"name": n})).json()["id"] for n in ("a", "b", "c")
    ]
    seen, cursor = [], None
    for _ in range(3):
        params = {"limit": 1}
        if cursor:
            params["cursor"] = cursor
        r = await client.get("/api/agents", params=params)
        assert r.status_code == 200
        body = r.json()
        assert len(body["items"]) == 1
        assert "project_id" not in body["items"][0]
        seen.append(body["items"][0]["id"])
        cursor = body["next_cursor"]
        if len(seen) < 3:
            assert cursor
    assert cursor is None
    assert seen == list(reversed(ids))


async def test_isolation_between_tests(client):
    assert (await client.get("/api/agents")).json()["items"] == []
