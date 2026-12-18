"""Agent 版本镜像回收策略测试。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.models import (
    Agent,
    AgentVersion,
    Release,
    RuntimeInstance,
    ThreadMap,
)
from app.services import image_gc


async def _make_agent(db, name: str) -> Agent:
    agent = Agent(name=name, slug=f"{name}-{uuid.uuid4().hex[:6]}")
    db.add(agent)
    await db.flush()
    return agent


async def _make_version(
    db,
    agent: Agent,
    number: int,
    created_at: datetime,
) -> AgentVersion:
    version = AgentVersion(
        agent_id=agent.id,
        number=number,
        status="draft_validated",
        source="local",
        image_digest=f"sha256:{number}",
        created_at=created_at,
    )
    db.add(version)
    await db.flush()
    return version


def _patch_docker(monkeypatch, tags: list[str]) -> list[str]:
    removed: list[str] = []

    async def _fake(*args, timeout: int = 120):
        if args and args[0] == "images":
            return 0, "\n".join(tags)
        if args and args[0] == "rmi":
            removed.append(args[1])
            return 0, ""
        return 1, "unexpected docker command"

    monkeypatch.setattr(image_gc, "_docker", _fake)
    return removed


async def test_prune_keeps_referenced_and_latest_draft_images(db, monkeypatch):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    agent = await _make_agent(db, "image-agent")
    versions = [
        await _make_version(db, agent, number, base + timedelta(minutes=number))
        for number in range(1, 6)
    ]
    released, threaded, runtime_used, old_draft, latest_draft = versions

    db.add(
        Release(
            agent_id=agent.id,
            agent_version_id=released.id,
            active=True,
        )
    )
    db.add(
        ThreadMap(
            agent_id=agent.id,
            agent_version_id=threaded.id,
            aegra_thread_id=f"thread-{uuid.uuid4().hex}",
        )
    )
    db.add(
        RuntimeInstance(
            agent_version_id=runtime_used.id,
            kind="draft",
            status="ready",
        )
    )
    await db.commit()

    orphan_id = str(uuid.uuid4())
    tags = [f"agent-builder/agent:{version.id}" for version in versions]
    tags.append(f"agent-builder/agent:{orphan_id}")
    removed = _patch_docker(monkeypatch, tags)

    result = await image_gc.prune_agent_images(db, keep_drafts=1)

    remove_tags = {item["tag"] for item in result["to_remove"]}
    assert remove_tags == {
        f"agent-builder/agent:{old_draft.id}",
        f"agent-builder/agent:{orphan_id}",
    }
    assert set(removed) == remove_tags
    assert result["removed"] == 2
    assert result["keep"]["draft"] == 1
    assert result["keep"]["release"] == 1
    assert result["keep"]["thread"] == 1
    assert result["keep"]["runtime"] == 1
    assert f"agent-builder/agent:{latest_draft.id}" not in remove_tags


async def test_prune_dry_run_does_not_remove(db, monkeypatch):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    agent = await _make_agent(db, "dry-run-agent")
    v1 = await _make_version(db, agent, 1, base)
    v2 = await _make_version(db, agent, 2, base + timedelta(minutes=1))
    await db.commit()

    tags = [
        f"agent-builder/agent:{v1.id}",
        f"agent-builder/agent:{v2.id}",
    ]
    removed = _patch_docker(monkeypatch, tags)

    result = await image_gc.prune_agent_images(db, keep_drafts=1, dry_run=True)

    assert [item["tag"] for item in result["to_remove"]] == [
        f"agent-builder/agent:{v1.id}"
    ]
    assert result["removed"] == 0
    assert removed == []
