"""email one-time login codes

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29 19:06:52.555525
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('login_codes',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('purpose', sa.Enum('login', 'register', name='login_code_purpose'), nullable=False),
    sa.Column('code_hash', sa.String(length=64), nullable=False),
    sa.Column('full_name', sa.String(length=200), nullable=True),
    sa.Column('preferred_locale', sa.String(length=8), server_default='en', nullable=False),
    sa.Column('failed_attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_login_codes'))
    )
    op.create_index('ix_login_codes_email_created_at', 'login_codes', ['email', 'created_at'], unique=False)
    op.add_column('users', sa.Column('email_verified_at', sa.DateTime(timezone=True), nullable=True))
    # Sign-in is passwordless from this revision on; existing users sign in with an emailed code.
    op.drop_column('users', 'password_hash')


def downgrade() -> None:
    # Passwords cannot be restored. '!' is not a valid hash, so password sign-in fails until reset.
    op.add_column('users', sa.Column('password_hash', sa.String(length=255), server_default='!', nullable=False))
    op.drop_column('users', 'email_verified_at')
    op.drop_index('ix_login_codes_email_created_at', table_name='login_codes')
    op.drop_table('login_codes')
    sa.Enum(name='login_code_purpose').drop(op.get_bind(), checkfirst=True)
