"""Referral codes and referrer link on users

Revision ID: d2e4f6a8b0c1
Revises: c1d3e5f7a9b2
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d2e4f6a8b0c1"
down_revision: Union[str, Sequence[str], None] = "c1d3e5f7a9b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("referral_code", sa.String(16), nullable=True))
    op.execute("UPDATE users SET referral_code = upper(substr(md5(id::text), 1, 10))")
    op.alter_column("users", "referral_code", nullable=False)
    op.create_index("ix_users_referral_code", "users", ["referral_code"], unique=True)
    op.add_column("users", sa.Column("referred_by_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_users_referred_by_id_users", "users", "users", ["referred_by_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_users_referred_by_id", "users", ["referred_by_id"])


def downgrade() -> None:
    op.drop_index("ix_users_referred_by_id", table_name="users")
    op.drop_constraint("fk_users_referred_by_id_users", "users", type_="foreignkey")
    op.drop_column("users", "referred_by_id")
    op.drop_index("ix_users_referral_code", table_name="users")
    op.drop_column("users", "referral_code")
