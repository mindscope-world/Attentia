"""Separate referral balance: new ledger account and entry types

Revision ID: f4a6b8c0d2e3
Revises: e3f5a7b9c1d2
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f4a6b8c0d2e3"
down_revision: Union[str, Sequence[str], None] = "e3f5a7b9c1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE ledger_account ADD VALUE IF NOT EXISTS 'referral'")
        op.execute("ALTER TYPE ledger_entry_type ADD VALUE IF NOT EXISTS 'referral_commission'")
        op.execute("ALTER TYPE ledger_entry_type ADD VALUE IF NOT EXISTS 'referral_payout'")


def downgrade() -> None:
    pass  # Postgres cannot drop enum values; they are harmless when unused
