"""Genie turn usage: cost per turn, daily LLM budget, rate limits

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.db


revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'genie_turn_usage',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('ip_hash', sa.String(length=64), nullable=False),
        sa.Column('conversation_id', sa.String(length=40), nullable=True),
        sa.Column('turn', sa.Integer(), server_default='0', nullable=False),
        sa.Column('provider', sa.String(length=20), server_default='', nullable=False),
        sa.Column('model', sa.String(length=80), server_default='', nullable=False),
        sa.Column('llm_calls', sa.Integer(), server_default='0', nullable=False),
        sa.Column('prompt_tokens', sa.Integer(), server_default='0', nullable=False),
        sa.Column('completion_tokens', sa.Integer(), server_default='0', nullable=False),
        sa.Column('max_prompt_tokens', sa.Integer(), server_default='0', nullable=False),
        sa.Column('cost_usd', sa.Float(), server_default='0', nullable=False),
        sa.Column('anthropic_cost_usd', sa.Float(), server_default='0', nullable=False),
        sa.Column('latency_ms', sa.Integer(), nullable=True),
        sa.Column('created_at', app.db.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('genie_turn_usage', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_genie_turn_usage_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_genie_turn_usage_ip_hash'), ['ip_hash'], unique=False)
        batch_op.create_index(batch_op.f('ix_genie_turn_usage_created_at'), ['created_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('genie_turn_usage', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_genie_turn_usage_created_at'))
        batch_op.drop_index(batch_op.f('ix_genie_turn_usage_ip_hash'))
        batch_op.drop_index(batch_op.f('ix_genie_turn_usage_user_id'))
    op.drop_table('genie_turn_usage')
