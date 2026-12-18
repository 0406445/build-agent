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
from app.services.agent_image import image_ref, legacy_image_ref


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


def _patch_docker(
    monkeypatch,
    tags: list[str],
    containers: list[tuple[str, str]] | None = None,
) -> dict[str, list]:
    calls: dict[str, list] = {"rmi": [], "tag": [], "rm": []}

    async def _fake(*args, timeout: int = 120):
        if args and args[0] == "images":
            return 0, "\n".join(tags)
        if args and args[0] == "ps":
            lines = [
                f"{name}\t{status}" for name, status in (containers or [])
            ]
            return 0, "\n".join(lines)
        if args and args[0] == "rm":
            calls["rm"].append(args[2])
            return 0, ""
        if args and args[0] == "rmi":
            calls["rmi"].append(args[1])
            return 0, ""
        if args and args[0] == "tag":
            calls["tag"].append((args[1], args[2]))
            return 0, ""
        if args and args[0] == "image":
            return 1, "no such image"
        return 1, "unexpected docker command"

    monkeypatch.setattr(image_gc, "_docker", _fake)
    return calls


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

    tags = [
        image_ref(
            agent.slug,
            version.number,
            version.id,
            "release" if version is released else "draft",
        )
        for version in versions
    ]
    tags.append("agent-builder/agent:ghost-v99-deadbeef")
    calls = _patch_docker(monkeypatch, tags)

    result = await image_gc.prune_agent_images(db, keep_drafts=1)

    remove_tags = {item["tag"] for item in result["to_remove"]}
    assert remove_tags == {
        image_ref(agent.slug, old_draft.number, old_draft.id, "draft"),
        "agent-builder/agent:ghost-v99-deadbeef",
    }
    assert set(calls["rmi"]) == remove_tags
    assert result["removed"] == 2
    assert result["keep"]["draft"] == 1
    assert result["keep"]["release"] == 1
    assert result["keep"]["thread"] == 1
    assert result["keep"]["runtime"] == 1
    assert (
        image_ref(agent.slug, latest_draft.number, latest_draft.id, "draft")
        not in remove_tags
    )
    assert (
        image_ref(agent.slug, released.number, released.id, "release")
        not in remove_tags
    )
    assert result["to_retag"] == []


async def test_prune_dry_run_does_not_change_docker(db, monkeypatch):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    agent = await _make_agent(db, "dry-run-agent")
    v1 = await _make_version(db, agent, 1, base)
    v2 = await _make_version(db, agent, 2, base + timedelta(minutes=1))
    await db.commit()

    tags = [
        image_ref(agent.slug, v1.number, v1.id),
        image_ref(agent.slug, v2.number, v2.id),
    ]
    calls = _patch_docker(monkeypatch, tags)

    result = await image_gc.prune_agent_images(db, keep_drafts=1, dry_run=True)

    assert [item["tag"] for item in result["to_remove"]] == [
        image_ref(agent.slug, v1.number, v1.id)
    ]
    assert result["removed"] == 0
    assert calls["rmi"] == []
    assert calls["tag"] == []


async def test_prune_retags_legacy_uuid_image_to_readable_tag(db, monkeypatch):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    agent = await _make_agent(db, "legacy-agent")
    version = await _make_version(db, agent, 7, base)
    await db.commit()

    legacy = legacy_image_ref(version.id)
    expected = image_ref(agent.slug, version.number, version.id)
    calls = _patch_docker(monkeypatch, [legacy])

    result = await image_gc.prune_agent_images(db, keep_drafts=1)

    assert result["to_retag"][0]["from"] == legacy
    assert result["to_retag"][0]["to"] == expected
    assert calls["tag"] == [(legacy, expected)]
    assert calls["rmi"] == [legacy]
    assert result["retagged"] == 1
    assert result["removed"] == 0


async def test_prune_cleans_exited_containers_before_removing_old_images(
    db, monkeypatch
):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    agent = await _make_agent(db, "container-agent")
    old = await _make_version(db, agent, 1, base)
    latest = await _make_version(db, agent, 2, base + timedelta(minutes=1))
    await db.commit()

    tags = [
        image_ref(agent.slug, old.number, old.id, "draft"),
        image_ref(agent.slug, latest.number, latest.id, "draft"),
    ]
    calls = _patch_docker(
        monkeypatch,
        tags,
        containers=[
            ("agent-builder-agents-draft-old", "Exited (3) 2 hours ago"),
            ("agent-builder-agents-draft-running", "Up 10 minutes"),
            ("agent-builder-project-postgres", "Exited (0) 1 hour ago"),
        ],
    )

    result = await image_gc.prune_agent_images(db, keep_drafts=1)

    assert calls["rm"] == ["agent-builder-agents-draft-old"]
    assert result["containers_removed"] == 1
    assert result["removed"] == 1
