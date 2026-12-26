"""users.onboarded: an account signs up first (email and password) and gives diet, allergies and city in the
3-step onboarding afterwards; until then the web API refuses catalogue, cart and order calls. Existing users,
eval users and guests already have a full profile, so the column defaults to true.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0008'
down_revision: Union[str, None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('onboarded', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('onboarded')
