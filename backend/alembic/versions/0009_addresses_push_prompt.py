"""Saved delivery addresses (exact point + the user's own address lines, several per user, one default) and the
"ask once" push prompt answer on notification_prefs.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db import UTCDateTime


revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'addresses',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('label', sa.String(length=10), nullable=False),
        sa.Column('flat', sa.String(length=80), nullable=False),
        sa.Column('building', sa.String(length=120), nullable=False),
        sa.Column('street', sa.String(length=200), nullable=False),
        sa.Column('landmark', sa.String(length=120), nullable=False),
        sa.Column('pincode', sa.String(length=6), nullable=False),
        sa.Column('city', sa.String(length=40), nullable=False),
        sa.Column('lat', sa.Float(), nullable=False),
        sa.Column('lng', sa.Float(), nullable=False),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
    )
    op.create_index('ix_addresses_user_id', 'addresses', ['user_id'])
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('default_address_id', sa.Integer(), nullable=True))
    with op.batch_alter_table('notification_prefs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('push_prompt', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('push_prompted_at', UTCDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('notification_prefs', schema=None) as batch_op:
        batch_op.drop_column('push_prompted_at')
        batch_op.drop_column('push_prompt')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('default_address_id')
    op.drop_index('ix_addresses_user_id', table_name='addresses')
    op.drop_table('addresses')
