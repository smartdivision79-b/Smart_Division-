"""Phase 7 expansion models: building concepts, terrain datasets, and preliminary costs."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.models.user import utc_now


class BuildingConcept(SQLModel, table=True):
    """Conceptual building footprint and massing model placed inside a plot."""

    __tablename__ = "buildings"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    plot_id: str = Field(foreign_key="plots.id", index=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    concept_type: str = Field(default="residential_home", max_length=64)
    footprint_geometry: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    parameters_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    status: str = Field(default="conceptual", max_length=32)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)


class TerrainDataset(SQLModel, table=True):
    """Uploaded elevation raster/grid dataset with vertical datum, source & resolution."""

    __tablename__ = "terrain_datasets"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    parcel_id: str = Field(foreign_key="parcels.id", index=True, max_length=36)
    storage_key: str = Field(max_length=500)
    resolution: float = Field(default=5.0)
    vertical_datum: str = Field(default="UNKNOWN", max_length=64)
    source: str = Field(default="user_uploaded", max_length=240)
    date: str | None = Field(default=None, max_length=40)
    metadata_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)


class CostEstimate(SQLModel, table=True):
    """Configurable preliminary development cost or comparison value scenario item."""

    __tablename__ = "cost_estimates"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    category: str = Field(index=True, max_length=64)
    item_label: str = Field(default="", max_length=160)
    quantity: float = Field(default=0.0)
    unit: str = Field(default="m2", max_length=32)
    unit_rate: float = Field(default=0.0)
    total_amount: float = Field(default=0.0)
    currency: str = Field(default="INR", max_length=12)
    assumptions_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    estimate_date: datetime = Field(default_factory=utc_now)
    created_by: str = Field(foreign_key="users.id", max_length=36)
