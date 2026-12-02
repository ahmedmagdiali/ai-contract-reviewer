"""Chat usage metrics: route, model, cached/reasoning tokens, timings and estimated cost.

Additive and nullable only: existing rows keep working and older code ignores the columns.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("route", sa.String(16)),
    ("model", sa.String(200)),
    ("reasoning_effort", sa.String(16)),
    ("cached_input_tokens", sa.Integer()),
    ("reasoning_tokens", sa.Integer()),
    ("streamed", sa.Boolean()),
    ("ttft_ms", sa.Integer()),
    ("duration_ms", sa.Integer()),
    ("cost_usd", sa.Numeric(12, 6)),
)


def upgrade() -> None:
    for name, column_type in _COLUMNS:
        op.add_column("chat_messages", sa.Column(name, column_type, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(_COLUMNS):
        op.drop_column("chat_messages", name)
