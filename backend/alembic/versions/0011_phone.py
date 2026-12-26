"""Phone number on the account (sign-up, login by code) and on each order (for the delivery partner).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.db


revision: str = '0011'
down_revision: Union[str, None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.add_column(sa.Column('phone', sa.String(16), nullable=True))  # E.164, e.g. +919876543210
        b.add_column(sa.Column('phone_verified_at', app.db.UTCDateTime(), nullable=True))
    op.create_index('ix_users_phone', 'users', ['phone'], unique=True)
    with op.batch_alter_table('orders') as b:
        b.add_column(sa.Column('contact_phone', sa.String(16), nullable=True))  # copied from the profile, like the address


def downgrade() -> None:
    with op.batch_alter_table('orders') as b:
        b.drop_column('contact_phone')
    op.drop_index('ix_users_phone', table_name='users')
    with op.batch_alter_table('users') as b:
        b.drop_column('phone_verified_at')
        b.drop_column('phone')
