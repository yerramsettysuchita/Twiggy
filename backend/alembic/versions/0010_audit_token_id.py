"""Which token acted, on every audit event: the assistant permissions page shows each token's own last action.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0010'
down_revision: Union[str, None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # a plain integer (no foreign key): tokens are never deleted, only revoked, and SQLite batch mode stays simple
    with op.batch_alter_table('audit_events') as b:
        b.add_column(sa.Column('token_id', sa.Integer(), nullable=True))
    op.create_index('ix_audit_events_token_id', 'audit_events', ['token_id'])


def downgrade() -> None:
    op.drop_index('ix_audit_events_token_id', table_name='audit_events')
    with op.batch_alter_table('audit_events') as b:
        b.drop_column('token_id')
