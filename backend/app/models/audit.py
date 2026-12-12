"""Append-only audit trail model."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.models.user import utc_now


class AuditEvent(SQLModel, table=True):
    """Append-only record of key mutations, role changes, preferences, and approvals."""

    __tablename__ = "audit_events"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str | None = Field(
        default=None, foreign_key="projects.id", index=True, max_length=36
    )
    actor_id: str = Field(foreign_key="users.id", index=True, max_length=36)
    event_type: str = Field(index=True, max_length=80)
    object_type: str = Field(max_length=60)
    object_id: str = Field(max_length=36)
    before_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    after_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    timestamp: datetime = Field(default_factory=utc_now, index=True)
