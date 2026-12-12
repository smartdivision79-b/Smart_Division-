"""Project, membership, and project-level constraint models."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.enums import (
    AllocationMode,
    AreaUnit,
    ConstraintSeverity,
    ConstraintSource,
    InvitationStatus,
    ProjectRole,
    ProjectStatus,
    SharedAreaPolicy,
    UnitSystem,
)
from app.models.user import utc_now


class Project(SQLModel, table=True):
    """Top-level land-sharing and subdivision project."""

    __tablename__ = "projects"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    name: str = Field(index=True, max_length=200)
    location: str = Field(default="", max_length=240)
    description: str = Field(default="", max_length=2000)
    status: ProjectStatus = Field(default=ProjectStatus.DRAFT, index=True, max_length=40)
    default_units: UnitSystem = Field(default=UnitSystem.METRIC, max_length=20)
    currency: str = Field(default="INR", max_length=10)
    allocation_mode: AllocationMode = Field(default=AllocationMode.EQUAL_AREA, max_length=40)
    shared_area_policy: SharedAreaPolicy = Field(
        default=SharedAreaPolicy.DEDUCT_SHARED_FIRST, max_length=40
    )
    estimated_area_value: float | None = Field(default=None)
    estimated_area_unit: AreaUnit | None = Field(default=None, max_length=20)
    estimated_area_sqm: float | None = Field(default=None)
    created_by: str = Field(foreign_key="users.id", index=True, max_length=36)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ProjectMember(SQLModel, table=True):
    """User participation, role, and approver designation within a project."""

    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member"),)

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    user_id: str = Field(foreign_key="users.id", index=True, max_length=36)
    role: ProjectRole = Field(default=ProjectRole.PARTICIPANT, max_length=40)
    is_required_approver: bool = Field(default=False)
    invitation_status: InvitationStatus = Field(default=InvitationStatus.ACTIVE, max_length=32)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class LayoutConstraint(SQLModel, table=True):
    """Project-level engineering, shared-area, or planning rule constraint."""

    __tablename__ = "layout_constraints"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    type: str = Field(index=True, max_length=80)
    parameters_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    source: ConstraintSource = Field(default=ConstraintSource.USER_DEFINED, max_length=40)
    severity: ConstraintSeverity = Field(default=ConstraintSeverity.HARD, max_length=32)
    enabled: bool = Field(default=True)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
