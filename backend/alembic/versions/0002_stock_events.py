"""stock events

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-13 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stock_events",
        sa.Column("id", sa.String(length=128), nullable=False),
        sa.Column("store_id", sa.String(length=64), nullable=False),
        sa.Column("product_id", sa.String(length=64), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("event_type", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("full_price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("reduced_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ('stock_add', 'sale', 'waste', 'damage', 'adjustment')",
            name="ck_stock_events_event_type",
        ),
        sa.CheckConstraint(
            "(event_type = 'stock_add' AND quantity > 0)"
            " OR (event_type IN ('sale', 'waste', 'damage') AND quantity < 0)"
            " OR (event_type = 'adjustment' AND quantity <> 0)",
            name="ck_stock_events_quantity_sign",
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_stock_events_batch",
        "stock_events",
        ["store_id", "product_id", "expiry_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_stock_events_occurred_at"), "stock_events", ["occurred_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_stock_events_occurred_at"), table_name="stock_events")
    op.drop_index("ix_stock_events_batch", table_name="stock_events")
    op.drop_table("stock_events")
