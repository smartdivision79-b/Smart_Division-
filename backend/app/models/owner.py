"""Landowner and versioned preference models."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.enums import (
    OwnershipVerificationStatus,
    PreferencePriority,
    PreferenceSource,
    PreferenceType,
)
from app.models.user import utc_now


class Owner(SQLModel, table=True):
    """Land-sharing participant record (separate from optional login user)."""

    __tablename__ = "owners"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_owner_user"),)

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    user_id: str | None = Field(default=None, foreign_key="users.id", index=True, max_length=36)
    display_name: str = Field(max_length=120)
    contact_reference: str | None = Field(default=None, max_length=255)
    ownership_share: float | None = Field(default=None)
    preferred_plot_area_sqm: float | None = Field(default=None)
    ownership_verification_status: OwnershipVerificationStatus = Field(
        default=OwnershipVerificationStatus.UNVERIFIED, max_length=40
    )
    supporting_record_reference: str | None = Field(default=None, max_length=255)
    status: str = Field(default="active", max_length=32)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class OwnerPreference(SQLModel, table=True):
    """Versioned preference or hard constraint submitted for an owner."""

    __tablename__ = "owner_preferences"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    owner_id: str = Field(foreign_key="owners.id", index=True, max_length=36)
    version: int = Field(index=True)
    is_current: bool = Field(default=True, index=True)
    preference_type: PreferenceType = Field(max_length=60)
    value_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    priority: PreferencePriority = Field(default=PreferencePriority.IMPORTANT, max_length=32)
    priority_rank: int = Field(default=1)
    weight: float = Field(default=1.0)
    is_hard_constraint: bool = Field(default=False)
    rationale: str = Field(default="", max_length=500)
    source: PreferenceSource = Field(default=PreferenceSource.OWNER_SUBMITTED, max_length=40)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)
