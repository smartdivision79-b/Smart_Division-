"""step4_owner_priority_rank_and_rationale

Revision ID: d9b4e1a2c3f4
Revises: c7f19c24b8a1
Create Date: 2026-12-13 17:12:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d9b4e1a2c3f4"
down_revision: str | Sequence[str] | None = "c7f19c24b8a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add priority_rank and rationale columns to owner_preferences."""
    with op.batch_alter_table("owner_preferences", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("priority_rank", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.add_column(
            sa.Column(
                "rationale",
                sqlmodel.sql.sqltypes.AutoString(length=500),
                server_default="",
                nullable=False,
            )
        )


def downgrade() -> None:
    """Remove priority_rank and rationale columns from owner_preferences."""
    with op.batch_alter_table("owner_preferences", schema=None) as batch_op:
        batch_op.drop_column("rationale")
        batch_op.drop_column("priority_rank")
