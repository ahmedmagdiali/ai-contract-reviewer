"""Endpoint fingerprint on analysis runs and chats, so a consented destination is pinned by path too.

Stores a SHA-256 of the canonical endpoint (resolver.endpoint_fingerprint), never the URL itself.
Additive and nullable only: rows made before this migration are compared without it.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

_TABLES = ("analysis_runs", "chat_conversations")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("provider_endpoint_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_column(table, "provider_endpoint_hash")
