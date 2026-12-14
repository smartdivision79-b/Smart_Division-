"""survey_verification_workflow

Revision ID: g3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-14 13:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "g3b4c5d6e7f8"
down_revision: str | Sequence[str] | None = "f2a3b4c5d6e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add formal survey verification status on parcels and review history table."""
    with op.batch_alter_table("parcels", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "survey_verification_status",
                sqlmodel.sql.sqltypes.AutoString(length=32),
                nullable=False,
                server_default="pending",
            )
        )

    op.create_table(
        "survey_verification_records",
        sa.Column("id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("parcel_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("project_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("from_status", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column("to_status", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column("decision_by", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
        sa.Column("reviewer_role", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("source_authority", sqlmodel.sql.sqltypes.AutoString(length=240), nullable=True),
        sa.Column("survey_date", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=True),
        sa.Column(
            "evidence_document_id", sqlmodel.sql.sqltypes.AutoString(length=36), nullable=True
        ),
        sa.Column("notes", sqlmodel.sql.sqltypes.AutoString(length=1000), nullable=False),
        sa.Column(
            "review_scope_note", sqlmodel.sql.sqltypes.AutoString(length=300), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["decision_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["evidence_document_id"], ["survey_documents.id"]),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("survey_verification_records", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_survey_verification_records_parcel_id"), ["parcel_id"])
        batch_op.create_index(
            batch_op.f("ix_survey_verification_records_project_id"), ["project_id"]
        )
        batch_op.create_index(batch_op.f("ix_survey_verification_records_to_status"), ["to_status"])


def downgrade() -> None:
    """Drop survey verification history table and parcel column."""
    with op.batch_alter_table("survey_verification_records", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_survey_verification_records_to_status"))
        batch_op.drop_index(batch_op.f("ix_survey_verification_records_project_id"))
        batch_op.drop_index(batch_op.f("ix_survey_verification_records_parcel_id"))
    op.drop_table("survey_verification_records")
    with op.batch_alter_table("parcels", schema=None) as batch_op:
        batch_op.drop_column("survey_verification_status")
