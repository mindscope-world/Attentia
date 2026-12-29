"""Per-tier referral settings: commission %, min invites, min depositors on packages

Revision ID: g8h9i0j1k2l3
Revises: a1b2c3d4e5f6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "g8h9i0j1k2l3"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "packages",
        sa.Column("referral_commission_pct", sa.Numeric(6, 4), nullable=False, server_default="0"),
    )
    op.add_column(
        "packages",
        sa.Column("referral_min_invites", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column(
        "packages",
        sa.Column("referral_min_depositors", sa.Integer(), nullable=False, server_default="2"),
    )


def downgrade() -> None:
    op.drop_column("packages", "referral_min_depositors")
    op.drop_column("packages", "referral_min_invites")
    op.drop_column("packages", "referral_commission_pct")
