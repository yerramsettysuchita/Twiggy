"""Genie conversations and the delivery experience (Day 3, Addendum 9)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.db


revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'genie_conversations',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('state', sa.JSON(), nullable=False),
        sa.Column('messages', sa.JSON(), nullable=False),
        sa.Column('turns', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', app.db.UTCDateTime(), nullable=False),
        sa.Column('updated_at', app.db.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('genie_conversations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_genie_conversations_user_id'), ['user_id'], unique=False)

    with op.batch_alter_table('confirmations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('delivery_instructions', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('contactless', sa.Boolean(), server_default=sa.false(), nullable=False))

    with op.batch_alter_table('orders', schema=None) as batch_op:
        batch_op.add_column(sa.Column('rider_id', sa.String(length=8), nullable=True))
        batch_op.add_column(sa.Column('otp_salt', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('otp_hash', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('otp_attempts', sa.Integer(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('handed_over_at', app.db.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column('handover_method', sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column('delivery_instructions', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('contactless', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('food_rating', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('rider_rating', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('rating_comment', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('tip_amount', sa.Integer(), server_default='0', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('orders', schema=None) as batch_op:
        for col in ('tip_amount', 'rating_comment', 'rider_rating', 'food_rating', 'contactless',
                    'delivery_instructions', 'handover_method', 'handed_over_at', 'otp_attempts', 'otp_hash',
                    'otp_salt', 'rider_id'):
            batch_op.drop_column(col)
    with op.batch_alter_table('confirmations', schema=None) as batch_op:
        batch_op.drop_column('contactless')
        batch_op.drop_column('delivery_instructions')
    with op.batch_alter_table('genie_conversations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_genie_conversations_user_id'))
    op.drop_table('genie_conversations')
