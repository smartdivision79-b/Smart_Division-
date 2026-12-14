"""Landowner and versioned preference schemas."""

import math
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import (
    OwnershipVerificationStatus,
    PreferencePriority,
    PreferenceSource,
    PreferenceType,
)


def _validate_positive_finite(value: float | None, label: str) -> float | None:
    if value is not None and (not math.isfinite(value) or value <= 0):
        raise ValueError(f"{label} must be a finite number greater than zero.")
    return value


def _validate_share_percentage(value: float | None) -> float | None:
    if value is not None and (not math.isfinite(value) or value <= 0 or value > 100):
        raise ValueError("Ownership share must be greater than 0% and at most 100%.")
    return value


class OwnerCreate(BaseModel):
    """Add a landowner participant to a project."""

    display_name: str = Field(min_length=1, max_length=120)
    user_id: str | None = Field(default=None, max_length=36)
    contact_reference: str | None = Field(default=None, max_length=255)
    ownership_share: float | None = None
    preferred_plot_area_sqm: float | None = None
    supporting_record_reference: str | None = Field(default=None, max_length=255)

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
        return _validate_share_percentage(value)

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
    ownership_verification_status: OwnershipVerificationStatus | None = None
    supporting_record_reference: str | None = Field(default=None, max_length=255)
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
        return _validate_share_percentage(value)

    @field_validator("preferred_plot_area_sqm")
    @classmethod
    def validate_preferred_area(cls, value: float | None) -> float | None:
        return _validate_positive_finite(value, "Preferred plot area (m2)")


class PreferenceItemInput(BaseModel):
    """Single preference or hard constraint item for an owner."""

    preference_type: PreferenceType
    value_json: dict[str, Any] = Field(default_factory=dict)
    priority: PreferencePriority = PreferencePriority.IMPORTANT
    priority_rank: int | None = Field(default=None, ge=1, le=100)
    weight: float = Field(default=1.0, ge=0.0, le=10.0)
    is_hard_constraint: bool = False
    rationale: str = Field(default="", max_length=500)
    source: PreferenceSource = PreferenceSource.OWNER_SUBMITTED

    @field_validator("rationale")
    @classmethod
    def normalize_rationale(cls, value: str) -> str:
        return value.strip()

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

        if self.preference_type == PreferenceType.PREFERRED_LOCATION:
            raw_zone = self.value_json.get("zone") or self.value_json.get("detail")
            if not isinstance(raw_zone, str) or not raw_zone.strip():
                raise ValueError(
                    "preferred_location requires a non-empty value_json.zone "
                    "(e.g. north, south, central)."
                )

        if self.preference_type == PreferenceType.WATER_ACCESS:
            preferred = self.value_json.get("preferred", True)
            if not isinstance(preferred, bool):
                raise ValueError("water_access requires boolean value_json.preferred.")

        if self.preference_type == PreferenceType.AGRICULTURAL_USE:
            raw_use = self.value_json.get("intended_use") or self.value_json.get("detail")
            if not isinstance(raw_use, str) or not raw_use.strip():
                raise ValueError(
                    "agricultural_use requires non-empty value_json.intended_use "
                    "(e.g. paddy, orchard)."
                )

        if self.preference_type == PreferenceType.DISTANCE_FROM_ROAD_M:
            min_m = self.value_json.get("min_m")
            max_m = self.value_json.get("max_m")
            target_m = self.value_json.get("target_m")
            numeric_vals = [v for v in (min_m, max_m, target_m) if v is not None]
            if not numeric_vals:
                raise ValueError(
                    "distance_from_road_m requires at least one finite distance "
                    "(min_m, max_m, or target_m)."
                )
            for dist in numeric_vals:
                if (
                    isinstance(dist, bool)
                    or not isinstance(dist, (int, float))
                    or not math.isfinite(dist)
                    or dist < 0
                ):
                    raise ValueError(
                        "distance_from_road_m values (min_m, max_m, target_m) must be >= 0."
                    )
            if min_m is not None and max_m is not None and float(min_m) > float(max_m):
                raise ValueError("distance_from_road_m requires min_m <= max_m.")

        return self


class OwnerPreferencesPut(BaseModel):
    """Replace current preference set by creating a new auditable version."""

    preferences: list[PreferenceItemInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_ranks(self) -> "OwnerPreferencesPut":
        explicit_ranks = [p.priority_rank for p in self.preferences if p.priority_rank is not None]
        if len(explicit_ranks) != len(set(explicit_ranks)):
            raise ValueError(
                "Each ranked preference must use a distinct priority_rank (1, 2, 3, ...)."
            )
        return self


class OwnerPreferenceRead(BaseModel):
    """Stored owner preference record."""

    id: str
    owner_id: str
    version: int
    is_current: bool
    preference_type: PreferenceType
    value_json: dict[str, Any]
    priority: PreferencePriority
    priority_rank: int
    weight: float
    is_hard_constraint: bool
    rationale: str
    source: PreferenceSource
    created_by: str
    created_at: datetime


class OwnerRead(BaseModel):
    """Landowner summary with current preferences, verification state, and privacy-aware contact."""

    id: str
    project_id: str
    user_id: str | None
    display_name: str
    contact_reference: str | None
    ownership_share: float | None
    preferred_plot_area_sqm: float | None
    ownership_verification_status: OwnershipVerificationStatus
    supporting_record_reference: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    current_preferences: list[OwnerPreferenceRead] = Field(default_factory=list)


class OwnerShareSummaryRead(BaseModel):
    """Project-level Step 1 share-total validation and ownership verification summary."""

    project_id: str
    total_owners: int
    active_owners: int
    known_share_owners: int
    unknown_share_owners: int
    unknown_share_owner_names: list[str]
    entered_share_total_pct: float
    remaining_share_pct: float
    share_validation_status: str
    share_validation_message: str
    unverified_owner_count: int
    records_checked_owner_count: int
    safeguard_notice: str


class OwnerPreferenceHistoryResponse(BaseModel):
    """Current and historical preference revisions for an owner."""

    owner_id: str
    current_version: int
    current_preferences: list[OwnerPreferenceRead]
    history: list[OwnerPreferenceRead]


class RequirementCompatibilityItem(BaseModel):
    """Aligned requirements across co-owners."""

    title: str
    owner_names: list[str]
    explanation: str


class RequirementConflictItem(BaseModel):
    """Potential conflict or feasibility tension across owner requirements."""

    severity: str
    conflict_type: str
    owner_names: list[str]
    description: str
    suggested_resolution: str


class RequirementGapItem(BaseModel):
    """Missing, unverified, or vague item needing clarification."""

    scope: str
    owner_name: str | None
    issue: str
    severity: str
    recommended_action: str


class OwnerPriorityItemRead(BaseModel):
    """Single ranked priority entry in an owner's summary."""

    rank: int
    preference_type: PreferenceType
    summary: str
    priority: PreferencePriority
    weight: float
    is_hard_constraint: bool
    rationale: str


class OwnerPrioritySummaryRead(BaseModel):
    """Transparent summary of one co-owner's ranked priorities and missing gaps."""

    owner_id: str
    display_name: str
    ownership_share: float | None
    ownership_verification_status: OwnershipVerificationStatus
    essential_count: int
    flexible_count: int
    priorities: list[OwnerPriorityItemRead]
    missing_notes: list[str]


class RequirementAnalysisRead(BaseModel):
    """Project-wide Step 5 comparison of compatible, conflicting, and unclear requirements."""

    project_id: str
    readiness_status: str
    readiness_message: str
    active_owner_count: int
    owners_with_preferences_count: int
    available_area_sqm: float | None
    available_area_source: str
    reserved_area_sqm: float
    compatible_items: list[RequirementCompatibilityItem]
    conflicts: list[RequirementConflictItem]
    missing_or_unclear: list[RequirementGapItem]
    owner_summaries: list[OwnerPrioritySummaryRead]
    disclaimer: str


class PreferenceMatchOptionRead(BaseModel):
    """Single owner-to-plot or owner-to-zone match option with deterministic reasoning."""

    target_id: str
    target_label: str
    fit_score: float
    hard_violations: int
    zone_tags: list[str]
    reasons: list[str]
    uncertainties: list[str]


class OwnerMatchingRecommendationRead(BaseModel):
    """Best suitable options, current vs solver-optimal comparison, and uncertainties per owner."""

    owner_id: str
    owner_name: str
    current_assigned_plot_label: str | None
    current_fit_score: float | None
    recommended_plot_label: str
    recommended_fit_score: float
    suitable_options: list[PreferenceMatchOptionRead]
    primary_reasons: list[str]
    uncertainty_notes: list[str]


class MatchingTradeOffRead(BaseModel):
    """Explicit trade-off surfaced when owner requirements compete or shift plots."""

    title: str
    affected_owners: list[str]
    trade_off_summary: str
    score_delta: float


class LayoutMatchingRankRead(BaseModel):
    """Suitability ranking across candidate layouts for all owners combined."""

    layout_id: str
    layout_name: str
    layout_version: int
    layout_status: str
    current_mean_fit_score: float
    optimized_mean_fit_score: float
    total_hard_violations: int


class PreferenceMatchingReportRead(BaseModel):
    """Complete Step 8 AI & optimization preference-matching report."""

    project_id: str
    mode: str
    solver_name: str
    selected_layout_id: str | None
    selected_layout_name: str | None
    parcel_is_verified_geometry: bool
    layout_rankings: list[LayoutMatchingRankRead]
    owner_matches: list[OwnerMatchingRecommendationRead]
    trade_offs: list[MatchingTradeOffRead]
    uncertainty_flags: list[str]
    ai_provider: str
    ai_narrative: str | None
    disclaimer: str
