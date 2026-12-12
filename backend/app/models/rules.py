"""Jurisdiction planning-rule documents and cited extracted provision models."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.models.user import utc_now


class RuleSource(SQLModel, table=True):
    """Uploaded jurisdiction planning document with authority and effective dates."""

    __tablename__ = "rule_sources"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    jurisdiction: str = Field(max_length=160)
    title: str = Field(max_length=240)
    authority: str = Field(default="", max_length=240)
    publication_date: str | None = Field(default=None, max_length=40)
    effective_date: str | None = Field(default=None, max_length=40)
    source_reference: str = Field(default="", max_length=300)
    raw_text: str = Field(max_length=50000)
    storage_key: str = Field(max_length=500)
    checksum: str = Field(max_length=64)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)


class ExtractedRule(SQLModel, table=True):
    """Single rule provision cited to an exact source document section and effective date."""

    __tablename__ = "extracted_rules"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    rule_source_id: str = Field(foreign_key="rule_sources.id", index=True, max_length=36)
    section_citation: str = Field(max_length=120)
    rule_category: str = Field(index=True, max_length=80)
    extracted_value_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    extracted_text: str = Field(max_length=2000)
    interpretation_note: str = Field(default="", max_length=1000)
    provenance_status: str = Field(
        default="verified_rule_text", max_length=40
    )  # verified_rule_text | ai_interpretation | conflicting_source | missing_source
    conflict_details: str | None = Field(default=None, max_length=500)
    applied_constraint_id: str | None = Field(
        default=None, foreign_key="layout_constraints.id", max_length=36
    )
    created_at: datetime = Field(default_factory=utc_now)
