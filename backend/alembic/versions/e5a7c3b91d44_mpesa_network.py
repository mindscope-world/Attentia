"""M-Pesa payment rail

Revision ID: e5a7c3b91d44
Revises: b4f8d2c61a90
"""
from typing import Sequence, Union

from alembic import op

revision: str = "e5a7c3b91d44"
down_revision: Union[str, Sequence[str], None] = "b4f8d2c61a90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE network ADD VALUE IF NOT EXISTS 'MPESA'")


def downgrade() -> None:
    # Postgres cannot drop an enum value; leaving it in place is harmless.
    pass
