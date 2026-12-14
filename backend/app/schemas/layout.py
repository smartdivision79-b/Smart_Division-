"""Pydantic schemas for layout generation, plot geometries, and validations."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.enums import (
    AllocationMode,
    ConstraintSeverity,
    LayoutStatus,
    SharedAreaPolicy,
    ValidationCheckStatus,
)


class LayoutGenerateRequest(BaseModel):
    """Parameters for generating deterministic candidate subdivision layouts."""

    parcel_id: str | None = None
    mode: AllocationMode | None = None
    shared_area_policy: SharedAreaPolicy | None = None
    shared_road_area_sqm: float | None = Field(default=None, ge=0.0)
    road_width_m: float = Field(default=6.0, gt=0.0, le=30.0)
    seed: int = Field(default=42, ge=0)
    num_alternatives: int = Field(default=3, ge=2, le=4)
    area_tolerance_pct: float = Field(default=0.5, gt=0.0, le=5.0)
    preferred_road_side: Literal["north", "south", "east", "west"] | None = None


class PlotRead(BaseModel):
    """Individual subdivided plot with geometry, owner link, and metrics."""

    id: str
    layout_id: str
    owner_id: str | None
    owner_name: str | None
    plot_label: str
    target_area: float
    actual_area: float
    perimeter_m: float
    frontage_m: float
    min_width_m: float
    compactness: float
    has_road_access: bool
    active_version: int
    score_summary: dict[str, Any]
    geometry_geojson: dict[str, Any]
    display_wgs84_geojson: dict[str, Any] | None


class RoadRead(BaseModel):
    """Generated or existing access road inside a layout."""

    id: str
    layout_id: str
    road_type: str
    width: float
    area: float
    geometry_geojson: dict[str, Any]
    display_wgs84_geojson: dict[str, Any] | None
    source: str


class SharedAreaRead(BaseModel):
    """Shared facility, buffer, or exclusion area inside a layout."""

    id: str
    layout_id: str
    type: str
    area: float
    geometry_geojson: dict[str, Any]
    display_wgs84_geojson: dict[str, Any] | None
    allocation_policy: str


class LayoutValidationRead(BaseModel):
    """Single mandatory validation check record."""

    id: str
    layout_id: str
    check_type: str
    status: ValidationCheckStatus
    severity: ConstraintSeverity
    details_json: dict[str, Any]
    checked_at: datetime


class LayoutSummaryRead(BaseModel):
    """Summary item returned when listing project layouts."""

    id: str
    project_id: str
    parcel_id: str
    parcel_version_id: str
    name: str
    mode: AllocationMode
    shared_area_policy: SharedAreaPolicy
    status: LayoutStatus
    version: int
    algorithm_version: str
    parameters_json: dict[str, Any]
    seed: int
    is_locked: bool
    plot_count: int
    total_plots_area_sqm: float
    total_roads_area_sqm: float
    created_at: datetime
    updated_at: datetime


class LayoutDetailRead(LayoutSummaryRead):
    """Full candidate layout including plots, roads, shared areas, and validations."""

    projected_crs: str
    parcel_bounds_projected: list[float]
    parcel_geometry_geojson: dict[str, Any]
    parcel_wgs84_geojson: dict[str, Any] | None
    parcel_site_features: list[dict[str, Any]] = Field(default_factory=list)
    plots: list[PlotRead]
    roads: list[RoadRead]
    shared_areas: list[SharedAreaRead]
    validations: list[LayoutValidationRead]
