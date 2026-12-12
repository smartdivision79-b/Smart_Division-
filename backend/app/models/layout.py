"""Subdivision layout, plot geometry version, road, shared area, and validation models."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.enums import (
    AllocationMode,
    ConstraintSeverity,
    LayoutStatus,
    SharedAreaPolicy,
    ValidationCheckStatus,
)
from app.models.user import utc_now


class Layout(SQLModel, table=True):
    """Generated or edited subdivision candidate layout."""

    __tablename__ = "layouts"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    parcel_id: str = Field(foreign_key="parcels.id", index=True, max_length=36)
    parcel_version_id: str = Field(
        foreign_key="parcel_geometry_versions.id", index=True, max_length=36
    )
    name: str = Field(max_length=200)
    mode: AllocationMode = Field(default=AllocationMode.EQUAL_AREA, max_length=40)
    shared_area_policy: SharedAreaPolicy = Field(
        default=SharedAreaPolicy.DEDUCT_SHARED_FIRST, max_length=40
    )
    status: LayoutStatus = Field(default=LayoutStatus.REVIEW_REQUIRED, index=True, max_length=32)
    version: int = Field(default=1)
    algorithm_version: str = Field(max_length=64)
    parameters_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    seed: int = Field(default=42)
    is_locked: bool = Field(default=False)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Plot(SQLModel, table=True):
    """Individual subdivided plot linked to an owner."""

    __tablename__ = "plots"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    owner_id: str | None = Field(default=None, foreign_key="owners.id", index=True, max_length=36)
    plot_label: str = Field(max_length=80)
    target_area: float = Field(default=0.0)
    actual_area: float = Field(default=0.0)
    perimeter_m: float = Field(default=0.0)
    frontage_m: float = Field(default=0.0)
    min_width_m: float = Field(default=0.0)
    compactness: float = Field(default=0.0)
    has_road_access: bool = Field(default=False)
    active_version: int = Field(default=1)
    score_summary: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    created_at: datetime = Field(default_factory=utc_now)


class PlotGeometryVersion(SQLModel, table=True):
    """Versioned geometry record for an individual subdivided plot."""

    __tablename__ = "plot_geometry_versions"
    __table_args__ = (UniqueConstraint("plot_id", "version", name="uq_plot_geom_version"),)

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    plot_id: str = Field(foreign_key="plots.id", index=True, max_length=36)
    version: int = Field(index=True)
    geometry_geojson: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    display_wgs84_geojson: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    area: float = Field(default=0.0)
    perimeter: float = Field(default=0.0)
    created_at: datetime = Field(default_factory=utc_now)


class Road(SQLModel, table=True):
    """Internal or boundary access road geometry belonging to a layout."""

    __tablename__ = "roads"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    road_type: str = Field(default="shared_access_road", max_length=60)
    width: float = Field(default=6.0)
    area: float = Field(default=0.0)
    geometry_geojson: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    display_wgs84_geojson: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    source: str = Field(default="generated", max_length=60)


class SharedArea(SQLModel, table=True):
    """Shared facility, reserve, or exclusion area belonging to a layout."""

    __tablename__ = "shared_areas"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    type: str = Field(max_length=60)
    area: float = Field(default=0.0)
    geometry_geojson: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    display_wgs84_geojson: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
    allocation_policy: str = Field(default="deduct_shared_first", max_length=60)


class LayoutValidation(SQLModel, table=True):
    """Mandatory geometry and rule validation check result for a layout."""

    __tablename__ = "layout_validations"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    check_type: str = Field(index=True, max_length=80)
    status: ValidationCheckStatus = Field(max_length=32)
    severity: ConstraintSeverity = Field(default=ConstraintSeverity.HARD, max_length=32)
    details_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    checked_at: datetime = Field(default_factory=utc_now)
