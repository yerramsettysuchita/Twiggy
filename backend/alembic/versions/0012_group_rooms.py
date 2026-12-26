"""Group order room (Phase 4.5 Batch C): rooms, members, items.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.db


revision: str = '0012'
down_revision: Union[str, None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'group_rooms',
        sa.Column('code', sa.String(24), primary_key=True),
        sa.Column('host_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('restaurant_id', sa.String(8), sa.ForeignKey('restaurants.id'), nullable=False),
        sa.Column('title', sa.String(60), nullable=False, server_default=''),
        sa.Column('budget', sa.Integer(), nullable=True),
        sa.Column('upi_id', sa.String(60), nullable=True),
        sa.Column('status', sa.String(12), nullable=False, server_default='open'),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('order_id', sa.String(24), nullable=True),
        sa.Column('created_at', app.db.UTCDateTime(), nullable=False),
        sa.Column('expires_at', app.db.UTCDateTime(), nullable=False),
    )
    op.create_index('ix_group_rooms_host_user_id', 'group_rooms', ['host_user_id'])
    op.create_table(
        'group_members',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('room_code', sa.String(24), sa.ForeignKey('group_rooms.code', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(40), nullable=False),
        sa.Column('diet', sa.String(16), nullable=False),
        sa.Column('allergens', sa.JSON(), nullable=False),
        sa.Column('is_host', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('token_hash', sa.String(64), nullable=True, unique=True),
        sa.Column('joined_at', app.db.UTCDateTime(), nullable=False),
    )
    op.create_index('ix_group_members_room_code', 'group_members', ['room_code'])
    op.create_table(
        'group_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('room_code', sa.String(24), sa.ForeignKey('group_rooms.code', ondelete='CASCADE'), nullable=False),
        sa.Column('member_id', sa.Integer(), sa.ForeignKey('group_members.id', ondelete='CASCADE'), nullable=False),
        sa.Column('dish_id', sa.String(8), sa.ForeignKey('dishes.id'), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('flagged_by', sa.Integer(), nullable=True),
        sa.Column('flag_reason', sa.String(300), nullable=True),
        sa.Column('created_at', app.db.UTCDateTime(), nullable=False),
    )
    op.create_index('ix_group_items_room_code', 'group_items', ['room_code'])


def downgrade() -> None:
    op.drop_table('group_items')
    op.drop_table('group_members')
    op.drop_table('group_rooms')
