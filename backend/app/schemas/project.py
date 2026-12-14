"""Project, membership, constraint, and audit schemas."""

import math
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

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
from app.schemas.auth import normalize_email


class ProjectCreate(BaseModel):
    """Payload to create a new Smart Division project."""

    name: str = Field(min_length=1, max_length=200)
    location: str = Field(default="", max_length=240)
    description: str = Field(default="", max_length=2000)
    default_units: UnitSystem = UnitSystem.METRIC
    currency: str = Field(default="INR", min_length=3, max_length=10)
    allocation_mode: AllocationMode = AllocationMode.EQUAL_AREA
    shared_area_policy: SharedAreaPolicy = SharedAreaPolicy.DEDUCT_SHARED_FIRST
    estimated_area_value: float | None = None
    estimated_area_unit: AreaUnit | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank.")
        return cleaned

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned.isalpha() or len(cleaned) < 3:
            raise ValueError("Currency must be a valid alphabetic currency code (e.g., INR, USD).")
        return cleaned

    @field_validator("estimated_area_value")
    @classmethod
    def validate_area(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Estimated area must be a finite number greater than zero.")
        return value

    @model_validator(mode="after")
    def validate_area_unit_pair(self) -> "ProjectCreate":
        if self.estimated_area_value is not None and self.estimated_area_unit is None:
            self.estimated_area_unit = AreaUnit.SQ_M
        return self


class ProjectUpdate(BaseModel):
    """Payload to rename, update policy, archive, or reopen a project."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=240)
    description: str | None = Field(default=None, max_length=2000)
    status: ProjectStatus | None = None
    default_units: UnitSystem | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=10)
    allocation_mode: AllocationMode | None = None
    shared_area_policy: SharedAreaPolicy | None = None
    estimated_area_value: float | None = None
    estimated_area_unit: AreaUnit | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank.")
        return cleaned

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned.isalpha() or len(cleaned) < 3:
            raise ValueError("Currency must be a valid alphabetic currency code (e.g., INR, USD).")
        return cleaned

    @field_validator("estimated_area_value")
    @classmethod
    def validate_area(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Estimated area must be a finite number greater than zero.")
        return value


class ProjectRead(BaseModel):
    """Project response enriched with caller role and summary counters."""

    id: str
    name: str
    location: str
    description: str
    status: ProjectStatus
    default_units: UnitSystem
    currency: str
    allocation_mode: AllocationMode
    shared_area_policy: SharedAreaPolicy
    estimated_area_value: float | None
    estimated_area_unit: AreaUnit | None
    estimated_area_sqm: float | None
    estimated_area_is_unverified: bool = True
    created_by: str
    created_at: datetime
    updated_at: datetime
    current_user_role: ProjectRole
    current_user_invitation_status: InvitationStatus
    member_count: int
    owner_count: int
    required_approver_count: int
    next_action: str


_ROLE_ALIASES: dict[str, str] = {
    "administrator": ProjectRole.PROJECT_OWNER.value,
    "admin": ProjectRole.PROJECT_OWNER.value,
    "owner": ProjectRole.PARTICIPANT.value,
    "co_owner": ProjectRole.PARTICIPANT.value,
    "viewer": ProjectRole.READ_ONLY_VIEWER.value,
}


def _normalize_project_role(value: Any) -> Any:
    if isinstance(value, str):
        key = value.strip().lower()
        return _ROLE_ALIASES.get(key, key)
    return value


class ProjectMemberCreate(BaseModel):
    """Invite or add an existing registered user to a project."""

    email: str = Field(min_length=3, max_length=320)
    role: ProjectRole = ProjectRole.PARTICIPANT
    is_required_approver: bool = False
    invitation_status: InvitationStatus = InvitationStatus.INVITED

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: Any) -> Any:
        return _normalize_project_role(value)


class ProjectMemberUpdate(BaseModel):
    """Update a member's role, approver status, or invitation state."""

    role: ProjectRole | None = None
    is_required_approver: bool | None = None
    invitation_status: InvitationStatus | None = None

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: Any) -> Any:
        if value is None:
            return None
        return _normalize_project_role(value)


class MemberInvitationRespond(BaseModel):
    """Allow an invited user to accept or decline their pending project invitation."""

    decision: Literal["accept", "decline"]


class ProjectMemberRead(BaseModel):
    """Project member view with privacy-aware email visibility."""

    id: str
    project_id: str
    user_id: str
    display_name: str
    email: str | None
    role: ProjectRole
    is_required_approver: bool
    invitation_status: InvitationStatus
    created_at: datetime


class LayoutConstraintCreate(BaseModel):
    """Create a project-level constraint or policy record."""

    type: str = Field(min_length=1, max_length=80)
    parameters_json: dict[str, Any] = Field(default_factory=dict)
    source: ConstraintSource = ConstraintSource.USER_DEFINED
    severity: ConstraintSeverity = ConstraintSeverity.HARD
    enabled: bool = True

    @field_validator("type")
    @classmethod
    def validate_type(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Constraint type cannot be blank.")
        return cleaned


class LayoutConstraintUpdate(BaseModel):
    """Update an existing project constraint."""

    parameters_json: dict[str, Any] | None = None
    source: ConstraintSource | None = None
    severity: ConstraintSeverity | None = None
    enabled: bool | None = None


class LayoutConstraintRead(BaseModel):
    """Constraint response."""

    id: str
    project_id: str
    type: str
    parameters_json: dict[str, Any]
    source: ConstraintSource
    severity: ConstraintSeverity
    enabled: bool
    created_by: str
    created_at: datetime
    updated_at: datetime


class AuditEventRead(BaseModel):
    """Append-only audit history record."""

    id: str
    project_id: str | None
    actor_id: str
    actor_display_name: str
    event_type: str
    object_type: str
    object_id: str
    before_json: dict[str, Any] | None
    after_json: dict[str, Any] | None
    timestamp: datetime
