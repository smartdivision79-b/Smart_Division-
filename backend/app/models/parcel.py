"""Parcel, versioned geometry, and survey document provenance models."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.enums import (
    AreaUnit,
    ParcelSourceStatus,
    SurveyVerificationStatus,
    ValidationStatus,
)
from app.models.user import utc_now


class Parcel(SQLModel, table=True):
    """Land parcel belonging to a project (supports multiple parcels per project)."""

    __tablename__ = "parcels"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    name: str = Field(max_length=200)
    source_status: ParcelSourceStatus = Field(
        default=ParcelSourceStatus.MANUAL_UNVERIFIED, max_length=40
    )
    area_value: float = Field(default=0.0)
    area_unit: AreaUnit = Field(default=AreaUnit.SQ_M, max_length=20)
    area_sqm: float = Field(default=0.0)
    perimeter_m: float | None = Field(default=None)
    crs: str = Field(default="UNKNOWN", max_length=64)
    projected_crs: str | None = Field(default=None, max_length=64)
    survey_date: str | None = Field(default=None, max_length=40)
    source_authority: str | None = Field(default=None, max_length=240)
    stated_accuracy: str | None = Field(default=None, max_length=120)
    is_verified_geometry: bool = Field(default=False)
    survey_verification_status: SurveyVerificationStatus = Field(
        default=SurveyVerificationStatus.PENDING, max_length=32
    )
    active_version: int = Field(default=0)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SurveyDocument(SQLModel, table=True):
    """Private uploaded survey file and provenance metadata."""

    __tablename__ = "survey_documents"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    parcel_id: str | None = Field(default=None, foreign_key="parcels.id", index=True, max_length=36)
    storage_key: str = Field(max_length=512)
    original_filename: str = Field(max_length=255)
    file_type: str = Field(max_length=40)
    file_size_bytes: int = Field(default=0)
    checksum: str = Field(max_length=64)
    source: str | None = Field(default=None, max_length=240)
    survey_date: str | None = Field(default=None, max_length=40)
    crs: str = Field(default="EPSG:4326", max_length=64)
    units: str = Field(default="metre", max_length=40)
    stated_accuracy: str | None = Field(default=None, max_length=120)
    metadata_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    uploaded_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)


class ParcelGeometryVersion(SQLModel, table=True):
    """Versioned parcel boundary and site-feature geometry (version 1 is immutable source)."""

    __tablename__ = "parcel_geometry_versions"
    __table_args__ = (UniqueConstraint("parcel_id", "version", name="uq_parcel_geom_version"),)

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    parcel_id: str = Field(foreign_key="parcels.id", index=True, max_length=36)
    version: int = Field(index=True)
    is_immutable_source: bool = Field(default=False)
    geometry_geojson: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    projected_geometry_geojson: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    display_wgs84_geojson: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    site_features_json: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    area_sqm: float = Field(default=0.0)
    perimeter_m: float = Field(default=0.0)
    crs: str = Field(max_length=64)
    projected_crs: str = Field(max_length=64)
    validation_status: ValidationStatus = Field(default=ValidationStatus.VALID, max_length=32)
    validation_details_json: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    source_file_id: str | None = Field(
        default=None, foreign_key="survey_documents.id", max_length=36
    )
    checksum: str = Field(max_length=64)
    notes: str = Field(default="", max_length=500)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)


class ParcelRegistration(SQLModel, table=True):
    """Map-first registration metadata, location hierarchy, shape inputs & verification state."""

    __tablename__ = "parcel_registrations"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    parcel_id: str = Field(foreign_key="parcels.id", unique=True, index=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)

    # Identification & workflow state (never auto-promoted to officially_verified)
    registration_status: str = Field(default="draft", max_length=40, index=True)
    is_draft: bool = Field(default=True)
    identification_method: str = Field(default="map_polygon", max_length=40)
    land_description: str = Field(default="", max_length=1000)
    preferred_area_unit: str = Field(default="acre", max_length=20)

    # Location hierarchy & coordinate provenance
    country: str = Field(default="India", max_length=120)
    state: str = Field(default="", max_length=120)
    district: str = Field(default="", max_length=120)
    mandal_taluk: str = Field(default="", max_length=120)
    village: str = Field(default="", max_length=160)
    city: str = Field(default="", max_length=120)
    pin_code: str = Field(default="", max_length=20)
    centroid_lat: float | None = Field(default=None)
    centroid_lon: float | None = Field(default=None)
    location_source: str = Field(default="user_entered", max_length=80)
    location_confidence: str = Field(default="unverified", max_length=120)

    # Official cadastral identifiers (optional unless verified dataset available)
    survey_number: str = Field(default="", max_length=120)
    subdivision_number: str = Field(default="", max_length=120)

    # Shape & raw submitted geometry (kept separate from derived metrics)
    shape_type: str = Field(default="polygon", max_length=40)
    manual_dimensions_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    submitted_coordinates_json: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )

    # Optional farm & site condition fields
    land_category: str = Field(default="agricultural", max_length=40)
    road_access: str = Field(default="", max_length=160)
    water_availability: str = Field(default="", max_length=160)
    irrigation_source: str = Field(default="", max_length=160)
    soil_type: str = Field(default="", max_length=160)
    current_land_use: str = Field(default="", max_length=200)

    # Optional provisional valuation reference (only when user supplies sourced rate data)
    estimated_rate_per_sqm: float | None = Field(default=None)
    valuation_source: str = Field(default="", max_length=240)
    valuation_date: str | None = Field(default=None, max_length=40)

    # Verification record (only populated by explicit qualified/government verification)
    verification_source: str | None = Field(default=None, max_length=240)
    verification_date: str | None = Field(default=None, max_length=40)
    verification_notes: str = Field(default="", max_length=500)

    updated_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ParcelAttachment(SQLModel, table=True):
    """Supporting parcel photographs, field sketches, and land record documents."""

    __tablename__ = "parcel_attachments"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    parcel_id: str = Field(foreign_key="parcels.id", index=True, max_length=36)
    category: str = Field(default="supporting_doc", max_length=40)
    storage_key: str = Field(max_length=512)
    original_filename: str = Field(max_length=255)
    content_type: str = Field(default="application/octet-stream", max_length=120)
    file_size_bytes: int = Field(default=0)
    checksum: str = Field(max_length=64)
    notes: str = Field(default="", max_length=500)
    uploaded_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)


class SurveyVerificationRecord(SQLModel, table=True):
    """Formal review log for parcel survey verification (document check, not legal title)."""

    __tablename__ = "survey_verification_records"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    parcel_id: str = Field(foreign_key="parcels.id", index=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    from_status: str = Field(max_length=32)
    to_status: str = Field(max_length=32, index=True)
    decision_by: str = Field(foreign_key="users.id", max_length=36)
    reviewer_role: str = Field(max_length=40)
    source_authority: str | None = Field(default=None, max_length=240)
    survey_date: str | None = Field(default=None, max_length=40)
    evidence_document_id: str | None = Field(
        default=None, foreign_key="survey_documents.id", max_length=36
    )
    notes: str = Field(default="", max_length=1000)
    review_scope_note: str = Field(
        default=(
            "Survey document verification reflects technical review of submitted files "
            "and does NOT certify legal ownership or title."
        ),
        max_length=300,
    )
    created_at: datetime = Field(default_factory=utc_now)
