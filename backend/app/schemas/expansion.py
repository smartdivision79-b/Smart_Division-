"""Pydantic schemas for Phase 7: 3D twin, building concepts, terrain, drainage & costs."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class BuildingConceptCreate(BaseModel):
    """Create a conceptual building footprint & massing placement inside a plot."""

    concept_type: Literal[
        "residential_home", "duplex", "courtyard_villa", "mixed_use", "open_pavilion"
    ] = "residential_home"
    stories: int = Field(default=2, ge=1, le=5)
    floor_height_m: float = Field(default=3.2, ge=2.4, le=5.0)
    footprint_width_m: float = Field(default=10.0, gt=2.0, le=80.0)
    footprint_depth_m: float = Field(default=12.0, gt=2.0, le=80.0)
    setback_front_m: float = Field(default=3.0, ge=0.0, le=30.0)
    setback_side_m: float = Field(default=2.0, ge=0.0, le=20.0)
    setback_rear_m: float = Field(default=3.0, ge=0.0, le=30.0)
    setback_source: str = Field(
        default="User-configured conceptual setback assumptions (not jurisdiction verified)",
        min_length=1,
        max_length=240,
    )
    orientation_deg: float = Field(default=0.0, ge=-180.0, le=180.0)
    parking_spaces: int = Field(default=2, ge=0, le=20)


class BuildingConceptRead(BaseModel):
    """Conceptual building massing + envelope & daylight screening warnings."""

    id: str
    plot_id: str
    layout_id: str
    concept_type: str
    footprint_geometry: dict[str, Any]
    parameters_json: dict[str, Any]
    status: str
    created_at: datetime
    disclaimer: str


class TerrainDatasetRead(BaseModel):
    """Uploaded elevation dataset with computed slope, contour bands & flow paths."""

    id: str
    parcel_id: str
    resolution: float
    vertical_datum: str
    source: str
    date: str | None
    metadata_json: dict[str, Any]
    created_at: datetime


class TerrainJsonGridUpload(BaseModel):
    """Structured elevation grid JSON for terrain analysis (`x_min`, `y_min`, `grid`)."""

    x_min: float
    y_min: float
    resolution_m: float = Field(gt=0.1, le=500.0)
    vertical_datum: str = Field(default="LOCAL_DATUM", min_length=1, max_length=64)
    source: str = Field(default="User elevation grid", min_length=1, max_length=240)
    date: str | None = Field(default=None, max_length=40)
    grid: list[list[float]] = Field(min_length=2)


class DrainageScreeningRead(BaseModel):
    """Preliminary drainage corridor & low-lying screening analysis."""

    layout_id: str
    has_elevation_data: bool
    screening_basis: str
    summary: str
    flow_paths: list[list[list[float]]]
    low_lying_zones: list[dict[str, Any]]
    plot_warnings: list[dict[str, Any]]
    suggestions: list[str]
    disclaimer: str


class CostLineItemInput(BaseModel):
    """Optional unit-rate override for one cost or value scenario line item."""

    category: Literal[
        "roads",
        "earthworks",
        "drainage",
        "utilities",
        "conceptual_construction",
        "preliminary_plot_value",
    ]
    unit_rate: float = Field(ge=0.0)
    source: str = Field(default="User override", min_length=1, max_length=200)
    assumptions: str = Field(default="", max_length=300)


class CostScenarioCreate(BaseModel):
    """Compute & store a preliminary development cost and optional value scenario."""

    scenario_name: str = Field(default="Baseline Concept", min_length=1, max_length=100)
    currency: str | None = Field(default=None, max_length=12)
    comparable_value_per_sqm: float | None = Field(default=None, ge=0.0)
    comparable_source: str | None = Field(default=None, max_length=240)
    overrides: list[CostLineItemInput] = Field(default_factory=list)


class CostEstimateRead(BaseModel):
    """Stored itemized preliminary cost or value benchmark entry."""

    id: str
    project_id: str
    layout_id: str
    category: str
    item_label: str
    quantity: float
    unit: str
    unit_rate: float
    total_amount: float
    currency: str
    assumptions_json: dict[str, Any]
    estimate_date: datetime


class CostSummaryResponse(BaseModel):
    """Scenario totals plus explicit disclaimers preventing appraisal misrepresentation."""

    layout_id: str
    currency: str
    total_development_cost: float
    preliminary_estimated_gross_value: float | None
    items: list[CostEstimateRead]
    disclaimer: str


class Model3DResponse(BaseModel):
    """Authoritative 3D Digital Twin scene assembled directly from 2D layout + terrain."""

    layout_id: str
    layout_name: str
    layout_version: int
    projected_crs: str
    bounds_projected: list[float]
    has_terrain_elevation: bool
    surface_mode: Literal["flat_conceptual", "dem_elevation"]
    surface_label: str
    terrain_metadata: dict[str, Any] | None
    parcel_rings: list[list[list[float]]]
    plots: list[dict[str, Any]]
    roads: list[dict[str, Any]]
    shared_areas: list[dict[str, Any]]
    site_features: list[dict[str, Any]]
    buildings: list[BuildingConceptRead]
    flow_paths: list[list[list[float]]]
    disclaimer: str
