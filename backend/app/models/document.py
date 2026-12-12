"""Generated PDF report and DXF CAD export metadata model."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.models.user import utc_now


class Document(SQLModel, table=True):
    """Exported PDF planning report or DXF CAD file scoped to a layout and project."""

    __tablename__ = "documents"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    layout_version: int = Field(default=1)
    type: str = Field(index=True, max_length=24)  # "pdf" | "dxf"
    filename: str = Field(max_length=255)
    storage_key: str = Field(max_length=500)
    checksum: str = Field(max_length=64)
    file_size_bytes: int = Field(default=0)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    generated_at: datetime = Field(default_factory=utc_now)
    metadata_json: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
