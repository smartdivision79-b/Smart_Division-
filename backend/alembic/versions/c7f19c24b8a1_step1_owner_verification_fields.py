"""step1_owner_verification_fields

Revision ID: c7f19c24b8a1
Revises: 5e1da761c015
Create Date: 2026-12-13 17:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7f19c24b8a1"
down_revision: str | Sequence[str] | None = "5e1da761c015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add ownership verification status and supporting record reference columns to owners."""
    with op.batch_alter_table("owners", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "ownership_verification_status",
                sqlmodel.sql.sqltypes.AutoString(length=40),
                server_default="unverified",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "supporting_record_reference",
                sqlmodel.sql.sqltypes.AutoString(length=255),
                nullable=True,
            )
        )


def downgrade() -> None:
    """Remove ownership verification status and supporting record reference columns."""
    with op.batch_alter_table("owners", schema=None) as batch_op:
        batch_op.drop_column("supporting_record_reference")
        batch_op.drop_column("ownership_verification_status")
