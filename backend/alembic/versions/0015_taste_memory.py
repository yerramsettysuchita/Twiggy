"""Taste memory (G2): a switch for "your usual" and an erase point. Erase moves taste_reset_at forward instead of
deleting orders, so bills, invoices and refunds keep working.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.db


revision: str = '0015'
down_revision: Union[str, None] = '0014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('remember_taste', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.add_column(sa.Column('taste_reset_at', app.db.UTCDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.drop_column('taste_reset_at')
        batch.drop_column('remember_taste')
