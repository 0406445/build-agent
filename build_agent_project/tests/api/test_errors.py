import pytest


def _assert_envelope(body, code):
    assert set(body) == {"error"}
    err = body["error"]
    assert err["code"] == code
    assert "message" in err
    assert "request_id" in err


async def test_validation_error_missing_field(client):
    r = await client.post("/api/agents", json={})
    assert r.status_code == 422
    _assert_envelope(r.json(), "VALIDATION_ERROR")


async def test_validation_error_bad_slug(client):
    r = await client.post("/api/agents", json={"name": "a", "slug": "Bad Slug"})
    assert r.status_code == 422
    _assert_envelope(r.json(), "VALIDATION_ERROR")


async def test_validation_error_bad_limit(client):
    r = await client.get("/api/agents", params={"limit": 0})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_unknown_route_404(client):
    r = await client.get("/api/does-not-exist")
    assert r.status_code == 404
    _assert_envelope(r.json(), "NOT_FOUND")


@pytest.mark.parametrize(
    "path",
    ["/api/agents/not-a-uuid", "/api/versions/not-a-uuid"],
)
async def test_invalid_uuid_422(client, path):
    r = await client.get(path)
    assert r.status_code == 422
    _assert_envelope(r.json(), "VALIDATION_ERROR")


async def test_request_id_echoed(client):
    r = await client.get("/api/does-not-exist", headers={"X-Request-ID": "rid-1"})
    assert r.headers["X-Request-ID"] == "rid-1"
    assert r.json()["error"]["request_id"] == "rid-1"


async def test_projects_routes_gone(client):
    assert (await client.get("/api/projects")).status_code == 404
    assert (await client.post("/api/projects", json={"name": "x"})).status_code == 404
