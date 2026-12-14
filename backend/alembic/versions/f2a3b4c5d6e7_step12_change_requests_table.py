"""step12_change_requests_table

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-13 18:18:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2a3b4c5d6e7"
down_revision: str | Sequence[str] | None = "e1f2a3b4c5d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create change_requests table for Step 12 structured owner review workflow."""
    op.create_table(
        "change_requests",
        sa.Column("id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("project_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("layout_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=True),
        sa.Column("plot_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=True),
        sa.Column("layout_version", sa.Integer(), nullable=True),
        sa.Column("requester_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("category", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(length=160), nullable=False),
        sa.Column("description", sqlmodel.sql.sqltypes.AutoString(length=2000), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column("response_note", sqlmodel.sql.sqltypes.AutoString(length=2000), nullable=False),
        sa.Column("responded_by", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=True),
        sa.Column("responded_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["layout_id"], ["layouts.id"]),
        sa.ForeignKeyConstraint(["plot_id"], ["plots.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["requester_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["responded_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("change_requests", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_change_requests_layout_id"), ["layout_id"])
        batch_op.create_index(batch_op.f("ix_change_requests_project_id"), ["project_id"])
        batch_op.create_index(batch_op.f("ix_change_requests_requester_id"), ["requester_id"])
        batch_op.create_index(batch_op.f("ix_change_requests_status"), ["status"])


def downgrade() -> None:
    """Drop change_requests table."""
    with op.batch_alter_table("change_requests", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_change_requests_status"))
        batch_op.drop_index(batch_op.f("ix_change_requests_requester_id"))
        batch_op.drop_index(batch_op.f("ix_change_requests_project_id"))
        batch_op.drop_index(batch_op.f("ix_change_requests_layout_id"))
    op.drop_table("change_requests")
