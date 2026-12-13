"""Landowner and versioned preference schemas."""

import math
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import PreferencePriority, PreferenceSource, PreferenceType


def _validate_positive_finite(value: float | None, label: str) -> float | None:
    if value is not None and (not math.isfinite(value) or value <= 0):
        raise ValueError(f"{label} must be a finite number greater than zero.")
    return value


class OwnerCreate(BaseModel):
    """Add a landowner participant to a project."""

    display_name: str = Field(min_length=1, max_length=120)
    user_id: str | None = Field(default=None, max_length=36)
    contact_reference: str | None = Field(default=None, max_length=255)
    ownership_share: float | None = None
    preferred_plot_area_sqm: float | None = None

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Owner display name cannot be blank.")
        return cleaned

    @field_validator("ownership_share")
    @classmethod
    def validate_share(cls, value: float | None) -> float | None:
        return _validate_positive_finite(value, "Ownership share")

    @field_validator("preferred_plot_area_sqm")
    @classmethod
    def validate_preferred_area(cls, value: float | None) -> float | None:
        return _validate_positive_finite(value, "Preferred plot area (m2)")


class OwnerBulkCreate(BaseModel):
    """Add several landowner participants to a project in one operation."""

    owners: list[OwnerCreate] = Field(min_length=2, max_length=50)


class OwnerUpdate(BaseModel):
    """Update landowner details."""

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    user_id: str | None = Field(default=None, max_length=36)
    contact_reference: str | None = Field(default=None, max_length=255)
    ownership_share: float | None = None
    preferred_plot_area_sqm: float | None = None
    status: str | None = Field(default=None, max_length=32)

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Owner display name cannot be blank.")
        return cleaned

    @field_validator("ownership_share")
    @classmethod
    def validate_share(cls, value: float | None) -> float | None:
        return _validate_positive_finite(value, "Ownership share")

    @field_validator("preferred_plot_area_sqm")
    @classmethod
    def validate_preferred_area(cls, value: float | None) -> float | None:
        return _validate_positive_finite(value, "Preferred plot area (m2)")


class PreferenceItemInput(BaseModel):
    """Single preference or hard constraint item for an owner."""

    preference_type: PreferenceType
    value_json: dict[str, Any] = Field(default_factory=dict)
    priority: PreferencePriority = PreferencePriority.IMPORTANT
    weight: float = Field(default=1.0, ge=0.0, le=10.0)
    is_hard_constraint: bool = False
    source: PreferenceSource = PreferenceSource.OWNER_SUBMITTED

    @model_validator(mode="after")
    def validate_semantics(self) -> "PreferenceItemInput":
        if self.preference_type == PreferenceType.SPECIAL_NOTES and self.is_hard_constraint:
            raise ValueError(
                "Free-text special notes cannot be marked as a binding hard constraint. "
                "Create a structured constraint instead."
            )

        if self.preference_type == PreferenceType.TARGET_AREA_SQM:
            raw_area = self.value_json.get("area_sqm")
            if (
                not isinstance(raw_area, (int, float))
                or not math.isfinite(raw_area)
                or raw_area <= 0
            ):
                raise ValueError("target_area_sqm requires numeric value_json.area_sqm > 0.")

        if self.preference_type == PreferenceType.FRONTAGE_MIN_M:
            raw_m = self.value_json.get("min_m")
            if not isinstance(raw_m, (int, float)) or not math.isfinite(raw_m) or raw_m <= 0:
                raise ValueError("frontage_min_m requires numeric value_json.min_m > 0.")

        return self


class OwnerPreferencesPut(BaseModel):
    """Replace current preference set by creating a new auditable version."""

    preferences: list[PreferenceItemInput] = Field(default_factory=list)


class OwnerPreferenceRead(BaseModel):
    """Stored owner preference record."""

    id: str
    owner_id: str
    version: int
    is_current: bool
    preference_type: PreferenceType
    value_json: dict[str, Any]
    priority: PreferencePriority
    weight: float
    is_hard_constraint: bool
    source: PreferenceSource
    created_by: str
    created_at: datetime


class OwnerRead(BaseModel):
    """Landowner summary with current preferences and privacy-aware contact."""

    id: str
    project_id: str
    user_id: str | None
    display_name: str
    contact_reference: str | None
    ownership_share: float | None
    preferred_plot_area_sqm: float | None
    status: str
    created_at: datetime
    updated_at: datetime
    current_preferences: list[OwnerPreferenceRead] = Field(default_factory=list)


class OwnerPreferenceHistoryResponse(BaseModel):
    """Current and historical preference revisions for an owner."""

    owner_id: str
    current_version: int
    current_preferences: list[OwnerPreferenceRead]
    history: list[OwnerPreferenceRead]
