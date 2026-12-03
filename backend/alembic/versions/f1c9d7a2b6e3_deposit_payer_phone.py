"""Payer phone number on M-Pesa deposits

Revision ID: f1c9d7a2b6e3
Revises: e5a7c3b91d44
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f1c9d7a2b6e3"
down_revision: Union[str, Sequence[str], None] = "e5a7c3b91d44"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deposits", sa.Column("payer_phone", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("deposits", "payer_phone")
