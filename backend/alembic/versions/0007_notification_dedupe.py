"""notifications.dedupe_key + unique (dedupe_key, channel): one order status creates exactly one notification,
even when two pages read the order at the same moment (both used to see the old notified_status and both sent)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0007'
down_revision: Union[str, None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.add_column(sa.Column('dedupe_key', sa.String(length=120), nullable=True))
        batch_op.create_unique_constraint('uq_notifications_dedupe_channel', ['dedupe_key', 'channel'])


def downgrade() -> None:
    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.drop_constraint('uq_notifications_dedupe_channel', type_='unique')
        batch_op.drop_column('dedupe_key')
