"""add market rates and preferred city

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("preferred_city", sa.String(length=32), nullable=True))
    op.create_table(
        "market_rates",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("metal", sa.String(length=16), nullable=False),
        sa.Column("purity", sa.String(length=16), nullable=False),
        sa.Column("market_type", sa.String(length=32), nullable=False),
        sa.Column("city", sa.String(length=32), nullable=True),
        sa.Column("price", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("unit", sa.String(length=16), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.Column("metadata", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_market_rates_lookup",
        "market_rates",
        ["city", "metal", "purity", "market_type", "source_timestamp"],
    )


def downgrade() -> None:
    op.drop_index("ix_market_rates_lookup", table_name="market_rates")
    op.drop_table("market_rates")
    op.drop_column("users", "preferred_city")
