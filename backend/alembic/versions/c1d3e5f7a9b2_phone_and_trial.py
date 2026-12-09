"""Mandatory phone number on users; free-trial flag on interactions

Revision ID: c1d3e5f7a9b2
Revises: b8e2c4d6f0a3
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c1d3e5f7a9b2"
down_revision: Union[str, Sequence[str], None] = "b8e2c4d6f0a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("phone", sa.String(16), nullable=True))
    op.create_index("ix_users_phone", "users", ["phone"], unique=True)
    op.add_column("interactions", sa.Column("trial", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("interactions", "trial")
    op.drop_index("ix_users_phone", table_name="users")
    op.drop_column("users", "phone")
