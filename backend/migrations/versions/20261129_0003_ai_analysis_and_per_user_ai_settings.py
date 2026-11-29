"""ai analysis and per-user ai settings

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29 19:23:39.901767
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('user_ai_settings',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('mode', sa.Enum('system', 'openai', 'custom', name='ai_provider_mode'), nullable=False),
    sa.Column('api_key_encrypted', sa.Text(), nullable=True),
    sa.Column('api_key_hint', sa.String(length=8), nullable=True),
    sa.Column('base_url', sa.String(length=500), nullable=True),
    sa.Column('model', sa.String(length=200), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_ai_settings_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_user_ai_settings'))
    )
    op.create_table('analysis_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('contract_id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Enum('queued', 'running', 'completed', 'partial', 'failed', name='analysis_status'), server_default='queued', nullable=False),
    sa.Column('provider_mode', sa.String(length=16), nullable=False),
    sa.Column('provider_label', sa.String(length=300), nullable=False),
    sa.Column('model', sa.String(length=200), nullable=False),
    sa.Column('output_language', sa.String(length=8), nullable=False),
    sa.Column('modules', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('consented_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['contract_id'], ['contracts.id'], name=op.f('fk_analysis_runs_contract_id_contracts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_analysis_runs_owner_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analysis_runs'))
    )
    op.create_index(op.f('ix_analysis_runs_contract_id'), 'analysis_runs', ['contract_id'], unique=False)
    op.create_index(op.f('ix_analysis_runs_owner_id'), 'analysis_runs', ['owner_id'], unique=False)
    op.create_index('ix_analysis_runs_status_created_at', 'analysis_runs', ['status', 'created_at'], unique=False)
    op.create_table('analysis_results',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('module', sa.String(length=50), nullable=False),
    sa.Column('module_version', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('completed', 'failed', name='analysis_module_status'), nullable=False),
    sa.Column('output', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=True),
    sa.Column('output_tokens', sa.Integer(), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['analysis_runs.id'], name=op.f('fk_analysis_results_run_id_analysis_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analysis_results')),
    sa.UniqueConstraint('run_id', 'module', name='uq_analysis_results_run_module')
    )


def downgrade() -> None:
    op.drop_table('analysis_results')
    op.drop_index('ix_analysis_runs_status_created_at', table_name='analysis_runs')
    op.drop_index(op.f('ix_analysis_runs_owner_id'), table_name='analysis_runs')
    op.drop_index(op.f('ix_analysis_runs_contract_id'), table_name='analysis_runs')
    op.drop_table('analysis_runs')
    op.drop_table('user_ai_settings')
    for enum_name in ('analysis_module_status', 'analysis_status', 'ai_provider_mode'):
        sa.Enum(name=enum_name).drop(op.get_bind(), checkfirst=True)
