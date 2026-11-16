"""demand learning: count events, demand state, model version on recommendations

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-16 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPES = "'stock_add', 'sale', 'waste', 'damage', 'adjustment'"
_SIGNS = (
    "(event_type = 'stock_add' AND quantity > 0)"
    " OR (event_type IN ('sale', 'waste', 'damage') AND quantity < 0)"
    " OR (event_type = 'adjustment' AND quantity <> 0)"
)


def _state_columns() -> list[sa.Column]:
    return [
        sa.Column("updated_through", sa.Date(), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    # A count is a colleague's routine count: counted minus recorded stock, zero included.
    op.drop_constraint("ck_stock_events_event_type", "stock_events", type_="check")
    op.drop_constraint("ck_stock_events_quantity_sign", "stock_events", type_="check")
    op.create_check_constraint(
        "ck_stock_events_event_type", "stock_events", f"event_type IN ({_TYPES}, 'count')"
    )
    op.create_check_constraint(
        "ck_stock_events_quantity_sign", "stock_events", f"{_SIGNS} OR event_type = 'count'"
    )

    op.create_table(
        "demand_states",
        sa.Column("store_id", sa.String(length=64), nullable=False),
        sa.Column("product_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *_state_columns(),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("store_id", "product_id"),
    )
    op.create_table(
        "store_demand_states",
        sa.Column("store_id", sa.String(length=64), nullable=False),
        *_state_columns(),
        sa.PrimaryKeyConstraint("store_id"),
    )

    # Recommendations made from curves or the fallback ladder keep their source; their curve
    # version is dropped with the curves.
    op.add_column("recommendations", sa.Column("model_version", sa.Integer(), nullable=True))
    op.drop_column("recommendations", "curve_version")


def downgrade() -> None:
    op.add_column(
        "recommendations", sa.Column("curve_version", sa.String(length=255), nullable=True)
    )
    op.drop_column("recommendations", "model_version")
    op.drop_table("store_demand_states")
    op.drop_table("demand_states")
    # Counts become adjustments, which keeps stock on hand; a count of no difference has no
    # equivalent and is dropped.
    op.execute("DELETE FROM stock_events WHERE event_type = 'count' AND quantity = 0")
    op.execute("UPDATE stock_events SET event_type = 'adjustment' WHERE event_type = 'count'")
    op.drop_constraint("ck_stock_events_quantity_sign", "stock_events", type_="check")
    op.drop_constraint("ck_stock_events_event_type", "stock_events", type_="check")
    op.create_check_constraint(
        "ck_stock_events_event_type", "stock_events", f"event_type IN ({_TYPES})"
    )
    op.create_check_constraint("ck_stock_events_quantity_sign", "stock_events", _SIGNS)
