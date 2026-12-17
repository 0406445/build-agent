"""jobs and document versions

R363：document 版本链（version / parent_id / is_latest / content_hash）。
R365：job 表（DB 队列 + 进度/重试/取消）。

注意：`ix_chunk_fts` / `ix_chunk_trgm` / `ix_chunk_embedding` 是首个迁移里用
原生 SQL 建的表达式/HNSW 索引，Alembic 无法反射，autogenerate 会误判为
"已删除"；此处保留，不动它们。

Revision ID: 33ea8ac4045b
Revises: 16396992722c
Create Date: 2026-12-15 10:17:03.789114
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '33ea8ac4045b'
down_revision: str | None = '16396992722c'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('job',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('type', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('target_id', sa.UUID(), nullable=True),
    sa.Column('progress', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('cancel_requested', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job'))
    )
    op.create_index('ix_job_status', 'job', ['status', 'created_at'], unique=False)
    op.create_index('ix_job_target', 'job', ['type', 'target_id'], unique=False)

    op.add_column('document', sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False))
    op.add_column('document', sa.Column('parent_id', sa.UUID(), nullable=True))
    op.add_column('document', sa.Column('is_latest', sa.Boolean(), server_default=sa.text('true'), nullable=False))
    op.add_column('document', sa.Column('content_hash', sa.Text(), nullable=True))
    op.create_index('ix_document_latest', 'document', ['kb_id', 'is_latest'], unique=False)
    op.create_index('ix_document_name', 'document', ['kb_id', 'filename'], unique=False)
    op.create_foreign_key(
        op.f('fk_document_parent_id_document'),
        'document',
        'document',
        ['parent_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    op.drop_constraint(op.f('fk_document_parent_id_document'), 'document', type_='foreignkey')
    op.drop_index('ix_document_name', table_name='document')
    op.drop_index('ix_document_latest', table_name='document')
    op.drop_column('document', 'content_hash')
    op.drop_column('document', 'is_latest')
    op.drop_column('document', 'parent_id')
    op.drop_column('document', 'version')
    op.drop_index('ix_job_target', table_name='job')
    op.drop_index('ix_job_status', table_name='job')
    op.drop_table('job')
