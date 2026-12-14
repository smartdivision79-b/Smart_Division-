"""Pydantic request and response schemas for parcels, registrations, shapes, and files."""

import math
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import (
    AreaUnit,
    LandCategory,
    LandIdentificationMethod,
    LandRegistrationStatus,
    LandShapeType,
    ParcelSourceStatus,
    SiteFeatureType,
    SurveyVerificationStatus,
    ValidationStatus,
)


def _positive_finite(value: float | None, label: str) -> float | None:
    if value is not None and (not math.isfinite(value) or value <= 0):
        raise ValueError(f"{label} must be a finite number greater than zero.")
    return value


class ParcelRegistrationInput(BaseModel):
    """Optional location, identification, land category & lifecycle metadata for a parcel."""

    registration_status: LandRegistrationStatus | None = None
    is_draft: bool | None = None
    identification_method: LandIdentificationMethod | None = None
    land_description: str | None = Field(default=None, max_length=1000)
    preferred_area_unit: AreaUnit | None = None

    country: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    district: str | None = Field(default=None, max_length=120)
    mandal_taluk: str | None = Field(default=None, max_length=120)
    village: str | None = Field(default=None, max_length=160)
    city: str | None = Field(default=None, max_length=120)
    pin_code: str | None = Field(default=None, max_length=20)
    centroid_lat: float | None = None
    centroid_lon: float | None = None
    location_source: str | None = Field(default=None, max_length=80)
    location_confidence: str | None = Field(default=None, max_length=120)

    survey_number: str | None = Field(default=None, max_length=120)
    subdivision_number: str | None = Field(default=None, max_length=120)
    shape_type: LandShapeType | None = None
    manual_dimensions_json: dict[str, Any] | None = None

    land_category: LandCategory | None = None
    road_access: str | None = Field(default=None, max_length=160)
    water_availability: str | None = Field(default=None, max_length=160)
    irrigation_source: str | None = Field(default=None, max_length=160)
    soil_type: str | None = Field(default=None, max_length=160)
    current_land_use: str | None = Field(default=None, max_length=200)

    estimated_rate_per_sqm: float | None = None
    valuation_source: str | None = Field(default=None, max_length=240)
    valuation_date: str | None = Field(default=None, max_length=40)

    verification_source: str | None = Field(default=None, max_length=240)
    verification_date: str | None = Field(default=None, max_length=40)
    verification_notes: str | None = Field(default=None, max_length=500)

    @field_validator("estimated_rate_per_sqm")
    @classmethod
    def validate_estimated_rate(cls, value: float | None) -> float | None:
        return _positive_finite(value, "Estimated rate per m2")

    @model_validator(mode="after")
    def validate_valuation_source(self) -> "ParcelRegistrationInput":
        if self.estimated_rate_per_sqm is not None and not (self.valuation_source or "").strip():
            raise ValueError(
                "valuation_source is required whenever estimated_rate_per_sqm is provided."
            )
        return self


class ParcelRegistrationRead(BaseModel):
    """Full stored registration profile and verification clarity metadata."""

    id: str
    parcel_id: str
    project_id: str
    registration_status: str
    is_draft: bool
    identification_method: str
    land_description: str
    preferred_area_unit: str
    country: str
    state: str
    district: str
    mandal_taluk: str
    village: str
    city: str
    pin_code: str
    centroid_lat: float | None
    centroid_lon: float | None
    location_source: str
    location_confidence: str
    survey_number: str
    subdivision_number: str
    shape_type: str
    manual_dimensions_json: dict[str, Any]
    submitted_coordinates_json: dict[str, Any] | None
    land_category: str
    road_access: str
    water_availability: str
    irrigation_source: str
    soil_type: str
    current_land_use: str
    estimated_rate_per_sqm: float | None = None
    valuation_source: str = ""
    valuation_date: str | None = None
    verification_source: str | None
    verification_date: str | None
    verification_notes: str
    updated_by: str
    created_at: datetime
    updated_at: datetime


class ParcelAttachmentRead(BaseModel):
    """Supporting photograph or document linked to a land registration."""

    id: str
    project_id: str
    parcel_id: str
    category: str
    original_filename: str
    content_type: str
    file_size_bytes: int
    checksum: str
    notes: str
    uploaded_by: str
    created_at: datetime


class SiteFeatureInput(BaseModel):
    """Annotated site feature marked on a parcel working copy (location or metric)."""

    id: str | None = None
    feature_type: SiteFeatureType
    label: str = Field(min_length=1, max_length=120)
    geometry: dict[str, Any]
    crs: str | None = Field(default=None, max_length=64)
    notes: str = Field(default="", max_length=500)


class SiteFeaturesUpdate(BaseModel):
    """Replace marked site features on a new working geometry version."""

    features: list[SiteFeatureInput] = Field(default_factory=list)
    notes: str = Field(default="Updated marked site features", max_length=500)


class ParcelCreate(BaseModel):
    """Create a parcel via draft, manual shape measurements, or upcoming GIS/GeoJSON upload."""

    name: str = Field(min_length=1, max_length=200)
    area_value: float | None = None
    area_unit: AreaUnit = AreaUnit.SQ_M
    length_m: float | None = None
    width_m: float | None = None
    shape_type: LandShapeType | None = None
    manual_dimensions: dict[str, Any] | None = None
    crs: str = Field(default="LOCAL:METRIC", max_length=64)
    survey_date: str | None = Field(default=None, max_length=40)
    source_authority: str | None = Field(default=None, max_length=240)
    stated_accuracy: str | None = Field(default=None, max_length=120)
    registration: ParcelRegistrationInput | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Parcel name cannot be blank.")
        return cleaned

    @field_validator("area_value")
    @classmethod
    def validate_area(cls, value: float | None) -> float | None:
        return _positive_finite(value, "Area value")

    @field_validator("length_m")
    @classmethod
    def validate_length(cls, value: float | None) -> float | None:
        return _positive_finite(value, "Length (m)")

    @field_validator("width_m")
    @classmethod
    def validate_width(cls, value: float | None) -> float | None:
        return _positive_finite(value, "Width (m)")

    @model_validator(mode="after")
    def validate_dimensions_pair(self) -> "ParcelCreate":
        if (self.length_m is None) != (self.width_m is None):
            raise ValueError("Both length_m and width_m must be provided together.")
        return self


class ParcelBoundaryDraftRequest(BaseModel):
    """Save an interactive map-drawn WGS84 or local polygon boundary (never auto-verified)."""

    geojson: dict[str, Any]
    crs: str = Field(default="EPSG:4326", max_length=64)
    notes: str = Field(default="User-drawn map boundary draft", max_length=500)
    submit_registration: bool = False
    site_features: list[SiteFeatureInput] | None = None


class ManualShapePreviewRequest(BaseModel):
    """Validate and compute exact geometry from manual shape measurements."""

    shape_type: LandShapeType
    dimensions: dict[str, Any]
    area_unit: AreaUnit = AreaUnit.SQ_M


class ManualShapePreviewResponse(BaseModel):
    """Calculated metric geometry and multi-unit conversions for manual dimensions."""

    shape_type: LandShapeType
    area_sqm: float
    perimeter_m: float
    edge_lengths_m: list[float]
    unit_conversions: dict[str, float]
    projected_geometry_geojson: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)


class SurveyVerificationDecisionInput(BaseModel):
    """Authorized surveyor or project owner workflow decision on a parcel survey."""

    status: SurveyVerificationStatus
    source_authority: str | None = Field(default=None, max_length=240)
    survey_date: str | None = Field(default=None, max_length=40)
    evidence_document_id: str | None = Field(default=None, max_length=36)
    notes: str = Field(default="", max_length=1000)


class SurveyVerificationRecordRead(BaseModel):
    """Audit trail entry for parcel survey verification decisions."""

    id: str
    parcel_id: str
    project_id: str
    from_status: SurveyVerificationStatus
    to_status: SurveyVerificationStatus
    decision_by: str
    reviewer_name: str | None = None
    reviewer_role: str
    source_authority: str | None = None
    survey_date: str | None = None
    evidence_document_id: str | None = None
    notes: str
    review_scope_note: str
    created_at: datetime


class ParcelRead(BaseModel):
    """Parcel summary record with multi-unit conversions and optional registration profile."""

    id: str
    project_id: str
    name: str
    source_status: ParcelSourceStatus
    area_value: float
    area_unit: AreaUnit
    area_sqm: float
    perimeter_m: float | None
    crs: str
    projected_crs: str | None
    survey_date: str | None
    source_authority: str | None
    stated_accuracy: str | None
    is_verified_geometry: bool
    survey_verification_status: SurveyVerificationStatus = SurveyVerificationStatus.PENDING
    active_version: int
    created_by: str
    created_at: datetime
    updated_at: datetime
    unit_conversions: dict[str, float] = Field(default_factory=dict)
    registration: ParcelRegistrationRead | None = None


class SurveyDocumentRead(BaseModel):
    """Private survey file metadata."""

    id: str
    project_id: str
    parcel_id: str | None
    original_filename: str
    file_type: str
    file_size_bytes: int
    checksum: str
    source: str | None
    survey_date: str | None
    crs: str
    units: str
    stated_accuracy: str | None
    uploaded_by: str
    created_at: datetime


class ParcelGeometryVersionRead(BaseModel):
    """Versioned parcel geometry with projected metrics and validation report."""

    id: str
    parcel_id: str
    version: int
    is_immutable_source: bool
    geometry_geojson: dict[str, Any]
    projected_geometry_geojson: dict[str, Any]
    display_wgs84_geojson: dict[str, Any] | None
    site_features_json: list[dict[str, Any]]
    area_sqm: float
    perimeter_m: float
    edge_lengths_m: list[float]
    bounds_projected: list[float]
    centroid_projected: list[float]
    crs: str
    projected_crs: str
    validation_status: ValidationStatus
    validation_details_json: list[dict[str, Any]]
    source_file_id: str | None
    checksum: str
    notes: str
    created_by: str
    created_at: datetime


class ParcelGeometryResponse(BaseModel):
    """Complete parcel geometry payload with provenance, registration, attachments, and versions."""

    parcel: ParcelRead
    active_geometry: ParcelGeometryVersionRead | None
    source_document: SurveyDocumentRead | None
    registration: ParcelRegistrationRead | None = None
    attachments: list[ParcelAttachmentRead] = Field(default_factory=list)
    verification_history: list[SurveyVerificationRecordRead] = Field(default_factory=list)
    versions: list[ParcelGeometryVersionRead] = Field(default_factory=list)


class DownloadLinkResponse(BaseModel):
    """Short-lived private download token response."""

    doc_id: str
    expires_in_seconds: int
    download_url: str
