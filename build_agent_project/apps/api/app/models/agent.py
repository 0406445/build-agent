"""Agent / Draft / AgentVersion 表（CONTRACTS §4）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

VERSION_STATUS_SQL = (
    "status IN ('draft','building','draft_built','draft_validated',"
    "'published','archived','build_failed')"
)
SOURCE_SQL = "source IN ('local','zip','git')"


class Agent(Base):
    __tablename__ = "agent"
    __table_args__ = (UniqueConstraint("slug", name="uq_agent_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    runtime_config: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Draft(Base):
    __tablename__ = "draft"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agent.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    workspace: Mapped[str] = mapped_column(Text, nullable=False)
    # 不建 FK：draft 先于 version 创建，指向的基版本可能已被归档
    base_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True
    )
    requirement: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    design: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # Builder 对话里维护的任务板：[{id,title,status,detail,source,created_at,updated_at}]
    tasks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    requirement_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AgentVersion(Base):
    __tablename__ = "agent_version"
    __table_args__ = (
        UniqueConstraint("agent_id", "number", name="uq_agent_version_agent_number"),
        Index("ix_agent_version_agent_number", "agent_id", "number"),
        CheckConstraint(VERSION_STATUS_SQL, name="agent_version_status"),
        CheckConstraint(SOURCE_SQL, name="agent_version_source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agent.id", ondelete="CASCADE"),
        nullable=False,
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    source: Mapped[str] = mapped_column(Text, nullable=False, default="local")
    image_digest: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_error: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
