"""Paymento crypto rail

Revision ID: a3d5f7b9c2e1
Revises: a7d2e9c41b58
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a3d5f7b9c2e1"
down_revision: Union[str, Sequence[str], None] = "a7d2e9c41b58"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE network ADD VALUE IF NOT EXISTS 'CRYPTO'")
    op.add_column("deposits", sa.Column("payment_token", sa.String(64), nullable=True))
    op.create_unique_constraint("uq_deposits_payment_token", "deposits", ["payment_token"])


def downgrade() -> None:
    op.drop_constraint("uq_deposits_payment_token", "deposits", type_="unique")
    op.drop_column("deposits", "payment_token")
