"""Builder 自测结构化 SSE 上报接口测试。"""

from __future__ import annotations

import uuid


async def test_selftest_events_accumulate_and_return_latest(client):
    agent_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())

    r1 = await client.post(
        f"/api/agents/{agent_id}/debug/selftest/events",
        json={
            "run_id": run_id,
            "input": "ticketId=1",
            "version_id": "v34",
            "status": "running",
            "events": [
                {"at": 0, "event": "metadata", "data": {"run_id": "r1"}},
                {"at": 100, "event": "updates", "data": {"ticket": {}}},
            ],
        },
    )
    assert r1.status_code == 200
    assert r1.json()["events"] == 2

    r2 = await client.post(
        f"/api/agents/{agent_id}/debug/selftest/events",
        json={
            "run_id": run_id,
            "status": "success",
            "thread_id": "thread-1",
            "interrupted": False,
            "events": [
                {
                    "at": 200,
                    "event": "messages",
                    "data": [
                        {"role": "assistant", "content": "done"},
                        {"langgraph_node": "agent"},
                    ],
                }
            ],
        },
    )
    assert r2.status_code == 200
    assert r2.json()["events"] == 3

    latest = await client.get(f"/api/agents/{agent_id}/debug/selftest/latest")
    assert latest.status_code == 200
    run = latest.json()["run"]
    assert run["id"] == run_id
    assert run["input"] == "ticketId=1"
    assert run["version_id"] == "v34"
    assert run["status"] == "success"
    assert run["thread_id"] == "thread-1"
    assert [item["event"] for item in run["events"]] == [
        "metadata",
        "updates",
        "messages",
    ]


async def test_selftest_latest_empty_for_unknown_agent(client):
    r = await client.get(f"/api/agents/{uuid.uuid4()}/debug/selftest/latest")
    assert r.status_code == 200
    assert r.json()["run"] is None
