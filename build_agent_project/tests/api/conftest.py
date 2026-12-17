"""API 测试公共夹具：独立测试库 builder_test + 直连 ASGI。

必须在 import app.* 之前设置环境变量。
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://builder:builder@localhost:7103/builder_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
_WORKSPACES = tempfile.mkdtemp(prefix="builder-test-ws-")
os.environ["WORKSPACES_ROOT"] = _WORKSPACES
atexit.register(shutil.rmtree, _WORKSPACES, ignore_errors=True)

from collections.abc import AsyncIterator  # noqa: E402

import httpx  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.db.session import get_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402

assert "builder_test" in TEST_DATABASE_URL, "refusing to run against a non-test database"

# 依赖顺序：子表在前
_TABLES = [
    "workspace_snapshot",
    "graph_snapshot",
    "build",
    "release",
    "draft",
    "agent_version",
    "agent",
    "secret",
]


@pytest_asyncio.fixture
async def engine() -> AsyncIterator:
    # NullPool：每个测试的事件循环独立，避免跨 loop 复用连接
    eng = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with eng.begin() as conn:
        # 测试库每次重建：create_all 不会给旧表补新列（如 draft.requirement_*）
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        existing = {
            row[0]
            for row in await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
        }
        tables = [t for t in _TABLES if t in existing]
        await conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine) -> AsyncIterator[AsyncSession]:
    maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as session:
        yield session


@pytest_asyncio.fixture
async def client(engine) -> AsyncIterator[httpx.AsyncClient]:
    maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def _override() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = _override
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def agent(client: httpx.AsyncClient) -> dict:
    resp = await client.post("/api/agents", json={"name": "Agent"})
    assert resp.status_code == 201
    return resp.json()

