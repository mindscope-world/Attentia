"""Drop TRC-20 / POLYGON networks; add platform fee amount on deposits

Revision ID: b8e2c4d6f0a3
Revises: a3d5f7b9c2e1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b8e2c4d6f0a3"
down_revision: Union[str, Sequence[str], None] = "a3d5f7b9c2e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    for table in ("deposits", "withdrawals"):
        n = conn.execute(sa.text(f"SELECT count(*) FROM {table} WHERE network::text IN ('TRC-20','POLYGON')")).scalar()
        if n:
            raise RuntimeError(
                f"{n} row(s) in {table} still use TRC-20/POLYGON. Resolve or archive them before removing the networks."
            )
    op.execute("ALTER TYPE network RENAME TO network_old")
    op.execute("CREATE TYPE network AS ENUM ('ERC-20', 'MPESA', 'CRYPTO')")
    for table in ("deposits", "withdrawals"):
        op.execute(f"ALTER TABLE {table} ALTER COLUMN network TYPE network USING network::text::network")
    op.execute("DROP TYPE network_old")
    op.add_column("deposits", sa.Column("fee_amount", sa.Numeric(18, 6), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("deposits", "fee_amount")
    op.execute("ALTER TYPE network ADD VALUE IF NOT EXISTS 'TRC-20'")
    op.execute("ALTER TYPE network ADD VALUE IF NOT EXISTS 'POLYGON'")
