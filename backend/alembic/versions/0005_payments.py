"""Payments (Addendum 8): Razorpay TEST MODE only, one payment per confirmation, webhook events deduplicated

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.db


revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'payments',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('confirmation_id', sa.String(length=48), nullable=False),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), server_default='INR', nullable=False),
        sa.Column('acknowledge_high_value', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('rzp_order_id', sa.String(length=40), nullable=False),
        sa.Column('rzp_payment_id', sa.String(length=40), nullable=True),
        sa.Column('order_id', sa.String(length=24), nullable=True),
        sa.Column('refund_id', sa.String(length=40), nullable=True),
        sa.Column('failure_reason', sa.String(length=200), nullable=True),
        sa.Column('created_at', app.db.UTCDateTime(), nullable=False),
        sa.Column('paid_at', app.db.UTCDateTime(), nullable=True),
        sa.Column('refunded_at', app.db.UTCDateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['confirmation_id'], ['confirmations.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('confirmation_id'),
        sa.UniqueConstraint('rzp_order_id'),
        sa.UniqueConstraint('rzp_payment_id'),
    )
    with op.batch_alter_table('payments', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_payments_user_id'), ['user_id'], unique=False)
    op.create_table(
        'payment_events',
        sa.Column('event_id', sa.String(length=64), nullable=False),
        sa.Column('event', sa.String(length=40), nullable=False),
        sa.Column('received_at', app.db.UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint('event_id'),
    )
    with op.batch_alter_table('orders', schema=None) as batch_op:
        batch_op.add_column(sa.Column('payment_method', sa.String(length=20), server_default='pay_on_delivery',
                                      nullable=False))
        batch_op.add_column(sa.Column('payment_id', sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('orders', schema=None) as batch_op:
        batch_op.drop_column('payment_id')
        batch_op.drop_column('payment_method')
    op.drop_table('payment_events')
    with op.batch_alter_table('payments', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_payments_user_id'))
    op.drop_table('payments')
