"""Per-tier earnings, withdrawal gate, and deposit fee

Revision ID: s1t2u3v4w5x6
Revises: m4n5o6p7q8r9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "s1t2u3v4w5x6"
down_revision: Union[str, Sequence[str], None] = "m4n5o6p7q8r9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "packages",
        sa.Column("reward_per_ad", sa.Numeric(10, 4), nullable=False, server_default="0"),
    )
    op.add_column(
        "packages",
        sa.Column("min_ads", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column(
        "packages",
        sa.Column("deposit_fee_pct", sa.Numeric(6, 4), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("packages", "deposit_fee_pct")
    op.drop_column("packages", "min_ads")
    op.drop_column("packages", "reward_per_ad")
