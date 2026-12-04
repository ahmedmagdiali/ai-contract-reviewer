"""Analysis usage metrics: cached and reasoning tokens and estimated cost per module result.

Additive and nullable only: existing rows keep working and older code ignores the columns.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("cached_input_tokens", sa.Integer()),
    ("reasoning_tokens", sa.Integer()),
    ("cost_usd", sa.Numeric(12, 6)),
)


def upgrade() -> None:
    for name, column_type in _COLUMNS:
        op.add_column("analysis_results", sa.Column(name, column_type, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(_COLUMNS):
        op.drop_column("analysis_results", name)
