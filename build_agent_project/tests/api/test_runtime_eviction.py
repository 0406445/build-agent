"""draft 运行时清理：旧版本淘汰、全局 LRU、闲置回收。"""

from __future__ import annotations

import types
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.models import Agent, AgentVersion, RuntimeInstance
from app.services import runtime_manager


@pytest.fixture(autouse=True)
def fake_docker(monkeypatch):
    async def _fake(*_args, timeout: int = 120):
        return 0, ""

    monkeypatch.setattr(runtime_manager, "_docker", _fake)


async def _make_version(
    db, name: str, number: int = 1, agent: Agent | None = None
) -> tuple[Agent, AgentVersion]:
    if agent is None:
        agent = Agent(name=name, slug=f"{name}-{uuid.uuid4().hex[:6]}")
        db.add(agent)
        await db.flush()
    version = AgentVersion(
        agent_id=agent.id, number=number, status="draft_validated", source="local"
    )
    db.add(version)
    await db.flush()
    return agent, version


def _make_runtime(version: AgentVersion, last_used: datetime, status: str = "ready"):
    return RuntimeInstance(
        agent_version_id=version.id,
        kind="draft",
        container_id="container",
        base_url="http://127.0.0.1:1",
        status=status,
        last_used_at=last_used,
    )


async def test_enforce_stops_old_versions_of_same_agent(db):
    now = datetime.now(timezone.utc)
    agent, v1 = await _make_version(db, "same-agent", 1)
    _, v2 = await _make_version(db, "same-agent", 2, agent=agent)
    old = _make_runtime(v1, now)
    db.add(old)
    await db.commit()

    stopped = await runtime_manager.enforce_draft_runtime_quota(
        db, v2, exclude_version_id=v2.id
    )

    assert stopped == 1
    await db.refresh(old)
    assert old.status == "stopped"


async def test_enforce_global_lru_limit(db, monkeypatch):
    monkeypatch.setattr(
        runtime_manager,
        "get_settings",
        lambda: types.SimpleNamespace(runtime_max_draft_instances=2),
    )
    now = datetime.now(timezone.utc)
    runtimes: list[RuntimeInstance] = []
    for index in range(3):
        _, version = await _make_version(db, f"agent-{index}")
        runtime = _make_runtime(
            version, now - timedelta(minutes=30 - index), status="ready"
        )
        db.add(runtime)
        runtimes.append(runtime)
    _, target_version = await _make_version(db, "agent-target")
    await db.commit()

    stopped = await runtime_manager.enforce_draft_runtime_quota(
        db, target_version, exclude_version_id=target_version.id
    )

    assert stopped == 2
    for runtime in runtimes:
        await db.refresh(runtime)
    assert [runtime.status for runtime in runtimes] == [
        "stopped",
        "stopped",
        "ready",
    ]


async def test_stop_other_draft_runtimes_keeps_current_version(db):
    now = datetime.now(timezone.utc)
    agent, v1 = await _make_version(db, "keep-current", 1)
    _, v2 = await _make_version(db, "keep-current", 2, agent=agent)
    old = _make_runtime(v1, now - timedelta(minutes=10))
    current = _make_runtime(v2, now)
    db.add_all([old, current])
    await db.commit()

    stopped = await runtime_manager.stop_other_draft_runtimes(
        db, agent.id, keep_version_id=v2.id
    )

    assert stopped == 1
    await db.refresh(old)
    await db.refresh(current)
    assert old.status == "stopped"
    assert current.status == "ready"


async def test_reap_idle_draft_runtimes(db):
    now = datetime.now(timezone.utc)
    _, old_version = await _make_version(db, "idle-old")
    _, fresh_version = await _make_version(db, "idle-fresh")
    old = _make_runtime(old_version, now - timedelta(hours=2))
    fresh = _make_runtime(fresh_version, now - timedelta(minutes=5))
    db.add_all([old, fresh])
    await db.commit()

    stopped = await runtime_manager.reap_idle_draft_runtimes(
        idle_minutes=30, session=db
    )

    assert stopped == 1
    await db.refresh(old)
    await db.refresh(fresh)
    assert old.status == "stopped"
    assert fresh.status == "ready"
