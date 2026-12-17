"""agents top-level: drop project layer

Revision ID: 29dc6b799a47
Revises: a373ee481293
Create Date: 2026-12-14 11:53:30.049133
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "29dc6b799a47"
down_revision: str | None = "a373ee481293"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # agent: 去掉 project_id，slug 全局唯一
    op.drop_constraint(op.f("fk_agent_project_id_project"), "agent", type_="foreignkey")
    op.drop_index(op.f("ix_agent_project_id"), table_name="agent")
    op.drop_constraint(op.f("uq_agent_project_slug"), "agent", type_="unique")
    op.drop_column("agent", "project_id")
    op.create_unique_constraint("uq_agent_slug", "agent", ["slug"])

    # secret: 去掉 project_id，name 全局唯一
    op.drop_constraint(op.f("fk_secret_project_id_project"), "secret", type_="foreignkey")
    op.drop_index(op.f("uq_secret_global_name"), table_name="secret")
    op.drop_constraint(op.f("uq_secret_project_name"), "secret", type_="unique")
    op.drop_column("secret", "project_id")
    op.create_unique_constraint("uq_secret_name", "secret", ["name"])

    op.drop_table("project")


def downgrade() -> None:
    op.create_table(
        "project",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.TEXT(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project")),
    )

    op.drop_constraint("uq_agent_slug", "agent", type_="unique")
    op.add_column("agent", sa.Column("project_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_agent_project_id_project"),
        "agent",
        "project",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint("uq_agent_project_slug", "agent", ["project_id", "slug"])
    op.create_index(op.f("ix_agent_project_id"), "agent", ["project_id"])

    op.drop_constraint("uq_secret_name", "secret", type_="unique")
    op.add_column("secret", sa.Column("project_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_secret_project_id_project"),
        "secret",
        "project",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint("uq_secret_project_name", "secret", ["project_id", "name"])
    op.create_index(
        op.f("uq_secret_global_name"),
        "secret",
        ["name"],
        unique=True,
        postgresql_where=sa.text("project_id IS NULL"),
    )
