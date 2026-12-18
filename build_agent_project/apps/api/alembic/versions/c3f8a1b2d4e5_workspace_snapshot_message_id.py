"""workspace snapshot message id

Revision ID: c3f8a1b2d4e5
Revises: b7c1f2a4d9e0
Create Date: 2026-12-18 11:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "c3f8a1b2d4e5"
down_revision: str | None = "b7c1f2a4d9e0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspace_snapshot",
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("workspace_snapshot", "message_id")
