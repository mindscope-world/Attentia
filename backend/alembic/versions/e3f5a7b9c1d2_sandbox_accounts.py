"""Sandbox wallets for the test account: one hidden account per package slot

Revision ID: e3f5a7b9c1d2
Revises: d2e4f6a8b0c1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e3f5a7b9c1d2"
down_revision: Union[str, Sequence[str], None] = "d2e4f6a8b0c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("sandbox_owner_id", sa.Uuid(), nullable=True))
    op.add_column("users", sa.Column("sandbox_slot", sa.String(32), nullable=True))
    op.add_column("users", sa.Column("sandbox_current_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_users_sandbox_owner", "users", "users", ["sandbox_owner_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_users_sandbox_current", "users", "users", ["sandbox_current_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_users_sandbox_owner_id", "users", ["sandbox_owner_id"])
    # Sandbox wallets share their owner's phone number, so uniqueness only applies to real accounts.
    op.drop_index("ix_users_phone", table_name="users")
    op.create_index("ix_users_phone", "users", ["phone"], unique=True, postgresql_where=sa.text("sandbox_owner_id IS NULL"))


def downgrade() -> None:
    op.drop_index("ix_users_phone", table_name="users")
    op.create_index("ix_users_phone", "users", ["phone"], unique=True)
    op.drop_index("ix_users_sandbox_owner_id", table_name="users")
    op.drop_constraint("fk_users_sandbox_current", "users", type_="foreignkey")
    op.drop_constraint("fk_users_sandbox_owner", "users", type_="foreignkey")
    op.drop_column("users", "sandbox_current_id")
    op.drop_column("users", "sandbox_slot")
    op.drop_column("users", "sandbox_owner_id")
