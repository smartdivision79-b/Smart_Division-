"""Pydantic schemas for interactive 2D layout editing, revision restore, and exports."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.enums import ConstraintSeverity, LayoutStatus, ValidationCheckStatus


class PlotGeometryInput(BaseModel):
    """Edited or newly split plot polygon payload in layout projected CRS."""

    plot_id: str | None = Field(default=None, max_length=36)
    owner_id: str | None = Field(default=None, max_length=36)
    plot_label: str = Field(min_length=1, max_length=64)
    target_area: float | None = Field(default=None, ge=0.0)
    geometry_geojson: dict[str, Any]


class RoadGeometryInput(BaseModel):
    """Edited or added internal road polygon in layout projected CRS."""

    road_id: str | None = Field(default=None, max_length=36)
    road_type: str = Field(default="shared_access_road", max_length=64)
    width: float = Field(default=6.0, gt=0.0, le=50.0)
    source: str = Field(default="manual_edit", max_length=64)
    geometry_geojson: dict[str, Any]


class SharedAreaGeometryInput(BaseModel):
    """Edited or added shared area polygon in layout projected CRS."""

    shared_id: str | None = Field(default=None, max_length=36)
    type: str = Field(default="shared_facility", max_length=64)
    allocation_policy: str = Field(default="deduct_shared_first", max_length=64)
    geometry_geojson: dict[str, Any]


class LayoutEditPreviewRequest(BaseModel):
    """Request to compute live metrics and re-validate manual 2D geometry edits."""

    expected_version: int | None = Field(default=None, ge=1)
    plots: list[PlotGeometryInput] = Field(min_length=1)
    roads: list[RoadGeometryInput] | None = None
    shared_areas: list[SharedAreaGeometryInput] | None = None


class LayoutEditCommitRequest(LayoutEditPreviewRequest):
    """Request to commit validated manual 2D geometry edits as a new layout version."""

    expected_version: int = Field(ge=1)
    summary: str = Field(default="Manual 2D geometry edit", min_length=1, max_length=300)


class PlotPreviewMetricRead(BaseModel):
    """Computed geometric metrics returned before and after 2D edits."""

    key: str
    plot_id: str | None
    owner_id: str | None
    plot_label: str
    target_area: float
    actual_area: float
    perimeter_m: float
    frontage_m: float
    min_width_m: float
    compactness: float
    has_road_access: bool
    area_diff_sqm: float
    geometry_geojson: dict[str, Any]


class ValidationCheckPreview(BaseModel):
    """Non-persisted validation check result produced during live edit preview."""

    check_type: str
    status: ValidationCheckStatus
    severity: ConstraintSeverity
    details_json: dict[str, Any]


class AffectedPreferenceDeltaRead(BaseModel):
    """Change in satisfaction for a single owner preference caused by a draft edit."""

    preference_type: str
    priority: str
    priority_rank: int
    before_fit_score: float | None
    after_fit_score: float
    delta_score: float
    impact_status: Literal["improved", "worsened", "unchanged", "new"]
    detail: str


class OwnerEditImpactRead(BaseModel):
    """Per-owner area, frontage, valuation, and preference impact across a draft edit."""

    owner_id: str | None
    owner_name: str
    plot_label: str
    area_before_sqm: float | None
    area_after_sqm: float
    area_delta_sqm: float
    frontage_before_m: float | None
    frontage_after_m: float
    frontage_delta_m: float
    preference_score_before: float | None
    preference_score_after: float
    preference_score_delta: float
    estimated_value_delta: float | None = None
    valuation_currency: str | None = None
    affected_preferences: list[AffectedPreferenceDeltaRead] = Field(default_factory=list)


class LayoutEditPreviewResponse(BaseModel):
    """Live re-validation and metric calculation output for candidate edits."""

    layout_id: str
    current_version: int
    overall_status: LayoutStatus
    can_commit: bool
    total_plots_area_sqm: float
    total_roads_area_sqm: float
    plots: list[PlotPreviewMetricRead]
    validations: list[ValidationCheckPreview]
    blocking_reasons: list[str]
    owner_impacts: list[OwnerEditImpactRead] = Field(default_factory=list)
    impact_summary: list[str] = Field(default_factory=list)


class LayoutExportRequest(BaseModel):
    """Request to generate a downloadable PDF report or DXF CAD artifact."""

    format: Literal["pdf", "dxf"]


class DocumentRead(BaseModel):
    """Exported PDF or DXF artifact metadata with protected download URL."""

    id: str
    project_id: str
    layout_id: str
    layout_version: int
    type: str
    filename: str
    checksum: str
    file_size_bytes: int
    generated_at: datetime
    metadata_json: dict[str, Any]
    download_url: str
