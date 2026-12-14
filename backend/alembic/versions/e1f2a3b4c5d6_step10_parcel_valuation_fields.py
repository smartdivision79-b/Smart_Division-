"""step10_parcel_valuation_fields

Revision ID: e1f2a3b4c5d6
Revises: d9b4e1a2c3f4
Create Date: 2026-12-13 18:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e1f2a3b4c5d6"
down_revision: str | Sequence[str] | None = "d9b4e1a2c3f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add optional sourced land valuation columns to parcel_registrations."""
    with op.batch_alter_table("parcel_registrations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("estimated_rate_per_sqm", sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "valuation_source",
                sqlmodel.sql.sqltypes.AutoString(length=240),
                server_default="",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "valuation_date",
                sqlmodel.sql.sqltypes.AutoString(length=40),
                nullable=True,
            )
        )


def downgrade() -> None:
    """Remove optional land valuation columns from parcel_registrations."""
    with op.batch_alter_table("parcel_registrations", schema=None) as batch_op:
        batch_op.drop_column("valuation_date")
        batch_op.drop_column("valuation_source")
        batch_op.drop_column("estimated_rate_per_sqm")
