"""product unit cost, the cost of each unit wasted (ADR-0019)

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-18 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("unit_cost", sa.Numeric(12, 4), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "unit_cost")
