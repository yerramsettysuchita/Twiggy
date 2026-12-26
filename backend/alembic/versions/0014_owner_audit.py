"""Owner audit (26 Dec): a gate or landmark note for the rider, a packaging rating, schedule for later, and per-item
customisation (spice preference and a short cooking note, both untrusted text for the kitchen).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.db


revision: str = '0014'
down_revision: Union[str, None] = '0013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('confirmations') as batch:
        batch.add_column(sa.Column('gate_note', sa.String(80), nullable=True))
        batch.add_column(sa.Column('scheduled_for', app.db.UTCDateTime(), nullable=True))
    with op.batch_alter_table('orders') as batch:
        batch.add_column(sa.Column('gate_note', sa.String(80), nullable=True))
        batch.add_column(sa.Column('packaging_rating', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('scheduled_for', app.db.UTCDateTime(), nullable=True))
    for table in ('cart_items', 'order_items'):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column('spice_pref', sa.String(12), nullable=True))
            batch.add_column(sa.Column('cooking_note', sa.String(80), nullable=True))


def downgrade() -> None:
    for table in ('order_items', 'cart_items'):
        with op.batch_alter_table(table) as batch:
            batch.drop_column('cooking_note')
            batch.drop_column('spice_pref')
    with op.batch_alter_table('orders') as batch:
        batch.drop_column('scheduled_for')
        batch.drop_column('packaging_rating')
        batch.drop_column('gate_note')
    with op.batch_alter_table('confirmations') as batch:
        batch.drop_column('scheduled_for')
        batch.drop_column('gate_note')
