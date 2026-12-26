"""Rain mode (Phase 4.5 D5): the user's own "it is raining here" report (users.rain_until), and whether an order
was placed in rain mode (orders.rain), so its simulated rider keeps the longer promise.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import app.db


revision: str = '0013'
down_revision: Union[str, None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('rain_until', app.db.UTCDateTime(), nullable=True))
    with op.batch_alter_table('orders') as batch:
        batch.add_column(sa.Column('rain', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('orders') as batch:
        batch.drop_column('rain')
    with op.batch_alter_table('users') as batch:
        batch.drop_column('rain_until')
