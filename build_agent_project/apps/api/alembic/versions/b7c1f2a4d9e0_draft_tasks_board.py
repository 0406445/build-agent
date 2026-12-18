"""draft tasks board

Revision ID: b7c1f2a4d9e0
Revises: a7139717c19f
Create Date: 2026-12-18 10:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "b7c1f2a4d9e0"
down_revision: str | None = "a7139717c19f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "draft",
        sa.Column("tasks", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("draft", "tasks")
